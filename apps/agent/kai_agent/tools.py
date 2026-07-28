"""Agent tools over the knowledge base and the intelligence table.

Each tool returns a JSON string and never raises: a tool that throws inside the
event loop turns into an opaque failure mid-answer, whereas an error object lets
the model tell the user what went wrong. Empty results say so explicitly, which
is what makes "not found in the sources" a real answer rather than a guess.
"""

import json
from typing import Any

from kai_core import compliance, retrieval, store
from kai_core.corpus import PRODUCTS
from kai_core.models import DocType
from strands import tool

#: Tools whose results carry citable snippets.
CITATION_TOOLS = frozenset({"search_knowledge_base", "check_claim_compliance"})

NO_RESULTS = "No matching content found in the sources."


def _json(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, default=str)


def _error(exc: Exception) -> str:
    return _json({"error": f"{type(exc).__name__}: {exc}", "results": []})


@tool
def search_knowledge_base(query: str, product: str | None = None) -> str:
    """Search the source documents for passages relevant to a question.

    Use this for open questions, or when the facts table has no row for what was
    asked. Every result carries the file it came from, the line range, and the
    exact snippet — quote that snippet verbatim when citing it.

    Args:
        query: What to look for, in natural language.
        product: Optional product slug to narrow the search. One of
            ritual-essential-for-women, wellwoman-original,
            moleqlar-vitamin-b-komplex.

    Returns:
        JSON with a `results` list of {source_file, doc_type, product, snippet,
        line_range}, or a `message` saying nothing was found.
    """
    try:
        snippets = retrieval.search(query, product=product)
        if not snippets:
            return _json({"results": [], "message": NO_RESULTS})
        return _json({"results": [snippet.model_dump() for snippet in snippets]})
    except Exception as error:  # noqa: BLE001 - surfaced to the model, never raised
        return _error(error)


@tool
def get_product_facts(product: str, attribute: str | None = None) -> str:
    """Read precomputed facts for a product from the intelligence table.

    Each row carries its source, the snippet it was extracted from, a confidence
    score, and a `flag` field. A flag of "conflict" means other sources disagree
    about this attribute — call `get_flags` for the competing values.

    Args:
        product: Product slug: ritual-essential-for-women, wellwoman-original,
            or moleqlar-vitamin-b-komplex.
        attribute: Optional attribute name, e.g. vitamin_b12,
            suitable_for_vegans, price, pack_size.

    Returns:
        JSON with a `facts` list, or a `message` when the product has no rows.
    """
    try:
        if product not in PRODUCTS:
            return _json(
                {
                    "facts": [],
                    "message": f"Unknown product {product!r}. Known: {', '.join(PRODUCTS)}",
                }
            )
        facts = store.get_facts(product, attribute)
        if not facts:
            return _json({"facts": [], "message": NO_RESULTS})
        return _json({"facts": [fact.model_dump() for fact in facts]})
    except Exception as error:  # noqa: BLE001
        return _error(error)


@tool
def get_flags(product: str | None = None) -> str:
    """List the known problems in the data.

    Covers three kinds: `conflict` (sources give different values), `missing` (no
    source states a value), and `non_compliant_claim` (marketing wording that is
    not permitted in the EU/UK). Each flag lists every source involved with its
    snippet.

    Args:
        product: Optional product slug to filter by.

    Returns:
        JSON with a `flags` list, or a `message` when there are none.
    """
    try:
        flags = store.get_flags(product)
        if not flags:
            return _json({"flags": [], "message": "No flags recorded."})
        return _json({"flags": [flag.model_dump() for flag in flags]})
    except Exception as error:  # noqa: BLE001
        return _error(error)


@tool
def check_claim_compliance(claim_text: str) -> str:
    """Check marketing wording against the EU/UK authorised-claims register.

    Only the exact authorised wording may be used under EC 1924/2006 and the GB
    NHC register; a claim being scientifically plausible does not make it legal.

    Args:
        claim_text: The wording to check, e.g. "boosts your immune system".

    Returns:
        JSON with `verdict` (compliant, non_compliant or unknown), a `reason`,
        the `register_citation` it was judged against, and supporting `results`
        from the register.
    """
    try:
        result = compliance.check_claim(claim_text)
        payload = result.model_dump()
        payload["results"] = [
            snippet.model_dump()
            for snippet in retrieval.search(claim_text, doc_type=str(DocType.claims_register))
        ]
        return _json(payload)
    except Exception as error:  # noqa: BLE001
        return _error(error)


ALL_TOOLS = [
    search_knowledge_base,
    get_product_facts,
    get_flags,
    check_claim_compliance,
]
