from decimal import Decimal

from kai_core import units
from kai_core.models import Basis


def test_mass_units_canonicalise_to_micrograms():
    assert units.parse_quantity("25", "µg").magnitude == Decimal(25)
    assert units.parse_quantity("25", "ug").magnitude == Decimal(25)
    assert units.parse_quantity("330", "mg").magnitude == Decimal(330_000)
    assert units.parse_quantity("2,1", "mg").magnitude == Decimal("2100.0")


def test_iu_is_a_separate_dimension_from_mass():
    iu = units.parse_quantity("1000", "IU")
    mass = units.parse_quantity("25", "µg")
    assert iu.dimension == "iu"
    assert not iu.comparable_with(mass)


def test_german_decimal_comma_and_thousands_separator():
    assert units.parse_number("2,1") == Decimal("2.1")
    assert units.parse_number("24,90") == Decimal("24.90")
    assert units.parse_number("1,204") == Decimal(1204)


def test_money_parsing_across_currencies():
    gbp = units.parse_money("£7.99")
    eur = units.parse_money("EUR 24,90")
    eur_suffix = units.parse_money("19,99 €")
    usd = units.parse_money("$39.00 USD")

    assert (gbp.currency, gbp.magnitude) == ("GBP", Decimal("7.99"))
    assert (eur.currency, eur.magnitude) == ("EUR", Decimal("24.90"))
    assert (eur_suffix.currency, eur_suffix.magnitude) == ("EUR", Decimal("19.99"))
    assert (usd.currency, usd.magnitude) == ("USD", Decimal("39.00"))
    assert not gbp.comparable_with(eur)


def test_approximate_values_are_marked():
    assert units.parse_quantity("~320", "mg").approximate
    assert units.parse_quantity("around 320", "mg").approximate
    assert not units.parse_quantity("320", "mg").approximate


def test_absence_markers_are_not_quantities():
    for value in [
        "not published",
        "Currently unavailable",
        "Not confirmed by the seller.",
        "no official EU or UK price",
    ]:
        assert units.is_absence_marker(value)
        assert units.parse_quantity(value) is None


def test_basis_conversion_only_bridges_capsule_and_serving():
    per_capsule = units.parse_quantity("4", "µg")
    per_serving = units.convert_basis(per_capsule, Basis.per_capsule, Basis.per_serving, 2)
    assert per_serving.magnitude == Decimal(8)

    back = units.convert_basis(per_serving, Basis.per_serving, Basis.per_capsule, 2)
    assert back.magnitude == Decimal(4)

    assert units.convert_basis(per_capsule, Basis.per_capsule, Basis.per_pack, 2) is None


def test_boolean_normalisation_handles_qualified_answers():
    assert units.normalise_boolean("Yes") == "yes"
    assert units.normalise_boolean("NO (contains gelatin)") == "no"
    assert units.normalise_boolean("Ja") == "yes"
    assert units.normalise_boolean("30 capsules") is None
