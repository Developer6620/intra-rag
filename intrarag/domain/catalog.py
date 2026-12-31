"""The tables of a company database, and which of their columns may be used."""

import re
from collections.abc import Mapping
from dataclasses import dataclass, replace

# Words that often mean private data. The dashboard marks these columns, and
# "Allow all" leaves them out.
_PRIVATE_WORDS = re.compile(
    r"pass|pwd|secret|token|salar|payroll|cnic|ssn|card|cvv|otp|hash|"
    r"iban|account_no|api_?key|private",
    re.IGNORECASE,
)

# Table name -> allowed columns, in the order of the table. An empty mapping
# allows nothing. None, where accepted, means everything the login can read.
ColumnAccess = Mapping[str, tuple[str, ...]]


@dataclass(frozen=True, slots=True)
class ColumnReference:
    table: str
    column: str


@dataclass(frozen=True, slots=True)
class Column:
    name: str
    type: str
    comment: str = ""
    refers_to: ColumnReference | None = None


@dataclass(frozen=True, slots=True)
class Table:
    name: str
    comment: str
    approximate_rows: int | None
    columns: tuple[Column, ...] = ()

    @property
    def column_names(self) -> tuple[str, ...]:
        return tuple(column.name for column in self.columns)

    def looks_private(self, column: Column) -> bool:
        return bool(_PRIVATE_WORDS.search(f"{self.name} {column.name} {column.comment}"))


# Table name -> table. Ordered by name, as the database returns it.
Catalog = Mapping[str, Table]


@dataclass(frozen=True, slots=True)
class PreviewPage:
    rows: list[list[str | None]]
    more: bool


def permitted(catalog: Catalog, access: ColumnAccess | None) -> dict[str, Table]:
    """Return the catalog reduced to the columns the chatbot may use."""
    if access is None:
        return {name: table for name, table in catalog.items() if table.columns}
    reduced = {}
    for name, table in catalog.items():
        allowed = frozenset(access.get(name, ()))
        columns = tuple(c for c in table.columns if c.name in allowed)
        if columns:
            reduced[name] = replace(table, columns=columns)
    return reduced


def existing_columns(catalog: Catalog, requested: Mapping[str, list[str]]) -> ColumnAccess:
    """Keep the requested columns that really exist, in table order."""
    access = {name: tuple(columns) for name, columns in requested.items()}
    return {name: table.column_names for name, table in permitted(catalog, access).items()}


def describe(catalog: Catalog) -> str:
    """Write the tables out for the language model.

    Only what is in the given catalog appears, so with a reduced one the model
    never learns that other columns exist.
    """
    visible = {name: frozenset(table.column_names) for name, table in catalog.items()}
    lines = []
    for table in catalog.values():
        lines.append(f"{table.name}: {table.comment}")
        for column in table.columns:
            line = f"  {column.name} {column.type}"
            target = column.refers_to
            if target and target.column in visible.get(target.table, ()):
                line += f" -> {target.table}.{target.column}"  # shows how to join
            if column.comment:
                line += f" ({column.comment})"
            lines.append(line)
    return "\n".join(lines)
