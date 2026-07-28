"""Structured fact extraction with a verbatim-evidence gate.

Nova is asked to fill a strict schema through a forced tool call. Every row must
quote a snippet that appears character-for-character in the source document;
rows that fail that check are discarded rather than repaired, because a snippet
the model invented is exactly the failure this system exists to prevent.
"""

import json
from typing import Any, Literal

import boto3
from pydantic import BaseModel, Field, ValidationError

from . import config
from .chunking import line_range_for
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


def _tool_input(response: dict[str, Any]) -> dict[str, Any] | None:
    for block in response.get("output", {}).get("message", {}).get("content", []):
        tool_use = block.get("toolUse")
        if tool_use and tool_use.get("name") == TOOL_NAME:
            payload = tool_use.get("input")
            if isinstance(payload, str):
                return dict(json.loads(payload))
            return dict(payload or {})
    return None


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
    compliance checker, and the rows rejected for failing the verbatim check.
    """
    runtime = client or bedrock_runtime()
    meta = meta_for(source_file)

    response = runtime.converse(
        modelId=config.MODEL_ID,
        system=[
            {
                "text": _SYSTEM_PROMPT.format(
                    products=", ".join(PRODUCTS),
                    attributes=", ".join(ATTRIBUTE_VOCABULARY),
                )
            }
        ],
        messages=[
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
        ],
        toolConfig=_tool_config(),
        # Extraction is a reading task, not a creative one: the same corpus must
        # yield the same facts every run. Sampling made the count swing between
        # 31 and 55 facts, which silently dropped seeded conflicts (the MoleQlar
        # B12 pair among them) from one ingest to the next.
        inferenceConfig=config.DETERMINISTIC,
    )

    payload = _tool_input(response)
    if payload is None:
        return [], [], [RejectedRow(kind="fact", reason="model returned no tool call", payload={})]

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
        line_range = line_range_for(raw_text, row.snippet)
        if line_range is None:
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
                snippet=row.snippet,
                line_range=map_line_range(line_range, line_map),
                confidence=row.confidence,
            )
        )

    claims = [claim for claim in extraction.claims if claim.snippet in raw_text]
    rejected.extend(
        RejectedRow(kind="claim", reason="claim snippet not verbatim", payload=claim.model_dump())
        for claim in extraction.claims
        if claim.snippet not in raw_text
    )

    return facts, claims, rejected
