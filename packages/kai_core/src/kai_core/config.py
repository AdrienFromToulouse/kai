"""Environment-derived configuration shared by the agent and the intelligence API.

Every value is overridable so tests and local runs never touch real resources by
accident. Resource names follow the ADR-001 convention ``kai-{env}-{resource}``.
"""

import os

KAI_ENV = os.getenv("KAI_ENV", "prod")
AWS_REGION = os.getenv("AWS_REGION", "eu-west-1")

VECTOR_BUCKET = os.getenv("KAI_VECTOR_BUCKET", f"kai-{KAI_ENV}-vectors")
VECTOR_INDEX = os.getenv("KAI_VECTOR_INDEX", "product-docs")
RAW_DOCS_BUCKET = os.getenv("KAI_RAW_DOCS_BUCKET", f"kai-{KAI_ENV}-raw-docs")
TABLE_NAME = os.getenv("KAI_TABLE", f"kai-{KAI_ENV}-intelligence")

MODEL_ID = os.getenv("MODEL_ID", "eu.amazon.nova-2-lite-v1:0")
EMBED_MODEL_ID = os.getenv("EMBED_MODEL_ID", "amazon.titan-embed-text-v2:0")

EMBED_DIMENSIONS = 1024
DISTANCE_METRIC = "cosine"
TOP_K = 5

#: Inference settings for the pipeline's reading tasks -- extraction and the
#: compliance judgement. Both must give the same answer for the same corpus, so
#: they are run without sampling. The chat agent is deliberately not covered:
#: conversation is the one place variation is wanted.
#:
#: ``maxTokens`` is set explicitly because the default is the model's, not ours:
#: a fact-dense document can run past it, and a tool call cut off mid-JSON does
#: not come back as a usable toolUse block -- the whole document is then lost.
#: The compliance judgement is short and never approaches the ceiling.
DETERMINISTIC = {"temperature": 0.0, "maxTokens": 8192}
