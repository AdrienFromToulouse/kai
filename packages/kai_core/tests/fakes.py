"""Test doubles shared by the kai_core, backend and agent suites.

Nothing here talks to AWS: each fake implements only the operations kai actually
calls, and records them so tests can assert on the interaction.
"""

import io
import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
DOCS_DIR = REPO_ROOT / "data" / "docs"


def load_doc(name: str) -> str:
    return (DOCS_DIR / name).read_text(encoding="utf-8")


def load_corpus() -> dict[str, str]:
    return {path.name: path.read_text(encoding="utf-8") for path in sorted(DOCS_DIR.iterdir())}


class FakeBedrock:
    """Stands in for bedrock-runtime; returns queued responses and records calls."""

    def __init__(
        self,
        converse_responses: list[dict[str, Any]] | None = None,
        embedding: list[float] | None = None,
    ) -> None:
        self.converse_responses = list(converse_responses or [])
        self.embedding = embedding or [0.01] * 1024
        self.converse_calls: list[dict[str, Any]] = []
        self.embed_calls: list[dict[str, Any]] = []

    def converse(self, **kwargs: Any) -> dict[str, Any]:
        self.converse_calls.append(kwargs)
        if not self.converse_responses:
            raise AssertionError("FakeBedrock.converse called with no queued response")
        return self.converse_responses.pop(0)

    def invoke_model(self, **kwargs: Any) -> dict[str, Any]:
        self.embed_calls.append(kwargs)
        return {"body": io.BytesIO(json.dumps({"embedding": self.embedding}).encode())}


class RepeatingBedrock(FakeBedrock):
    """Answers every ``converse`` with the same response. Useful for whole-pipeline runs."""

    def __init__(self, response: dict[str, Any], embedding: list[float] | None = None) -> None:
        super().__init__(embedding=embedding)
        self._response = response

    def converse(self, **kwargs: Any) -> dict[str, Any]:
        self.converse_calls.append(kwargs)
        return self._response


