"""DynamoDB access for the precomputed intelligence table.

Single table, keys ``pk``/``sk``:

    fact  PRODUCT#{product}  FACT#{attribute}#{basis}#{unit|-}#{source_file}#{line_range}
    flag  FLAGS              {product|-}#{flag_type}#{attribute}
    run   RUN#{run_id}       META
    rej   RUN#{run_id}       REJECT#{nnn}
    idx   RUNS                 {started_at}#{run_id}

The fact key is wide because one document states the same attribute several
times and means something different each time: doc 01 gives vitamin D3 as
"25 ug (1000 IU)" (two units), nutrients appear both per-capsule and
per-serving, and doc 01 lists both "$39.00 USD" and "EU / UK price: not
published" as prices. ``line_range`` is the final discriminator -- two distinct
statements always come from different lines, so it separates them while a
genuinely repeated extraction still collapses.

Getting this wrong is expensive in two different ways: too narrow a key makes
DynamoDB reject the whole BatchWriteItem (losing every fact in the run), and
de-duplicating without these fields silently discards real measurements.
"""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import boto3
from boto3.dynamodb.conditions import Attr, Key

from . import config
from .corpus import PRODUCTS
from .models import Fact, Flag, FlagSource, IngestRun, Rejection, RunStats, RunStatus

_table: Any = None


def table() -> Any:
    global _table
    if _table is None:
        _table = boto3.resource("dynamodb", region_name=config.AWS_REGION).Table(config.TABLE_NAME)
    return _table


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _to_dynamo(value: Any) -> Any:
    """DynamoDB rejects floats; store them as Decimal."""
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, dict):
        return {k: _to_dynamo(v) for k, v in value.items() if v is not None}
    if isinstance(value, list):
        return [_to_dynamo(v) for v in value]
    return value


