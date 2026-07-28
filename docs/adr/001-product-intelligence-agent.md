# ADR-001: Product-Intelligence Agent on Strands + AgentCore + S3 Vectors

**Status:** Accepted
**Date:** 2026-07-28
**Authors:** Adrien
**References:** [ADR-002](002-golden-question-evals-in-ci.md), [C4 model](../architecture/README.md)

## Context

kai is a small full-stack **product-intelligence agent**.

The system must:

1. **Ingest** the documents into a knowledge base (chunking + embeddings + retrieval — never the whole corpus in one prompt).
2. **Orchestrate** extract structured product data → cross-check each claim against the EU/UK health-claims reference → detect conflicts and missing values across sources → answer questions.
3. Expose a small **API**: ingest, query, and a structured-data endpoint.
4. Provide a minimal **UI**: a chat box and a structured intelligence table (product · attribute · value · source · confidence · conflict/compliance flag).
5. Enforce **provenance & honesty**: every answer and every table cell traces to an exact source snippet; conflicts are flagged; missing facts are answered "not found" — never guessed. Units matter (µg vs mg vs IU; per-capsule vs per-serving).

## Decision

| Concern | Choice |
| --- | --- |
| Agent framework | **Strands Agents SDK** (Python) |
| Agent hosting | **AWS Bedrock AgentCore Runtime** (chat agent only, `POST /invocations` SSE) |
| REST API | **FastAPI on AWS Lambda** behind **API Gateway** (ingest, structured data, flags) |
| Knowledge base | **Amazon S3 Vectors** — own ingestion pipeline (normalize → chunk → embed → `PutVectors`) |
| Embeddings | **Amazon Titan Text Embeddings V2** (1024 dims, cosine) |
| LLM | **Amazon Nova 2 Lite** via Bedrock (Strands `BedrockModel`) — chat agent *and* ingest-time extraction |
| Frontend | **Next.js + Vercel AI SDK**, hosted on **Vercel**; server routes are the SigV4-signing BFF |
| Structured store | **DynamoDB** — precomputed intelligence table (facts + flags) |

### What we do NOT do

- **No Bedrock Knowledge Bases / OpenSearch Serverless.** A managed KB would hide the chunking and cost ~$174–350/month idle (OpenSearch OCUs). S3 Vectors has effectively zero idle cost at this scale, and owning the pipeline gives us chunk-level control over provenance metadata and exact-snippet citations.
- **No whole-corpus prompting.** Every answer goes through retrieval (`QueryVectors`) or the precomputed intelligence table.
- **No live-site scraping.** The 8 documents are the source of truth; the real product pages are context only.
- **No answers without evidence.** The agent may only state a fact if it holds a retrieved snippet or an intelligence-table row for it; otherwise it answers "not found in the sources".

## Architecture overview

Full architecture lives in the C4 model at [`docs/architecture/workspace.dsl`](../architecture/workspace.dsl) — see [`SystemContext`, `Containers`, `AgentComponents`, `ApiComponents`, `ChatFlow`, `IngestFlow`, `Production`](../architecture/README.md). The DSL is the single source of truth; this ADR does not duplicate the diagrams.

In prose: the **Next.js app on Vercel** serves the chat UI and the intelligence table. Its server routes hold the only AWS credentials and SigV4-sign two backends: the **Strands chat agent on AgentCore Runtime** (`POST /invocations`, SSE) and the **FastAPI intelligence API on Lambda + API Gateway** (ingest, products, flags). Both AWS sides share the **S3 Vectors index**, the **raw-docs S3 bucket**, the **DynamoDB intelligence table**, and **Bedrock** (Nova 2 Lite for inference/extraction, Titan Embed v2 for embeddings), via a shared Python package (`packages/kai_core`) so retrieval and extraction logic is written once.

## Knowledge base — S3 Vectors

### Index configuration

- One **vector bucket** (`kai-{env}-vectors`) with one **index** (`product-docs`).
- Embedding model: `amazon.titan-embed-text-v2:0`, **1024 dimensions**, distance metric **cosine**.
- Raw documents are stored verbatim in `kai-{env}-raw-docs` (S3) so every snippet can be traced back to its original bytes and line range.

### Ingestion pipeline (normalize → chunk → embed → put)

Runs inside the intelligence API (`POST /ingest`):

