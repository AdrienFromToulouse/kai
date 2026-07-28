"""End-to-end ingest over the real corpus, with every AWS call faked."""

import pytest
from fakes import FakeS3, FakeS3Vectors, FakeTable, RepeatingBedrock, tool_response
from kai_backend.ingest import worker
from kai_core import normalize, store
from kai_core.corpus import meta_for
from kai_core.models import FlagType, RunStatus


@pytest.fixture
def table() -> FakeTable:
    return FakeTable()


def bedrock_returning(facts: list[dict], claims: list[dict] | None = None) -> RepeatingBedrock:
    """Every document extraction returns the same rows, so tests stay declarative."""
    return RepeatingBedrock(
        tool_response("record_extraction", {"facts": facts, "claims": claims or []})
    )


def run(table: FakeTable, fake_s3: FakeS3, bedrock: RepeatingBedrock) -> FakeS3Vectors:
    vectors_client = FakeS3Vectors()
    store.create_run("run-1", table_resource=table)
    worker.run_ingest(
        "run-1", s3=fake_s3, bedrock=bedrock, vectors_client=vectors_client, table=table
    )
    return vectors_client


def test_full_pipeline_builds_the_knowledge_base_and_succeeds(table, fake_s3):
    bedrock = bedrock_returning([])

    vectors_client = run(table, fake_s3, bedrock)

    run_row = store.get_run("run-1", table_resource=table)
    assert run_row.status == RunStatus.succeeded
    assert run_row.stats.documents == 8
    assert run_row.stats.chunks > 0
    assert run_row.stats.vectors == run_row.stats.chunks
    assert len(vectors_client.indexes) == 1


def test_a_rejected_row_is_kept_with_the_snippet_that_failed_the_gate(table, fake_s3):
    """The count and the evidence must agree, or the number cannot be audited."""
    bedrock = bedrock_returning(
        [
            {
                "product": "wellwoman-original",
                "attribute": "pack_size",
                "value": "30",
                "unit": "capsules",
                "basis": "per_pack",
                "snippet": "no document anywhere contains this sentence",
                "confidence": 0.9,
            }
        ]
    )

    run(table, fake_s3, bedrock)

    stats = store.get_run("run-1", table_resource=table).stats
    rejections = store.get_rejections("run-1", table_resource=table)

    assert len(rejections) == stats.facts_rejected + stats.claims_rejected
    assert rejections[0].kind == "fact"
    assert rejections[0].snippet == "no document anywhere contains this sentence"
    assert rejections[0].attribute == "pack_size"
    assert rejections[0].source_file.endswith((".md", ".txt", ".html"))


def test_a_discarded_claim_is_not_reported_as_a_lost_fact(table, fake_s3):
    """The two counters answer different questions.

    A rejected claim costs a compliance check; a rejected fact costs a table
    row. Summing both into facts_rejected made ten thrown-away claims look like
    ten facts the pipeline had failed to extract.
    """
    bedrock = bedrock_returning(
        [],
        claims=[
            {
                "product": "wellwoman-original",
                "claim_text": "invented",
                "snippet": "no document contains this sentence",
            }
        ],
    )

    run(table, fake_s3, bedrock)

    stats = store.get_run("run-1", table_resource=table).stats
    assert stats.facts_rejected == 0
    assert stats.claims_rejected > 0


def test_a_document_that_yields_no_facts_is_named_on_the_run(table, fake_s3):
    """A count of dropped rows cannot say a whole source was lost.

    Doc 07 is hard-wrapped, so the verbatim gate rejected every sentence the
    model quoted from it and the document contributed nothing -- indistinguishable
    from a document that had nothing to say, which is why nobody noticed.
    """
    bedrock = bedrock_returning(
        [
            {
                "product": "wellwoman-original",
                "attribute": "pack_size",
                "value": "30",
                "basis": "per_pack",
                # Only the H&B listing says this, so every other document ends
                # the run with no facts to its name.
                "snippet": "Pack size: 30 Capsules",
                "confidence": 0.9,
            }
        ]
    )

    run(table, fake_s3, bedrock)

    stats = store.get_run("run-1", table_resource=table).stats
    assert stats.facts_extracted == 1
    # Seven documents, minus the claims register, which is never mined for facts.
    assert len(stats.documents_without_facts) == 6
    assert "07_supplement_comparison_review_UNDATED.txt" in stats.documents_without_facts
    assert "04_wellwoman_holland_and_barrett_listing.html" not in stats.documents_without_facts


