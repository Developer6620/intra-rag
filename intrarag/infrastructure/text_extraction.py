from collections.abc import Iterator
from pathlib import Path

from pypdf import PdfReader

from ..domain.errors import UnreadableDocument


class FileTextExtractor:
    def pages(self, path: Path) -> Iterator[tuple[int, str]]:
        for number, text in enumerate(self._raw_pages(path), start=1):
            # PDFs break lines in odd places, so every run of white space becomes
            # one space. This also loses paragraph breaks.
            text = " ".join(text.split())
            if text:
                yield number, text

    @staticmethod
    def _raw_pages(path: Path) -> list[str]:
        try:
            if path.suffix.lower() == ".pdf":
                return [page.extract_text() or "" for page in PdfReader(path).pages]
            # "-sig" drops the invisible mark some Windows editors put first
            return [path.read_text(encoding="utf-8-sig")]
        except OSError:
            raise  # for example still locked by the program that is copying it
        except Exception as error:
            # A damaged PDF makes pypdf raise nearly anything, not only its own errors
            raise UnreadableDocument("The file could not be read.") from error
