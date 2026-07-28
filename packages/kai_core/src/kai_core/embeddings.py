"""Titan Text Embeddings V2 access."""

import json
from typing import Any

import boto3

from . import config

_client: Any = None


def bedrock_runtime() -> Any:
    global _client
    if _client is None:
        _client = boto3.client("bedrock-runtime", region_name=config.AWS_REGION)
    return _client


def embed_text(text: str, *, client: Any = None) -> list[float]:
    """Embed one string into a 1024-dimension normalised vector."""
    runtime = client or bedrock_runtime()
    response = runtime.invoke_model(
        modelId=config.EMBED_MODEL_ID,
        body=json.dumps(
            {
                "inputText": text,
                "dimensions": config.EMBED_DIMENSIONS,
                "normalize": True,
            }
        ),
    )
    payload = json.loads(response["body"].read())
    return list(payload["embedding"])


def embed_batch(texts: list[str], *, client: Any = None) -> list[list[float]]:
    """Embed several strings. Sequential — the corpus is eight small documents."""
    runtime = client or bedrock_runtime()
    return [embed_text(text, client=runtime) for text in texts]
