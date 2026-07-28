"""Section-aware chunking over the original document text.

Chunks carry the original bytes and their 1-based inclusive line range, so any
snippet retrieved later can be traced back to exact lines of the source file.
"""

import re
from typing import NamedTuple

from .corpus import meta_for
from .models import Chunk

MAX_TOKENS = 500
SPLIT_TARGET_TOKENS = 400
OVERLAP_LINES = 2

_HEADING_RE = re.compile(r"^\s{0,3}#{1,6}\s")
_UNDERLINE_RE = re.compile(r"^\s*[=-]{4,}\s*$")


def estimate_tokens(text: str) -> int:
    """Rough token count. Precision beyond ±20% buys nothing at these sizes."""
    return max(1, len(text) // 4)


def _split_sections(lines: list[str]) -> list[tuple[int, int]]:
    """Group line indices into sections at headings and blank-line boundaries."""
    sections: list[tuple[int, int]] = []
    start: int | None = None

    for i, line in enumerate(lines):
        blank = not line.strip()
        if blank:
            if start is not None:
                sections.append((start, i - 1))
                start = None
            continue

        # An underline binds to the line above it rather than starting a section.
        starts_section = _HEADING_RE.match(line) and start is not None
        if starts_section:
            sections.append((start, i - 1))  # type: ignore[arg-type]
            start = i
            continue

        if start is None:
            start = i

    if start is not None:
        sections.append((start, len(lines) - 1))
    return sections


def _split_long(lines: list[str], start: int, end: int) -> list[tuple[int, int]]:
    """Break an oversized section at line boundaries, with a small overlap."""
    pieces: list[tuple[int, int]] = []
    cursor = start
    while cursor <= end:
        piece_end = cursor
        tokens = 0
        while piece_end <= end:
            tokens += estimate_tokens(lines[piece_end])
            if tokens >= SPLIT_TARGET_TOKENS and piece_end > cursor:
                break
            piece_end += 1
        piece_end = min(piece_end, end)
        pieces.append((cursor, piece_end))
        if piece_end >= end:
            break
        cursor = max(piece_end - OVERLAP_LINES + 1, cursor + 1)
    return pieces


def chunk_document(source_file: str, raw_text: str) -> list[Chunk]:
    """Chunk a document, preserving original text and line provenance."""
    meta = meta_for(source_file)
    lines = raw_text.splitlines()
    if not lines:
        return []

    sections = _split_sections(lines)
    if not sections:
        return []

    # Merge adjacent sections while they fit in one chunk.
    merged: list[tuple[int, int]] = []
    for start, end in sections:
        section_tokens = estimate_tokens("\n".join(lines[start : end + 1]))
        if section_tokens > MAX_TOKENS:
            merged.extend(_split_long(lines, start, end))
            continue
        if merged:
            prev_start, prev_end = merged[-1]
            combined = estimate_tokens("\n".join(lines[prev_start : end + 1]))
            if combined <= MAX_TOKENS:
                merged[-1] = (prev_start, end)
                continue
        merged.append((start, end))

    return [
        Chunk(
            key=f"{source_file}#chunk-{index}",
            source_file=source_file,
            text="\n".join(lines[start : end + 1]),
            line_start=start + 1,
            line_end=end + 1,
            product=meta.product,
            doc_type=meta.doc_type,
        )
        for index, (start, end) in enumerate(merged)
    ]


class SnippetMatch(NamedTuple):
    """Where a quoted snippet sits in the source, and what the source says there."""

    #: 1-based inclusive line range, e.g. ``"10-11"``.
    line_range: str
    #: The source's own text for the matched span -- not the caller's snippet.
    text: str


def locate_snippet(raw_text: str, snippet: str) -> SnippetMatch | None:
    """Locate a quoted snippet in the source, tolerating only its line wrapping.

    Every word must appear in order, spelled exactly as the source spells it:
    "Vitamin B12" never matches a source reading "Vitam1n B12", so a model that
    repairs OCR damage or converts a unit is still rejected. Only the whitespace
    between words is flexible, because a snippet that spans a hard-wrapped line
    cannot be quoted contiguously -- the source has a newline and an indent where
    the sentence has a space, and the numbered view the model reads has a line
    gutter there too. Holding that against the model discards real evidence: the
    whole of doc 07 is wrapped, so it lost every fact it stated.

    Returns the source's text for the span, so callers store what the document
    says rather than how the model retyped it.
    """
    offset = raw_text.find(snippet)
    if offset >= 0:
        return _match(raw_text, offset, offset + len(snippet))

    words = snippet.split()
    if not words:
        return None
    flexible = re.search(r"\s+".join(re.escape(word) for word in words), raw_text)
    if flexible is None:
        return None
    return _match(raw_text, flexible.start(), flexible.end())


def _match(raw_text: str, start: int, end: int) -> SnippetMatch:
    start_line = raw_text.count("\n", 0, start) + 1
    end_line = start_line + raw_text.count("\n", start, end)
    return SnippetMatch(line_range=f"{start_line}-{end_line}", text=raw_text[start:end])


def line_range_for(raw_text: str, snippet: str) -> str | None:
    """The 1-based inclusive line range a snippet occupies, or None if it is absent."""
    match = locate_snippet(raw_text, snippet)
    return match.line_range if match else None
