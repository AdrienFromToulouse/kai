"""Structured fact extraction with a verbatim-evidence gate.

Nova is asked to fill a strict schema through a forced tool call. Every row must
quote a snippet whose words appear, spelled exactly as the source spells them, in
the source document; rows that fail that check are discarded rather than
repaired, because a snippet the model invented is exactly the failure this system
exists to prevent. Line wrapping is the one thing forgiven -- see
``chunking.locate_snippet`` -- and the snippet stored is the source's text, not
the model's copy of it.
"""

import json
from typing import Any, Literal

import boto3
from pydantic import BaseModel, Field, ValidationError

from . import config
from .chunking import locate_snippet
from .corpus import PRODUCTS, meta_for
from .models import Basis, Fact

_client: Any = None

TOOL_NAME = "record_extraction"


def bedrock_runtime() -> Any:
    global _client
    if _client is None:
        _client = boto3.client("bedrock-runtime", region_name=config.AWS_REGION)
    return _client


class ExtractedFact(BaseModel):
    product: str
    attribute: str
    value: str
    unit: str | None = None
    basis: Basis = Basis.unspecified
    snippet: str
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)


class ExtractedClaim(BaseModel):
    product: str | None = None
    claim_text: str
    snippet: str


class DocumentExtraction(BaseModel):
    facts: list[ExtractedFact] = Field(default_factory=list)
    claims: list[ExtractedClaim] = Field(default_factory=list)


class RejectedRow(BaseModel):
    kind: Literal["fact", "claim"]
    reason: str
    payload: dict[str, Any]


ATTRIBUTE_VOCABULARY = [
    "serving_size",
    "servings_per_pack",
    "pack_size",
    "directions",
    "suitable_for_vegans",
    "suitable_for_vegetarians",
    "vitamin_b12",
    "vitamin_d",
    "vitamin_b6",
    "folate",
    "iron",
    "omega_3_dha",
    "price",
    "allergens",
    "capsule_material",
]

_SYSTEM_PROMPT = """You extract product facts for a regulatory intelligence system.

Rules that cannot be broken:
- Every fact must include a `snippet` copied CHARACTER-FOR-CHARACTER from the
  document, including any spelling or OCR errors (write "Vitam1n" if the document
  says "Vitam1n"). Never clean up, translate or paraphrase a snippet.
- Each line you are shown is prefixed `L###|`. That prefix numbers the line, it
  is not part of the document: never copy it into a snippet.
- A snippet may span several lines. When a sentence is wrapped, quote the whole
  sentence -- the words must be exact, but the line breaks and the indentation
  that continues a wrapped line do not have to be reproduced.
- Never state a value the document does not contain.
- Record explicit absences as facts too: if the text says a price is "not
  published", that is a fact with that value.
- Units are recorded exactly as written (µg, ug, mg, IU, mg/serving...).
- `basis` says what the amount is measured against. Use per_capsule for "per
  capsule"/"pro Kapsel", per_serving when the document defines a serving (e.g.
  "per 2-capsule serving"), per_day for daily doses, per_pack for pack totals,
  and unspecified when the document does not say.
- Keep three pack quantities apart, they are different facts: `serving_size` is
  how much is taken at once ("2 capsules per day"), `servings_per_pack` is how
  many doses the pack holds ("Servings: 30"), and `pack_size` is the total count
  ("60 capsules"). A listing often states all three and they must not be merged.
- In `claims`, list only HEALTH AND NUTRITION CLAIMS: statements that the product
  or one of its nutrients does something to the body or to health ("supports
  normal energy metabolism", "boosts your immune system", "contributes to normal
  vision"). These are the statements EU/UK claims law governs.
  Do NOT list product attributes or logistics as claims -- diet suitability
  (vegan, gluten-free, non-GMO), origin ("Made in Germany"), certification
  ("USP Verified", "third-party tested"), directions, pack size, format or price
  are not health claims. When in doubt, leave it out.
  Each claim carries its verbatim snippet.

Valid product slugs: {products}
Prefer these attribute names when they fit: {attributes}
"""


_RETRY_NUDGE = (
    f"You did not call the tool. Call `{TOOL_NAME}` now with the facts and claims "
    "found in the document above. Do not answer in prose."
)


def _tool_config() -> dict[str, Any]:
    return {
        "tools": [
            {
                "toolSpec": {
                    "name": TOOL_NAME,
                    "description": "Record the facts and claims found in the document.",
                    "inputSchema": {"json": DocumentExtraction.model_json_schema()},
                }
            }
        ],
        "toolChoice": {"tool": {"name": TOOL_NAME}},
    }


def _numbered(raw_text: str) -> str:
    return "\n".join(f"L{i:03d}|{line}" for i, line in enumerate(raw_text.splitlines(), 1))


def _converse(runtime: Any, messages: list[dict[str, Any]]) -> dict[str, Any]:
    return dict(
        runtime.converse(
            modelId=config.MODEL_ID,
            system=[
                {
                    "text": _SYSTEM_PROMPT.format(
                        products=", ".join(PRODUCTS),
                        attributes=", ".join(ATTRIBUTE_VOCABULARY),
                    )
                }
            ],
            messages=messages,
            toolConfig=_tool_config(),
            # Extraction is a reading task, not a creative one: the same corpus
            # must yield the same facts every run. Sampling made the count swing
            # between 31 and 55 facts, which silently dropped seeded conflicts
            # (the MoleQlar B12 pair among them) from one ingest to the next.
            inferenceConfig=config.DETERMINISTIC,
        )
    )


