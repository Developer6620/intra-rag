import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import PurePosixPath

from .errors import InvalidInput

SUPPORTED_TYPES = frozenset({".pdf", ".txt", ".md"})

CHUNK_WORDS = 300
OVERLAP_WORDS = 40

_FORBIDDEN_IN_NAMES = re.compile(r'[<>:"|?*\x00-\x1f]')
_MAX_NAME_LENGTH = 150


@dataclass(frozen=True, slots=True)
class Chunk:
    file: str
    page: int
    text: str


@dataclass(frozen=True, slots=True)
class Passage:
    """A stored chunk that came back from a search."""

    file: str
    page: int
    text: str
    score: float


@dataclass(frozen=True, slots=True)
class StoredFile:
    name: str
    bytes: int


def is_supported(name: str) -> bool:
    return PurePosixPath(name).suffix.lower() in SUPPORTED_TYPES


def split_into_chunks(
    text: str, size: int = CHUNK_WORDS, overlap: int = OVERLAP_WORDS
) -> Iterator[str]:
    """Yield pieces of `size` words, each repeating the last `overlap` words.

    700 words become 1-300, 261-560 and 521-700.
    """
    words = text.split()
    for start in range(0, len(words), size - overlap):
        yield " ".join(words[start : start + size])
        # Otherwise a last piece could hold nothing but overlap
        if start + size >= len(words):
            return


def safe_file_name(name: str) -> str:
    """Return the bare file name, or refuse one that is unsafe to store."""
    # Both separators count, whatever system this runs on
    name = PurePosixPath(name.replace("\\", "/")).name.strip()
    if not is_supported(name) or name.startswith("."):
        raise InvalidInput("Only PDF, TXT and MD files work.")
    if _FORBIDDEN_IN_NAMES.search(name) or len(name) > _MAX_NAME_LENGTH:
        raise InvalidInput("Rename the file using simple characters, then try again.")
    return name
