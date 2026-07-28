"""Deterministic conflict and gap detection.

No model is involved here. Disagreements between sources are decided by parsing
and comparing values in code, so the same corpus always produces the same flags.
Values are only compared once they are on the same footing: same dimension, same
currency, and same basis (per-capsule against per-serving is bridged through the
product's serving size, never assumed away).
"""

import re
from decimal import Decimal

from . import units
from .corpus import SERVING_CAPSULES
from .models import Basis, Fact, Flag, FlagSource, FlagType

#: Values differing by more than this fraction count as a conflict; anything
#: smaller is rounding noise between sources.
RELATIVE_TOLERANCE = Decimal("0.01")

#: Attribute names vary by source; fold the variants onto one canonical name.
ATTRIBUTE_ALIASES: dict[str, str] = {
    "b12": "vitamin_b12",
    "vitamin_b_12": "vitamin_b12",
    "vitamin_b12_methylcobalamin": "vitamin_b12",
    "methylcobalamin": "vitamin_b12",
    "dha": "omega_3_dha",
    "omega3_dha": "omega_3_dha",
    "omega_3": "omega_3_dha",
    "vegan": "suitable_for_vegans",
    "vegan_suitable": "suitable_for_vegans",
    "is_vegan": "suitable_for_vegans",
    "vegetarian": "suitable_for_vegetarians",
    "suitable_for_vegetarian": "suitable_for_vegetarians",
    "vitamin_d3": "vitamin_d",
    "retail_price": "price",
    "rrp": "price",
    "price_gbp": "price",
    "price_eur": "price",
    "price_usd": "price",
    "eu_uk_price": "price",
    "serving": "serving_size",
    # "Servings: 30" is how many doses the pack holds, not how much a dose is.
    # Folding it into serving_size made doc 02's 30 contradict doc 01's
    # "2 capsules per day" -- a conflict between two sources that agree.
    "servings": "servings_per_pack",
    "servings_per_container": "servings_per_pack",
}


#: Currencies grouped into the market whose price they express.
_MARKET_BY_CURRENCY = {"GBP": "eu_uk", "EUR": "eu_uk", "USD": "us"}

_EU_UK_RE = re.compile(r"\b(eu|uk|gb|europe|european|british)\b", re.IGNORECASE)
_US_RE = re.compile(r"\b(us|usa|united states)\b", re.IGNORECASE)


def canonical_attribute(attribute: str) -> str:
    key = attribute.strip().casefold().replace(" ", "_").replace("-", "_")
    return ATTRIBUTE_ALIASES.get(key, key)


def price_market(fact: Fact) -> str:
    """Which market's price a fact states.

    A price only means something next to its market: doc 01 lists "$39.00 USD"
    and "EU / UK price: not published" one line apart, and treating both as the
    same attribute hides the gap -- the US price makes the group look answered.
    The currency decides it; absence markers carry no currency, so their wording
    does.
    """
    currency = units.currency_of(fact.value) or units.currency_of(fact.snippet)
    if currency in _MARKET_BY_CURRENCY:
        return _MARKET_BY_CURRENCY[currency]

    text = f"{fact.value} {fact.snippet}"
    if _EU_UK_RE.search(text):
        return "eu_uk"
    if _US_RE.search(text):
        return "us"
    return "eu_uk"


def group_attribute(fact: Fact) -> str:
    """The attribute a fact is compared under. Prices are split by market."""
    attribute = canonical_attribute(fact.attribute)
    if attribute == "price":
        return f"price_{price_market(fact)}"
    return attribute


def _serving_capsules(product: str, facts: list[Fact]) -> int:
    for fact in facts:
        if canonical_attribute(fact.attribute) == "serving_size":
            quantity = units.parse_quantity(fact.value, fact.unit)
            if quantity and quantity.dimension == "count" and quantity.magnitude > 0:
                return int(quantity.magnitude)
    return SERVING_CAPSULES.get(product, 1)


def _source(fact: Fact) -> FlagSource:
    return FlagSource(
        source_file=fact.source_file,
        value=fact.value,
        unit=fact.unit,
        basis=fact.basis,
        snippet=fact.snippet,
        line_range=fact.line_range,
    )


def _values_differ(a: units.Quantity, b: units.Quantity) -> bool:
    if not a.comparable_with(b):
        return False
    if a.magnitude == b.magnitude:
        return False
    largest = max(abs(a.magnitude), abs(b.magnitude))
    if largest == 0:
        return False
    return abs(a.magnitude - b.magnitude) / largest > RELATIVE_TOLERANCE