def _content(response: dict[str, Any]) -> list[dict[str, Any]]:
    return list(response.get("output", {}).get("message", {}).get("content", []))


def _tool_input(response: dict[str, Any]) -> dict[str, Any] | None:
    for block in _content(response):
        tool_use = block.get("toolUse")
        if tool_use and tool_use.get("name") == TOOL_NAME:
            payload = tool_use.get("input")
            if isinstance(payload, str):
                return dict(json.loads(payload))
            return dict(payload or {})
    return None


def _answered_in_text(response: dict[str, Any]) -> str:
    """Whatever the model said instead of calling the tool."""
    return " ".join(
        block["text"].strip()
        for block in _content(response)
        if isinstance(block.get("text"), str) and block["text"].strip()
    )


def _no_tool_call(response: dict[str, Any]) -> dict[str, Any]:
    """What a response that carries no tool call can tell us about why.

    A bare "no tool call" says nothing about why a whole document was lost, so
    the stop reason is kept -- ``max_tokens`` there means the tool call was
    truncated rather than refused -- along with whatever the model said instead.
    """
    return {
        "stopReason": str(response.get("stopReason") or "unknown"),
        "text": _answered_in_text(response)[:500],
    }


def map_line_range(line_range: str, line_map: list[int] | None) -> str:
    """Translate a range in the extracted text back to lines of the original file.

    HTML is flattened before extraction, so "L3" of the flattened text is some
    other line of the ``.html``; ``line_map`` carries that correspondence. Other
    formats are extracted from the file itself and pass through untouched.
    """
    if not line_map:
        return line_range
    start_text, _, end_text = line_range.partition("-")
    try:
        start, end = int(start_text), int(end_text or start_text)
    except ValueError:
        return line_range
    mapped = [line_map[i - 1] for i in (start, end) if 1 <= i <= len(line_map)]
    if not mapped:
        return line_range
    return f"{min(mapped)}-{max(mapped)}"


def extract_document(
    source_file: str,
    raw_text: str,
    *,
    client: Any = None,
    line_map: list[int] | None = None,
) -> tuple[list[Fact], list[ExtractedClaim], list[RejectedRow]]:
    """Extract facts and claims from one document.

    ``raw_text`` is the document's source text -- the file itself, except for HTML
    which arrives flattened (see ``normalize.source_text``); ``line_map`` then
    carries each flattened line back to its line in the original file.

    Returns accepted facts (with computed line ranges), the claims to send to the
    compliance checker, and the rejected rows -- usually one per row that failed
    the verbatim check, but a single row standing for the whole document when the
    model never called the recording tool.
    """
    runtime = client or bedrock_runtime()
    meta = meta_for(source_file)

    messages: list[dict[str, Any]] = [
        {
            "role": "user",
            "content": [
                {
                    "text": (
                        f"Document: {source_file}\n"
                        f"Known product: {meta.product or 'not product-specific'}\n\n"
                        f"{_numbered(raw_text)}"
                    )
                }
            ],
        }
    ]

    response = _converse(runtime, messages)
    payload = _tool_input(response)

    if payload is None:
        # A document that produces no tool call produces no facts at all, so it
        # is worth one more turn. Resending the same request would not help --
        # extraction runs at temperature 0, so it would return the same
        # response -- the conversation has to move on for the answer to change.
        first_attempt = _no_tool_call(response)
        messages = [
            *messages,
            {"role": "assistant", "content": [{"text": first_attempt["text"] or "(no answer)"}]},
            {"role": "user", "content": [{"text": _RETRY_NUDGE}]},
        ]
        response = _converse(runtime, messages)
        payload = _tool_input(response)

        if payload is None:
            detail = _no_tool_call(response)
            return (
                [],
                [],
                [
                    RejectedRow(
                        kind="fact",
                        reason=(
                            "model returned no tool call, even after a retry "
                            f"(stopReason={detail['stopReason']}) -- no facts or claims "
                            "were extracted from this document"
                        ),
                        payload={**detail, "first_attempt": first_attempt},
                    )
                ],
            )

    try:
        extraction = DocumentExtraction.model_validate(payload)
    except ValidationError as error:
        return (
            [],
            [],
            [RejectedRow(kind="fact", reason=f"schema violation: {error}", payload=payload)],
        )

    facts: list[Fact] = []
    rejected: list[RejectedRow] = []

    for row in extraction.facts:
        match = locate_snippet(raw_text, row.snippet)
        if match is None:
            rejected.append(
                RejectedRow(
                    kind="fact",
                    reason="snippet is not a verbatim substring of the source",
                    payload=row.model_dump(),
                )
            )
            continue
        product = row.product if row.product in PRODUCTS else meta.product
        if not product:
            rejected.append(
                RejectedRow(kind="fact", reason="no resolvable product", payload=row.model_dump())
            )
            continue
        facts.append(
            Fact(
                product=product,
                attribute=row.attribute,
                value=row.value,
                unit=row.unit,
                basis=row.basis,
                source_file=source_file,
                doc_type=meta.doc_type,
                # The source's own text, not the model's retyping of it, so a
                # citation is verbatim by construction rather than by diligence.
                snippet=match.text,
                line_range=map_line_range(match.line_range, line_map),
                confidence=row.confidence,
            )
        )

    claims: list[ExtractedClaim] = []
    for claim in extraction.claims:
        match = locate_snippet(raw_text, claim.snippet)
        if match is None:
            rejected.append(
                RejectedRow(
                    kind="claim", reason="claim snippet not verbatim", payload=claim.model_dump()
                )
            )
            continue
        claims.append(claim.model_copy(update={"snippet": match.text}))

    return facts, claims, rejected
