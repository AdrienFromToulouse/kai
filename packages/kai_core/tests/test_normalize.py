from fakes import load_doc
from kai_core.models import DocFormat
from kai_core.normalize import normalize

HB_LISTING = "04_wellwoman_holland_and_barrett_listing.html"
DATASHEET = "05_moleqlar_vitamin_b_komplex_datasheet_PDF_extract.txt"


def test_html_keeps_attribute_pairs_and_unescapes_entities():
    text = normalize(load_doc(HB_LISTING), DocFormat.html)

    assert "Suitable for Vegans: Yes" in text
    assert "Suitable for Vegetarians: Yes" in text
    assert "£7.99" in text
    assert "<" not in text and "&pound;" not in text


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
