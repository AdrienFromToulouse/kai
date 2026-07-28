"""The ingest pipeline: normalize → chunk → embed → put → extract → check → persist.

Runs to completion in one invocation. The API returns before this starts, so the
pipeline is free to take minutes; progress is reported through the run row.
"""

import json
import logging
from typing import Any

import boto3
from kai_core import chunking, compliance, config, conflicts, embeddings, normalize, store, vectors
from kai_core import extraction as extraction_module
from kai_core.corpus import CLAIMS_REGISTER_FILE, CORPUS, meta_for
from kai_core.models import (
    DocType,
    Fact,
    Flag,
    FlagSource,
    FlagType,
    Rejection,
    RunStats,
    RunStatus,
)

log = logging.getLogger(__name__)

_s3: Any = None


def s3_client() -> Any:
    global _s3
    if _s3 is None:
        _s3 = boto3.client("s3", region_name=config.AWS_REGION)
    return _s3


def list_documents(*, client: Any = None) -> list[str]:
    """Names of corpus documents present in the raw-docs bucket."""
    s3 = client or s3_client()
    paginator = s3.get_paginator("list_objects_v2")
    found: list[str] = []
    for page in paginator.paginate(Bucket=config.RAW_DOCS_BUCKET):
        for item in page.get("Contents", []):
            name = item["Key"].rsplit("/", 1)[-1]
            if name in CORPUS:
                found.append(item["Key"])
    return sorted(found)


def read_document(key: str, *, client: Any = None) -> str:
    s3 = client or s3_client()
    response = s3.get_object(Bucket=config.RAW_DOCS_BUCKET, Key=key)
    return str(response["Body"].read().decode("utf-8"))


def run_ingest(
    run_id: str,
    *,
    s3: Any = None,
    bedrock: Any = None,
    vectors_client: Any = None,
    table: Any = None,
) -> RunStats:
    """Rebuild the knowledge base and the intelligence table from the raw documents."""
    stats = RunStats()
    try:
        store.update_run(
            run_id, status=RunStatus.running, step="reading documents", table_resource=table
        )
        keys = list_documents(client=s3)
        if not keys:
            raise RuntimeError(
                f"no corpus documents found in s3://{config.RAW_DOCS_BUCKET} — run the seed script first"
            )

        raw_documents = {key.rsplit("/", 1)[-1]: read_document(key, client=s3) for key in keys}
        stats.documents = len(raw_documents)

        # The text everything downstream quotes. HTML is flattened so a citation
        # matches what a reader sees; the line map carries each flattened line
        # back to the original file. See ADR-001 §Ingestion pipeline.
        documents = {
            source_file: normalize.source_text(raw, meta_for(source_file).doc_format)
            for source_file, raw in raw_documents.items()
        }
        line_maps = {
            source_file: normalize.source_line_map(raw, meta_for(source_file).doc_format)
            for source_file, raw in raw_documents.items()
        }

        store.update_run(run_id, step="building knowledge base", table_resource=table)
        vectors.ensure_index(client=vectors_client)
        for source_file, raw_text in documents.items():
            meta = meta_for(source_file)
            chunks = chunking.chunk_document(source_file, raw_text)
            if not chunks:
                continue
            # Normalisation improves the embedding; the stored snippet stays verbatim.
            embedded = embeddings.embed_batch(
                [normalize.embedding_text(chunk.text, meta.doc_format) for chunk in chunks],
                client=bedrock,
            )
            stats.chunks += len(chunks)
            stats.vectors += vectors.put_chunks(chunks, embedded, client=vectors_client)

        store.update_run(run_id, step="extracting facts", table_resource=table)
        facts: list[Fact] = []
        claims: list[tuple[str, extraction_module.ExtractedClaim]] = []
        rejections: list[Rejection] = []
        for source_file, raw_text in documents.items():
            if meta_for(source_file).doc_type == DocType.claims_register:
                continue
            extracted, doc_claims, rejected = extraction_module.extract_document(
                source_file, raw_text, client=bedrock, line_map=line_maps.get(source_file)
            )
            facts.extend(extracted)
            claims.extend((source_file, claim) for claim in doc_claims)
            stats.facts_extracted += len(extracted)
            # Facts and claims fail the verbatim gate for different reasons and
            # mean different things, so they are counted apart -- a rejected
            # claim costs a compliance check, a rejected fact costs a table row.
            stats.facts_rejected += sum(1 for row in rejected if row.kind == "fact")
            stats.claims_rejected += sum(1 for row in rejected if row.kind == "claim")
            if not extracted:
                # Every corpus document states something about a product, so one
                # contributing nothing means the pipeline lost it rather than
                # that it was empty -- a distinction the counts above cannot
                # draw, which is how the whole of doc 07 went missing unnoticed.
                stats.documents_without_facts.append(source_file)
                log.warning("no facts extracted from %s", source_file)
            for row in rejected:
                rejections.append(_rejection(source_file, row))
                log.warning(
                    "rejected %s from %s: %s | %s",
                    row.kind,
                    source_file,
                    row.reason,
                    json.dumps(row.payload)[:400],
                )

        store.update_run(run_id, step="checking claim compliance", table_resource=table)
        register_text = documents.get(CLAIMS_REGISTER_FILE, "")
        flags: list[Flag] = [
            flag
            for source_file, claim in claims
            if (
                flag := _compliance_flag(
                    source_file, claim, register_text, documents, bedrock, line_maps
                )
            )
        ]

        store.update_run(run_id, step="detecting conflicts and gaps", table_resource=table)
        stamped, detected = conflicts.detect(facts)
        flags.extend(detected)
        stats.flags = len(flags)

        store.update_run(run_id, step="persisting intelligence", table_resource=table)
        store.clear_intelligence(table_resource=table)
        store.put_facts(
            [fact.model_copy(update={"run_id": run_id}) for fact in stamped],
            table_resource=table,
        )
        store.put_flags(
            [flag.model_copy(update={"run_id": run_id}) for flag in flags],
            table_resource=table,
        )
        store.put_rejections(run_id, rejections, table_resource=table)

        store.update_run(
            run_id, status=RunStatus.succeeded, step="done", stats=stats, table_resource=table
        )
        return stats

    except Exception as error:  # noqa: BLE001 - the run row is how failures surface
        log.exception("ingest run %s failed", run_id)
        store.update_run(
            run_id,
            status=RunStatus.failed,
            error=str(error),
            stats=stats,
            table_resource=table,
        )
        raise


