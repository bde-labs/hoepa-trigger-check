import json
from decimal import Decimal
from typing import Any, List, NoReturn, Optional, Tuple

from .model import EXEMPTIONS, Loan, InputError, RateTerms, Term, TABLE


def refuse_constant(name: str) -> NoReturn:
    raise InputError("invalid JSON constant")


def refuse_float(text: str) -> NoReturn:
    raise InputError("a number with a fraction or exponent is not allowed; money and rates are strings")


def parse_json(text: str) -> Any:
    try:
        return json.loads(text, parse_constant=refuse_constant, parse_float=refuse_float)
    except (ValueError, RecursionError):
        raise InputError("invalid JSON")


def need(node: Any, key: str, where: str) -> Any:
    if not isinstance(node, dict):
        raise InputError("%s must be an object" % where)
    if key not in node:
        raise InputError("%s is missing %s" % (where, key))
    return node[key]


def whole(value: Any, name: str, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < low or value > high:
        raise InputError("%s must be a whole number from %d to %d" % (name, low, high))
    return value


def flag(value: Any, name: str) -> bool:
    if not isinstance(value, bool):
        raise InputError("%s must be true or false" % name)
    return value


def choice(value: Any, name: str, allowed: Tuple[str, ...]) -> str:
    if not isinstance(value, str) or value not in allowed:
        raise InputError("%s must be one of %s" % (name, ", ".join(allowed)))
    return value


def decimal_text(value: Any, name: str, places: int, whole_digits: int) -> Decimal:
    if not isinstance(value, str) or value == "":
        raise InputError("%s must be a non-negative string such as 12.50" % name)
    head, dot, tail = value.partition(".")
    digits = head + tail
    if head == "" or (dot == "." and tail == "") or not digits.isascii() or not digits.isdigit() or "." in tail:
        raise InputError("%s must be a non-negative string such as 12.50" % name)
    if len(head) > whole_digits or len(tail) > places:
        raise InputError("%s has too many digits" % name)
    return Decimal(value)


def amount(value: Any, name: str) -> Decimal:
    return decimal_text(value, name, 2, 10)


def rate(value: Any, name: str) -> Decimal:
    return decimal_text(value, name, 4, 3)


def optional(node: Any, key: str, reader: Any, name: str) -> Optional[Any]:
    if not isinstance(node, dict) or node.get(key) is None:
        return None
    return reader(node[key], name)


def load_date(value: Any) -> Tuple[int, int, int]:
    if not isinstance(value, str) or len(value) != 10 or value[4] != "-" or value[7] != "-" or not (value[:4] + value[5:7] + value[8:]).isdigit() or not value.isascii():
        raise InputError("application_date must be YYYY-MM-DD")
    year, month, day = int(value[:4]), int(value[5:7]), int(value[8:])
    leap = year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)
    last = (31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)[month - 1] if 1 <= month <= 12 else 0
    if not 1990 <= year <= 2100 or not 1 <= day <= last:
        raise InputError("application_date is not a valid date from 1990 to 2100")
    return (year, month, day)


def load_rate_terms(node: Any) -> RateTerms:
    kind = choice(need(node, "type", "rate_terms"), "rate_terms type", ("fixed", "index", "other_variable"))
    zero = Decimal(0)
    if kind == "fixed":
        return RateTerms(kind, rate(need(node, "rate", "rate_terms"), "rate"), zero, zero)
    if kind == "index":
        return RateTerms(kind, rate(need(node, "initial_rate", "rate_terms"), "initial_rate"),
                         rate(need(node, "index_at_rate_set", "rate_terms"), "index_at_rate_set"),
                         rate(need(node, "max_margin", "rate_terms"), "max_margin"))
    return RateTerms(kind, rate(need(node, "max_rate", "rate_terms"), "max_rate"), zero, zero)


def load_term(node: Any, index: int) -> Term:
    where = "prepayment term %d" % (index + 1)
    raw = need(node, "chargeable_until_month", where)
    month = None if raw is None else whole(raw, "chargeable_until_month", 1, 1200)
    percent = optional(node, "percent_of_prepaid", rate, "percent_of_prepaid")
    flat = optional(node, "flat_amount", amount, "flat_amount")
    if percent is None and flat is None:
        raise InputError("%s needs percent_of_prepaid or flat_amount" % where)
    return Term(month, percent, flat, optional(node, "min_amount_prepaid", amount, "min_amount_prepaid"))


def load_loan(node: Any, index: int) -> Loan:
    where = "loan %d" % (index + 1)
    loan_id = need(node, "loan_id", where)
    if not isinstance(loan_id, str) or loan_id == "" or len(loan_id) > 40 or not loan_id.isprintable() or " " in loan_id:
        raise InputError("%s loan_id must be a short word without spaces" % where)
    where = "loan " + loan_id
    year = whole(need(node, "threshold_year", where), "threshold_year", 2014, 2026)
    exemption = need(node, "exemption", where)
    if exemption is not None:
        choice(exemption, "exemption", tuple(EXEMPTIONS))
    credit = choice(need(node, "credit_type", where), "credit_type", ("closed_end", "open_end"))
    note = amount(need(node, "note_amount", where), "note_amount")
    total = amount(need(node, "total_loan_amount", where), "total_loan_amount")
    if credit == "open_end" and total != note:
        raise InputError("%s: an open_end loan needs total_loan_amount equal to note_amount" % where)
    terms = need(node, "prepayment_terms", where)
    if not isinstance(terms, list) or len(terms) > 20:
        raise InputError("%s prepayment_terms must be a list of at most 20 terms" % where)
    discount = optional(node, "discount_points_excluded", amount, "discount_points_excluded")
    return Loan(loan_id, load_date(need(node, "application_date", where)), year,
                flag(need(node, "principal_dwelling", where), "principal_dwelling"), credit,
                choice(need(node, "lien", where), "lien", ("first", "subordinate")),
                flag(need(node, "dwelling_personal_property", where), "dwelling_personal_property"), exemption,
                note, total, amount(need(node, "points_and_fees", where), "points_and_fees"),
                load_rate_terms(need(node, "rate_terms", where)), rate(need(node, "coverage_rate", where), "coverage_rate"),
                rate(need(node, "coverage_apr", where), "coverage_apr"), rate(need(node, "apor", where), "apor"),
                Decimal(0) if discount is None else discount, optional(node, "undiscounted_rate", rate, "undiscounted_rate"),
                [load_term(t, i) for i, t in enumerate(terms)])


def load_loans(text: str) -> List[Loan]:
    items = need(parse_json(text), "loans", "the file")
    if not isinstance(items, list) or not 1 <= len(items) <= 200:
        raise InputError("loans must be a list of 1 to 200 entries")
    found = [load_loan(item, i) for i, item in enumerate(items)]
    if len(set(x.loan_id for x in found)) != len(found):
        raise InputError("loan ids must be unique")
    return found