def _from_dynamo(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, dict):
        return {k: _from_dynamo(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_from_dynamo(v) for v in value]
    return value


def fact_keys(fact: Fact) -> tuple[str, str]:
    return (
        f"PRODUCT#{fact.product}",
        f"FACT#{fact.attribute}#{fact.basis}#{fact.unit or '-'}"
        f"#{fact.source_file}#{fact.line_range}",
    )


def flag_keys(flag: Flag) -> tuple[str, str]:
    return "FLAGS", f"{flag.product or '-'}#{flag.flag_type}#{flag.attribute}"


def _write_unique(target: Any, items: dict[tuple[str, str], dict[str, Any]]) -> int:
    """Write items already collapsed by key, and report how many rows landed.

    BatchWriteItem rejects the entire request if two items share a key, so the
    caller de-duplicates first rather than relying on boto3's
    ``overwrite_by_pkeys`` -- that only looks inside each 25-item flush buffer,
    so a collision spanning a flush would still fail the run.
    """
    with target.batch_writer() as batch:
        for item in items.values():
            batch.put_item(Item=item)
    return len(items)


def put_facts(facts: list[Fact], *, table_resource: Any = None) -> int:
    items: dict[tuple[str, str], dict[str, Any]] = {}
    for fact in facts:
        pk, sk = fact_keys(fact)
        item = _to_dynamo(fact.model_dump(exclude_none=True))
        item.update({"pk": pk, "sk": sk, "entity": "fact", "created_at": _now()})
        items[(pk, sk)] = item
    return _write_unique(table_resource or table(), items)


def put_flags(flags: list[Flag], *, table_resource: Any = None) -> int:
    items: dict[tuple[str, str], dict[str, Any]] = {}
    for flag in flags:
        pk, sk = flag_keys(flag)
        item = _to_dynamo(flag.model_dump(exclude_none=True))
        item.update({"pk": pk, "sk": sk, "entity": "flag", "created_at": _now()})
        items[(pk, sk)] = item
    return _write_unique(table_resource or table(), items)


def get_facts(
    product: str, attribute: str | None = None, *, table_resource: Any = None
) -> list[Fact]:
    target = table_resource or table()
    prefix = f"FACT#{attribute}#" if attribute else "FACT#"
    response = target.query(
        KeyConditionExpression=Key("pk").eq(f"PRODUCT#{product}") & Key("sk").begins_with(prefix)
    )
    return [_fact_from_item(item) for item in response.get("Items", [])]


def get_all_facts(*, table_resource: Any = None) -> list[Fact]:
    facts: list[Fact] = []
    for product in PRODUCTS:
        facts.extend(get_facts(product, table_resource=table_resource))
    return facts


def get_flags(product: str | None = None, *, table_resource: Any = None) -> list[Flag]:
    target = table_resource or table()
    condition = Key("pk").eq("FLAGS")
    if product:
        condition = condition & Key("sk").begins_with(f"{product}#")
    response = target.query(KeyConditionExpression=condition)
    return [_flag_from_item(item) for item in response.get("Items", [])]


def _fact_from_item(item: dict[str, Any]) -> Fact:
    data = {k: _from_dynamo(v) for k, v in item.items() if k not in {"pk", "sk", "entity"}}
    data.pop("created_at", None)
    return Fact.model_validate(data)


def _flag_from_item(item: dict[str, Any]) -> Flag:
    data = {k: _from_dynamo(v) for k, v in item.items() if k not in {"pk", "sk", "entity"}}
    data.pop("created_at", None)
    data["sources"] = [FlagSource.model_validate(s) for s in data.get("sources", [])]
    return Flag.model_validate(data)


def clear_intelligence(*, table_resource: Any = None) -> int:
    """Delete all fact and flag rows so a re-ingest is idempotent. Runs are kept."""
    target = table_resource or table()
    keys: list[tuple[str, str]] = []

    for product in PRODUCTS:
        response = target.query(KeyConditionExpression=Key("pk").eq(f"PRODUCT#{product}"))
        keys.extend((item["pk"], item["sk"]) for item in response.get("Items", []))

    response = target.query(KeyConditionExpression=Key("pk").eq("FLAGS"))
    keys.extend((item["pk"], item["sk"]) for item in response.get("Items", []))

    with target.batch_writer() as batch:
        for pk, sk in keys:
            batch.delete_item(Key={"pk": pk, "sk": sk})
    return len(keys)


def create_run(run_id: str, *, table_resource: Any = None) -> IngestRun:
    run = IngestRun(run_id=run_id, status=RunStatus.queued, started_at=_now())
    _put_run(run, table_resource=table_resource)

    # Each run owns its partition, so runs cannot be ordered without scanning
    # the table. This pointer puts them all in one partition keyed by start
    # time -- ISO-8601 sorts lexicographically -- so "the latest run" is a
    # one-item query.
    target = table_resource or table()
    target.put_item(
        Item={
            "pk": "RUNS",
            "sk": f"{run.started_at}#{run_id}",
            "entity": "run_index",
            "run_id": run_id,
        }
    )
    return run


def get_latest_run(*, table_resource: Any = None) -> IngestRun | None:
    """The most recent run, or None if the corpus has never been ingested."""
    target = table_resource or table()
    response = target.query(
        KeyConditionExpression=Key("pk").eq("RUNS"),
        ScanIndexForward=False,
        Limit=1,
    )
    items = response.get("Items", [])
    if items:
        # Read the run itself rather than trusting the pointer, so the status
        # reflects a run still in progress.
        return get_run(items[0]["run_id"], table_resource=target)

    return _latest_run_without_pointer(target)


def _latest_run_without_pointer(target: Any) -> IngestRun | None:
    """Fallback for runs recorded before pointers existed.

    Without this the UI would show no summary until the next ingest, which
    looks like a broken feature. Every new run writes a pointer, so this stops
    being reachable once the older runs age out and can then be deleted.
    """
    response = target.scan(
        FilterExpression=Attr("entity").eq("ingest_run"),
        ProjectionExpression="run_id, started_at",
    )
    runs = [item for item in response.get("Items", []) if item.get("started_at")]
    if not runs:
        return None
    newest = max(runs, key=lambda item: str(item["started_at"]))
    return get_run(str(newest["run_id"]), table_resource=target)


def update_run(
    run_id: str,
    *,
    status: RunStatus | None = None,
    step: str | None = None,
    error: str | None = None,
    stats: RunStats | None = None,
    table_resource: Any = None,
) -> IngestRun:
    run = get_run(run_id, table_resource=table_resource) or IngestRun(run_id=run_id)
    if status is not None:
        run.status = status
        if status in {RunStatus.succeeded, RunStatus.failed}:
            run.finished_at = _now()
    if step is not None:
        run.step = step
    if error is not None:
        run.error = error
    if stats is not None:
        run.stats = stats
    _put_run(run, table_resource=table_resource)
    return run


def get_run(run_id: str, *, table_resource: Any = None) -> IngestRun | None:
    target = table_resource or table()
    response = target.get_item(Key={"pk": f"RUN#{run_id}", "sk": "META"})
    item = response.get("Item")
    if not item:
        return None
    data = {k: _from_dynamo(v) for k, v in item.items() if k not in {"pk", "sk", "entity"}}
    return IngestRun.model_validate(data)


#: Stored snippets are bounded: a rejected snippet is model output, so its
#: length is not something the corpus constrains.
MAX_REJECTION_SNIPPET = 500


def put_rejections(run_id: str, rejections: list[Rejection], *, table_resource: Any = None) -> int:
    """Persist the rows the verbatim gate discarded, under the run that made them."""
    items: dict[tuple[str, str], dict[str, Any]] = {}
    for index, rejection in enumerate(rejections):
        pk, sk = f"RUN#{run_id}", f"REJECT#{index:03d}"
        trimmed = rejection.model_copy(
            update={"snippet": rejection.snippet[:MAX_REJECTION_SNIPPET]}
        )
        item = _to_dynamo(trimmed.model_dump(exclude_none=True))
        item.update({"pk": pk, "sk": sk, "entity": "rejection", "created_at": _now()})
        items[(pk, sk)] = item
    return _write_unique(table_resource or table(), items)


def get_rejections(run_id: str, *, table_resource: Any = None) -> list[Rejection]:
    target = table_resource or table()
    response = target.query(
        KeyConditionExpression=Key("pk").eq(f"RUN#{run_id}") & Key("sk").begins_with("REJECT#")
    )
    return [
        Rejection.model_validate(
            {
                k: _from_dynamo(v)
                for k, v in item.items()
                if k not in {"pk", "sk", "entity", "created_at"}
            }
        )
        for item in response.get("Items", [])
    ]


def _put_run(run: IngestRun, *, table_resource: Any = None) -> None:
    target = table_resource or table()
    item = _to_dynamo(run.model_dump(exclude_none=True))
    item.update({"pk": f"RUN#{run.run_id}", "sk": "META", "entity": "ingest_run"})
    target.put_item(Item=item)
