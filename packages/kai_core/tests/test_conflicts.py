"""The seeded issues from ADR-001 §Acceptance criteria must be found in code."""

from kai_core import conflicts
from kai_core.models import Basis, Fact, FlagType


def fact(
    product, attribute, value, source_file, unit=None, basis=Basis.unspecified, snippet=None
) -> Fact:
    return Fact(
        product=product,
        attribute=attribute,
        value=value,
        unit=unit,
        basis=basis,
        source_file=source_file,
        snippet=snippet if snippet is not None else f"{attribute}: {value}",
        line_range="1-1",
        confidence=0.9,
    )


def flags_for(facts, flag_type=None):
    _, flags = conflicts.detect(facts)
    if flag_type:
        return [flag for flag in flags if flag.flag_type == flag_type]
    return flags


def test_moleqlar_b12_conflict_survives_unit_spelling_differences():
    """25 ug (datasheet) vs 500 µg (Amazon.de) — same basis, twentyfold apart."""
    facts = [
        fact(
            "moleqlar-vitamin-b-komplex",
            "vitamin_b12",
            "25",
            "05_datasheet.txt",
            unit="ug",
            basis=Basis.per_capsule,
        ),
        fact(
            "moleqlar-vitamin-b-komplex",
            "vitamin_b12",
            "500",
            "06_amazon_de.txt",
            unit="µg",
            basis=Basis.per_capsule,
        ),
    ]

    found = flags_for(facts, FlagType.conflict)

    assert len(found) == 1
    assert found[0].attribute == "vitamin_b12"
    assert {source.source_file for source in found[0].sources} == {
        "05_datasheet.txt",
        "06_amazon_de.txt",
    }


def test_ritual_dha_conflict_across_three_sources_including_an_approximate_value():
    facts = [
        fact(
            "ritual-essential-for-women",
            "omega_3_dha",
            "330",
            "01_official.md",
            unit="mg",
            basis=Basis.per_serving,
        ),
        fact(
            "ritual-essential-for-women",
            "omega_3_dha",
            "300",
            "02_amazon_uk.txt",
            unit="mg",
            basis=Basis.per_serving,
        ),
        fact(
            "ritual-essential-for-women",
            "dha",
            "~320",
            "07_blog.txt",
            unit="mg",
            basis=Basis.per_serving,
        ),
    ]

    found = flags_for(facts, FlagType.conflict)

    assert len(found) == 1, "alias 'dha' must fold onto omega_3_dha"
    assert len(found[0].sources) == 3


def test_wellwoman_vegan_contradiction_is_flagged_categorically():
    facts = [
        fact(
            "wellwoman-original", "suitable_for_vegans", "NO (contains gelatin)", "03_official.md"
        ),
        fact("wellwoman-original", "suitable_for_vegans", "Yes", "04_hb_listing.html"),
    ]

    found = flags_for(facts, FlagType.conflict)

    assert len(found) == 1
    assert found[0].attribute == "suitable_for_vegans"


def test_price_conflicts_are_flagged_within_a_currency():
    facts = [
        fact("wellwoman-original", "price", "£8.95", "03_official.md"),
        fact("wellwoman-original", "price", "£7.99", "04_hb_listing.html"),
    ]

    assert len(flags_for(facts, FlagType.conflict)) == 1


def test_prices_in_different_currencies_are_not_compared():
    facts = [
        fact("moleqlar-vitamin-b-komplex", "price", "EUR 24,90", "05_datasheet.txt"),
        fact("moleqlar-vitamin-b-komplex", "price", "$29.00", "06_amazon_de.txt"),
    ]

    assert flags_for(facts, FlagType.conflict) == []


def test_missing_eu_uk_price_is_a_gap_corroborated_by_every_source():
    facts = [
        fact("ritual-essential-for-women", "price", "not published", "01_official.md"),
        fact("ritual-essential-for-women", "price", "Currently unavailable", "02_amazon_uk.txt"),
        fact(
            "ritual-essential-for-women",
            "price",
            "could not find an official EU or UK price",
            "07_blog.txt",
        ),
    ]

    found = flags_for(facts, FlagType.missing)

    assert len(found) == 1
    assert len(found[0].sources) == 3
    assert flags_for(facts, FlagType.conflict) == []


def test_servings_per_pack_is_not_confused_with_serving_size():
    """Doc 01 says "Serving size: 2 capsules per day"; doc 02 says "Servings: 30".

    They describe different quantities and the sources agree, but folding
    "servings" into serving_size compared 2 against 30 and reported a conflict
    on every run.
    """
    facts = [
        fact("ritual-essential-for-women", "serving_size", "2 capsules per day", "01_official.md"),
        fact("ritual-essential-for-women", "servings", "30", "02_amazon_uk.txt"),
    ]

    assert flags_for(facts, FlagType.conflict) == []


