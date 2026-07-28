"""The single Lambda serves two event shapes; the router must not confuse them."""

from typing import Any

from kai_backend import handler


def api_gateway_event(path: str = "/health") -> dict[str, Any]:
    return {
        "version": "1.0",
        "resource": path,
        "path": path,
        "httpMethod": "GET",
        "headers": {"host": "example.execute-api.eu-west-1.amazonaws.com"},
        "multiValueHeaders": {},
        "queryStringParameters": None,
        "multiValueQueryStringParameters": None,
        "requestContext": {
            "accountId": "123456789012",
            "apiId": "abc123",
            "domainName": "example.execute-api.eu-west-1.amazonaws.com",
            "httpMethod": "GET",
            "path": path,
            "protocol": "HTTP/1.1",
            "requestId": "test",
            "resourcePath": path,
            "stage": "prod",
            "identity": {"sourceIp": "127.0.0.1"},
        },
        "body": None,
        "isBase64Encoded": False,
    }


def test_ingest_self_invocation_runs_the_worker_and_skips_the_http_stack(monkeypatch):
    ran: list[str] = []
    monkeypatch.setattr(
        "kai_backend.ingest.worker.run_ingest", lambda run_id, **_: ran.append(run_id)
    )

    result = handler.lambda_handler({"kai_action": "ingest", "run_id": "abc"}, None)

    assert result == {"ok": True, "run_id": "abc"}
    assert ran == ["abc"]


def test_http_events_are_served_through_mangum():
    response = handler.lambda_handler(api_gateway_event("/health"), None)

    assert response["statusCode"] == 200
    assert '"status":"ok"' in response["body"].replace(" ", "")


def test_worker_path_does_not_reinvoke_itself(monkeypatch):
    """A recursive self-invoke would loop the account's Lambda concurrency."""
    invoked: list[Any] = []
    monkeypatch.setattr("kai_backend.ingest.worker.run_ingest", lambda run_id, **_: None)
    monkeypatch.setattr(
        "kai_backend.routers.ingest.lambda_client", lambda: invoked.append("called")
    )

    handler.lambda_handler({"kai_action": "ingest", "run_id": "abc"}, None)

    assert invoked == []
