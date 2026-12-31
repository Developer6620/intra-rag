from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from .documents import Passage

MAX_RESULT_ROWS = 50


class Source(StrEnum):
    FILES = "files"
    DATABASE = "database"
    BOTH = "both"

    @property
    def uses_database(self) -> bool:
        return self is not Source.FILES

    @property
    def uses_files(self) -> bool:
        return self is not Source.DATABASE


@dataclass(frozen=True, slots=True)
class ApprovedQuery:
    """`shown` is what the model wrote, tidied. `runnable` is what may be run."""

    shown: str
    runnable: str


@dataclass(frozen=True, slots=True)
class QueryResult:
    sql: str
    rows: list[dict[str, Any]]


@dataclass(frozen=True, slots=True)
class Answer:
    text: str
    source: Source
    passages: tuple[Passage, ...] = ()
    result: QueryResult | None = None
