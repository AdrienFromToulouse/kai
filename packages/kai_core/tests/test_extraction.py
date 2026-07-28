from fakes import FakeBedrock, load_doc, tool_response
from kai_core import conflicts, extraction, normalize
from kai_core.models import DocFormat

DATASHEET = "05_moleqlar_vitamin_b_komplex_datasheet_PDF_extract.txt"
OFFICIAL = "03_vitabiotics_wellwoman_original_official.md"
LISTING = "04_wellwoman_holland_and_barrett_listing.html"
REVIEW = "07_supplement_comparison_review_UNDATED.txt"


def test_verbatim_snippet_is_accepted_and_its_line_range_computed():
    raw = load_doc(DATASHEET)
    client = FakeBedrock(
        [
            tool_response(
                extraction.TOOL_NAME,
                {
                    "facts": [
                        {
                            "product": "moleqlar-vitamin-b-komplex",
                            "attribute": "vitamin_b12",
                            "value": "25",
                            "unit": "ug",
                            "basis": "per_capsule",
                            "snippet": "Vitam1n B12 (Methylcobalam1n)",
                            "confidence": 0.95,
                        }
                    ],
                    "claims": [],
                },
            )
        ]
    )

    facts, claims, rejected = extraction.extract_document(DATASHEET, raw, client=client)

    assert rejected == []
    assert len(facts) == 1
    assert facts[0].line_range == "10-10"
    assert facts[0].snippet == "Vitam1n B12 (Methylcobalam1n)"
    assert facts[0].doc_type == "datasheet"
    assert claims == []


def test_html_is_quoted_as_a_reader_sees_it_and_still_cites_the_file_line():
    """The listing's raw bytes say ``&pound;7.99``; a reader sees ``£7.99``.

    Comparing the natural quotation against the markup rejected it as fabricated,
    so the Wellwoman price never reached the table and its conflict with the
    official £8.95 went unflagged. HTML is therefore extracted from its
    de-marked-up text, with the line range mapped back to the original file.
    """
    raw = load_doc(LISTING)
    source = normalize.source_text(raw, DocFormat.html)
    client = FakeBedrock(
        [
            tool_response(
                extraction.TOOL_NAME,
                {
                    "facts": [
                        {
                            "product": "wellwoman-original",
                            "attribute": "price",
                            "value": "7.99",
                            "unit": "GBP",
                            "basis": "unspecified",
                            "snippet": "£7.99",
                            "confidence": 0.9,
                        }
                    ],
                    "claims": [],
                },
            )
        ]
    )

    facts, _, rejected = extraction.extract_document(
        LISTING,
        source,
        client=client,
        line_map=normalize.source_line_map(raw, DocFormat.html),
    )

    assert rejected == []
    assert facts[0].snippet == "£7.99"
    # Raw line 5 is `<div class="price">&pound;7.99</div>`.
    assert facts[0].line_range == "5-5"
    assert "&pound;7.99" in raw.splitlines()[4]


def test_snippet_that_cleans_up_the_source_is_rejected_as_fabricated():
    """The model must quote OCR damage as-is; a tidied quote is not evidence."""
    client = FakeBedrock(
        [
            tool_response(
                extraction.TOOL_NAME,
                {
                    "facts": [
                        {
                            "product": "moleqlar-vitamin-b-komplex",
                            "attribute": "vitamin_b12",
                            "value": "25",
                            "unit": "µg",
                            "basis": "per_capsule",
                            "snippet": "Vitamin B12 (Methylcobalamin) 25 µg",
                            "confidence": 0.99,
                        }
                    ],
                    "claims": [],
                },
            )
        ]
    )

    facts, _, rejected = extraction.extract_document(DATASHEET, load_doc(DATASHEET), client=client)

    assert facts == []
    assert len(rejected) == 1
    assert "verbatim" in rejected[0].reason


