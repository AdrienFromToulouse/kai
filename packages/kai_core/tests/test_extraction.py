from fakes import FakeBedrock, load_doc, tool_response
from kai_core import extraction, normalize
from kai_core.models import DocFormat

DATASHEET = "05_moleqlar_vitamin_b_komplex_datasheet_PDF_extract.txt"
OFFICIAL = "03_vitabiotics_wellwoman_original_official.md"
LISTING = "04_wellwoman_holland_and_barrett_listing.html"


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


def test_missing_tool_call_is_reported():
    client = FakeBedrock([{"output": {"message": {"role": "assistant", "content": []}}}])

    facts, _, rejected = extraction.extract_document(DATASHEET, load_doc(DATASHEET), client=client)

    assert facts == []
    assert "no tool call" in rejected[0].reason


def test_extraction_forces_the_recording_tool():
    client = FakeBedrock([tool_response(extraction.TOOL_NAME, {"facts": [], "claims": []})])

    extraction.extract_document(DATASHEET, load_doc(DATASHEET), client=client)

    tool_config = client.converse_calls[0]["toolConfig"]
    assert tool_config["toolChoice"] == {"tool": {"name": extraction.TOOL_NAME}}
    assert tool_config["tools"][0]["toolSpec"]["name"] == extraction.TOOL_NAME
