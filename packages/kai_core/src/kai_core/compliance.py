"""EU/UK health-claim compliance checking.

The authorised-wording list is small and explicit, so the decision is made in
code wherever the register settles it. A single constrained model call is used
only for wording the register does not resolve on its own.
"""

import json
import re
from enum import StrEnum
from typing import Any

import boto3
from pydantic import BaseModel, ValidationError

from . import config, retrieval
from .corpus import CLAIMS_REGISTER_FILE
from .models import DocType

_client: Any = None

JUDGE_TOOL = "judge_claim"

_QUOTED_RE = re.compile(r'^\s*-\s*"([^"]+)"')
_AUTHORISED_HEADING = re.compile(r"authorised", re.IGNORECASE)
_FORBIDDEN_HEADING = re.compile(r"not permitted|non-compliant", re.IGNORECASE)

#: Disease prevention/treatment wording is prohibited on food supplements outright.
_PROHIBITION_RE = re.compile(
    r"\bcure[sd]?\b|\btreats?\b|\bprevents?\b|\bdetox(?:es|ify|ifies)?\b|\bheals?\b",
    re.IGNORECASE,
)


def bedrock_runtime() -> Any:
    global _client
    if _client is None:
        _client = boto3.client("bedrock-runtime", region_name=config.AWS_REGION)
    return _client


class Verdict(StrEnum):
    compliant = "compliant"
    non_compliant = "non_compliant"
    not_a_claim = "not_a_claim"
    unknown = "unknown"


class ComplianceResult(BaseModel):
    claim_text: str
    verdict: Verdict
    reason: str
    register_citation: str | None = None
    method: str = "deterministic"


class _Judgement(BaseModel):
    is_health_claim: bool
    authorised: bool
    register_citation: str = ""
    reason: str = ""


def parse_register(register_text: str) -> tuple[list[str], list[str]]:
    """Split the register into its authorised and non-compliant wording lists."""
    authorised: list[str] = []
    forbidden: list[str] = []
    bucket: list[str] | None = None

    for line in register_text.splitlines():
        if line.startswith("#"):
            if _AUTHORISED_HEADING.search(line):
                bucket = authorised
            elif _FORBIDDEN_HEADING.search(line):
                bucket = forbidden
            else:
                bucket = None
            continue
        match = _QUOTED_RE.match(line)
        if match and bucket is not None:
            bucket.append(match.group(1))
    return authorised, forbidden


