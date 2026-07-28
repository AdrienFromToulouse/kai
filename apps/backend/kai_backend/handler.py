"""Lambda entrypoint.

One function serves two shapes of event: HTTP requests proxied from API Gateway,
and the asynchronous self-invocation that carries the ingest work. The ingest
payload is checked first because it is not an API Gateway event and Mangum would
not know what to do with it.
"""

from typing import Any

from mangum import Mangum

from kai_backend import config
from kai_backend.app import app

_asgi: Mangum | None = None


def _adapter() -> Mangum:
    """Build the ASGI adapter on first use.

    Mangum claims an asyncio event loop when it is constructed, so building it
    lazily keeps that out of module import and leaves the loop owned by whoever
    is actually running the request.
    """
    global _asgi
    if _asgi is None:
        _asgi = Mangum(app, lifespan="off")
    return _asgi


def lambda_handler(event: dict[str, Any], context: Any) -> Any:
    if isinstance(event, dict) and event.get("kai_action") == config.INGEST_ACTION:
        from kai_backend.ingest.worker import run_ingest

        run_id = event["run_id"]
        run_ingest(run_id)
        return {"ok": True, "run_id": run_id}

    return _adapter()(event, context)