def test_a_wrapped_sentence_is_quotable_and_stores_the_source_text():
    """Doc 07 wraps at ~72 characters, so every sentence in it spans two lines.

    The model quoted this one as a sentence -- the only sensible reading -- and
    the contiguous-substring gate called it fabricated. That cost the document
    all of its facts, this one being the ``NO`` that makes Wellwoman's vegan
    suitability a conflict rather than an uncontested "Yes".
    """
    raw = load_doc(REVIEW)
    client = FakeBedrock(
        [
            tool_response(
                extraction.TOOL_NAME,
                {
                    "facts": [
                        {
                            "product": "wellwoman-original",
                            "attribute": "suitable_for_vegans",
                            "value": "NO",
                            "basis": "unspecified",
                            "snippet": (
                                "the capsule is gelatin, so it is NOT suitable for vegans "
                                "or vegetarians"
                            ),
                            "confidence": 0.7,
                        }
                    ],
                    "claims": [],
                },
            )
        ]
    )

    facts, _, rejected = extraction.extract_document(REVIEW, raw, client=client)

    assert rejected == []
    assert facts[0].line_range == "10-11"
    # What is stored is the document's text, wrap intact -- not the model's
    # rewrap of it, so the citation is verbatim by construction.
    assert facts[0].snippet in raw
    assert "NOT\n  suitable" in facts[0].snippet


def test_the_wellwoman_vegan_conflict_survives_extraction():
    """The regression this exists to catch, end to end.

    ``test_conflicts.py`` asserts the flag from two hand-written rows both
    labelled ``suitable_for_vegans``; nothing checked that extraction produces
    them. It did not: doc 07's row was dropped by the verbatim gate, leaving a
    group of one, no flag, and a chat agent truthfully reporting no conflict.
    """
    review = load_doc(REVIEW)
    listing = normalize.source_text(load_doc(LISTING), DocFormat.html)

    from_review, _, review_rejects = extraction.extract_document(
        REVIEW,
        review,
        client=FakeBedrock(
            [
                tool_response(
                    extraction.TOOL_NAME,
                    {
                        "facts": [
                            {
                                "product": "wellwoman-original",
                                "attribute": "suitable_for_vegans",
                                "value": "NO",
                                "snippet": (
                                    "Wellwoman: great all-rounder BUT the capsule is gelatin, "
                                    "so it is NOT suitable for vegans or vegetarians despite "
                                    "what some shops tag it as."
                                ),
                                "confidence": 0.7,
                            }
                        ],
                        "claims": [],
                    },
                )
            ]
        ),
    )
    from_listing, _, listing_rejects = extraction.extract_document(
        LISTING,
        listing,
        client=FakeBedrock(
            [
                tool_response(
                    extraction.TOOL_NAME,
                    {
                        "facts": [
                            {
                                "product": "wellwoman-original",
                                "attribute": "suitable_for_vegans",
                                "value": "Yes",
                                "snippet": "Suitable for Vegans: Yes",
                                "confidence": 0.8,
                            }
                        ],
                        "claims": [],
                    },
                )
            ]
        ),
        line_map=normalize.source_line_map(load_doc(LISTING), DocFormat.html),
    )

    assert (review_rejects, listing_rejects) == ([], [])

    stamped, flags = conflicts.detect(from_review + from_listing)

    assert [flag.attribute for flag in flags] == ["suitable_for_vegans"]
    assert {source.source_file for source in flags[0].sources} == {REVIEW, LISTING}
    # Stamped on the rows too, because that is what the chat agent's narrow
    # get_product_facts(product, "suitable_for_vegans") lookup can see.
    assert [fact.flag for fact in stamped] == ["conflict", "conflict"]


def test_claims_are_returned_for_compliance_checking():
    raw = load_doc(OFFICIAL)
    snippet = raw.splitlines()[0]
    client = FakeBedrock(
        [
            tool_response(
                extraction.TOOL_NAME,
                {
                    "facts": [],
                    "claims": [
                        {
                            "product": "wellwoman-original",
                            "claim_text": "supports women's health",
                            "snippet": snippet,
                        },
                        {
                            "product": "wellwoman-original",
                            "claim_text": "invented",
                            "snippet": "this text is not in the document",
                        },
                    ],
                },
            )
        ]
    )

    _, claims, rejected = extraction.extract_document(OFFICIAL, raw, client=client)

    assert [claim.claim_text for claim in claims] == ["supports women's health"]
    assert any("claim snippet not verbatim" in row.reason for row in rejected)
    # Tagged so the run report does not present a discarded claim as a lost fact.
    assert [row.kind for row in rejected] == ["claim"]


def test_schema_violation_is_reported_not_raised():
    client = FakeBedrock(
        [tool_response(extraction.TOOL_NAME, {"facts": [{"product": "x"}], "claims": []})]
    )

    facts, claims, rejected = extraction.extract_document(
        DATASHEET, load_doc(DATASHEET), client=client
    )

    assert (facts, claims) == ([], [])
    assert "schema violation" in rejected[0].reason


