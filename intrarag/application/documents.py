from collections.abc import Iterator
from itertools import batched
from pathlib import Path

from ..domain.documents import Chunk, Passage, split_into_chunks
from ..domain.errors import NoTextFound
from .ports import Embedder, PassageStore, TextExtractor

PASSAGES_PER_QUESTION = 4
_EMBEDDING_BATCH = 16  # keeps each request to the model small


class DocumentIndex:
    """Makes files searchable by meaning."""

    def __init__(self, extractor: TextExtractor, embedder: Embedder, store: PassageStore):
        self._extractor = extractor
        self._embedder = embedder
        self._store = store

    def add(self, collection: str, path: Path) -> int:
        """Store a file, replacing an older version. Returns the number of chunks."""
        chunks = list(self._chunks(path))
        if not chunks:
            raise NoTextFound("No text found. If this is a scanned PDF, it needs OCR first.")
        # All vectors come first, so the old version survives if the model fails
        vectors = [
            vector
            for batch in batched(chunks, _EMBEDDING_BATCH, strict=False)
            for vector in self._embedder.embed_chunks([chunk.text for chunk in batch])
        ]
        self._store.replace_file(collection, path.name, chunks, vectors)
        return len(chunks)

    def closest(
        self, collection: str, question: str, limit: int = PASSAGES_PER_QUESTION
    ) -> list[Passage]:
        if not self._store.has(collection):
            return []
        return self._store.closest(collection, self._embedder.embed_question(question), limit)

    def remove(self, collection: str, file: str) -> None:
        self._store.remove_file(collection, file)

    def drop(self, collection: str) -> None:
        self._store.drop(collection)

    def _chunks(self, path: Path) -> Iterator[Chunk]:
        for page, text in self._extractor.pages(path):
            for piece in split_into_chunks(text):
                yield Chunk(path.name, page, piece)
