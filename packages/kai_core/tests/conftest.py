"""Fixtures for the kai_core suite. No test here touches AWS."""

import os
from pathlib import Path

import pytest

os.environ.setdefault("AWS_REGION", "eu-west-1")
os.environ.setdefault("AWS_DEFAULT_REGION", "eu-west-1")

from fakes import (  # noqa: E402
    DOCS_DIR,
    FakeBedrock,
    FakeS3,
    FakeS3Vectors,
    FakeTable,
    load_corpus,
    load_doc,
    tool_response,
)

__all__ = [
    "FakeBedrock",
    "FakeS3",
    "FakeS3Vectors",
    "FakeTable",
    "load_doc",
    "tool_response",
]


@pytest.fixture
def docs_dir() -> Path:
    return DOCS_DIR


@pytest.fixture
def corpus_text() -> dict[str, str]:
    return load_corpus()
