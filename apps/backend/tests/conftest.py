"""Fixtures for the backend suite. No test here touches AWS."""

import os
import sys
from pathlib import Path

import pytest

os.environ.setdefault("AWS_REGION", "eu-west-1")
os.environ.setdefault("AWS_DEFAULT_REGION", "eu-west-1")

REPO_ROOT = Path(__file__).resolve().parents[3]
# The fakes live with kai_core because that is what they stand in for.
sys.path.insert(0, str(REPO_ROOT / "packages" / "kai_core" / "tests"))

from fakes import FakeS3, load_corpus  # noqa: E402


@pytest.fixture
def corpus_objects() -> dict[str, str]:
    return load_corpus()


@pytest.fixture
def fake_s3(corpus_objects: dict[str, str]) -> FakeS3:
    return FakeS3(corpus_objects)
