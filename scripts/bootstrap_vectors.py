#!/usr/bin/env python3
"""Provision the kai S3 Vectors bucket and index.

This is a script rather than a CloudFormation template because S3 Vectors is in
preview and ships no CFN resource types yet. Re-run it freely: it is idempotent.
Check whether CFN support has landed with::

    aws cloudformation describe-type --type RESOURCE \
        --type-name AWS::S3Vectors::VectorBucket --region eu-west-1
"""

import argparse
import sys

from kai_core import config, vectors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env", default=config.KAI_ENV, help="environment suffix")
    parser.add_argument("--region", default=config.AWS_REGION)
    parser.add_argument(
        "--dry-run", action="store_true", help="print what would be created and exit"
    )
    args = parser.parse_args()

    bucket = f"kai-{args.env}-vectors"
    print(f"vector bucket : {bucket}")
    print(f"index         : {config.VECTOR_INDEX}")
    print(f"dimensions    : {config.EMBED_DIMENSIONS} ({config.DISTANCE_METRIC})")
    print(f"region        : {args.region}")

    if args.dry_run:
        print("\ndry run — nothing created")
        return 0

    if bucket != config.VECTOR_BUCKET:
        print(
            f"\nrefusing to run: KAI_ENV resolves to {config.VECTOR_BUCKET!r} but --env "
            f"asks for {bucket!r}. Set KAI_ENV={args.env} and retry.",
            file=sys.stderr,
        )
        return 1

    vectors.ensure_index()
    print("\ndone — bucket and index are in place")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