def _normalise(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", " ", text.casefold()).strip()


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def check_claim(
    claim_text: str,
    *,
    register_text: str | None = None,
    client: Any = None,
    retrieval_fn: Any = None,
) -> ComplianceResult:
    """Judge a marketing claim against the EU/UK authorised-wording register."""
    if register_text is None:
        search = retrieval_fn or retrieval.search
        snippets = search(claim_text, doc_type=str(DocType.claims_register))
        register_text = "\n".join(item.snippet for item in snippets)

    authorised, forbidden = parse_register(register_text)
    claim_norm = _squash(_normalise(claim_text))

    for wording in forbidden:
        if _squash(_normalise(wording)) in claim_norm:
            return ComplianceResult(
                claim_text=claim_text,
                verdict=Verdict.non_compliant,
                reason=(
                    f'"{wording}" is listed in the register as wording that is not '
                    "permitted (vague/absolute, not the authorised form)."
                ),
                register_citation=wording,
            )

    if _PROHIBITION_RE.search(claim_text):
        return ComplianceResult(
            claim_text=claim_text,
            verdict=Verdict.non_compliant,
            reason=(
                "Implies prevention, treatment or cure of disease, which is prohibited "
                "on food supplements under EC 1924/2006."
            ),
            register_citation="Any claim implying prevention, treatment or cure of disease",
        )

    for wording in authorised:
        if _squash(_normalise(wording)) in claim_norm:
            return ComplianceResult(
                claim_text=claim_text,
                verdict=Verdict.compliant,
                reason="Matches authorised wording in the register.",
                register_citation=wording,
            )

    return _judge_with_model(claim_text, register_text, authorised, client=client)


def _judge_with_model(
    claim_text: str,
    register_text: str,
    authorised: list[str],
    *,
    client: Any = None,
) -> ComplianceResult:
    """Ask the model one constrained question when the register does not settle it."""
    runtime = client or bedrock_runtime()
    try:
        response = runtime.converse(
            modelId=config.MODEL_ID,
            system=[
                {
                    "text": (
                        "You check marketing text against EU Regulation (EC) No 1924/2006 "
                        "and the GB NHC register.\n\n"
                        "First decide `is_health_claim`: does the text state that the "
                        "product or a nutrient affects health or a bodily function? "
                        "Diet suitability (vegan, gluten-free, non-GMO), origin, "
                        "certification, testing, directions, format and price are NOT "
                        "health claims -- for those set is_health_claim false and stop; "
                        "claims law does not govern them.\n\n"
                        "Only if it is a health claim, judge `authorised`: nothing but "
                        "the exact authorised wording is permitted, and a scientifically "
                        "plausible claim is not automatically legal."
                    )
                }
            ],
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "text": (
                                f"Register:\n{register_text}\n\n"
                                f"Text under review: {claim_text!r}\n\n"
                                "Is this a health claim, and if so is it authorised wording?"
                            )
                        }
                    ],
                }
            ],
            toolConfig={
                "tools": [
                    {
                        "toolSpec": {
                            "name": JUDGE_TOOL,
                            "description": "Record the compliance judgement.",
                            "inputSchema": {"json": _Judgement.model_json_schema()},
                        }
                    }
                ],
                "toolChoice": {"tool": {"name": JUDGE_TOOL}},
            },
            # The same claim must get the same verdict on every run.
            inferenceConfig=config.DETERMINISTIC,
        )
    except Exception as error:  # noqa: BLE001 - degrade to "unknown", never crash ingest
        return ComplianceResult(
            claim_text=claim_text,
            verdict=Verdict.unknown,
            reason=f"Judgement unavailable: {error}",
            method="llm",
        )

    payload: dict[str, Any] | None = None
    for block in response.get("output", {}).get("message", {}).get("content", []):
        tool_use = block.get("toolUse")
        if tool_use and tool_use.get("name") == JUDGE_TOOL:
            raw = tool_use.get("input")
            payload = json.loads(raw) if isinstance(raw, str) else dict(raw or {})
            break

    if payload is None:
        return ComplianceResult(
            claim_text=claim_text,
            verdict=Verdict.unknown,
            reason="Model returned no judgement.",
            method="llm",
        )

    try:
        judgement = _Judgement.model_validate(payload)
    except ValidationError as error:
        # An unparseable judgement must not take the whole ingest down with it.
        return ComplianceResult(
            claim_text=claim_text,
            verdict=Verdict.unknown,
            reason=f"Judgement malformed: {error}",
            method="llm",
        )

    if not judgement.is_health_claim:
        # Claims law only governs statements about health effects. Judging a
        # product attribute against the register would flag "Made in Germany"
        # as non-compliant purely for not being authorised wording.
        return ComplianceResult(
            claim_text=claim_text,
            verdict=Verdict.not_a_claim,
            reason=judgement.reason
            or "Not a health or nutrition claim; the register does not apply.",
            method="llm",
        )

    return ComplianceResult(
        claim_text=claim_text,
        verdict=Verdict.compliant if judgement.authorised else Verdict.non_compliant,
        reason=judgement.reason
        or (
            "Authorised wording per the register."
            if judgement.authorised
            else "Not authorised wording under EC 1924/2006 / GB NHC register."
        ),
        register_citation=judgement.register_citation or None,
        method="llm",
    )


def register_source_file() -> str:
    return CLAIMS_REGISTER_FILE
