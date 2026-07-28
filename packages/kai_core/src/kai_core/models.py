"""Domain models shared by the ingest pipeline, the REST API and the chat agent."""

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field


class DocType(StrEnum):
    official_product_page = "official_product_page"
    marketplace_listing = "marketplace_listing"
    retailer_listing = "retailer_listing"
    datasheet = "datasheet"
    blog_review = "blog_review"
    claims_register = "claims_register"


class DocFormat(StrEnum):
    markdown = "markdown"
    html = "html"
    text = "text"
    ocr_text = "ocr_text"


class Basis(StrEnum):
    """What a quantity is measured against. Comparing across bases is invalid."""

    per_capsule = "per_capsule"
    per_serving = "per_serving"
    per_day = "per_day"
    per_pack = "per_pack"
    unspecified = "unspecified"


class FlagType(StrEnum):
    conflict = "conflict"
    missing = "missing"
    non_compliant_claim = "non_compliant_claim"


class RunStatus(StrEnum):
    queued = "queued"
    running = "running"
    succeeded = "succeeded"
    failed = "failed"


class Chunk(BaseModel):
    """A slice of a source document. ``text`` is always the original bytes."""

    key: str
    source_file: str
    text: str
    line_start: int
    line_end: int
    product: str | None = None
    doc_type: DocType

    @property
    def line_range(self) -> str:
        return f"{self.line_start}-{self.line_end}"


class Fact(BaseModel):
    product: str
    attribute: str
    value: str
    unit: str | None = None
    basis: Basis = Basis.unspecified
    source_file: str
    doc_type: DocType | None = None
    snippet: str
    line_range: str
    confidence: float = Field(ge=0.0, le=1.0)
    flag: FlagType | None = None
    run_id: str | None = None


class FlagSource(BaseModel):
    source_file: str
    value: str | None = None
    unit: str | None = None
    basis: Basis | None = None
    snippet: str
    line_range: str


class Flag(BaseModel):
    flag_type: FlagType
    product: str | None = None
    attribute: str
    summary: str
    sources: list[FlagSource] = Field(default_factory=list)
    register_citation: str | None = None
    run_id: str | None = None


class RunStats(BaseModel):
    documents: int = 0
    chunks: int = 0
    vectors: int = 0
    facts_extracted: int = 0
    facts_rejected: int = 0
    claims_rejected: int = 0
    flags: int = 0
    #: Documents that produced no fact at all. A count of rejected rows cannot
    #: say this: a document losing every fact reads the same as a document that
    #: had none to give, which is how the whole of doc 07 went missing unnoticed.
    documents_without_facts: list[str] = Field(default_factory=list)


class Rejection(BaseModel):
    """A row the verbatim gate threw away, kept so the decision can be audited.

    Reporting only a count tells an analyst that evidence was discarded without
    letting them judge whether it should have been, so the offending snippet is
    kept alongside the reason. ``snippet`` is what the model claimed to be
    quoting -- not text from the document, which is precisely why it was cut.
    """

    kind: Literal["fact", "claim"]
    reason: str
    source_file: str
    snippet: str = ""
    product: str | None = None
    attribute: str | None = None
    value: str | None = None
    claim_text: str | None = None


class IngestRun(BaseModel):
    run_id: str
    status: RunStatus = RunStatus.queued
    step: str | None = None
    started_at: str | None = None
    finished_at: str | None = None
    error: str | None = None
    stats: RunStats = Field(default_factory=RunStats)


class RetrievedSnippet(BaseModel):
    source_file: str
    doc_type: str | None = None
    product: str | None = None
    snippet: str
    line_range: str
    distance: float | None = None
