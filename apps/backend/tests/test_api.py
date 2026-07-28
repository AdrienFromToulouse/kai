import pytest
from fakes import FakeTable
from fastapi.testclient import TestClient
from kai_backend.app import app
from kai_backend.routers import ingest as ingest_router
from kai_core import store
from kai_core.models import Basis, Fact, Flag, FlagSource, FlagType, Rejection


@pytest.fixture
def table(monkeypatch) -> FakeTable:
    fake = FakeTable()
    monkeypatch.setattr(store, "table", lambda: fake)
    return fake


@pytest.fixture
def client(table: FakeTable) -> TestClient:
    return TestClient(app)


def seed_fact(table: FakeTable, **overrides) -> None:
    data = {
        "product": "wellwoman-original",
        "attribute": "pack_size",
        "value": "30",
        "unit": "capsules",
        "basis": Basis.per_pack,
        "source_file": "03_vitabiotics_wellwoman_original_official.md",
        "snippet": "Pack size: 30 capsules",
        "line_range": "5-5",
        "confidence": 0.9,
    }
    store.put_facts([Fact(**{**data, **overrides})], table_resource=table)


def test_health_reports_environment(client: TestClient):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_products_returns_every_product_with_its_facts(client: TestClient, table: FakeTable):
    seed_fact(table)

    body = client.get("/products").json()

    assert body["count"] == 1
    assert {entry["product"] for entry in body["products"]} == {
        "ritual-essential-for-women",
        "wellwoman-original",
        "moleqlar-vitamin-b-komplex",
    }
    wellwoman = next(e for e in body["products"] if e["product"] == "wellwoman-original")
    assert wellwoman["facts"][0]["snippet"] == "Pack size: 30 capsules"


def test_single_product_can_be_filtered_by_attribute(client: TestClient, table: FakeTable):
    seed_fact(table)
    seed_fact(table, attribute="suitable_for_vegans", value="NO (contains gelatin)")

    body = client.get("/products/wellwoman-original?attribute=suitable_for_vegans").json()

    assert [fact["value"] for fact in body["facts"]] == ["NO (contains gelatin)"]


def test_unknown_product_is_a_404_naming_the_known_products(client: TestClient):
    response = client.get("/products/not-a-product")

    assert response.status_code == 404
    assert "wellwoman-original" in response.json()["detail"]


def test_flags_report_counts_by_type(client: TestClient, table: FakeTable):
    store.put_flags(
        [
            Flag(
                flag_type=FlagType.conflict,
                product="moleqlar-vitamin-b-komplex",
                attribute="vitamin_b12",
                summary="25 µg vs 500 µg",
                sources=[
                    FlagSource(
                        source_file="05_moleqlar_vitamin_b_komplex_datasheet_PDF_extract.txt",
                        value="25",
                        unit="ug",
                        snippet="25 ug",
                        line_range="10-10",
                    )
                ],
            ),
            Flag(
                flag_type=FlagType.missing,
                product="ritual-essential-for-women",
                attribute="price",
                summary="No EU/UK price in any source",
            ),
        ],
        table_resource=table,
    )

    body = client.get("/flags").json()

    assert body["count"] == 2
    assert body["by_type"]["conflict"] == 1
    assert body["by_type"]["missing"] == 1
    assert body["flags"][0]["sources"][0]["line_range"] == "10-10"


def test_flags_can_be_filtered_by_product(client: TestClient, table: FakeTable):
    store.put_flags(
        [
            Flag(
                flag_type=FlagType.conflict,
                product="wellwoman-original",
                attribute="suitable_for_vegans",
                summary="yes vs no",
            ),
            Flag(
                flag_type=FlagType.missing,
                product="ritual-essential-for-women",
                attribute="price",
                summary="gap",
            ),
        ],
        table_resource=table,
    )

    body = client.get("/flags?product=wellwoman-original").json()

    assert body["count"] == 1


def test_ingest_returns_202_with_a_pollable_run_id(
    client: TestClient, table: FakeTable, monkeypatch
):
    """The API must answer before the pipeline runs — API Gateway waits 29s."""
    started: list[str] = []
    monkeypatch.setattr(ingest_router, "run_ingest", started.append)

    response = client.post("/ingest")

    body = response.json()
    assert response.status_code == 202
    assert body["status"] == "queued"
    assert body["poll"] == f"/ingest/{body['run_id']}"
    assert started == [body["run_id"]], "pipeline runs in the background, not in the request"

    run = client.get(f"/ingest/{body['run_id']}").json()
    assert run["run_id"] == body["run_id"]
    assert run["status"] == "queued"


def test_polling_an_unknown_run_is_a_404(client: TestClient):
    assert client.get("/ingest/does-not-exist").status_code == 404


def test_latest_run_is_served_with_its_rejections(
    client: TestClient, table: FakeTable, monkeypatch
):
    """This is what the UI reads on load, so the summary survives a reload."""
    monkeypatch.setattr(ingest_router, "run_ingest", lambda _run_id: None)
    first = client.post("/ingest").json()["run_id"]
    latest = client.post("/ingest").json()["run_id"]
    store.put_rejections(
        latest,
        [
            Rejection(
                kind="fact",
                reason="snippet is not a verbatim substring of the source",
                source_file="07_supplement_comparison_review_UNDATED.txt",
                snippet="DHA 320 mg per serving",
            )
        ],
        table_resource=table,
    )

    body = client.get("/ingest").json()

    assert body["run_id"] == latest, "must be the newest run, not the first"
    assert body["run_id"] != first
    assert [r["snippet"] for r in body["rejections"]] == ["DHA 320 mg per serving"]


def test_latest_run_is_null_before_any_ingest(client: TestClient, table: FakeTable):
    response = client.get("/ingest")

    assert response.status_code == 200
    assert response.json() is None
