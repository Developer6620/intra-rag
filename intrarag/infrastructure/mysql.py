"""Read-only access to MySQL and MariaDB."""

import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from typing import Any

import pymysql

from ..domain.answers import ApprovedQuery
from ..domain.catalog import Column, ColumnReference, PreviewPage, Table
from ..domain.clients import DatabaseConnection
from ..domain.errors import DatabaseUnavailable, QueryFailed

_QUERY_SECONDS = 5
_PREVIEW_ROWS = 25
_PREVIEW_LENGTH = 120

_SYSTEM_DATABASES = frozenset(
    {"information_schema", "mysql", "performance_schema", "sys", "phpmyadmin"}
)
_READ_RIGHTS = frozenset({"SELECT", "USAGE", "SHOW VIEW"})

# What the person at the dashboard can do about it. The driver's own message can
# hold user names and addresses, so it is never passed on.
_EXPLANATIONS = {
    1044: "This user is not allowed to open that database.",
    1045: "The username or password is wrong.",
    1049: "There is no database with that name on this server.",
    1130: "The server does not accept connections from this computer.",
    2003: "Nothing answered at that host and port. Check both, and that MySQL is running.",
    2013: "The server closed the connection. Check the port.",
}

_TABLES = """
    SELECT table_name, table_comment, table_rows
    FROM information_schema.tables
    WHERE table_schema = %s ORDER BY table_name"""

_COLUMNS = """
    SELECT c.table_name, c.column_name, c.column_type, c.column_comment,
           MAX(k.referenced_table_name), MAX(k.referenced_column_name)
    FROM information_schema.columns c
    LEFT JOIN information_schema.key_column_usage k
      ON k.table_schema = c.table_schema AND k.table_name = c.table_name
     AND k.column_name = c.column_name AND k.referenced_table_name IS NOT NULL
    WHERE c.table_schema = %s
    GROUP BY c.table_name, c.column_name, c.column_type, c.column_comment, c.ordinal_position
    ORDER BY c.table_name, c.ordinal_position"""


def _unavailable(error: Exception) -> DatabaseUnavailable:
    code = error.args[0] if error.args else 0
    return DatabaseUnavailable(
        _EXPLANATIONS.get(code, f"The database refused the connection ({code}).")
    )


def _quoted(name: str) -> str:
    return "`" + name.replace("`", "``") + "`"


def _as_preview(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, bytes):
        return "(binary data)"
    text = str(value)
    return text if len(text) <= _PREVIEW_LENGTH else text[:_PREVIEW_LENGTH] + "…"


class MySqlGateway:
    @contextmanager
    def open(self, connection: DatabaseConnection) -> Iterator["MySqlSession"]:
        link = self._connect(connection)
        try:
            self._restrict(link)
            yield MySqlSession(link, connection.database)
        except pymysql.MySQLError as error:
            raise _unavailable(error) from error
        finally:
            link.close()

    def database_names(self, connection: DatabaseConnection) -> list[str]:
        with self.open(replace(connection, database="")) as session:
            return session.database_names()

    @staticmethod
    def _connect(connection: DatabaseConnection) -> pymysql.Connection:
        try:
            return pymysql.connect(
                host=connection.host,
                port=connection.port,
                user=connection.user,
                password=connection.password,
                database=connection.database or None,
                charset="utf8mb4",
                autocommit=True,
                connect_timeout=5,
                read_timeout=_QUERY_SECONDS + 5,
            )
        # A host that does not speak MySQL can raise the last two
        except (pymysql.MySQLError, OSError, RuntimeError) as error:
            raise _unavailable(error) from error

    @staticmethod
    def _restrict(link: pymysql.Connection) -> None:
        """Have the server refuse writes and stop slow queries, whatever the login may do."""
        with link.cursor() as cursor:
            try:
                cursor.execute("SET SESSION TRANSACTION READ ONLY")
                try:  # MariaDB counts in seconds, MySQL in milliseconds
                    cursor.execute("SET SESSION max_statement_time = %s", (_QUERY_SECONDS,))
                except pymysql.MySQLError:
                    cursor.execute("SET SESSION max_execution_time = %s", (_QUERY_SECONDS * 1000,))
            except pymysql.MySQLError as error:
                raise DatabaseUnavailable(
                    "This server does not support read-only connections."
                ) from error


class MySqlSession:
    def __init__(self, link: pymysql.Connection, database: str):
        self._link = link
        self._database = database

    def database_names(self) -> list[str]:
        names = (name for (name,) in self._fetch("SHOW DATABASES"))
        return [name for name in names if name.lower() not in _SYSTEM_DATABASES]

    def can_write(self) -> bool:
        """True if the login has more rights than reading."""
        for (grant,) in self._fetch("SHOW GRANTS FOR CURRENT_USER"):
            match = re.match(r"GRANT (.+?) ON ", grant)
            if match:
                rights = re.sub(r"\(.*?\)", "", match[1]).split(",")
                if {right.strip().upper() for right in rights} - _READ_RIGHTS:
                    return True
        return False

    def catalog(self) -> dict[str, Table]:
        columns: dict[str, list[Column]] = {}
        for table, name, type_, comment, ref_table, ref_column in self._fetch(
            _COLUMNS, self._database
        ):
            target = ColumnReference(ref_table, ref_column) if ref_table else None
            columns.setdefault(table, []).append(Column(name, type_, comment or "", target))
        return {
            # MySQL writes the word VIEW in the comment of a view
            name: Table(
                name,
                "" if comment == "VIEW" else comment or "",
                rows,
                tuple(columns.get(name, ())),
            )
            for name, comment, rows in self._fetch(_TABLES, self._database)
        }

    def preview(self, table: str, page: int) -> PreviewPage:
        # One row more than is shown tells whether there is a next page
        rows = self._fetch(
            f"SELECT * FROM {_quoted(self._database)}.{_quoted(table)} LIMIT %s OFFSET %s",
            _PREVIEW_ROWS + 1,
            page * _PREVIEW_ROWS,
        )
        shown = [[_as_preview(value) for value in row] for row in rows[:_PREVIEW_ROWS]]
        return PreviewPage(shown, more=len(rows) > _PREVIEW_ROWS)

    def run(self, query: ApprovedQuery) -> list[dict[str, Any]]:
        try:
            with self._link.cursor(pymysql.cursors.DictCursor) as cursor:
                cursor.execute(query.runnable)
                return list(cursor.fetchall())
        except pymysql.MySQLError as error:
            raise QueryFailed(str(error)) from error

    def _fetch(self, sql: str, *values: Any) -> tuple[tuple, ...]:
        with self._link.cursor() as cursor:
            cursor.execute(sql, values or None)
            return cursor.fetchall()
