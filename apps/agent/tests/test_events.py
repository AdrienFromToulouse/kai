"""The Strands→wire translation is a contract with the frontend adapter."""

import json

import pytest
from kai_agent.events import translate


async def stream_of(events):
    for event in events:
        yield event


async def collect(events) -> list[dict]:
    return [event async for event in translate(stream_of(events))]


SEARCH_RESULT = json.dumps(
    {
        "results": [
            {
                "source_file": "05_moleqlar_vitamin_b_komplex_datasheet_PDF_extract.txt",
                "line_range": "10-10",
                "snippet": "Vitam1n B12 (Methylcobalam1n) 25 ug",
            },
            {
                "source_file": "06_moleqlar_amazon_de_listing.txt",
                "line_range": "6-6",
                "snippet": "- Vitamin B12: 500 µg pro Kapsel (methylcobalamin)",
            },
        ]
    }
)


def tool_result_event(tool_use_id: str, content: str) -> dict:
    return {
        "type": "tool_result",
        "tool_result": {
            "toolUseId": tool_use_id,
            "status": "success",
            "content": [{"text": content}],
        },
    }


@pytest.mark.asyncio
async def test_text_deltas_become_text_events_and_the_stream_ends_with_done():
    events = await collect([{"data": "Hello"}, {"data": " world"}])

    assert events == [
        {"type": "text_delta", "text": "Hello"},
        {"type": "text_delta", "text": " world"},
        {"type": "done"},
    ]


@pytest.mark.asyncio
async def test_tool_use_is_reported_with_its_complete_input():
    """Arguments stream in fragments; the event must carry the assembled input."""
    events = await collect(
        [
            {"current_tool_use": {"toolUseId": "t1", "name": "get_flags", "input": '{"pro'}},
            {
                "current_tool_use": {
                    "toolUseId": "t1",
                    "name": "get_flags",
                    "input": '{"product": "x"}',
                }
            },
            tool_result_event("t1", '{"flags": []}'),
        ]
    )

    tool_use = next(e for e in events if e["type"] == "tool_use")
    assert tool_use == {
        "type": "tool_use",
        "tool_use_id": "t1",
        "name": "get_flags",
        "input": {"product": "x"},
    }


@pytest.mark.asyncio
async def test_tool_result_carries_the_tools_json_payload():
    events = await collect(
        [
            {"current_tool_use": {"toolUseId": "t1", "name": "get_flags", "input": "{}"}},
            tool_result_event("t1", '{"flags": []}'),
        ]
    )

    result = next(e for e in events if e["type"] == "tool_result")
    assert result["name"] == "get_flags"
    assert json.loads(result["content"]) == {"flags": []}


@pytest.mark.asyncio
async def test_search_results_produce_citation_events():
    events = await collect(
        [
            {
                "current_tool_use": {
                    "toolUseId": "t1",
                    "name": "search_knowledge_base",
                    "input": '{"query": "b12"}',
                }
            },
            tool_result_event("t1", SEARCH_RESULT),
        ]
    )

    citations = next(e for e in events if e["type"] == "citations")
    assert len(citations["items"]) == 2
    assert citations["items"][0]["line_range"] == "10-10"
    assert "Vitam1n" in citations["items"][0]["snippet"]


@pytest.mark.asyncio
async def test_repeated_citations_are_emitted_once_per_run():
    events = await collect(
        [
            {
                "current_tool_use": {
                    "toolUseId": "t1",
                    "name": "search_knowledge_base",
                    "input": "{}",
                }
            },
            tool_result_event("t1", SEARCH_RESULT),
            {
                "current_tool_use": {
                    "toolUseId": "t2",
                    "name": "search_knowledge_base",
                    "input": "{}",
                }
            },
            tool_result_event("t2", SEARCH_RESULT),
        ]
    )

    citation_events = [e for e in events if e["type"] == "citations"]
    assert len(citation_events) == 1


@pytest.mark.asyncio
async def test_tools_without_snippets_produce_no_citations():
    events = await collect(
        [
            {"current_tool_use": {"toolUseId": "t1", "name": "get_flags", "input": "{}"}},
            tool_result_event("t1", '{"flags": [{"flag_type": "missing"}]}'),
        ]
    )

    assert not any(e["type"] == "citations" for e in events)


@pytest.mark.asyncio
async def test_unparseable_tool_output_does_not_break_the_stream():
    events = await collect(
        [
            {
                "current_tool_use": {
                    "toolUseId": "t1",
                    "name": "search_knowledge_base",
                    "input": "{}",
                }
            },
            tool_result_event("t1", "not json at all"),
        ]
    )

    assert not any(e["type"] == "citations" for e in events)
    assert events[-1] == {"type": "done"}


@pytest.mark.asyncio
async def test_a_failure_mid_stream_is_reported_and_ends_the_run():
    async def exploding():
        yield {"data": "partial"}
        raise RuntimeError("model throttled")

    events = [event async for event in translate(exploding())]

    assert events[0] == {"type": "text_delta", "text": "partial"}
    assert events[-1]["type"] == "error"
    assert "throttled" in events[-1]["message"]


@pytest.mark.asyncio
async def test_unrecognised_strands_events_are_ignored():
    events = await collect(
        [{"init_event_loop": True}, {"start": True}, {"data": "hi"}, {"event": {"foo": 1}}]
    )

    assert events == [{"type": "text_delta", "text": "hi"}, {"type": "done"}]
