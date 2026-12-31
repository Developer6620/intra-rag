import hashlib
from enum import StrEnum
from pathlib import Path

from ..domain.errors import NoTextFound, UnreadableDocument
from .documents import DocumentIndex
from .ports import PassageStore


class SyncOutcome(StrEnum):
    STORED = "Stored"
    SKIPPED = "Skipped"
    REMOVED = "Removed"
    FAILED = "FAILED"


class FolderSync:
    """Keeps a collection matched to a folder. The folder decides what is stored."""

    def __init__(
        self, folder: Path, collection: str, documents: DocumentIndex, store: PassageStore
    ):
        self.folder = folder
        self._collection = collection
        self._documents = documents
        self._store = store

    def known_files(self) -> set[str]:
        """Files in the folder, and files stored from it earlier."""
        in_folder = {path.name for path in self.folder.iterdir() if path.is_file()}
        return in_folder | self._store.fingerprints(self._collection).keys()

    def sync(self, name: str) -> tuple[SyncOutcome, str] | None:
        """Handle one file as it is now. Returns None if there was nothing to do.

        What happened to the file does not matter, so doing this twice is harmless.
        """
        path = self.folder / name
        stored = self._store.fingerprints(self._collection)
        if not path.is_file():
            if name not in stored:
                return None
            self._documents.remove(self._collection, name)
            return SyncOutcome.REMOVED, ""

        fingerprint = hashlib.sha256(path.read_bytes()).hexdigest()
        if stored.get(name) == fingerprint:
            return SyncOutcome.SKIPPED, "no change"
        try:
            count = self._documents.add(self._collection, path)
        except (NoTextFound, UnreadableDocument) as error:
            self._documents.remove(self._collection, name)
            return SyncOutcome.FAILED, str(error)
        # Saved last, so an interrupted run is done again next time
        self._store.set_fingerprint(self._collection, name, fingerprint)
        return SyncOutcome.STORED, f"{count} chunks"
