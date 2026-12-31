"""Keeps clients and their files in the data folder."""

import json
import shutil
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict
from functools import cached_property
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from ..domain.clients import Client, DatabaseConnection
from ..domain.documents import StoredFile
from ..domain.errors import NotFound, SecretKeyMismatch

_FERNET_START = "gAAAAA"  # every value Fernet encrypts begins with this


class SecretBox:
    """Encrypts single values with SECRET_KEY."""

    def __init__(self, secret_key: str):
        self._secret_key = secret_key

    @cached_property
    def _fernet(self) -> Fernet:
        # Made on first use, so the service can start, closed, before it has keys
        if not self._secret_key:
            raise SecretKeyMismatch("SECRET_KEY is not set. Run: python service.py admin-key")
        return Fernet(self._secret_key)

    def lock(self, value: str) -> str:
        return self._fernet.encrypt(value.encode()).decode()

    def unlock(self, value: str) -> str:
        # The original project kept links and keys as plain text. Those are read
        # as they are, and encrypted the next time the client is saved.
        if not value.startswith(_FERNET_START):
            return value
        try:
            return self._fernet.decrypt(value.encode()).decode()
        except InvalidToken as error:
            raise SecretKeyMismatch(
                "SECRET_KEY in .env has changed. Put the old one back to open the saved clients."
            ) from error


class JsonClientRepository:
    """All clients in one JSON file, with their secrets encrypted."""

    def __init__(self, folder: Path, box: SecretBox):
        self._file = folder / "clients.json"
        self._box = box
        self._lock = threading.Lock()

    def all(self) -> list[Client]:
        return [self._from_record(record) for record in self._read().values()]

    def get(self, client_id: str) -> Client | None:
        record = self._read().get(client_id)
        return self._from_record(record) if record else None

    def add(self, client: Client) -> None:
        with self._lock:
            self._write({**self._read(), client.id: self._to_record(client)})

    def update(self, client_id: str, change: Callable[[Client], Client]) -> Client:
        with self._lock:
            records = self._read()
            if client_id not in records:
                raise NotFound("That client no longer exists.")
            client = change(self._from_record(records[client_id]))
            records[client_id] = self._to_record(client)
            self._write(records)
            return client

    def delete(self, client_id: str) -> None:
        with self._lock:
            records = self._read()
            records.pop(client_id, None)
            self._write(records)

    def _read(self) -> dict[str, dict[str, Any]]:
        try:
            return json.loads(self._file.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}

    def _write(self, records: dict[str, dict[str, Any]]) -> None:
        self._file.parent.mkdir(parents=True, exist_ok=True)
        # Written beside the real file and swapped in, so a crash cannot leave half
        unfinished = self._file.with_suffix(".json.tmp")
        unfinished.touch(mode=0o600)
        unfinished.write_text(json.dumps(records, indent=2), encoding="utf-8")
        unfinished.replace(self._file)

    def _to_record(self, client: Client) -> dict[str, Any]:
        record = asdict(client)
        record["link_token"] = self._box.lock(client.link_token)
        record["api_key"] = self._box.lock(client.api_key)
        if client.connection:
            record["connection"]["password"] = self._box.lock(client.connection.password)
        return record

    def _from_record(self, record: dict[str, Any]) -> Client:
        connection = record["connection"]
        if connection:
            password = self._box.unlock(connection["password"])
            connection = DatabaseConnection(**{**connection, "password": password})
        return Client(
            id=record["id"],
            name=record["name"],
            tagline=record.get("tagline", ""),
            active=record["active"],
            link_token=self._box.unlock(record["link_token"]),
            api_key=self._box.unlock(record["api_key"]),
            connection=connection,
            access={table: tuple(columns) for table, columns in record["access"].items()},
        )


class ClientFolders:
    """The files each client's chatbot can read, one folder per client."""

    def __init__(self, folder: Path):
        self._root = folder / "files"

    def names_and_sizes(self, client_id: str) -> list[StoredFile]:
        folder = self._root / client_id
        if not folder.is_dir():
            return []
        files = [StoredFile(p.name, p.stat().st_size) for p in folder.iterdir() if p.is_file()]
        return sorted(files, key=lambda file: file.name.lower())

    @contextmanager
    def incoming(self, client_id: str, name: str, content: bytes) -> Iterator[Path]:
        folder = self._root / client_id
        waiting = folder / "incoming" / name
        waiting.parent.mkdir(parents=True, exist_ok=True)
        waiting.write_bytes(content)
        try:
            yield waiting
            waiting.replace(folder / name)
        finally:
            waiting.unlink(missing_ok=True)

    def remove(self, client_id: str, name: str) -> None:
        (self._root / client_id / name).unlink(missing_ok=True)

    def remove_all(self, client_id: str) -> None:
        shutil.rmtree(self._root / client_id, ignore_errors=True)