def _rejection(source_file: str, row: extraction_module.RejectedRow) -> Rejection:
    """Keep a discarded row auditable: which document, why, and what was claimed."""
    payload = row.payload
    return Rejection(
        kind=row.kind,
        reason=row.reason,
        source_file=source_file,
        snippet=str(payload.get("snippet") or ""),
        product=payload.get("product"),
        attribute=payload.get("attribute"),
        value=payload.get("value"),
        claim_text=payload.get("claim_text"),
    )


def _compliance_flag(
    source_file: str,
    claim: extraction_module.ExtractedClaim,
    register_text: str,
    documents: dict[str, str],
    bedrock: Any,
    line_maps: dict[str, list[int] | None] | None = None,
) -> Flag | None:
    result = compliance.check_claim(claim.claim_text, register_text=register_text, client=bedrock)
    if result.verdict != compliance.Verdict.non_compliant:
        return None

    found = chunking.line_range_for(documents.get(source_file, ""), claim.snippet)
    line_range = (
        extraction_module.map_line_range(found, (line_maps or {}).get(source_file)) if found else ""
    )
    return Flag(
        flag_type=FlagType.non_compliant_claim,
        product=claim.product,
        attribute=_claim_slug(claim.claim_text),
        summary=result.reason,
        register_citation=result.register_citation,
        sources=[
            FlagSource(
                source_file=source_file,
                value=claim.claim_text,
                snippet=claim.snippet,
                line_range=line_range,
            )
        ],
    )


def _claim_slug(claim_text: str) -> str:
    words = "".join(c if c.isalnum() or c.isspace() else " " for c in claim_text).split()
    return "-".join(word.lower() for word in words[:6]) or "claim"
