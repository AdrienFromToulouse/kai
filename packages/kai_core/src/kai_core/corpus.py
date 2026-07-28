"""Static manifest of the fixed 8-document corpus.

Provenance metadata is declared here rather than inferred from filenames at
runtime: the corpus is fixed, and a wrong guess would silently mislabel every
fact extracted from a document.
"""

from dataclasses import dataclass

from .models import DocFormat, DocType

RITUAL = "ritual-essential-for-women"
WELLWOMAN = "wellwoman-original"
MOLEQLAR = "moleqlar-vitamin-b-komplex"

PRODUCTS = [RITUAL, WELLWOMAN, MOLEQLAR]

#: S3 Vectors filterable metadata cannot hold None; documents that belong to no
#: single product carry this sentinel.
NO_PRODUCT = "—"


@dataclass(frozen=True)
class DocMeta:
    product: str | None
    doc_type: DocType
    doc_format: DocFormat


CORPUS: dict[str, DocMeta] = {
    "01_ritual_essential_for_women_official.md": DocMeta(
        RITUAL, DocType.official_product_page, DocFormat.markdown
    ),
    "02_ritual_amazon_co_uk_listing.txt": DocMeta(
        RITUAL, DocType.marketplace_listing, DocFormat.text
    ),
    "03_vitabiotics_wellwoman_original_official.md": DocMeta(
        WELLWOMAN, DocType.official_product_page, DocFormat.markdown
    ),
    "04_wellwoman_holland_and_barrett_listing.html": DocMeta(
        WELLWOMAN, DocType.retailer_listing, DocFormat.html
    ),
    "05_moleqlar_vitamin_b_komplex_datasheet_PDF_extract.txt": DocMeta(
        MOLEQLAR, DocType.datasheet, DocFormat.ocr_text
    ),
    "06_moleqlar_amazon_de_listing.txt": DocMeta(
        MOLEQLAR, DocType.marketplace_listing, DocFormat.text
    ),
    "07_supplement_comparison_review_UNDATED.txt": DocMeta(
        None, DocType.blog_review, DocFormat.text
    ),
    "08_eu_uk_health_claims_reference.md": DocMeta(
        None, DocType.claims_register, DocFormat.markdown
    ),
}

CLAIMS_REGISTER_FILE = "08_eu_uk_health_claims_reference.md"

#: How many capsules make up one serving, per product. Needed to compare a
#: per-capsule value against a per-serving one.
SERVING_CAPSULES: dict[str, int] = {
    RITUAL: 2,
    WELLWOMAN: 1,
    MOLEQLAR: 1,
}


def meta_for(source_file: str) -> DocMeta:
    """Look up a document's provenance metadata.

    Raises:
        KeyError: if the file is not part of the declared corpus.
    """
    try:
        return CORPUS[source_file]
    except KeyError:
        raise KeyError(
            f"{source_file!r} is not in the kai corpus manifest; add it to CORPUS first"
        ) from None