def _aligned(
    fact: Fact, quantity: units.Quantity, target_basis: Basis, serving_capsules: int
) -> units.Quantity | None:
    """Put a quantity on the target basis, or None when the two cannot be compared."""
    basis = fact.basis
    if basis == Basis.unspecified or basis == target_basis:
        return quantity
    return units.convert_basis(quantity, basis, target_basis, serving_capsules)


def _quantity(fact: Fact, attribute: str) -> units.Quantity | None:
    """Parse a fact's value, letting a price borrow its currency from the snippet."""
    if attribute.startswith("price_"):
        money = units.parse_money(fact.value, context=fact.snippet)
        if money is not None:
            return money
    return units.parse_quantity(fact.value, fact.unit)


def _numeric_conflict(
    product: str, attribute: str, group: list[Fact], serving_capsules: int
) -> Flag | None:
    parsed: list[tuple[Fact, units.Quantity]] = []
    for fact in group:
        quantity = _quantity(fact, attribute)
        if quantity is not None:
            parsed.append((fact, quantity))
    if len(parsed) < 2:
        return None

    target_basis = next(
        (fact.basis for fact, _ in parsed if fact.basis != Basis.unspecified),
        Basis.unspecified,
    )

    aligned: list[tuple[Fact, units.Quantity]] = []
    for fact, quantity in parsed:
        converted = _aligned(fact, quantity, target_basis, serving_capsules)
        if converted is not None:
            aligned.append((fact, converted))

    conflicting: list[Fact] = []
    for i in range(len(aligned)):
        for j in range(i + 1, len(aligned)):
            if _values_differ(aligned[i][1], aligned[j][1]):
                for fact, _ in (aligned[i], aligned[j]):
                    if fact not in conflicting:
                        conflicting.append(fact)
    if not conflicting:
        return None

    rendered = ", ".join(
        f"{fact.value}{' ' + fact.unit if fact.unit else ''} ({fact.source_file})"
        for fact in conflicting
    )
    return Flag(
        flag_type=FlagType.conflict,
        product=product,
        attribute=attribute,
        summary=f"Sources disagree on {attribute}: {rendered}",
        sources=[_source(fact) for fact in conflicting],
    )


def _categorical_conflict(product: str, attribute: str, group: list[Fact]) -> Flag | None:
    labelled: list[tuple[Fact, str]] = []
    for fact in group:
        if _quantity(fact, attribute) is not None:
            continue
        answer = units.normalise_boolean(fact.value)
        if answer:
            labelled.append((fact, answer))

    if len({answer for _, answer in labelled}) < 2:
        return None

    rendered = ", ".join(f"{fact.value} ({fact.source_file})" for fact, _ in labelled)
    return Flag(
        flag_type=FlagType.conflict,
        product=product,
        attribute=attribute,
        summary=f"Sources disagree on {attribute}: {rendered}",
        sources=[_source(fact) for fact, _ in labelled],
    )


def detect(facts: list[Fact]) -> tuple[list[Fact], list[Flag]]:
    """Group facts and flag disagreements and gaps.

    Returns the facts with their ``flag`` field stamped, plus the flag rows.
    """
    grouped: dict[tuple[str, str], list[Fact]] = {}
    for fact in facts:
        grouped.setdefault((fact.product, group_attribute(fact)), []).append(fact)

    by_product: dict[str, list[Fact]] = {}
    for fact in facts:
        by_product.setdefault(fact.product, []).append(fact)

    flags: list[Flag] = []
    conflicted: set[int] = set()

    for (product, attribute), group in sorted(grouped.items()):
        absent = [fact for fact in group if units.is_absence_marker(fact.value)]
        concrete = [fact for fact in group if fact not in absent]

        if not concrete:
            if absent:
                flags.append(
                    Flag(
                        flag_type=FlagType.missing,
                        product=product,
                        attribute=attribute,
                        summary=(
                            f"No source states {attribute} for {product}; "
                            f"{len(absent)} source(s) explicitly say it is unavailable."
                        ),
                        sources=[_source(fact) for fact in absent],
                    )
                )
            continue

        serving_capsules = _serving_capsules(product, by_product.get(product, []))
        flag = _numeric_conflict(product, attribute, concrete, serving_capsules)
        if flag is None:
            flag = _categorical_conflict(product, attribute, concrete)
        if flag is None:
            continue

        flags.append(flag)
        flagged_files = {source.source_file for source in flag.sources}
        for fact in group:
            if fact.source_file in flagged_files:
                conflicted.add(id(fact))

    stamped = []
    for fact in facts:
        if id(fact) in conflicted:
            stamped.append(fact.model_copy(update={"flag": FlagType.conflict}))
        else:
            stamped.append(fact)

    return stamped, flags
