"""Ingest control plane.

The pipeline runs for longer than API Gateway will wait, so the request only
registers a run and returns its id. In Lambda the work continues in an
asynchronous self-invocation; locally it runs as a background task.
"""

import json
import logging
import os
from typing import Any
from uuid import uuid4

import boto3
from fastapi import APIRouter, BackgroundTasks, HTTPException
from kai_core import config as core_config
from kai_core import store
from kai_core.models import IngestRun, Rejection

from kai_backend import config
from kai_backend.ingest.worker import run_ingest

log = logging.getLogger(__name__)
router = APIRouter(tags=["ingest"])

_lambda: Any = None


def lambda_client() -> Any:
    global _lambda
    if _lambda is None:
        _lambda = boto3.client("lambda", region_name=core_config.AWS_REGION)
    return _lambda


class IngestAccepted(dict):
    pass


@router.post("/ingest", status_code=202)
def start_ingest(background: BackgroundTasks) -> dict[str, str]:
    """Kick off a full re-ingest. Returns immediately with a run id to poll."""
    run_id = uuid4().hex
    store.create_run(run_id)

    if config.IS_LAMBDA:
        lambda_client().invoke(
            FunctionName=os.environ["AWS_LAMBDA_FUNCTION_NAME"],
            InvocationType="Event",
            Payload=json.dumps({"kai_action": config.INGEST_ACTION, "run_id": run_id}),
        )
    else:
        background.add_task(run_ingest, run_id)

    return {"run_id": run_id, "status": "queued", "poll": f"/ingest/{run_id}"}


class IngestRunDetail(IngestRun):
    """A run plus the evidence it threw away.

    Composed on read rather than stored on the run item, so the persisted shape
    stays a single small record while the caller still gets one round trip.
    """

    rejections: list[Rejection] = []


@router.get("/ingest", response_model=IngestRunDetail | None)
def get_latest_ingest_run() -> IngestRunDetail | None:
    """The most recent run, so the UI can show its summary after a reload.

    Returns null rather than 404 when nothing has been ingested: an empty table
    is a normal state, not an error.
    """
    run = store.get_latest_run()
    if run is None:
        return None
    return IngestRunDetail(**run.model_dump(), rejections=store.get_rejections(run.run_id))


@router.get("/ingest/{run_id}", response_model=IngestRunDetail)
def get_ingest_run(run_id: str) -> IngestRunDetail:
    run = store.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"no ingest run with id {run_id}")
    return IngestRunDetail(**run.model_dump(), rejections=store.get_rejections(run_id))