def test_every_stored_vector_carries_a_verbatim_snippet(table, fake_s3, corpus_objects):
    """Verbatim against the document's source text: raw bytes, HTML flattened.

    HTML is the one format quoted against its de-marked-up form -- the raw file
    says ``&pound;7.99`` where every reader sees ``£7.99`` (ADR-001 §Ingestion
    pipeline). Everything else, OCR especially, is still byte-exact.
    """
    vectors_client = run(table, fake_s3, bedrock_returning([]))

    for key, vector in vectors_client.vectors.items():
        source_file = key.split("#")[0]
        expected = normalize.source_text(
            corpus_objects[source_file], meta_for(source_file).doc_format
        )
        assert vector["metadata"]["snippet"] in expected


def test_the_scanned_datasheet_is_still_quoted_byte_for_byte(table, fake_s3, corpus_objects):
    """The HTML carve-out must not leak to OCR text.

    ``repair_ocr`` rewrites "ug" to "µg"; citing that would claim the datasheet
    printed a unit it never printed, which is the fidelity acceptance criterion
    #3 turns on.
    """
    datasheet = "05_moleqlar_vitamin_b_komplex_datasheet_PDF_extract.txt"
    vectors_client = run(table, fake_s3, bedrock_returning([]))

    snippets = [
        vector["metadata"]["snippet"]
        for key, vector in vectors_client.vectors.items()
        if key.startswith("05_")
    ]

    assert snippets
    for snippet in snippets:
        assert snippet in corpus_objects[datasheet]
    assert any("ug" in snippet and "µg" not in snippet for snippet in snippets)


def test_the_claims_register_is_embedded_but_never_mined_for_facts(table, fake_s3):
    bedrock = bedrock_returning([])

    vectors_client = run(table, fake_s3, bedrock)

    register_vectors = [
        key for key in vectors_client.vectors if key.startswith("08_eu_uk_health_claims")
    ]
    assert register_vectors, "the register must be retrievable"
    extracted_documents = {
        call["messages"][0]["content"][0]["text"].splitlines()[0] for call in bedrock.converse_calls
    }
    assert not any("08_eu_uk_health_claims" in doc for doc in extracted_documents)


def test_seeded_b12_conflict_reaches_the_flags_table(table, fake_s3):
    """25 µg in the datasheet against 500 µg on Amazon.de must surface as a conflict."""
    bedrock = RepeatingBedrock(tool_response("record_extraction", {"facts": [], "claims": []}))

    def extraction_for(source_file: str) -> dict:
        if source_file.startswith("05_moleqlar"):
            return {
                "facts": [
                    {
                        "product": "moleqlar-vitamin-b-komplex",
                        "attribute": "vitamin_b12",
                        "value": "25",
                        "unit": "ug",
                        "basis": "per_capsule",
                        "snippet": "Vitam1n B12 (Methylcobalam1n)",
                        "confidence": 0.9,
                    }
                ],
                "claims": [],
            }
        if source_file.startswith("06_moleqlar"):
            return {
                "facts": [
                    {
                        "product": "moleqlar-vitamin-b-komplex",
                        "attribute": "vitamin_b12",
                        "value": "500",
                        "unit": "µg",
                        "basis": "per_capsule",
                        "snippet": "- Vitamin B12: 500 µg pro Kapsel (methylcobalamin)",
                        "confidence": 0.9,
                    }
                ],
                "claims": [],
            }
        return {"facts": [], "claims": []}

    def converse(**kwargs):
        bedrock.converse_calls.append(kwargs)
        header = kwargs["messages"][0]["content"][0]["text"].splitlines()[0]
        source_file = header.removeprefix("Document: ").strip()
        return tool_response("record_extraction", extraction_for(source_file))

    bedrock.converse = converse  # type: ignore[method-assign]
    run(table, fake_s3, bedrock)

    flags = store.get_flags(table_resource=table)
    conflicts = [flag for flag in flags if flag.flag_type == FlagType.conflict]
    assert len(conflicts) == 1
    assert conflicts[0].attribute == "vitamin_b12"
    assert {source.source_file for source in conflicts[0].sources} == {
        "05_moleqlar_vitamin_b_komplex_datasheet_PDF_extract.txt",
        "06_moleqlar_amazon_de_listing.txt",
    }

    facts = store.get_facts("moleqlar-vitamin-b-komplex", table_resource=table)
    assert all(fact.flag == FlagType.conflict for fact in facts)
    assert all(fact.run_id == "run-1" for fact in facts)


