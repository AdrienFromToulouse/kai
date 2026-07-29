# kai: Product Intelligence Agent

A small full-stack agent that ingests 8 messy documents about 3 EU/UK supplement products, builds a knowledge base, extracts structured facts with provenance, checks marketing claims against the EU/UK health-claims register, flags conflicts and gaps, and answers questions, always citing the exact source snippet and never guessing.

## Stack

| Layer | Tech |
| --- | --- |
| Agent | [Strands Agents SDK](https://strandsagents.com/) on AWS Bedrock AgentCore Runtime |
| LLM / embeddings | Amazon Nova 2 Lite · Titan Text Embeddings V2 (via Bedrock) |
| Knowledge base | [Amazon S3 Vectors](https://aws.amazon.com/s3/features/vectors/) (own chunking + embedding pipeline) |
| API | FastAPI on Lambda + API Gateway (`/ingest`, `/products`, `/flags`) |
| Structured store | DynamoDB (precomputed intelligence table: facts + flags) |
| Frontend | Next.js + Vercel AI SDK on Vercel (chat + intelligence table) |

## Layout

```
apps/agent      Strands chat agent on AgentCore Runtime; CDK deploys it (cdk/)
apps/backend    FastAPI intelligence API on Lambda; SAM deploys it
apps/frontend   Next.js UI and the SigV4-signing server routes
packages/kai_core   Shared: chunking, embeddings, retrieval, extraction,
                    compliance, conflict detection, DynamoDB access
infra/cloudformation   DynamoDB table, raw-docs bucket, frontend IAM user
data/docs       The 8 source documents; the corpus is the source of truth
scripts         Provision the S3 Vectors index; upload the corpus
```

Python lives in a single [uv](https://docs.astral.sh/uv/) workspace: one lockfile, one virtualenv, `kai_core` shared by both apps.

## Getting started

```bash
make install     # uv sync --all-packages
make check       # ruff, mypy and every Python suite; no AWS calls
```

Frontend:

```bash
cd apps/frontend && pnpm install
pnpm test && pnpm build
```

### Running it

The corpus lives in S3 and inference runs on Bedrock, so exercising the system end to end needs AWS ([deployment guide](docs/operations/deploy.md)). Once the table, buckets and vector index exist:

```bash
make dev-agent     # agent on :8080  (POST /invocations, GET /ping)
make dev-backend   # API on :8085    (/health, /ingest, /products, /flags)

cd apps/frontend
cp .env.local.example .env.local   # uncomment the local-mode block
pnpm dev                            # UI on :3000, talking to both, unsigned
```

## How the agent answers

Ingest runs once and precomputes the intelligence table; a question then costs
tool calls, not a re-read of the corpus.

```mermaid
flowchart LR
    subgraph ingest ["Ingest: one run, offline"]
        direction LR
        N[normalise] --> C[chunk] --> E[embed] --> V[(S3 Vectors)]
        C --> X[extract facts + claims<br/>verbatim gate] --> K[compliance check<br/>conflict + gap detection] --> D[(DynamoDB)]
    end

    Q([question]) --> A{{Strands agent<br/>Nova 2 Lite}}
    A -->|"known product + attribute"| T1[get_product_facts]
    A -->|"open question, or no row"| T2[search_knowledge_base]
    A -->|"marketing wording"| T3[check_claim_compliance]
    A -->|"what is wrong with the data"| T4[get_flags]
    T1 --> D
    T4 --> D
    T2 --> V
    T3 --> V
    T1 & T2 & T3 & T4 -->|"snippet + source_file + line_range,<br/>or an explicit empty result"| A
    A --> R([answer, every fact quoting its snippet])
```

Each tool returns JSON and never raises: an error object lets the model say what
broke, and an empty result is what makes "not found in the sources" answerable.

**At 10,000 documents** the ingest run breaks first: it is one sequential pass in
a single Lambda invocation (a Bedrock extraction call per document, the whole
document in one prompt, then a full `clear_intelligence` and rewrite), so it
blows the 15-minute ceiling long before the vector index or the table feels the
size. I would fan the per-document work out over a queue (SQS + a worker Lambda,
one message per document), key each document by a content hash so a run only
touches what changed, extract per chunk instead of per document, and make the
persist step an upsert-and-sweep rather than a truncate, so a partial run
degrades into stale rows rather than an empty table.

## How provenance is enforced

The system is built so that an unsupported claim cannot reach the user:

- **Chunks keep their original bytes.** Normalisation (HTML stripping, OCR repair) only ever feeds the embedding model. The stored snippet is the source text, so a citation is verbatim, including the OCR damage in the MoleQlar datasheet.
- **Extracted facts must quote the source.** Every row the model produces must include a snippet that appears character-for-character in the document; the line range is then computed by locating it. A tidied-up quote fails the check and the row is discarded.
- **Conflicts are found in code, not by the model.** Values are unit-normalised (µg, mg and IU are distinct; per-capsule and per-serving are bridged only through a known serving size) and compared deterministically, so the same corpus always yields the same flags.
- **"Not found" is a real answer.** When retrieval and the facts table are both empty, the agent says so instead of substituting an adjacent fact: a US price is not an EU/UK price.

## Documentation

- **Decisions:** [ADR summary](docs/adr/summary.md) · [ADR-001: architecture](docs/adr/001-product-intelligence-agent.md) · [ADR-002: golden-question evals in CI](docs/adr/002-golden-question-evals-in-ci.md)
- **Architecture:** [C4 model](docs/architecture/README.md) (Structurizr DSL, single source of truth for diagrams)
- **Operations:** [deployment guide](docs/operations/deploy.md) (eu-west-1, order of operations, manual prerequisites)
