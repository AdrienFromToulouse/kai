from fakes import FakeTable
from kai_core import store
from kai_core.models import (
    Basis,
    Fact,
    Flag,
    FlagSource,
    FlagType,
    Rejection,
    RunStats,
    RunStatus,
)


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


def test_one_document_can_state_the_same_attribute_in_two_units():
    """Doc 01 gives vitamin D3 as "25 ug (1000 IU)" -- both must survive.

    Keyed on attribute and source alone these collided, which failed the whole
    BatchWriteItem and lost every fact in the run.
    """
    table = FakeTable()
    micrograms = make_fact(attribute="vitamin_d3", value="25", unit="ug")
    international_units = make_fact(attribute="vitamin_d3", value="1000", unit="IU")

    written = store.put_facts([micrograms, international_units], table_resource=table)

    stored = store.get_facts("wellwoman-original", "vitamin_d3", table_resource=table)
    assert written == 2
    assert sorted(fact.unit for fact in stored) == ["IU", "ug"]


def test_same_attribute_per_capsule_and_per_serving_are_separate_rows():
    table = FakeTable()
    per_capsule = make_fact(attribute="vitamin_b12", value="25", basis=Basis.per_capsule)
    per_serving = make_fact(attribute="vitamin_b12", value="50", basis=Basis.per_serving)

    written = store.put_facts([per_capsule, per_serving], table_resource=table)

    stored = store.get_facts("wellwoman-original", "vitamin_b12", table_resource=table)
    assert written == 2
    assert sorted(fact.value for fact in stored) == ["25", "50"]


def test_a_price_and_its_absence_marker_from_one_document_both_survive():
    """Doc 01 states both "$39.00 USD" and "EU / UK price: not published".

    They share attribute, basis and unit, so without line_range in the key the
    de-duplication silently dropped one -- and losing the absence marker is what
    stops the conflict detector from raising the "missing EU/UK price" flag.
    """
    table = FakeTable()
    us_price = make_fact(attribute="price", value="$39.00 USD", unit=None, line_range="24-24")
    no_eu_price = make_fact(attribute="price", value="not published", unit=None, line_range="25-25")

    written = store.put_facts([us_price, no_eu_price], table_resource=table)

    values = sorted(
        f.value for f in store.get_facts("wellwoman-original", "price", table_resource=table)
    )
    assert written == 2
    assert values == ["$39.00 USD", "not published"]


def test_identical_facts_collapse_instead_of_failing_the_batch():
    """A model can emit the same row twice; that must not cost the whole run."""
    table = FakeTable()

    written = store.put_facts([make_fact(), make_fact()], table_resource=table)

    assert written == 1
    assert len(store.get_facts("wellwoman-original", table_resource=table)) == 1


def test_identical_flags_collapse_instead_of_failing_the_batch():
    table = FakeTable()
    flag = Flag(
        flag_type=FlagType.conflict,
        product="wellwoman-original",
        attribute="suitable_for_vegans",
        summary="yes vs no",
    )

    written = store.put_flags([flag, flag], table_resource=table)

    assert written == 1
    assert len(store.get_flags(table_resource=table)) == 1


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


def test_rejections_round_trip_and_stay_scoped_to_their_run():
    """The discarded snippet is the point: a count alone cannot be audited."""
    table = FakeTable()
    store.create_run("run-a", table_resource=table)
    store.create_run("run-b", table_resource=table)

    written = store.put_rejections(
        "run-a",
        [
            Rejection(
                kind="fact",
                reason="snippet is not a verbatim substring of the source",
                source_file="07_supplement_comparison_review_UNDATED.txt",
                snippet="DHA 320 mg per serving",
                product="ritual-essential-for-women",
                attribute="omega_3_dha",
                value="320",
            ),
            Rejection(
                kind="claim",
                reason="claim snippet not verbatim",
                source_file="01_ritual_essential_for_women_official.md",
                snippet="supports immunity",
                claim_text="supports immunity",
            ),
        ],
        table_resource=table,
    )

    stored = store.get_rejections("run-a", table_resource=table)

    assert written == 2
    assert [r.kind for r in stored] == ["fact", "claim"]
    assert stored[0].snippet == "DHA 320 mg per serving"
    assert stored[0].attribute == "omega_3_dha"
    assert store.get_rejections("run-b", table_resource=table) == []
    # Rejections live in the run's partition but must not be mistaken for it.
    assert store.get_run("run-a", table_resource=table).run_id == "run-a"


def test_a_long_rejected_snippet_is_truncated():
    table = FakeTable()

    store.put_rejections(
        "run-c",
        [Rejection(kind="fact", reason="not verbatim", source_file="x.md", snippet="z" * 2000)],
        table_resource=table,
    )

    stored = store.get_rejections("run-c", table_resource=table)
    assert len(stored[0].snippet) == store.MAX_REJECTION_SNIPPET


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


def test_latest_run_is_the_newest_of_several():
    """The UI reads this after a reload, so it must be the newest, not the first."""
    table = FakeTable()
    for run_id in ("run-old", "run-middle", "run-new"):
        store.create_run(run_id, table_resource=table)

    latest = store.get_latest_run(table_resource=table)

    assert latest is not None
    assert latest.run_id == "run-new"


def test_latest_run_reflects_live_status_not_the_pointer():
    table = FakeTable()
    store.create_run("run-1", table_resource=table)
    store.update_run("run-1", status=RunStatus.running, step="embedding", table_resource=table)

    latest = store.get_latest_run(table_resource=table)

    assert (latest.status, latest.step) == (RunStatus.running, "embedding")


def test_latest_run_is_none_before_any_ingest():
    assert store.get_latest_run(table_resource=FakeTable()) is None


def test_latest_run_still_found_for_a_run_written_without_a_pointer():
    """Runs recorded before the pointer existed must not vanish from the UI."""
    table = FakeTable()
    store.create_run("run-legacy", table_resource=table)
    # Drop the pointer, leaving only the run row as the older records have.
    pointer = next(key for key in table.items if key[0] == "RUNS")
    del table.items[pointer]

    latest = store.get_latest_run(table_resource=table)

    assert latest is not None
    assert latest.run_id == "run-legacy"


def test_missing_run_returns_none():
    assert store.get_run("nope", table_resource=FakeTable()) is None