def test_non_compliant_claim_is_flagged_against_the_register(table, fake_s3):
    claim_snippet = '"Clinically-backed daily multivitamin that BOOSTS YOUR IMMUNE SYSTEM and'
    bedrock = RepeatingBedrock(tool_response("record_extraction", {"facts": [], "claims": []}))

    def converse(**kwargs):
        bedrock.converse_calls.append(kwargs)
        header = kwargs["messages"][0]["content"][0]["text"].splitlines()[0]
        if header.startswith("Document: 02_ritual_amazon"):
            return tool_response(
                "record_extraction",
                {
                    "facts": [],
                    "claims": [
                        {
                            "product": "ritual-essential-for-women",
                            "claim_text": "BOOSTS YOUR IMMUNE SYSTEM",
                            "snippet": claim_snippet,
                        }
                    ],
                },
            )
        return tool_response("record_extraction", {"facts": [], "claims": []})

    bedrock.converse = converse  # type: ignore[method-assign]
    run(table, fake_s3, bedrock)

    flags = store.get_flags(table_resource=table)
    non_compliant = [flag for flag in flags if flag.flag_type == FlagType.non_compliant_claim]
    assert len(non_compliant) == 1
    assert non_compliant[0].register_citation == "Boosts your immune system"
    assert non_compliant[0].sources[0].line_range == "5-5"


def test_re_ingesting_replaces_rather_than_duplicates(table, fake_s3):
    facts = [
        {
            "product": "wellwoman-original",
            "attribute": "pack_size",
            "value": "30",
            "unit": "capsules",
            "basis": "per_pack",
            "snippet": "Format: 30 capsules · 1 capsule per day (30-day supply)",
            "confidence": 0.9,
        }
    ]

    def converse(**kwargs):
        header = kwargs["messages"][0]["content"][0]["text"].splitlines()[0]
        rows = facts if header.startswith("Document: 03_vitabiotics") else []
        return tool_response("record_extraction", {"facts": rows, "claims": []})

    bedrock = RepeatingBedrock(tool_response("record_extraction", {"facts": [], "claims": []}))
    bedrock.converse = converse  # type: ignore[method-assign]

    run(table, fake_s3, bedrock)
    first = store.get_all_facts(table_resource=table)
    run(table, fake_s3, bedrock)
    second = store.get_all_facts(table_resource=table)

    assert len(first) == len(second) == 1


def test_an_empty_bucket_fails_the_run_with_a_useful_message(table):
    store.create_run("run-1", table_resource=table)

    with pytest.raises(RuntimeError, match="seed script"):
        worker.run_ingest(
            "run-1",
            s3=FakeS3({}),
            bedrock=bedrock_returning([]),
            vectors_client=FakeS3Vectors(),
            table=table,
        )

    assert store.get_run("run-1", table_resource=table).status == RunStatus.failed


def test_a_failure_mid_pipeline_is_recorded_on_the_run(table, fake_s3):
    class Exploding(RepeatingBedrock):
        def invoke_model(self, **kwargs):
            raise RuntimeError("bedrock throttled")

    store.create_run("run-1", table_resource=table)

    with pytest.raises(RuntimeError, match="throttled"):
        worker.run_ingest(
            "run-1",
            s3=fake_s3,
            bedrock=Exploding(tool_response("record_extraction", {"facts": [], "claims": []})),
            vectors_client=FakeS3Vectors(),
            table=table,
        )

    run_row = store.get_run("run-1", table_resource=table)
    assert run_row.status == RunStatus.failed
    assert "throttled" in run_row.error
