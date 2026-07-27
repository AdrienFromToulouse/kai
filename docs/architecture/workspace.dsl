workspace "kai — Product Intelligence Agent" "C4 model of the kai product-intelligence platform (ADR-001, ADR-002)" {

    model {
        analyst = person "Analyst" "Asks questions about the EU/UK supplement products and reviews the intelligence table and flags report."

        bedrock = softwareSystem "Amazon Bedrock" "Managed model inference: Nova 2 Lite (chat + extraction) and Titan Text Embeddings V2 (1024-dim embeddings)." "External"

        kai = softwareSystem "kai Product Intelligence" "Ingests messy product documents, extracts structured facts with provenance, checks EU/UK claim compliance, flags conflicts and gaps, and answers questions with exact-snippet citations." {

            frontend = container "Web Frontend" "Chat UI (useChat) + intelligence table with conflict/compliance badges. Server routes are the SigV4-signing BFF — the only holder of AWS credentials." "Next.js + Vercel AI SDK"

            agentRuntime = container "Chat Agent Runtime" "Strands agent answering questions via tools; streams SSE through POST /invocations. Enforces provenance rules: cite exact snippets, surface conflicts, say 'not found'." "Python, Strands Agents SDK, FastAPI" {
                invocationHandler = component "Invocation Handler" "POST /invocations endpoint; adapts requests/streams for AgentCore Runtime." "FastAPI"
                strandsAgent = component "Strands Agent" "Tool-using agent loop with the provenance system prompt." "Strands Agent"
                modelProvider = component "Model Provider" "BedrockModel wrapping Nova 2 Lite." "Strands BedrockModel"
                kbTool = component "search_knowledge_base" "Semantic retrieval over the S3 Vectors index; returns snippets with source file + line range." "Strands @tool"
                factsTool = component "get_product_facts / get_flags" "Reads precomputed facts, conflicts, gaps, and compliance flags." "Strands @tool"
                complianceTool = component "check_claim_compliance" "Compares claim wording against the authorised EU/UK claims register chunks." "Strands @tool"
            }

            intelligenceApi = container "Intelligence API" "REST API: ingest pipeline, structured product data, flags report." "Python, FastAPI on Lambda" {
                restRouters = component "REST Routers" "POST /ingest, GET /products, GET /products/{id}, GET /flags, GET /health." "FastAPI routers"
                ingestOrchestrator = component "Ingest Orchestrator" "Drives the pipeline: normalize → chunk → embed → put → extract → compliance → conflicts → persist." "Python"
                normalizer = component "Normalizer" "Per-format cleanup (HTML strip, OCR artifact repair, unit glyphs) for embedding quality; stored snippets stay verbatim." "Python"
                chunker = component "Chunker" "Section-aware chunking, ~300–500 tokens, small overlap." "Python"
                embedder = component "Embedder" "Titan Text Embeddings V2, 1024 dims." "Python, boto3"
                vectorWriter = component "Vector Writer" "PutVectors with provenance metadata (source_file, product, doc_type, line_range, snippet)." "Python, boto3"
                extractor = component "Structured Extractor" "Nova 2 Lite structured extraction per document; verbatim-snippet validation rejects fabricated evidence." "Python, Strands structured output"
                complianceChecker = component "Compliance Checker" "Checks marketing claims against the EU/UK authorised-claims register (EC 1924/2006 / GB NHC)." "Python"
                conflictDetector = component "Conflict Detector" "Deterministic: groups facts by (product, attribute), normalizes units (µg/mg/IU, per-capsule vs per-serving), flags conflicts and gaps." "Python"
            }

            vectorIndex = container "Vector Index" "S3 Vectors bucket + index 'product-docs': chunk embeddings with filterable (source_file, product, doc_type) and payload (snippet, line_range) metadata." "Amazon S3 Vectors" "Database"
            rawDocs = container "Raw Documents" "The 8 source documents, stored verbatim for snippet/line-range traceability." "Amazon S3" "Database"
            intelligenceTable = container "Intelligence Table" "Precomputed facts and flags: product · attribute · value · unit · source · snippet · confidence · flag." "Amazon DynamoDB" "Database"
        }

        # People
        analyst -> frontend "Chats, reviews intelligence table and flags" "HTTPS"

        # Frontend → backends
        frontend -> agentRuntime "Chat: POST /invocations, streams SSE adapted to the AI SDK protocol" "HTTPS + SigV4"
        frontend -> intelligenceApi "REST: ingest, products, flags" "HTTPS + SigV4 (API Gateway IAM auth)"

        # Agent runtime dependencies
        agentRuntime -> vectorIndex "QueryVectors (top-k, metadata filters)" "AWS API"
        agentRuntime -> intelligenceTable "Reads facts and flags" "AWS API"
        agentRuntime -> bedrock "Nova 2 Lite inference" "AWS API"

        # Intelligence API dependencies
        intelligenceApi -> rawDocs "Stores and reads source documents" "AWS API"
        intelligenceApi -> vectorIndex "PutVectors / QueryVectors" "AWS API"
        intelligenceApi -> intelligenceTable "Writes facts, conflicts, gaps, compliance flags; serves reads" "AWS API"
        intelligenceApi -> bedrock "Titan Embed v2 embeddings; Nova 2 Lite extraction" "AWS API"

        # Agent components
        invocationHandler -> strandsAgent "Runs the agent per request"
        strandsAgent -> modelProvider "Generates with"
        strandsAgent -> kbTool "Calls"
        strandsAgent -> factsTool "Calls"
        strandsAgent -> complianceTool "Calls"
        modelProvider -> bedrock "InvokeModel (Nova 2 Lite)" "AWS API"
        kbTool -> vectorIndex "QueryVectors" "AWS API"
        factsTool -> intelligenceTable "Query" "AWS API"
        complianceTool -> vectorIndex "QueryVectors (doc_type = claims_register)" "AWS API"

        # API components
        restRouters -> ingestOrchestrator "POST /ingest"
        restRouters -> intelligenceTable "GET /products, GET /flags" "AWS API"
        ingestOrchestrator -> normalizer "1. Normalize"
        ingestOrchestrator -> chunker "2. Chunk"
        ingestOrchestrator -> embedder "3. Embed"
        ingestOrchestrator -> vectorWriter "4. Put vectors"
        ingestOrchestrator -> extractor "5. Extract facts"
        ingestOrchestrator -> complianceChecker "6. Check claims"
        ingestOrchestrator -> conflictDetector "7. Detect conflicts and gaps"
        normalizer -> rawDocs "Reads raw documents" "AWS API"
        embedder -> bedrock "Titan Embed v2" "AWS API"
        vectorWriter -> vectorIndex "PutVectors" "AWS API"
        extractor -> bedrock "Nova 2 Lite structured extraction" "AWS API"
        complianceChecker -> intelligenceTable "Writes compliance flags" "AWS API"
        conflictDetector -> intelligenceTable "Writes fact rows, conflict and gap flags" "AWS API"

        production = deploymentEnvironment "Production" {
            deploymentNode "Vercel" "" "Vercel platform" {
                deploymentNode "Next.js runtime" "" "Node.js server routes + static assets" {
                    containerInstance frontend
                }
            }
            deploymentNode "AWS" "" "eu-west-1" {
                deploymentNode "Bedrock AgentCore Runtime" "" "Managed container runtime, session isolation, SigV4" {
                    containerInstance agentRuntime
                }
                deploymentNode "API Gateway" "" "REST, IAM auth" {
                    deploymentNode "Lambda" "" "Python 3.13" {
                        containerInstance intelligenceApi
                    }
                }
                deploymentNode "S3 Vectors" "" "Vector bucket kai-{env}-vectors" {
                    containerInstance vectorIndex
                }
                deploymentNode "S3" "" "Bucket kai-{env}-raw-docs" {
                    containerInstance rawDocs
                }
                deploymentNode "DynamoDB" "" "Table kai-{env}-intelligence" {
                    containerInstance intelligenceTable
                }
                deploymentNode "Amazon Bedrock" "" "Nova 2 Lite + Titan Embed v2" {
                    softwareSystemInstance bedrock
                }
            }
        }
    }

    views {
        systemContext kai "SystemContext" "C1 — kai with its user and external model provider." {
            include *
            autoLayout
        }

        container kai "Containers" "C2 — frontend, chat agent runtime, intelligence API, and the data stores." {
            include *
            autoLayout
        }

        component agentRuntime "AgentComponents" "C3 — inside the chat agent runtime." {
            include *
            autoLayout
        }

        component intelligenceApi "ApiComponents" "C3 — inside the intelligence API: REST routers and the ingest pipeline." {
            include *
            autoLayout
        }

        dynamic kai "ChatFlow" "A chat question: SigV4-signed invocation, tool calls, streamed answer with citations." {
            analyst -> frontend "Asks a question"
            frontend -> agentRuntime "POST /invocations (SigV4, SSE)"
            agentRuntime -> vectorIndex "QueryVectors: relevant snippets"
            agentRuntime -> intelligenceTable "Reads facts and flags"
            agentRuntime -> bedrock "Nova 2 Lite: reason over snippets"
            agentRuntime -> frontend "Streams tokens + citations (SSE → AI SDK stream)"
            autoLayout
        }

        dynamic kai "IngestFlow" "POST /ingest: build the KB and precompute the intelligence table." {
            frontend -> intelligenceApi "POST /ingest"
            intelligenceApi -> rawDocs "Reads the 8 source documents"
            intelligenceApi -> bedrock "Titan Embed v2 (chunks); Nova 2 Lite (extraction)"
            intelligenceApi -> vectorIndex "PutVectors with provenance metadata"
            intelligenceApi -> intelligenceTable "Writes facts, conflicts, gaps, compliance flags"
            autoLayout
        }

        deployment kai "Production" "Production" "Deployment — Vercel (frontend) + AWS (AgentCore, API Gateway/Lambda, S3 Vectors, S3, DynamoDB, Bedrock)." {
            include *
            autoLayout
        }

        styles {
            element "Person" {
                shape person
                background #08427b
                color #ffffff
            }
            element "Software System" {
                background #1168bd
                color #ffffff
            }
            element "External" {
                background #999999
                color #ffffff
            }
            element "Container" {
                background #438dd5
                color #ffffff
            }
            element "Component" {
                background #85bbf0
                color #000000
            }
            element "Database" {
                shape cylinder
            }
        }
    }
}
