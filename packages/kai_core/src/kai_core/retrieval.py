"""Semantic retrieval over the knowledge base."""

from typing import Any

from . import config, embeddings, vectors
from .models import RetrievedSnippet


def search(
    query_text: str,
    *,
    product: str | None = None,
    doc_type: str | None = None,
    top_k: int = config.TOP_K,
    bedrock_client: Any = None,
    vectors_client: Any = None,
) -> list[RetrievedSnippet]:
    """Embed a query and return the closest chunks with their provenance."""
    embedding = embeddings.embed_text(query_text, client=bedrock_client)
    return vectors.query(
        embedding,
        top_k=top_k,
        product=product,
        doc_type=doc_type,
        client=vectors_client,
    )
