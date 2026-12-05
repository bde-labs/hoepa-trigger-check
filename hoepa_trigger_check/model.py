from decimal import Context, Decimal, ROUND_HALF_UP
from typing import Dict, List, NamedTuple, Optional, Tuple

MAX_FILE_BYTES = 200000
CTX = Context(prec=40, rounding=ROUND_HALF_UP)
CENT = Decimal("0.01")
EXEMPTIONS = {"reverse_mortgage": "1026.32(a)(2)(i)", "initial_construction": "1026.32(a)(2)(ii)",
              "hfa_creditor": "1026.32(a)(2)(iii)", "usda_502_direct": "1026.32(a)(2)(iv)"}
# threshold year -> (loan-amount threshold, dollar trigger); comment 32(a)(1)(ii)-1 and -3
TABLE: Dict[int, Tuple[Decimal, Decimal]] = {
    2014: (Decimal("20000"), Decimal("1000")), 2015: (Decimal("20391"), Decimal("1020")),
    2016: (Decimal("20350"), Decimal("1017")), 2017: (Decimal("20579"), Decimal("1029")),
    2018: (Decimal("21032"), Decimal("1052")), 2019: (Decimal("21549"), Decimal("1077")),
    2020: (Decimal("21980"), Decimal("1099")), 2021: (Decimal("22052"), Decimal("1103")),
    2022: (Decimal("22969"), Decimal("1148")), 2023: (Decimal("24866"), Decimal("1243")),
    2024: (Decimal("26092"), Decimal("1305")), 2025: (Decimal("26968"), Decimal("1348")),
    2026: (Decimal("27592"), Decimal("1380")),
}


class InputError(Exception):
    pass


class RateTerms(NamedTuple):
    kind: str
    rate: Decimal
    index: Decimal
    margin: Decimal


class Term(NamedTuple):
    until_month: Optional[int]
    percent: Optional[Decimal]
    flat: Optional[Decimal]
    min_prepaid: Optional[Decimal]


class Loan(NamedTuple):
    loan_id: str
    applied: Tuple[int, int, int]
    year: int
    dwelling: bool
    credit_type: str
    lien: str
    personal_property: bool
    exemption: Optional[str]
    note: Decimal
    total: Decimal
    fees: Decimal
    terms: RateTerms
    coverage_rate: Decimal
    coverage_apr: Decimal
    apor: Decimal
    discount: Decimal
    undiscounted: Optional[Decimal]
    prepay: List[Term]


class Finding(NamedTuple):
    file: str
    loan_id: str
    check: str
    severity: str
    message: str


Row = Tuple[str, str, str]
Rows = List[Row]


def cents(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP, context=CTX)


def money(value: Decimal) -> str:
    return format(cents(value), "f")


def exact_money(value: Decimal) -> str:
    if value == cents(value):
        return money(value)
    return format(value.normalize(CTX), "f")


def places(value: Decimal, count: int) -> str:
    return format(value.quantize(Decimal(1).scaleb(-count), rounding=ROUND_HALF_UP, context=CTX), "f")
