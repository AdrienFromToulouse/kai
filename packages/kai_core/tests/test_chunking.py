import pytest
from fakes import load_doc
from kai_core.chunking import MAX_TOKENS, chunk_document, estimate_tokens, line_range_for
from kai_core.corpus import CORPUS

DATASHEET = "05_moleqlar_vitamin_b_komplex_datasheet_PDF_extract.txt"


@pytest.mark.parametrize("source_file", sorted(CORPUS))
def test_every_chunk_is_verbatim_and_line_ranges_are_exact(source_file):
    raw = load_doc(source_file)
    lines = raw.splitlines()

    chunks = chunk_document(source_file, raw)
    assert chunks, f"{source_file} produced no chunks"

    for chunk in chunks:
        assert chunk.text in raw, "chunk text must be a verbatim slice of the source"
        expected = "\n".join(lines[chunk.line_start - 1 : chunk.line_end])
        assert chunk.text == expected
        assert chunk.line_range == f"{chunk.line_start}-{chunk.line_end}"
        assert estimate_tokens(chunk.text) <= MAX_TOKENS


def test_chunks_carry_corpus_provenance():
    chunks = chunk_document(DATASHEET, load_doc(DATASHEET))

    assert {chunk.product for chunk in chunks} == {"moleqlar-vitamin-b-komplex"}
    assert {str(chunk.doc_type) for chunk in chunks} == {"datasheet"}
    assert chunks[0].key == f"{DATASHEET}#chunk-0"


def test_long_sections_are_split_within_the_token_budget():
    source_file = next(iter(CORPUS))
    long_doc = "\n".join(f"line {i} with enough words to carry weight" for i in range(400))

    chunks = chunk_document(source_file, long_doc)

    assert len(chunks) > 1
    assert all(estimate_tokens(chunk.text) <= MAX_TOKENS for chunk in chunks)
    assert chunks[0].line_start == 1
    assert chunks[-1].line_end == 400


def test_unknown_document_is_rejected_rather_than_guessed():
    with pytest.raises(KeyError):
        chunk_document("99_unknown_document.md", "content")


def test_line_range_for_locates_verbatim_snippets_only():
    raw = load_doc(DATASHEET)

    assert line_range_for(raw, "Vitam1n B12 (Methylcobalam1n)") == "10-10"
    assert line_range_for(raw, "Vitamin B12 (Methylcobalamin)") is None
