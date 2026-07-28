from fakes import load_doc
from kai_core.models import DocFormat
from kai_core.normalize import html_to_text_with_lines, normalize, source_text

HB_LISTING = "04_wellwoman_holland_and_barrett_listing.html"
DATASHEET = "05_moleqlar_vitamin_b_komplex_datasheet_PDF_extract.txt"


def test_html_keeps_attribute_pairs_and_unescapes_entities():
    text = normalize(load_doc(HB_LISTING), DocFormat.html)

    assert "Suitable for Vegans: Yes" in text
    assert "Suitable for Vegetarians: Yes" in text
    assert "£7.99" in text
    assert "<" not in text and "&pound;" not in text


def test_flattened_html_lines_point_back_at_the_file_they_came_from():
    """A citation must still locate the claim in the original .html.

    Every flattened line reports the source line it came from, including a
    <p> whose text wraps across two lines of the file.
    """
    raw = load_doc("04_wellwoman_holland_and_barrett_listing.html")

    text, origins = html_to_text_with_lines(raw)

    lines = text.splitlines()
    assert len(lines) == len(origins)
    located = list(zip(lines, origins, strict=True))
    assert ("£7.99", 5) in located
    # The marketing paragraph wraps; the second half belongs to the next line.
    assert ("energy release and immune function.", 14) in located


def test_source_text_flattens_html_but_leaves_the_scanned_datasheet_alone():
    datasheet = load_doc("05_moleqlar_vitamin_b_komplex_datasheet_PDF_extract.txt")

    unchanged = source_text(datasheet, DocFormat.ocr_text)

    # Quoting repaired OCR would claim the scan printed a unit it never printed.
    assert unchanged == datasheet
    assert "Vitam1n" in unchanged


def test_ocr_repairs_digit_substitutions_and_unit_glyphs():
    raw = load_doc(DATASHEET)
    text = normalize(raw, DocFormat.ocr_text)

    assert "Vitam1n" in raw and "Vitam1n" not in text
    assert "Vitamin B12 (Methylcobalamin)" in text
    assert "25 µg" in text
    assert "täglich" in text
    assert "Füllstoff" in text
    assert "........" not in text


def test_markdown_passes_through_unchanged_apart_from_trailing_space():
    source = "# Title\nBody text  \n\n- item\n"
    assert normalize(source, DocFormat.markdown) == "# Title\nBody text\n\n- item"
