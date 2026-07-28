#!/usr/bin/env python3
"""Upload the corpus to the raw-docs bucket.

The ingest pipeline reads documents only from S3, so this is how the corpus gets
into the system. It does not trigger ingest — call ``POST /ingest`` afterwards.
"""

import argparse
import sys
from pathlib import Path

import boto3
from kai_core import config
from kai_core.corpus import CORPUS

DOCS_DIR = Path(__file__).resolve().parents[1] / "data" / "docs"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bucket", default=config.RAW_DOCS_BUCKET)
    parser.add_argument("--region", default=config.AWS_REGION)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    documents = sorted(path for path in DOCS_DIR.iterdir() if path.name in CORPUS)
    missing = sorted(set(CORPUS) - {path.name for path in documents})
    if missing:
        print(f"missing from {DOCS_DIR}: {', '.join(missing)}", file=sys.stderr)
        return 1

    print(f"uploading {len(documents)} documents to s3://{args.bucket}/")
    if args.dry_run:
        for path in documents:
            print(f"  would upload {path.name}")
        print("\ndry run — nothing uploaded")
        return 0

    s3 = boto3.client("s3", region_name=args.region)
    for path in documents:
        s3.put_object(
            Bucket=args.bucket,
            Key=path.name,
            Body=path.read_bytes(),
            ContentType=_content_type(path.suffix),
        )
        print(f"  uploaded {path.name}")

    print("\ndone — now run POST /ingest to build the knowledge base")
    return 0


def _content_type(suffix: str) -> str:
    return {
        ".md": "text/markdown",
        ".html": "text/html",
        ".txt": "text/plain",
    }.get(suffix, "application/octet-stream")


if __name__ == "__main__":
    raise SystemExit(main())