def no_tool_call(stop_reason: str = "end_turn", text: str = "") -> dict:
    """A Converse response that carries no tool call -- the whole-document failure."""
    content = [{"text": text}] if text else []
    return {
        "output": {"message": {"role": "assistant", "content": content}},
        "stopReason": stop_reason,
    }


def test_missing_tool_call_is_reported():
    client = FakeBedrock([no_tool_call(), no_tool_call()])

    facts, _, rejected = extraction.extract_document(DATASHEET, load_doc(DATASHEET), client=client)

    assert facts == []
    assert "no tool call" in rejected[0].reason


def test_missing_tool_call_records_why_the_document_was_lost():
    """A bare "no tool call" cannot tell truncation from a refusal.

    Losing a document costs every fact in it, so the stop reason has to reach the
    run report: ``max_tokens`` there means the tool call was cut off and the
    output budget is too small, not that the model declined to answer.
    """
    client = FakeBedrock([no_tool_call("max_tokens"), no_tool_call("max_tokens")])

    _, _, rejected = extraction.extract_document(DATASHEET, load_doc(DATASHEET), client=client)

    assert len(rejected) == 1
    assert "max_tokens" in rejected[0].reason
    assert rejected[0].payload["stopReason"] == "max_tokens"


def test_a_text_answer_is_retried_and_the_second_tool_call_accepted():
    """Temperature 0 makes a bare retry pointless, so the nudge must be a new turn."""
    raw = load_doc(DATASHEET)
    client = FakeBedrock(
        [
            no_tool_call(text="I cannot find any facts in this document."),
            tool_response(
                extraction.TOOL_NAME,
                {
                    "facts": [
                        {
                            "product": "moleqlar-vitamin-b-komplex",
                            "attribute": "vitamin_b12",
                            "value": "25",
                            "unit": "ug",
                            "basis": "per_capsule",
                            "snippet": "Vitam1n B12 (Methylcobalam1n)",
                            "confidence": 0.95,
                        }
                    ],
                    "claims": [],
                },
            ),
        ]
    )

    facts, _, rejected = extraction.extract_document(DATASHEET, raw, client=client)

    assert rejected == []
    assert [fact.attribute for fact in facts] == ["vitamin_b12"]
    retry_messages = client.converse_calls[1]["messages"]
    assert [message["role"] for message in retry_messages] == ["user", "assistant", "user"]
    # The model's own answer is replayed so the nudge lands on a valid turn order.
    assert retry_messages[1]["content"][0]["text"] == "I cannot find any facts in this document."
    assert extraction.TOOL_NAME in retry_messages[2]["content"][0]["text"]


def test_the_retry_happens_once_and_keeps_both_attempts_auditable():
    client = FakeBedrock([no_tool_call("end_turn", "no."), no_tool_call("guardrail_intervened")])

    _, _, rejected = extraction.extract_document(DATASHEET, load_doc(DATASHEET), client=client)

    assert len(client.converse_calls) == 2
    assert len(rejected) == 1
    assert "after a retry" in rejected[0].reason
    assert rejected[0].payload["stopReason"] == "guardrail_intervened"
    assert rejected[0].payload["first_attempt"]["text"] == "no."


def test_extraction_forces_the_recording_tool():
    client = FakeBedrock([tool_response(extraction.TOOL_NAME, {"facts": [], "claims": []})])

    extraction.extract_document(DATASHEET, load_doc(DATASHEET), client=client)

    tool_config = client.converse_calls[0]["toolConfig"]
    assert tool_config["toolChoice"] == {"tool": {"name": extraction.TOOL_NAME}}
    assert tool_config["tools"][0]["toolSpec"]["name"] == extraction.TOOL_NAME


def test_extraction_caps_its_own_output():
    """Without a ceiling of our own, a dense document can run past the model's
    default and the truncated tool call takes the whole document with it."""
    client = FakeBedrock([tool_response(extraction.TOOL_NAME, {"facts": [], "claims": []})])

    extraction.extract_document(DATASHEET, load_doc(DATASHEET), client=client)

    assert client.converse_calls[0]["inferenceConfig"]["maxTokens"] >= 4096
