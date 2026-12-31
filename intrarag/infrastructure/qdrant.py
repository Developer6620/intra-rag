import uuid
from collections.abc import Iterator, Sequence
from contextlib import contextmanager

from qdrant_client import QdrantClient, models
from qdrant_client.http.exceptions import ApiException

from ..application.ports import Vector
from ..domain.documents import Chunk, Passage
from ..domain.errors import PassageStoreUnavailable

_SCROLL_PAGE = 500


@contextmanager
def _qdrant_errors() -> Iterator[None]:
    try:
        yield
    except ApiException as error:
        raise PassageStoreUnavailable("Qdrant is not responding.") from error


def _of_file(name: str) -> models.Filter:
    match = models.FieldCondition(key="file", match=models.MatchValue(value=name))
    return models.Filter(must=[match])


class QdrantPassageStore:
    def __init__(self, client: QdrantClient):
        self._client = client

    @_qdrant_errors()
    def has(self, collection: str) -> bool:
        return self._client.collection_exists(collection)

    @_qdrant_errors()
    def closest(self, collection: str, vector: Vector, limit: int) -> list[Passage]:
        hits = self._client.query_points(collection, query=vector, limit=limit).points
        return [
            Passage(
                hit.payload["file"], hit.payload["page"], hit.payload["text"], round(hit.score, 2)
            )
            for hit in hits
        ]

    @_qdrant_errors()
    def replace_file(
        self, collection: str, file: str, chunks: Sequence[Chunk], vectors: Sequence[Vector]
    ) -> None:
        if not self._client.collection_exists(collection):
            # The first file creates the collection. The model decides the vector size.
            params = models.VectorParams(size=len(vectors[0]), distance=models.Distance.COSINE)
            self._client.create_collection(collection, vectors_config=params)
        self._client.delete(collection, points_selector=_of_file(file))
        points = [
            models.PointStruct(
                id=str(uuid.uuid4()),
                vector=vector,
                payload={"file": chunk.file, "page": chunk.page, "text": chunk.text},
            )
            for chunk, vector in zip(chunks, vectors, strict=True)
        ]
        self._client.upload_points(collection, points, wait=True)

    @_qdrant_errors()
    def remove_file(self, collection: str, file: str) -> None:
        if self._client.collection_exists(collection):
            self._client.delete(collection, points_selector=_of_file(file))

    @_qdrant_errors()
    def drop(self, collection: str) -> None:
        if self._client.collection_exists(collection):
            self._client.delete_collection(collection)

    @_qdrant_errors()
    def fingerprints(self, collection: str) -> dict[str, str | None]:
        found: dict[str, str | None] = {}
        if not self._client.collection_exists(collection):
            return found
        offset = None
        while True:
            points, offset = self._client.scroll(
                collection, limit=_SCROLL_PAGE, offset=offset, with_payload=["file", "hash"]
            )
            found.update((p.payload["file"], p.payload.get("hash")) for p in points)
            if offset is None:
                return found

    @_qdrant_errors()
    def set_fingerprint(self, collection: str, file: str, fingerprint: str) -> None:
        self._client.set_payload(collection, payload={"hash": fingerprint}, points=_of_file(file))
