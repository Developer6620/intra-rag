import sqlglot
from sqlglot import exp

from ..domain.answers import MAX_RESULT_ROWS, ApprovedQuery
from ..domain.catalog import Catalog, Table
from ..domain.errors import QueryRefused

# Harmless functions that sqlglot does not know by name. Any other unknown one is
# refused: it could be SLEEP, LOAD_FILE or a function stored in the database.
_KNOWN_FUNCTIONS = frozenset(
    {
        "YEARWEEK", "MAKEDATE", "PERIOD_DIFF", "PERIOD_ADD", "TRUNCATE", "FIELD",
        "ELT", "FIND_IN_SET", "MID", "TIME_TO_SEC", "SEC_TO_TIME",
    }
)  # fmt: skip


class SqlGlotGuard:
    """Lets through a single SELECT, and only on the allowed columns.

    In the query that runs, every table is replaced by one holding nothing but
    its allowed columns:

        FROM employees  ->  FROM (SELECT id, name FROM employees) AS employees

    To the rest of the query a hidden column does not exist, so the database
    itself rejects it however it is written, and * cannot reveal it.
    """

    def approve(self, sql: str, allowed: Catalog, database: str) -> ApprovedQuery:
        query = self._single_select(sql)
        self._refuse_dangerous_parts(query)
        query = self._limit_rows(query)
        # Comments are dropped, because MySQL runs the ones that start with /*!
        shown = query.sql(dialect="mysql", comments=False)
        self._narrow_tables(query, allowed, database)
        return ApprovedQuery(shown, query.sql(dialect="mysql", comments=False))

    @staticmethod
    def _single_select(sql: str) -> exp.Query:
        try:
            statements = [s for s in sqlglot.parse(sql, read="mysql") if s]
        except sqlglot.errors.SqlglotError as error:
            raise QueryRefused("The SQL could not be read") from error
        if len(statements) != 1 or not isinstance(statements[0], (exp.Select, exp.SetOperation)):
            raise QueryRefused("Only a single SELECT is allowed")
        return statements[0]

    @staticmethod
    def _refuse_dangerous_parts(query: exp.Query) -> None:
        # A name defined in WITH can hide a real table, so WITH is refused too
        if query.find(exp.Into, exp.Lock, exp.With):
            raise QueryRefused("SELECT INTO, row locks and WITH are not allowed")
        if query.find(exp.Parameter, exp.SessionParameter):
            raise QueryRefused("Server variables are not allowed")
        for function in query.find_all(exp.Anonymous):
            if function.name.upper() not in _KNOWN_FUNCTIONS:
                raise QueryRefused("An unknown function is not allowed")

    @staticmethod
    def _limit_rows(query: exp.Query) -> exp.Query:
        limit = query.args.get("limit")
        size = limit.expression.name if isinstance(limit, exp.Limit) else ""
        if size.isdigit() and int(size) <= MAX_RESULT_ROWS:
            return query
        return query.limit(MAX_RESULT_ROWS)

    @staticmethod
    def _narrow_tables(query: exp.Query, allowed: Catalog, database: str) -> None:
        # MySQL on Windows ignores upper and lower case in table names
        any_case = {name.lower(): table for name, table in allowed.items()}
        for reference in list(query.find_all(exp.Table)):
            if reference.catalog or (reference.db and reference.db.lower() != database.lower()):
                raise QueryRefused("Another database is not allowed")
            name = reference.name
            table: Table | None = allowed.get(name) or any_case.get(name.lower())
            if table is None:
                raise QueryRefused("A table in the query is not allowed")
            if reference.args.get("joins"):
                raise QueryRefused("Joins inside brackets are not allowed")
            narrowed = exp.select(
                *(exp.column(column, quoted=True) for column in table.column_names)
            ).from_(exp.table_(table.name, db=database, quoted=True))
            alias = exp.to_identifier(reference.alias or name, quoted=True)
            reference.replace(narrowed.subquery(alias))
        for column in query.find_all(exp.Column):
            column.set("db", None)  # rag_company.orders.id -> orders.id
