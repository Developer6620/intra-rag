"""What the use cases need from the outside world.

The infrastructure layer implements these. Nothing here or in the use cases
knows that the answers come from Ollama, Qdrant, MySQL or a JSON file.
"""

from collections.abc import Callable, Iterator, Sequence
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Any, Protocol

from ..domain.answers import ApprovedQuery
from ..domain.catalog import Catalog, PreviewPage
from ..domain.clients import Client, DatabaseConnection
from ..domain.documents import Chunk, Passage, StoredFile

Vector = list[float]


class LanguageModel(Protocol):
    def write(self, rules: str, prompt: str) -> str: ...

    def fill_in(self, rules: str, prompt: str, fields: dict[str, dict]) -> dict[str, Any]:
        """Reply with a value for each field. `fields` maps names to JSON schemas."""

    def is_online(self) -> bool: ...


class Embedder(Protocol):
    def embed_chunks(self, texts: Sequence[str]) -> list[Vector]: ...

    def embed_question(self, text: str) -> Vector: ...


class PassageStore(Protocol):
    def has(self, collection: str) -> bool: ...

    def closest(self, collection: str, vector: Vector, limit: int) -> list[Passage]: ...

    def replace_file(
        self, collection: str, file: str, chunks: Sequence[Chunk], vectors: Sequence[Vector]
    ) -> None: ...

    def remove_file(self, collection: str, file: str) -> None: ...

    def drop(self, collection: str) -> None: ...

    def fingerprints(self, collection: str) -> dict[str, str | None]:
        """File name -> fingerprint, or None for a file stored without one."""

    def set_fingerprint(self, collection: str, file: str, fingerprint: str) -> None: ...


class TextExtractor(Protocol):
    def pages(self, path: Path) -> Iterator[tuple[int, str]]:
        """Yield (page number, text) for each page that has text."""


class DatabaseSession(Protocol):
    def catalog(self) -> Catalog: ...

    def preview(self, table: str, page: int) -> PreviewPage: ...

    def can_write(self) -> bool: ...

    def run(self, query: ApprovedQuery) -> list[dict[str, Any]]: ...


class DatabaseGateway(Protocol):
    def open(self, connection: DatabaseConnection) -> AbstractContextManager[DatabaseSession]:
        """Open a read-only session that is closed afterwards."""

    def database_names(self, connection: DatabaseConnection) -> list[str]: ...


class SqlGuard(Protocol):
    def approve(self, sql: str, allowed: Catalog, database: str) -> ApprovedQuery:
        """Raise QueryRefused unless this only reads the allowed columns."""


class ClientRepository(Protocol):
    def all(self) -> list[Client]: ...

    def get(self, client_id: str) -> Client | None: ...

    def add(self, client: Client) -> None: ...

    def update(self, client_id: str, change: Callable[[Client], Client]) -> Client:
        """Read, change and save one client without losing a parallel change."""

    def delete(self, client_id: str) -> None: ...


class ClientFiles(Protocol):
    def names_and_sizes(self, client_id: str) -> list[StoredFile]: ...

    def incoming(self, client_id: str, name: str, content: bytes) -> AbstractContextManager[Path]:
        """Hold an upload aside, and keep it only if the block succeeds."""

    def remove(self, client_id: str, name: str) -> None: ...

    def remove_all(self, client_id: str) -> None: ...
