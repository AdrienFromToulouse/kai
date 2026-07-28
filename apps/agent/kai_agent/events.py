"""Translate the Strands event stream into kai's SSE wire protocol.

The frontend adapter consumes these events, so the shape is a contract:

    {"type": "text_delta",  "text": str}
    {"type": "tool_use",    "tool_use_id": str, "name": str, "input": obj}
    {"type": "tool_result", "tool_use_id": str, "name": str, "content": str}
    {"type": "citations",   "items": [{source_file, line_range, snippet}]}
    {"type": "error",       "message": str}
    {"type": "done"}

Tool use is reported when its result arrives rather than when the model starts
emitting arguments, so the reported input is the complete one.
"""

import json
from collections.abc import AsyncIterator
from typing import Any

from kai_agent.tools import CITATION_TOOLS


def _tool_result_text(tool_result: dict[str, Any]) -> str:
    """Flatten a Strands tool result into the JSON string the tool returned."""
    parts = []
    for block in tool_result.get("content", []):
        if "text" in block:
            parts.append(block["text"])
        elif "json" in block:
            parts.append(json.dumps(block["json"], ensure_ascii=False))
    return "".join(parts)


def _citations(content: str) -> list[dict[str, Any]]:
    """Pull citable snippets out of a tool result payload."""
    try:
        payload = json.loads(content)
    except (json.JSONDecodeError, TypeError):
        return []
    if not isinstance(payload, dict):
        return []

    items = []
    for row in payload.get("results", []):
        if not isinstance(row, dict):
            continue
        if row.get("source_file") and row.get("snippet"):
            items.append(
                {
                    "source_file": row["source_file"],
                    "line_range": row.get("line_range", ""),
                    "snippet": row["snippet"],
                }
            )
    return items


async def translate(stream: AsyncIterator[Any]) -> AsyncIterator[dict[str, Any]]:
    """Convert Strands events into wire events, ending with `done` or `error`."""
    tool_names: dict[str, str] = {}
    tool_inputs: dict[str, Any] = {}
    seen_citations: set[tuple[str, str]] = set()

    try:
        async for event in stream:
            if not isinstance(event, dict):
                continue

            text = event.get("data")
            if isinstance(text, str) and text:
                yield {"type": "text_delta", "text": text}
                continue

            current = event.get("current_tool_use")
            if isinstance(current, dict) and current.get("toolUseId"):
                tool_use_id = current["toolUseId"]
                if current.get("name"):
                    tool_names[tool_use_id] = current["name"]
                if current.get("input") is not None:
                    tool_inputs[tool_use_id] = current["input"]
                continue

            tool_result = event.get("tool_result")
            if isinstance(tool_result, dict):
                tool_use_id = tool_result.get("toolUseId", "")
                name = tool_names.get(tool_use_id, "")
                content = _tool_result_text(tool_result)

                yield {
                    "type": "tool_use",
                    "tool_use_id": tool_use_id,
                    "name": name,
                    "input": _parsed_input(tool_inputs.get(tool_use_id)),
                }
                yield {
                    "type": "tool_result",
                    "tool_use_id": tool_use_id,
                    "name": name,
                    "content": content,
                }

                if name in CITATION_TOOLS:
                    fresh = [
                        item
                        for item in _citations(content)
                        if (item["source_file"], item["line_range"]) not in seen_citations
                    ]
                    for item in fresh:
                        seen_citations.add((item["source_file"], item["line_range"]))
                    if fresh:
                        yield {"type": "citations", "items": fresh}

    except Exception as error:  # noqa: BLE001 - the client needs to hear about it
        yield {"type": "error", "message": f"{type(error).__name__}: {error}"}
        return

    yield {"type": "done"}


def _parsed_input(raw: Any) -> Any:
    """Tool arguments arrive as accumulated JSON text while streaming."""
    if isinstance(raw, str):
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return {}
    return raw if raw is not None else {}
