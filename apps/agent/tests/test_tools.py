"""Tools must always answer with JSON — a raised exception derails the answer."""

import json

import pytest
from kai_agent import tools
from kai_core import compliance, retrieval, store
from kai_core.models import Basis, Fact, Flag, FlagType, RetrievedSnippet


def snippet(**overrides) -> RetrievedSnippet:
    data = {
        "source_file": "05_moleqlar_vitamin_b_komplex_datasheet_PDF_extract.txt",
        "doc_type": "datasheet",
        "product": "moleqlar-vitamin-b-komplex",
        "snippet": "Vitam1n B12 (Methylcobalam1n) ....................  25 ug",
        "line_range": "10-10",
        "distance": 0.12,
    }
    return RetrievedSnippet(**{**data, **overrides})


def fact(**overrides) -> Fact:
    data = {
        "product": "wellwoman-original",
        "attribute": "suitable_for_vegans",
        "value": "NO (contains gelatin)",
        "source_file": "03_vitabiotics_wellwoman_original_official.md",
        "snippet": "Suitable for vegetarians: NO (contains gelatin). Contains SOYA.",
        "line_range": "18-18",
        "confidence": 0.95,
        "basis": Basis.unspecified,
    }
    return Fact(**{**data, **overrides})


def test_search_returns_snippets_with_provenance(monkeypatch):
    monkeypatch.setattr(retrieval, "search", lambda *a, **k: [snippet()])

    payload = json.loads(tools.search_knowledge_base("how much B12"))

    assert payload["results"][0]["line_range"] == "10-10"
    assert "Vitam1n" in payload["results"][0]["snippet"], "OCR damage must survive"


def test_search_says_so_when_nothing_matches(monkeypatch):
    monkeypatch.setattr(retrieval, "search", lambda *a, **k: [])

    payload = json.loads(tools.search_knowledge_base("price of gold"))

    assert payload["results"] == []
    assert payload["message"] == tools.NO_RESULTS


def test_search_forwards_the_product_filter(monkeypatch):
    captured = {}

    def fake_search(query, **kwargs):
        captured.update(kwargs)
        return []

    monkeypatch.setattr(retrieval, "search", fake_search)
    tools.search_knowledge_base("vegan?", product="wellwoman-original")

    assert captured["product"] == "wellwoman-original"


def test_product_facts_expose_the_conflict_flag(monkeypatch):
    monkeypatch.setattr(store, "get_facts", lambda *a, **k: [fact(flag=FlagType.conflict)])

    payload = json.loads(tools.get_product_facts("wellwoman-original"))

    assert payload["facts"][0]["flag"] == "conflict"


def test_unknown_product_is_reported_with_the_known_slugs(monkeypatch):
    payload = json.loads(tools.get_product_facts("not-a-product"))

    assert payload["facts"] == []
    assert "wellwoman-original" in payload["message"]


def test_flags_tool_returns_recorded_flags(monkeypatch):
    monkeypatch.setattr(
        store,
        "get_flags",
        lambda *a, **k: [
            Flag(
                flag_type=FlagType.missing,
                product="ritual-essential-for-women",
                attribute="price",
                summary="No EU/UK price in any source",
            )
        ],
    )

    payload = json.loads(tools.get_flags())

    assert payload["flags"][0]["flag_type"] == "missing"


def test_compliance_tool_reports_verdict_and_register_citation(monkeypatch):
    monkeypatch.setattr(
        compliance,
        "check_claim",
        lambda *a, **k: compliance.ComplianceResult(
            claim_text="boosts your immune system",
            verdict=compliance.Verdict.non_compliant,
            reason="not authorised wording",
            register_citation="Boosts your immune system",
        ),
    )
    monkeypatch.setattr(retrieval, "search", lambda *a, **k: [])

    payload = json.loads(tools.check_claim_compliance("boosts your immune system"))

    assert payload["verdict"] == "non_compliant"
    assert payload["register_citation"] == "Boosts your immune system"


@pytest.mark.parametrize(
    ("call", "patch_target", "attribute"),
    [
        (lambda: tools.search_knowledge_base("q"), retrieval, "search"),
        (lambda: tools.get_product_facts("wellwoman-original"), store, "get_facts"),
        (lambda: tools.get_flags(), store, "get_flags"),
        (lambda: tools.check_claim_compliance("c"), compliance, "check_claim"),
    ],
)
def test_every_tool_soft_fails_instead_of_raising(monkeypatch, call, patch_target, attribute):
    def explode(*_a, **_k):
        raise RuntimeError("dynamodb unavailable")

    monkeypatch.setattr(patch_target, attribute, explode)

    payload = json.loads(call())

    assert "dynamodb unavailable" in payload["error"]


def test_the_agent_exposes_exactly_the_four_documented_tools():
    names = {getattr(t, "tool_name", getattr(t, "__name__", "")) for t in tools.ALL_TOOLS}

    assert names == {
        "search_knowledge_base",
        "get_product_facts",
        "get_flags",
        "check_claim_compliance",
    }
