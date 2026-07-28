"""Fixtures for the agent suite. No test here touches AWS or Bedrock."""

import os
import sys
from pathlib import Path

# Must be set before kai_core imports create any boto3 client.
os.environ.setdefault("AWS_REGION", "eu-west-1")
os.environ.setdefault("AWS_DEFAULT_REGION", "eu-west-1")

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "packages" / "kai_core" / "tests"))