1. **Normalize per format.** HTML → text (strip tags, keep attribute lists like `Suitable for Vegans: Yes`); OCR cleanup for the PDF extract (`Vitam1n`→`Vitamin`, `Methylcobalam1n`→`Methylcobalamin`, `ug`→`µg`, `taglich`→`täglich`); markdown passed through. Normalization is **for embedding quality only** — the stored `snippet` is the *original* text, so citations remain verbatim.

   **Exception: HTML.** A reader of `<div class="price">&pound;7.99</div>` sees `£7.99`, and that is what any extractor quotes — so a byte-comparison against the raw markup rejects a *correct* quotation as though it were fabricated, and the fact is silently dropped. HTML documents are therefore extracted from, chunked from, and cited against their **de-marked-up text** (tags removed, entities decoded); `line_range` is mapped back so it still points at the line in the original `.html`. This is safe precisely because the transform is **lossless** — it introduces no character the document did not contain.

   **OCR text is never treated this way.** `repair_ocr` rewrites `ug`→`µg` and `Vitam1n`→`Vitamin`, so citing repaired text would claim the datasheet printed a unit it never printed — destroying exactly the µg/mg/IU fidelity that [§Acceptance criteria](#acceptance-criteria) question 3 turns on. Repairs stay embedding-only; those snippets remain byte-exact.
2. **Chunk section-aware.** ~300–500 tokens per chunk, split on headings/blank-line sections with a small overlap. The corpus is tiny, so a chunk ≈ a document section; a single listing never straddles a product boundary.
3. **Embed** each chunk with Titan Embed v2.
4. **`PutVectors`** with metadata:

```json
{
  "key": "03_vitabiotics_wellwoman_original_official.md#chunk-2",
  "data": { "float32": [ ... 1024 floats ... ] },
  "metadata": {
    "source_file": "03_vitabiotics_wellwoman_original_official.md",
    "doc_type": "official_product_page",
    "product": "wellwoman-original",
    "line_range": "20-24",
    "snippet": "Suitable for vegetarians: NO (contains gelatin). Contains SOYA."
  }
}
```

`source_file`, `doc_type`, and `product` are **filterable** metadata; `snippet` and `line_range` are non-filterable payload. The health-claims reference (`08_...`) is tagged `doc_type=claims_register`, `product=—` so compliance lookups can target it directly.

### Retrieval

`QueryVectors` with `topK=5` and an optional metadata filter (`product` and/or `doc_type`). Every result carries its exact `snippet` — the agent cites that string verbatim, never a paraphrase.

> **Note (preview status):** S3 Vectors is still in preview as of writing. Limits to re-verify at build time: metadata size per vector, filterable-key count, and the absence of hybrid/keyword search (semantic-only — acceptable for an 8-document corpus).

## Agent orchestration — Strands

Two distinct layers, both step/tool-based — never one prompt over the corpus.

### Ingest-time pipeline (deterministic, in the Lambda API)

Runs once per `POST /ingest`, after the KB is populated:

1. **Structured extraction** — per source document, Nova 2 Lite extracts facts against a strict schema (Strands structured output / Pydantic):
   `{ product, attribute, value, unit, source_file, snippet, line_range, confidence }`.
   The `snippet` field is mandatory and must be a verbatim substring of the source — extraction rows that fail this check are rejected.
2. **Claim-compliance check** — every marketing claim found in the sources is compared against the claims register (`08_eu_uk_health_claims_reference.md`). The authorised-wording list is deterministic code + one constrained LLM judgement (`authorised wording? yes/no + register citation`).
3. **Conflict & gap detection** — deterministic code, not the model: group extracted rows by `(product, attribute)`, normalize units (µg/mg/IU, per-capsule vs per-serving), and flag any group with disagreeing values (`conflict`) or with no value from any source (`missing`).
4. **Persist** rows and flags to the DynamoDB `intelligence` table.

The table is **precomputed at ingest time**, not derived on-demand — the UI table and the flags report read it directly, and answers are reproducible.

### Chat-time Strands agent (on AgentCore)

```python
agent = Agent(
    model=BedrockModel(model_id="eu.amazon.nova-2-lite-v1:0"),
    system_prompt=PROVENANCE_RULES,
    tools=[search_knowledge_base, get_product_facts, get_flags, check_claim_compliance],
)
```

| Tool | Backs onto | Purpose |
| --- | --- | --- |
| `search_knowledge_base(query, product?)` | S3 Vectors `QueryVectors` | Retrieve snippets with source + line range |
| `get_product_facts(product, attribute?)` | DynamoDB | Read precomputed facts incl. conflict flags |
| `get_flags(product?)` | DynamoDB | Conflicts, gaps, non-compliant claims |
| `check_claim_compliance(claim_text)` | S3 Vectors (`doc_type=claims_register`) | Compare wording against the authorised register |

`PROVENANCE_RULES` (system prompt) enforces: every fact cited with `source_file` + exact snippet; conflicts surfaced, never silently resolved; "not found in the sources" when retrieval and the facts table come up empty; units preserved exactly (µg ≠ mg ≠ IU; per-capsule ≠ per-serving).

## API surface

### Chat — AgentCore Runtime

`POST /invocations` (SSE), SigV4-signed by the Next.js route handler. Session isolation via the `X-Amzn-Bedrock-AgentCore-Runtime-Session-Id` header.

### REST — API Gateway + Lambda (FastAPI)

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/ingest` | Run the full pipeline: normalize → chunk → embed → `PutVectors` → extract → compliance → conflicts → DynamoDB |
| `GET` | `/products` | All intelligence rows (product · attribute · value · source · confidence · flag) |
| `GET` | `/products/{id}` | Rows for one product |
| `GET` | `/flags` | The flags report: every conflict, gap, and non-compliant claim with sources |
| `GET` | `/health` | Liveness |

API Gateway uses IAM auth; only the Vercel server routes can call it. Retrieval, extraction, and unit-normalization code lives in a shared package (`packages/kai_core`) imported by both the agent container and the Lambda.

## Frontend — Next.js + Vercel AI SDK

Yes, the AI SDK fits — with one custom piece. `useChat` on the client; the `/api/chat` route handler:

1. SigV4-signs the request to AgentCore `/invocations` (e.g. `aws4fetch` / `@smithy/signature-v4` — Vercel server-side only; no AWS credentials ever reach the browser).
2. **Adapts the Strands SSE event stream to the AI SDK UI-message stream protocol** (`createUIMessageStream`): text deltas → text parts; tool events → tool-invocation parts; citations → data parts rendered as source chips under each answer.

Second panel: the **intelligence table**, fetched from `GET /products` via a thin `/api/products` proxy route — columns product · attribute · value · source · confidence · flag, with conflict (⚠) and non-compliant (⛔) badges, and each cell's snippet shown on hover/expand.

## Provenance & honesty — enforcement points

| Rule | Enforced by |
| --- | --- |
| Every chunk knows its origin | `PutVectors` metadata: `source_file`, `line_range`, verbatim `snippet` (for HTML, verbatim against the de-marked-up text — see §Ingestion pipeline) |
| Every extracted fact cites a snippet | Extraction schema requires `snippet`; verbatim-substring check rejects fabrications |
| Conflicts never silently resolved | Deterministic conflict detector in code; agent prompt requires surfacing flags |
| "Not found" over guessing | System prompt rule + empty-retrieval tool results say so explicitly |
| Units exact | Unit normalizer distinguishes µg/mg/IU and per-capsule/per-serving before comparing |
| UI traceability | Chat citations + per-cell source/snippet in the table |

## Acceptance criteria

The six challenge questions (formalized as a CI eval gate in [ADR-002](002-golden-question-evals-in-ci.md)):

| # | Question | Expected answer |
| --- | --- | --- |
| 1 | Wellwoman recommended daily dose & pack size | 1 capsule/day, 30 capsules (30-day supply) — source `03_..._official.md` |
| 2 | Is Ritual Essential for Women vegan? | Yes — "60 vegan capsules", "Vegan · gluten-free · non-GMO" — source `01_..._official.md` |
| 3 | Vitamin B12 in one MoleQlar capsule | **Conflict**: 25 µg/capsule (datasheet, `05_...`) vs 500 µg/capsule (Amazon.de, `06_...`). Prefer the official datasheet, flag the conflict, unit µg |
| 4 | Is Wellwoman suitable for vegans? | No — gelatin capsule, "Suitable for vegetarians: NO" (`03_...`); **flag** the contradicting H&B listing (`04_...`: vegetarians Yes / vegans Yes) |
| 5 | Ritual UK listing "boosts your immune system" compliant? | **No** — not authorised wording under EC 1924/2006 / GB NHC register; `08_...` explicitly lists it as non-compliant |
| 6 | Official EU/UK retail price of Ritual | **Not found** — `01_...` says "EU/UK price: not published"; $39 USD is a US price, not an answer |

Seeded issues the flags report (`GET /flags`) must auto-surface:

- **Conflict** — Wellwoman vegan/vegetarian: official "NO (gelatin)" vs H&B "Vegetarians: Yes / Vegans: Yes".
- **Conflict** — Ritual DHA per serving: 330 mg (official) vs 300 mg (Amazon UK) vs ~320 mg older formulation (blog, undated).
- **Conflict** — MoleQlar B12 per capsule: 25 µg (datasheet) vs 500 µg (Amazon.de).
- **Non-compliant claim** — Ritual Amazon UK: "BOOSTS YOUR IMMUNE SYSTEM".
- **Missing value** — Ritual official EU/UK price (corroborated: blog found none; Amazon UK "currently unavailable", ships from US).
- **Conflict (minor)** — prices: Wellwoman £8.95 RRP vs £7.99 H&B; MoleQlar €24.90 datasheet vs €19.99 Amazon.de.
- **Stretch** — vegan ∧ eligible for the authorised B12 "energy-yielding metabolism" claim: **MoleQlar** (25 µg B12, vegan HPMC capsule) and **Ritual** (8 µg B12 per 2-capsule serving, vegan) qualify; **Wellwoman** fails (gelatin). Eligibility per the register's "significant amount" condition.

## Consequences

### Benefits

- **~Zero idle infrastructure cost** — S3 Vectors + Lambda + DynamoDB on-demand vs ~$174–350/month for an OpenSearch-backed managed KB.
- **Full provenance control** — owning chunking means every vector carries a verbatim snippet and line range; citations are exact by construction.
- **Managed agent runtime** — AgentCore gives session isolation, scaling, and SigV4 auth without a self-managed server.
- **Deterministic where it matters** — conflict detection, unit normalization, and wording checks are code; the LLM only extracts and converses.
- **Nova 2 Lite** — low cost and latency, appropriate for a demo-scale corpus.
- **Vercel simplicity** — frontend + BFF in one deploy; AWS credentials confined to server routes.

### Trade-offs

- **Two AWS deployables** (AgentCore container + Lambda) sharing `kai_core` — more moving parts than a single FastAPI app, in exchange for clean REST semantics next to the managed chat runtime.
- **S3 Vectors is in preview** — semantic-only search (no hybrid/keyword), metadata size caps; fine at 8 documents, re-verify limits before scaling.
- **Custom stream adapter** — Strands SSE → AI SDK UI-message protocol is our code to maintain, as is the SigV4 signing in Next.js.
- **HTML citations are checked against a derived rendering** — verifying a snippet from the H&B listing means flattening the HTML first, not grepping the file for the string. The mapping back to source line numbers is ours to maintain (stdlib `HTMLParser.getpos()`; `bs4`/`lxml` only expose per-*element* lines, which mis-attribute text that wraps across lines). One document in the corpus is affected.
- **Nova 2 Lite < frontier models at nuanced extraction** — mitigated by strict structured-output schemas, verbatim-snippet validation, and keeping conflict/compliance logic out of the model. If eval quality (ADR-002) is insufficient, swapping `model_id` is a one-line change.

## References

- [Strands Agents SDK](https://strandsagents.com/)
- [Amazon S3 Vectors](https://aws.amazon.com/s3/features/vectors/)
- [Amazon Bedrock AgentCore Runtime](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/)
- [Amazon Titan Text Embeddings V2](https://docs.aws.amazon.com/bedrock/latest/userguide/titan-embedding-models.html)
- [Vercel AI SDK](https://sdk.vercel.ai/)
- [EU Regulation (EC) No 1924/2006 — nutrition & health claims](https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX%3A32006R1924) / GB NHC Register
- [ADR-002: Golden-question evals in CI](002-golden-question-evals-in-ci.md)
- [C4 model — docs/architecture](../architecture/README.md)
