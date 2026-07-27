# Architecture — C4 model

This folder holds the [C4 model](https://c4model.com/) of the kai product-intelligence platform, written as a single [Structurizr DSL](https://docs.structurizr.com/dsl) workspace.

## Files

- [`workspace.dsl`](workspace.dsl) — the model: the analyst, kai's containers and components, Amazon Bedrock as the external model provider, and the views below.

## Views

| View | Level | Shows |
|------|-------|-------|
| `SystemContext` | C1 | kai with its user (analyst) and the external system (Amazon Bedrock — Nova 2 Lite + Titan Embed v2). |
| `Containers` | C2 | Next.js frontend (Vercel), Strands chat agent runtime (AgentCore), FastAPI intelligence API (Lambda + API Gateway), and the data stores (S3 Vectors index, S3 raw-docs bucket, DynamoDB intelligence table). |
| `AgentComponents` | C3 | Inside the chat agent runtime: invocation handler, Strands agent, model provider, and the tools (`search_knowledge_base`, `get_product_facts` / `get_flags`, `check_claim_compliance`). |
| `ApiComponents` | C3 | Inside the intelligence API: REST routers and the ingest pipeline (normalizer → chunker → embedder → vector writer → extractor → compliance checker → conflict detector). |
| `ChatFlow` | dynamic | A chat question: SigV4-signed `POST /invocations` → QueryVectors + facts/flags reads → Nova 2 Lite → streamed SSE answer with citations, adapted to the AI SDK stream. |
| `IngestFlow` | dynamic | `POST /ingest`: read raw docs → embed → PutVectors with provenance metadata → extract → compliance check → conflict/gap detection → DynamoDB rows. |
| `Production` | deployment | Vercel (frontend) + AWS (AgentCore Runtime, API Gateway + Lambda, S3 Vectors, S3, DynamoDB, Bedrock). |

## Rendering the diagrams

- **Structurizr local**:
  ```bash
  docker run -it --rm -p 8080:8080 \
    -v "$(pwd)/docs/architecture:/usr/local/structurizr" \
    structurizr/structurizr local
  # open http://localhost:8080
  ```
- **structurizr-cli** to export to Mermaid/PlantUML/etc:
  ```bash
  structurizr-cli export -workspace docs/architecture/workspace.dsl -format mermaid
  ```
- The Structurizr MCP server (`https://mcp.structurizr.com/mcp`) can validate the DSL and export views without local tooling.

## Maintaining the model

Keep this model in sync with the [ADRs](../adr/). When an ADR changes a container, dependency, or flow, update `workspace.dsl` in the same change. The DSL is the single source of truth; rendered diagrams are derived from it.
