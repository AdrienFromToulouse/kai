"""Amazon S3 Vectors index access.

``source_file``, ``doc_type`` and ``product`` stay filterable; ``snippet`` and
``line_range`` are declared non-filterable so they can carry arbitrary payload
text without counting against filterable-metadata limits.
"""

from typing import Any

import boto3
from botocore.exceptions import ClientError

from . import config
from .corpus import NO_PRODUCT
from .models import Chunk, RetrievedSnippet

NON_FILTERABLE_KEYS = ["snippet", "line_range"]

_client: Any = None


def s3vectors() -> Any:
    global _client
    if _client is None:
        _client = boto3.client("s3vectors", region_name=config.AWS_REGION)
    return _client


def _already_exists(error: ClientError) -> bool:
    return error.response.get("Error", {}).get("Code") in {
        "ConflictException",
        "ResourceAlreadyExistsException",
        "BucketAlreadyExists",
        "BucketAlreadyOwnedByYou",
    }


def ensure_index(*, client: Any = None) -> None:
    """Create the vector bucket and index if they are not already there."""
    vectors = client or s3vectors()

    try:
        vectors.create_vector_bucket(vectorBucketName=config.VECTOR_BUCKET)
    except ClientError as error:
        if not _already_exists(error):
            raise

    try:
        vectors.create_index(
            vectorBucketName=config.VECTOR_BUCKET,
            indexName=config.VECTOR_INDEX,
            dataType="float32",
            dimension=config.EMBED_DIMENSIONS,
            distanceMetric=config.DISTANCE_METRIC,
            metadataConfiguration={"nonFilterableMetadataKeys": NON_FILTERABLE_KEYS},
        )
    except ClientError as error:
        if not _already_exists(error):
            raise


def put_chunks(chunks: list[Chunk], embeddings: list[list[float]], *, client: Any = None) -> int:
    """Write chunk vectors with their provenance metadata. Returns the count written."""
    if not chunks:
        return 0
    if len(chunks) != len(embeddings):
        raise ValueError("chunks and embeddings must be the same length")

    vectors = client or s3vectors()
    payload = [
        {
            "key": chunk.key,
            "data": {"float32": embedding},
            "metadata": {
                "source_file": chunk.source_file,
                "doc_type": str(chunk.doc_type),
                "product": chunk.product or NO_PRODUCT,
                "snippet": chunk.text,
                "line_range": chunk.line_range,
            },
        }
        for chunk, embedding in zip(chunks, embeddings, strict=True)
    ]
    vectors.put_vectors(
        vectorBucketName=config.VECTOR_BUCKET,
        indexName=config.VECTOR_INDEX,
        vectors=payload,
    )
    return len(payload)


def _build_filter(product: str | None, doc_type: str | None) -> dict[str, Any] | None:
    clauses = []
    if product:
        clauses.append({"product": {"$eq": product}})
    if doc_type:
        clauses.append({"doc_type": {"$eq": doc_type}})
    if not clauses:
        return None
    return clauses[0] if len(clauses) == 1 else {"$and": clauses}


def query(
    embedding: list[float],
    *,
    top_k: int = config.TOP_K,
    product: str | None = None,
    doc_type: str | None = None,
    client: Any = None,
) -> list[RetrievedSnippet]:
    """Nearest-neighbour search, optionally narrowed by product and/or doc type."""
    vectors = client or s3vectors()
    request: dict[str, Any] = {
        "vectorBucketName": config.VECTOR_BUCKET,
        "indexName": config.VECTOR_INDEX,
        "topK": top_k,
        "queryVector": {"float32": embedding},
        "returnMetadata": True,
        "returnDistance": True,
    }
    metadata_filter = _build_filter(product, doc_type)
    if metadata_filter:
        request["filter"] = metadata_filter

    response = vectors.query_vectors(**request)
    results = []
    for item in response.get("vectors", []):
        metadata = item.get("metadata", {})
        item_product = metadata.get("product")
        results.append(
            RetrievedSnippet(
                source_file=metadata.get("source_file", ""),
                doc_type=metadata.get("doc_type"),
                product=None if item_product == NO_PRODUCT else item_product,
                snippet=metadata.get("snippet", ""),
                line_range=metadata.get("line_range", ""),
                distance=item.get("distance"),
            )
        )
    return results
