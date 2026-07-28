# Architecture Decision Records

kai is a **product-intelligence agent**: a fixed corpus of messy product documents is ingested into a knowledge base, distilled into a provenance-backed intelligence table, and served through a chat agent and a REST API — with conflicts, gaps, and non-compliant claims surfaced rather than smoothed over.

## Vocabulary

- **Corpus** — the 8 source documents about 3 EU/UK supplement products. The source of truth (not the live product sites).
- **Knowledge base** — the S3 Vectors index of chunk embeddings, each carrying its verbatim source snippet and line range.
- **Intelligence table** — precomputed DynamoDB rows: product · attribute · value · unit · source · snippet · confidence · flag.
- **Flag** — a detected issue: cross-source conflict, missing value, or non-compliant claim (EC 1924/2006 / GB NHC).
- **Golden set** — the 6 challenge questions with known ground-truth assertions, run as a CI/CD gate.

## ADRs

| ADR | Decision | Status |
|-----|----------|--------|
| [001](001-product-intelligence-agent.md) | Product-Intelligence Agent on Strands + AgentCore + S3 Vectors (Nova 2 Lite, FastAPI on Lambda, Next.js + AI SDK on Vercel) | Accepted — implemented |
| [002](002-golden-question-evals-in-ci.md) | Golden-Question Evals as a CI/CD Gate | Proposed |

Architecture diagrams live in the [C4 model](../architecture/README.md) (`workspace.dsl` is the single source of truth); keep it in sync when an ADR changes a container, dependency, or flow.
