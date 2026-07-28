"""Per-format text normalisation.

Normalisation exists to improve embedding quality only: the text stored as a
snippet and cited back to the user is the original, so a citation stays verbatim
even when the source contains OCR damage.

HTML is the one exception, and ``source_text`` is where it is drawn. A reader of
``<div class="price">&pound;7.99</div>`` sees ``£7.99``, so that is what an
extractor quotes -- comparing it against the raw markup rejects a correct
quotation as though it were invented. HTML is therefore flattened before
extraction. That is safe because it is lossless: no character the document did
not contain is introduced. ``repair_ocr`` is the opposite, rewriting ``ug`` to
``µg``, so OCR text is never treated this way -- see ADR-001 §Ingestion pipeline.
"""

import html
import re
from html.parser import HTMLParser

from .models import DocFormat

#: OCR damage observed in the scanned datasheet. Order matters: the longer
#: cobalamin repair runs before the generic digit-for-letter ones.
_OCR_REPAIRS: list[tuple[str, str]] = [
    ("Methylcobalam1n", "Methylcobalamin"),
    ("cobalam1n", "cobalamin"),
    ("Vitam1n", "Vitamin"),
    ("vitam1n", "vitamin"),
    ("taglich", "täglich"),
    ("Fullstoff", "Füllstoff"),
    ("Unterstutzt", "Unterstützt"),
]

_UG_RE = re.compile(r"(?<=\d)\s?ug\b")
_DOT_LEADER_RE = re.compile(r"\.{4,}")


_BREAK_TAGS = {"li", "p", "div", "h1", "h2", "h3", "h4", "tr", "br"}


class _TextExtractor(HTMLParser):
    """Flattens HTML to text, keeping ``<span>Label:</span> Value`` pairs on one line.

    Each run of text remembers the source line it came from, so a snippet quoted
    from the flattened text can still be traced to a line in the original file.
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._parts: list[tuple[str, int | None]] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style"}:
            self._skip_depth += 1
        elif tag in _BREAK_TAGS:
            self._parts.append(("\n", None))

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style"} and self._skip_depth:
            self._skip_depth -= 1
        elif tag in _BREAK_TAGS - {"br"}:
            self._parts.append(("\n", None))

    def handle_data(self, data: str) -> None:
        if self._skip_depth:
            return
        # A text run can span several source lines (a wrapped &lt;p&gt;). Split it so
        # each output line keeps the source line it actually came from.
        start_line = self.getpos()[0]
        for offset, piece in enumerate(data.split("\n")):
            if offset:
                self._parts.append(("\n", None))
            text = piece.strip()
            if text:
                self._parts.append((text + " ", start_line + offset))

    def text_with_lines(self) -> tuple[str, list[int]]:
        """The flattened text, plus the source line each of its lines came from."""
        buffered: list[tuple[str, int | None]] = []
        current: list[str] = []
        origin: int | None = None

        for chunk, source_line in self._parts:
            if chunk == "\n":
                buffered.append(("".join(current), origin))
                current, origin = [], None
                continue
            current.append(chunk)
            if origin is None:
                origin = source_line
        buffered.append(("".join(current), origin))

        lines: list[str] = []
        origins: list[int] = []
        for raw_line, source_line in buffered:
            cleaned = re.sub(r"[ \t]+", " ", raw_line).strip()
            if cleaned:
                lines.append(cleaned)
                origins.append(source_line or 1)
        return "\n".join(lines), origins


def html_to_text_with_lines(source: str) -> tuple[str, list[int]]:
    """Flatten HTML, returning the text and a source line number per output line."""
    parser = _TextExtractor()
    parser.feed(source)
    parser.close()
    text, origins = parser.text_with_lines()
    return html.unescape(text), origins


def html_to_text(source: str) -> str:
    return html_to_text_with_lines(source)[0]


def repair_ocr(source: str) -> str:
    text = source
    for wrong, right in _OCR_REPAIRS:
        text = text.replace(wrong, right)
    text = _UG_RE.sub(" µg", text)
    text = _DOT_LEADER_RE.sub(" ", text)
    return text


def source_text(raw: str, doc_format: DocFormat) -> str:
    """The text facts are extracted from and snippets are quoted against.

    HTML is flattened so a quotation matches what a reader sees; every other
    format stays raw, so a citation never claims the scanned datasheet printed
    "µg" where it printed "ug".
    """
    return html_to_text(raw) if doc_format is DocFormat.html else raw


def source_line_map(raw: str, doc_format: DocFormat) -> list[int] | None:
    """Source line per line of ``source_text``, or None when it is the raw text."""
    if doc_format is not DocFormat.html:
        return None
    return html_to_text_with_lines(raw)[1]


def embedding_text(text: str, doc_format: DocFormat) -> str:
    """Embedding form of text that has already been through ``source_text``.

    HTML was flattened there, so only the remaining per-format cleanup applies.
    """
    return text if doc_format is DocFormat.html else normalize(text, doc_format)


def normalize(text: str, doc_format: DocFormat) -> str:
    """Return the embedding-facing form of ``text``."""
    match doc_format:
        case DocFormat.html:
            return html_to_text(text)
        case DocFormat.ocr_text:
            return repair_ocr(text)
        case _:
            return "\n".join(line.rstrip() for line in text.splitlines())
