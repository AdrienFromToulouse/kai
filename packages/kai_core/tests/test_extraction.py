from fakes import FakeBedrock, load_doc, tool_response
from kai_core import extraction

DATASHEET = "05_moleqlar_vitamin_b_komplex_datasheet_PDF_extract.txt"
OFFICIAL = "03_vitabiotics_wellwoman_original_official.md"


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
