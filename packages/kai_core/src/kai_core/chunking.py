"""Section-aware chunking over the original document text.

Chunks carry the original bytes and their 1-based inclusive line range, so any
snippet retrieved later can be traced back to exact lines of the source file.
"""

import re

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


def line_range_for(raw_text: str, snippet: str) -> str | None:
    """Locate a verbatim snippet and return its 1-based inclusive line range."""
    offset = raw_text.find(snippet)
    if offset < 0:
        return None
    start_line = raw_text.count("\n", 0, offset) + 1
    end_line = start_line + snippet.count("\n")
    return f"{start_line}-{end_line}"
