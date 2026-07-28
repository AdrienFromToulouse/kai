"""Per-format text normalisation.

Normalisation exists to improve embedding quality only. The text stored as a
snippet and cited back to the user is always the original, so a citation is
verbatim even when the source contains OCR damage.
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


class _TextExtractor(HTMLParser):
    """Flattens HTML to text, keeping ``<span>Label:</span> Value`` pairs on one line."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._parts: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style"}:
            self._skip_depth += 1
        elif tag in {"li", "p", "div", "h1", "h2", "h3", "h4", "tr", "br"}:
            self._parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style"} and self._skip_depth:
            self._skip_depth -= 1
        elif tag in {"li", "p", "div", "h1", "h2", "h3", "h4", "tr"}:
            self._parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth:
            return
        text = data.strip()
        if text:
            self._parts.append(text + " ")

    def text(self) -> str:
        joined = "".join(self._parts)
        lines = [re.sub(r"[ \t]+", " ", line).strip() for line in joined.split("\n")]
        return "\n".join(line for line in lines if line)


def html_to_text(source: str) -> str:
    parser = _TextExtractor()
    parser.feed(source)
    parser.close()
    return html.unescape(parser.text())


def repair_ocr(source: str) -> str:
    text = source
    for wrong, right in _OCR_REPAIRS:
        text = text.replace(wrong, right)
    text = _UG_RE.sub(" µg", text)
    text = _DOT_LEADER_RE.sub(" ", text)
    return text


def normalize(text: str, doc_format: DocFormat) -> str:
    """Return the embedding-facing form of ``text``."""
    match doc_format:
        case DocFormat.html:
            return html_to_text(text)
        case DocFormat.ocr_text:
            return repair_ocr(text)
        case _:
            return "\n".join(line.rstrip() for line in text.splitlines())
