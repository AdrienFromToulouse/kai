from fakes import FakeTable
from kai_core import store
from kai_core.models import Basis, Fact, Flag, FlagSource, FlagType, RunStats, RunStatus


def make_fact(**overrides) -> Fact:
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
    return Fact(**{**data, **overrides})


def test_facts_round_trip_including_float_confidence():
    table = FakeTable()
    store.put_facts([make_fact()], table_resource=table)

    facts = store.get_facts("wellwoman-original", table_resource=table)

    assert len(facts) == 1
    assert facts[0].confidence == 0.9
    assert facts[0].snippet == "Pack size: 30 capsules"


def test_facts_can_be_filtered_by_attribute():
    table = FakeTable()
    store.put_facts(
        [make_fact(), make_fact(attribute="suitable_for_vegans", value="NO")],
        table_resource=table,
    )

    only_vegan = store.get_facts("wellwoman-original", "suitable_for_vegans", table_resource=table)

    assert [fact.value for fact in only_vegan] == ["NO"]


def test_flags_round_trip_with_their_sources():
    table = FakeTable()
    flag = Flag(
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
    )
    store.put_flags([flag], table_resource=table)

    stored = store.get_flags(table_resource=table)

    assert len(stored) == 1
    assert stored[0].flag_type == FlagType.conflict
    assert stored[0].sources[0].line_range == "10-10"


def test_flags_can_be_filtered_by_product():
    table = FakeTable()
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
                summary="no EU/UK price",
            ),
        ],
        table_resource=table,
    )

    assert len(store.get_flags("wellwoman-original", table_resource=table)) == 1
    assert len(store.get_flags(table_resource=table)) == 2


def test_clear_intelligence_removes_facts_and_flags_but_keeps_runs():
    table = FakeTable()
    store.create_run("run-1", table_resource=table)
    store.put_facts([make_fact()], table_resource=table)
    store.put_flags(
        [Flag(flag_type=FlagType.missing, attribute="price", summary="gap")],
        table_resource=table,
    )

    removed = store.clear_intelligence(table_resource=table)

    assert removed == 2
    assert store.get_all_facts(table_resource=table) == []
    assert store.get_flags(table_resource=table) == []
    assert store.get_run("run-1", table_resource=table) is not None


def test_run_lifecycle_tracks_status_step_and_stats():
    table = FakeTable()
    store.create_run("run-2", table_resource=table)

    store.update_run("run-2", status=RunStatus.running, step="embedding", table_resource=table)
    running = store.get_run("run-2", table_resource=table)
    assert (running.status, running.step) == (RunStatus.running, "embedding")
    assert running.finished_at is None

    store.update_run(
        "run-2",
        status=RunStatus.succeeded,
        stats=RunStats(documents=8, chunks=12, facts_extracted=30),
        table_resource=table,
    )
    done = store.get_run("run-2", table_resource=table)
    assert done.status == RunStatus.succeeded
    assert done.stats.documents == 8
    assert done.finished_at is not None


def test_missing_run_returns_none():
    assert store.get_run("nope", table_resource=FakeTable()) is None
