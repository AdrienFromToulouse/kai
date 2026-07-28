"""Backend-specific configuration. Shared resource names live in kai_core.config."""

import os

#: Set by the Lambda runtime; absent when running under uvicorn locally.
FUNCTION_NAME = os.getenv("AWS_LAMBDA_FUNCTION_NAME")
IS_LAMBDA = bool(FUNCTION_NAME)

#: Payload marker that routes an asynchronous self-invocation to the ingest worker.
INGEST_ACTION = "ingest"
