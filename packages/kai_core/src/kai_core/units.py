"""Unit and quantity handling.

Units are load-bearing for this product: µg, mg and IU are routinely confused in
the source documents, and a per-capsule value is not a per-serving value. Mass is
canonicalised to µg so values can be compared; IU is deliberately kept as its own
dimension because converting it to mass requires a per-nutrient factor we do not
have.
"""

import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from .models import Basis

MICROGRAM = "µg"

#: Mass aliases → multiplier to reach µg.
_MASS_UNITS: dict[str, Decimal] = {
    "µg": Decimal(1),
    "μg": Decimal(1),  # U+03BC greek mu, distinct from U+00B5 micro sign
    "ug": Decimal(1),
    "mcg": Decimal(1),
    "mg": Decimal(1000),
    "g": Decimal(1_000_000),
}

_IU_UNITS = {"iu", "i.u.", "ie"}
_COUNT_UNITS = {"capsule", "capsules", "kapsel", "kapseln", "tablet", "tablets", "servings"}

_CURRENCY_SYMBOLS = {"£": "GBP", "€": "EUR", "$": "USD"}
_CURRENCY_CODES = {"gbp": "GBP", "eur": "EUR", "usd": "USD"}

_ABSENCE_RE = re.compile(
    r"not\s+published|not\s+available|currently\s+unavailable|not\s+found|not\s+listed"
    r"|not\s+confirmed|(?:could|can)\s*(?:not|n't)\s+find|no\s+official|unknown|n/?a\b",
    re.IGNORECASE,
)

_NUMBER_RE = re.compile(r"[-+]?\d+(?:[.,]\d+)*")


@dataclass(frozen=True)
class Quantity:
    """A parsed numeric value with an explicit dimension.

    ``magnitude`` is expressed in the canonical unit of ``dimension``: µg for
    mass, the raw number for iu/count, and major currency units for money.
    """

    magnitude: Decimal
    dimension: str  # mass | iu | count | money
    unit: str
    currency: str | None = None
    approximate: bool = False

    def comparable_with(self, other: "Quantity") -> bool:
        return self.dimension == other.dimension and self.currency == other.currency


def is_absence_marker(value: str | None) -> bool:
    """True when a value states that something is not available rather than giving it."""
    return bool(value) and bool(_ABSENCE_RE.search(value or ""))


def parse_number(text: str) -> Decimal | None:
    """Parse a number written in either English or German convention.

    ``2,1`` is 2.1 and ``24,90`` is 24.90 (German decimal comma), while ``2.318``
    and ``1,204`` are thousands-separated integers.
    """
    match = _NUMBER_RE.search(text)
    if not match:
        return None
    raw = match.group(0)

    if "," in raw and "." in raw:
        # Whichever separator comes last is the decimal one.
        if raw.rfind(",") > raw.rfind("."):
            raw = raw.replace(".", "").replace(",", ".")
        else:
            raw = raw.replace(",", "")
    elif "," in raw:
        # A single comma with exactly three digits after it is a thousands
        # separator ("1,204"); anything else is a German decimal comma ("24,90").
        decimals = len(raw.rsplit(",", 1)[1])
        raw = raw.replace(",", "") if raw.count(",") > 1 or decimals == 3 else raw.replace(",", ".")
    elif raw.count(".") > 1:
        raw = raw.replace(".", "")

    try:
        return Decimal(raw)
    except InvalidOperation:
        return None


def currency_of(text: str | None) -> str | None:
    """The currency a piece of text is written in, by symbol or ISO code."""
    if not text:
        return None
    for symbol, code in _CURRENCY_SYMBOLS.items():
        if symbol in text:
            return code
    lowered = text.lower()
    for code_text, code in _CURRENCY_CODES.items():
        if re.search(rf"\b{code_text}\b", lowered):
            return code
    return None


def parse_money(text: str, *, context: str | None = None) -> Quantity | None:
    """Parse a monetary amount such as ``£7.99``, ``EUR 24,90`` or ``19,99 €``.

    ``context`` supplies the currency when the value alone omits it: an HTML
    listing yields the value "7.99" whose surrounding snippet still reads
    "£7.99", and without the symbol that price cannot be compared with any other.
    """
    currency = currency_of(text) or currency_of(context)
    if currency is None:
        return None

    magnitude = parse_number(text)
    if magnitude is None:
        return None
    return Quantity(magnitude=magnitude, dimension="money", unit=currency, currency=currency)


def parse_quantity(value: str, unit_hint: str | None = None) -> Quantity | None:
    """Parse a value (plus optional declared unit) into a comparable quantity.

    Returns None when the text carries no comparable number — an absence marker,
    a yes/no answer, or free prose.
    """
    if not value:
        return None
    if is_absence_marker(value):
        return None

    text = value.strip()
    approximate = bool(re.search(r"[~≈]|\babout\b|\baround\b|\bapprox", text, re.IGNORECASE))

    money = parse_money(f"{text} {unit_hint or ''}")
    if money is not None:
        return Quantity(
            magnitude=money.magnitude,
            dimension="money",
            unit=money.unit,
            currency=money.currency,
            approximate=approximate,
        )

    magnitude = parse_number(text)
    if magnitude is None:
        return None

    unit_text = (unit_hint or "").strip()
    if not unit_text:
        # Take whatever follows the number in the value itself.
        trailing = _NUMBER_RE.sub("", text, count=1).strip()
        unit_text = trailing.split()[0] if trailing.split() else ""
    unit_text = unit_text.strip().strip("().,")
    lowered = unit_text.lower()

    if lowered in _IU_UNITS:
        return Quantity(magnitude, "iu", "IU", approximate=approximate)
    if unit_text in _MASS_UNITS or lowered in _MASS_UNITS:
        key = unit_text if unit_text in _MASS_UNITS else lowered
        return Quantity(magnitude * _MASS_UNITS[key], "mass", MICROGRAM, approximate=approximate)
    if lowered in _COUNT_UNITS:
        return Quantity(magnitude, "count", lowered, approximate=approximate)
    if not lowered:
        return Quantity(magnitude, "count", "", approximate=approximate)
    return None


def convert_basis(
    quantity: Quantity, from_basis: Basis, to_basis: Basis, serving_capsules: int
) -> Quantity | None:
    """Convert between per-capsule and per-serving. Other pairs are not comparable."""
    if from_basis == to_basis:
        return quantity
    if serving_capsules <= 0:
        return None
    pair = {from_basis, to_basis}
    if pair != {Basis.per_capsule, Basis.per_serving}:
        return None

    factor = (
        Decimal(serving_capsules)
        if to_basis == Basis.per_serving
        else Decimal(1) / Decimal(serving_capsules)
    )
    return Quantity(
        magnitude=quantity.magnitude * factor,
        dimension=quantity.dimension,
        unit=quantity.unit,
        currency=quantity.currency,
        approximate=quantity.approximate,
    )


_YES = {"yes", "true", "ja", "y", "suitable", "vegan"}
_NO = {"no", "false", "nein", "n", "not suitable"}


def normalise_boolean(value: str) -> str | None:
    """Map a yes/no-ish answer onto ``yes``/``no``, or None if it is neither."""
    token = value.strip().strip(".!").casefold()
    if token in _YES:
        return "yes"
    if token in _NO:
        return "no"
    # Handle phrasing like "NO (contains gelatin)" or "Yes — vegan capsule".
    head = re.split(r"[\s(—,-]", token, maxsplit=1)[0]
    if head in _YES:
        return "yes"
    if head in _NO:
        return "no"
    return None
