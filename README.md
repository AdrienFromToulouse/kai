# kai — Product Intelligence Agent

A small full-stack agent that ingests 8 messy documents about 3 EU/UK supplement products, builds a knowledge base, extracts structured facts with provenance, checks marketing claims against the EU/UK health-claims register, flags conflicts and gaps, and answers questions — always citing the exact source snippet, never guessing.

## Stack

| Layer | Tech |
| --- | --- |
| Agent | [Strands Agents SDK](https://strandsagents.com/) on AWS Bedrock AgentCore Runtime |
| LLM / embeddings | Amazon Nova 2 Lite · Titan Text Embeddings V2 (via Bedrock) |
| Knowledge base | [Amazon S3 Vectors](https://aws.amazon.com/s3/features/vectors/) — own chunking + embedding pipeline |
| API | FastAPI on Lambda + API Gateway (`/ingest`, `/products`, `/flags`) |
| Structured store | DynamoDB (precomputed intelligence table: facts + flags) |
| Frontend | Next.js + Vercel AI SDK on Vercel (chat + intelligence table) |

## Documentation

- **Decisions:** [ADR summary](docs/adr/summary.md) · [ADR-001 — architecture](docs/adr/001-product-intelligence-agent.md) · [ADR-002 — golden-question evals in CI](docs/adr/002-golden-question-evals-in-ci.md)
- **Architecture:** [C4 model](docs/architecture/README.md) (Structurizr DSL, single source of truth for diagrams)

## Status

Design phase — ADRs and C4 model only; implementation not started.