def tool_response(tool_name: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Build a Converse response carrying one forced tool call."""
    return {
        "output": {
            "message": {
                "role": "assistant",
                "content": [{"toolUse": {"name": tool_name, "input": payload}}],
            }
        },
        "stopReason": "tool_use",
    }


class FakeS3Vectors:
    """In-memory stand-in for the s3vectors client."""

    def __init__(self) -> None:
        self.buckets: set[str] = set()
        self.indexes: dict[str, dict[str, Any]] = {}
        self.vectors: dict[str, dict[str, Any]] = {}
        self.queries: list[dict[str, Any]] = []

    def create_vector_bucket(self, *, vectorBucketName: str, **_: Any) -> dict[str, Any]:  # noqa: N803
        self.buckets.add(vectorBucketName)
        return {}

    def create_index(
        self, *, vectorBucketName: str, indexName: str, **kwargs: Any
    ) -> dict[str, Any]:  # noqa: N803
        self.indexes[f"{vectorBucketName}/{indexName}"] = kwargs
        return {}

    def put_vectors(self, *, vectors: list[dict[str, Any]], **_: Any) -> dict[str, Any]:
        for vector in vectors:
            self.vectors[vector["key"]] = vector
        return {}

    def query_vectors(self, **kwargs: Any) -> dict[str, Any]:
        self.queries.append(kwargs)
        top_k = kwargs.get("topK", 5)
        return {
            "vectors": [
                {"key": key, "metadata": vector["metadata"], "distance": 0.1}
                for key, vector in list(self.vectors.items())[:top_k]
            ]
        }


class FakeS3:
    """In-memory S3 exposing only what the ingest worker uses."""

    def __init__(self, objects: dict[str, str]) -> None:
        self.objects = objects

    def get_paginator(self, _name: str) -> Any:
        contents = [{"Key": key} for key in sorted(self.objects)]

        class _Paginator:
            def paginate(self, **_: Any) -> list[dict[str, Any]]:
                return [{"Contents": contents}]

        return _Paginator()

    def get_object(self, *, Bucket: str, Key: str) -> dict[str, Any]:  # noqa: N803
        return {"Body": io.BytesIO(self.objects[Key].encode("utf-8"))}

    def put_object(self, *, Bucket: str, Key: str, Body: bytes, **_: Any) -> dict[str, Any]:  # noqa: N803
        self.objects[Key] = Body.decode("utf-8") if isinstance(Body, bytes) else str(Body)
        return {}


class _BatchWriter:
    """Batch writer that rejects duplicate keys the way BatchWriteItem does.

    Real DynamoDB fails the *whole* request with a ValidationException if two
    items in it share a key. An in-memory dict would instead let the second
    write silently win, so this fake would pass code that dies in production --
    which is exactly what happened once.
    """

    def __init__(self, table: "FakeTable") -> None:
        self._table = table
        self._seen: set[tuple[str, str]] = set()

    def __enter__(self) -> "_BatchWriter":
        return self

    def __exit__(self, *_: Any) -> None:
        return None

    def put_item(self, Item: dict[str, Any]) -> None:  # noqa: N803 - boto3 signature
        key = (Item["pk"], Item["sk"])
        if key in self._seen:
            raise ValueError(
                "An error occurred (ValidationException) when calling the BatchWriteItem "
                f"operation: Provided list of item keys contains duplicates: {key}"
            )
        self._seen.add(key)
        self._table.put_item(Item=Item)

    def delete_item(self, Key: dict[str, Any]) -> None:  # noqa: N803 - boto3 signature
        self._table.items.pop((Key["pk"], Key["sk"]), None)


class FakeTable:
    """In-memory DynamoDB table supporting the access patterns kai uses."""

    def __init__(self) -> None:
        self.items: dict[tuple[str, str], dict[str, Any]] = {}

    def put_item(self, *, Item: dict[str, Any]) -> None:  # noqa: N803 - boto3 signature
        self.items[(Item["pk"], Item["sk"])] = dict(Item)

    def get_item(self, *, Key: dict[str, Any]) -> dict[str, Any]:  # noqa: N803
        item = self.items.get((Key["pk"], Key["sk"]))
        return {"Item": dict(item)} if item else {}

    def batch_writer(self) -> _BatchWriter:
        return _BatchWriter(self)

    def query(  # noqa: N803 - boto3 signature
        self,
        *,
        KeyConditionExpression: Any,
        ScanIndexForward: bool = True,
        Limit: int | None = None,
    ) -> dict[str, Any]:
        pk, prefix = read_condition(KeyConditionExpression)
        matches = [
            dict(item)
            for (item_pk, item_sk), item in sorted(self.items.items())
            if item_pk == pk and (prefix is None or item_sk.startswith(prefix))
        ]
        if not ScanIndexForward:
            matches.reverse()
        if Limit is not None:
            matches = matches[:Limit]
        return {"Items": matches}

    def scan(  # noqa: N803 - boto3 signature
        self, *, FilterExpression: Any = None, ProjectionExpression: str | None = None
    ) -> dict[str, Any]:
        matches = [
            dict(item)
            for _, item in sorted(self.items.items())
            if FilterExpression is None or matches_filter(item, FilterExpression)
        ]
        return {"Items": matches}


def matches_filter(item: dict[str, Any], condition: Any) -> bool:
    """Evaluate the Attr(...).eq(...) filters the store uses in scans."""
    expression = getattr(condition, "_values", None)
    operator = getattr(condition, "expression_operator", "")
    if expression is None:
        return True
    if operator == "AND":
        return all(matches_filter(item, child) for child in expression)
    attribute, value = expression[0], expression[1]
    name = getattr(attribute, "name", None)
    if operator == "attribute_equal" or operator == "=":
        return item.get(name) == value
    raise AssertionError(f"unsupported filter operator in the fake: {operator!r}")


def read_condition(condition: Any) -> tuple[str, str | None]:
    """Pull the partition value and optional sort-key prefix out of a boto3 condition."""
    pk: str | None = None
    prefix: str | None = None

    def walk(node: Any) -> None:
        nonlocal pk, prefix
        expression = getattr(node, "_values", None)
        if expression is None:
            return
        operator = getattr(node, "expression_operator", "")
        if operator == "AND":
            for child in expression:
                walk(child)
            return
        key, value = expression[0], expression[1]
        key_name = getattr(key, "name", None)
        if key_name == "pk":
            pk = value
        elif key_name == "sk" and operator == "begins_with":
            prefix = value

    walk(condition)
    if pk is None:
        raise AssertionError("query condition did not include a pk equality")
    return pk, prefix