def test_a_us_price_does_not_answer_the_missing_eu_uk_price():
    """The real doc 01: "$39.00 USD" and "EU / UK price: not published", one line apart.

    Grouping every price together let the US figure stand in for the EU/UK one,
    so the gap went unflagged against the live corpus even though the
    absence-only fixture above passed.
    """
    facts = [
        fact(
            "ritual-essential-for-women",
            "price",
            "$39.00 USD",
            "01_official.md",
            snippet="Price: $39.00 USD (direct, US).",
        ),
        fact(
            "ritual-essential-for-women",
            "price",
            "not published",
            "01_official.md",
            snippet="EU / UK price: not published.",
        ),
    ]

    gaps = flags_for(facts, FlagType.missing)

    assert [flag.attribute for flag in gaps] == ["price_eu_uk"]
    assert flags_for(facts, FlagType.conflict) == []


def test_a_price_compares_even_when_only_its_snippet_carries_the_symbol():
    """The H&B listing yields the value "7.99"; the £ lives in the snippet.

    Without it the amount has no currency, so it was never comparable with the
    official £8.95 and the seeded price conflict stayed hidden.
    """
    facts = [
        fact("wellwoman-original", "price", "£8.95", "03_official.md"),
        fact("wellwoman-original", "price", "7.99", "04_hb_listing.html", snippet="£7.99"),
    ]

    assert len(flags_for(facts, FlagType.conflict)) == 1


def test_a_value_alongside_an_absence_marker_is_not_a_gap():
    facts = [
        fact("wellwoman-original", "price", "£8.95", "03_official.md"),
        fact("wellwoman-original", "price", "Currently unavailable", "04_hb_listing.html"),
    ]

    assert flags_for(facts, FlagType.missing) == []


def test_agreeing_sources_produce_no_flag():
    facts = [
        fact("wellwoman-original", "pack_size", "30", "03_official.md", unit="capsules"),
        fact("wellwoman-original", "pack_size", "30", "04_hb_listing.html", unit="capsules"),
    ]

    assert flags_for(facts) == []


def test_per_capsule_and_per_serving_are_bridged_by_the_serving_size():
    """8 µg per 2-capsule serving is the same as 4 µg per capsule — not a conflict."""
    facts = [
        fact("ritual-essential-for-women", "serving_size", "2", "01_official.md", unit="capsules"),
        fact(
            "ritual-essential-for-women",
            "vitamin_b12",
            "8",
            "01_official.md",
            unit="µg",
            basis=Basis.per_serving,
        ),
        fact(
            "ritual-essential-for-women",
            "vitamin_b12",
            "4",
            "02_amazon_uk.txt",
            unit="µg",
            basis=Basis.per_capsule,
        ),
    ]

    assert flags_for(facts, FlagType.conflict) == []


def test_mismatched_values_across_bases_still_conflict():
    facts = [
        fact("ritual-essential-for-women", "serving_size", "2", "01_official.md", unit="capsules"),
        fact(
            "ritual-essential-for-women",
            "vitamin_b12",
            "8",
            "01_official.md",
            unit="µg",
            basis=Basis.per_serving,
        ),
        fact(
            "ritual-essential-for-women",
            "vitamin_b12",
            "25",
            "02_amazon_uk.txt",
            unit="µg",
            basis=Basis.per_capsule,
        ),
    ]

    assert len(flags_for(facts, FlagType.conflict)) == 1


def test_iu_and_micrograms_are_never_compared():
    facts = [
        fact("ritual-essential-for-women", "vitamin_d", "25", "01_official.md", unit="µg"),
        fact("ritual-essential-for-women", "vitamin_d", "1000", "02_amazon_uk.txt", unit="IU"),
    ]

    assert flags_for(facts, FlagType.conflict) == []


def test_conflicting_facts_are_stamped_so_the_table_shows_the_flag():
    facts = [
        fact("wellwoman-original", "suitable_for_vegans", "NO", "03_official.md"),
        fact("wellwoman-original", "suitable_for_vegans", "Yes", "04_hb_listing.html"),
        fact("wellwoman-original", "pack_size", "30", "03_official.md", unit="capsules"),
    ]

    stamped, _ = conflicts.detect(facts)

    by_attribute = {(f.attribute, f.source_file): f.flag for f in stamped}
    assert by_attribute[("suitable_for_vegans", "03_official.md")] == FlagType.conflict
    assert by_attribute[("suitable_for_vegans", "04_hb_listing.html")] == FlagType.conflict
    assert by_attribute[("pack_size", "03_official.md")] is None


def test_rounding_noise_is_not_a_conflict():
    facts = [
        fact("wellwoman-original", "price", "£8.95", "03_official.md"),
        fact("wellwoman-original", "price", "£8.9500", "04_hb_listing.html"),
    ]

    assert flags_for(facts, FlagType.conflict) == []


def test_attribute_aliases_fold_onto_one_canonical_name():
    assert conflicts.canonical_attribute("B12") == "vitamin_b12"
    assert conflicts.canonical_attribute("Suitable for vegans") == "suitable_for_vegans"
    assert conflicts.canonical_attribute("RRP") == "price"
    assert conflicts.canonical_attribute("pack_size") == "pack_size"
