from decimal import Decimal
from typing import Optional, Tuple

from .model import CTX, EXEMPTIONS, TABLE, Loan, RateTerms, Row, Rows, Term, exact_money, money, places


def coverage_rate(terms: RateTerms) -> Decimal:
    if terms.kind == "index":
        return max(terms.rate, terms.index + terms.margin)
    return terms.rate


def apr_margin(loan: Loan) -> Decimal:
    if loan.lien == "subordinate" or (loan.personal_property and loan.note < 50000):
        return Decimal("8.5")
    return Decimal("6.5")


def apr_rows(loan: Loan) -> Rows:
    rows: Rows = []
    expected = coverage_rate(loan.terms)
    if expected != loan.coverage_rate:
        rows.append(("apr-trigger", "error", "coverage_rate: expected %s, stated %s" % (format(expected, "f"), format(loan.coverage_rate, "f"))))
    margin, spread = apr_margin(loan), loan.coverage_apr - loan.apor
    text = "coverage APR %s is %s points over APOR %s (trigger: more than %s)" % (format(loan.coverage_apr, "f"), places(spread, 3), format(loan.apor, "f"), format(margin, "f"))
    rows.append(("apr-trigger", "high-cost" if spread > margin else "info", text if spread > margin else "not covered: " + text))
    return rows


def fees_limit(loan: Loan) -> Tuple[Decimal, str]:
    threshold, trigger = TABLE[loan.year]
    if loan.note >= threshold:
        return CTX.multiply(loan.total, Decimal("0.05")), "5% tier"
    return min(CTX.multiply(loan.total, Decimal("0.08")), trigger), "8% or dollar tier"


def fees_rows(loan: Loan) -> Rows:
    rows: Rows = []
    limit, tier = fees_limit(loan)
    threshold = TABLE[loan.year][0]
    over = loan.fees > limit
    detail = "limit %s (%s, %d threshold %s, note %s)" % (exact_money(limit), tier, loan.year, money(threshold), money(loan.note))
    if over:
        rows.append(("points-fees-trigger", "high-cost", "points and fees %s exceed the %s" % (money(loan.fees), detail)))
    else:
        rows.append(("points-fees-trigger", "info", "not covered: points and fees %s do not exceed the %s" % (money(loan.fees), detail)))
    if loan.discount > 0:
        if loan.undiscounted is None:
            rows.append(("points-fees-trigger", "cannot-test", "discount points were excluded but undiscounted_rate is missing"))
        else:
            gap = loan.undiscounted - loan.apor
            allowed = CTX.multiply(loan.note, Decimal("0.02") if gap <= 1 else Decimal("0.01") if gap <= 2 else Decimal(0))
            if loan.discount > allowed:
                rows.append(("points-fees-trigger", "error", "excluded discount points %s exceed the allowed %s (undiscounted rate %s is %s points over APOR)"
                             % (money(loan.discount), exact_money(allowed), format(loan.undiscounted, "f"), places(gap, 3))))
    return rows


def term_row(loan: Loan, term: Term, number: int) -> Optional[Row]:
    if not ((term.percent is not None and term.percent > 0) or (term.flat is not None and term.flat > 0)):
        return None
    name = "term %d" % number
    if term.until_month is None or term.until_month > 36:
        return ("prepayment-trigger", "high-cost", "%s: a penalty can be charged after month 36" % name)
    if term.percent is not None and term.percent > 2:
        return ("prepayment-trigger", "high-cost", "%s: %s%% of the amount prepaid is more than 2%%" % (name, format(term.percent, "f")))
    if term.flat is not None and term.flat > 0:
        if loan.credit_type == "open_end":
            base = loan.note
        elif term.min_prepaid is None:
            return ("prepayment-trigger", "cannot-test", "%s: a flat amount needs min_amount_prepaid on a closed-end loan" % name)
        else:
            base = term.min_prepaid
        cap = CTX.multiply(base, Decimal("0.02"))
        if term.flat > cap:
            return ("prepayment-trigger", "high-cost", "%s: flat %s is more than 2%% of %s" % (name, money(term.flat), money(base)))
    return None


def prepayment_rows(loan: Loan) -> Rows:
    rows: Rows = []
    for number, term in enumerate(loan.prepay, 1):
        row = term_row(loan, term, number)
        if row is not None:
            rows.append(row)
    if not rows:
        rows.append(("prepayment-trigger", "info", "not covered: %d prepayment term(s), none beyond month 36 or above 2%%" % len(loan.prepay)))
    return rows


def scope_reason(loan: Loan) -> Optional[Tuple[str, str]]:
    if not loan.dwelling:
        return ("out of scope (not secured by the principal dwelling)", "not covered: not secured by the consumer's principal dwelling")
    if loan.exemption is not None:
        return ("exempt (%s)" % loan.exemption, "exempt: %s, %s" % (loan.exemption, EXEMPTIONS[loan.exemption]))
    if loan.applied < (2014, 1, 10):
        return ("out of scope (before 2014-01-10)", "out of scope: pre-2014 HOEPA test (Treasury benchmark; greater of 8% or indexed $400) not implemented")
    return None


def check_loan(loan: Loan) -> Rows:
    reason = scope_reason(loan)
    if reason is not None:
        return [("scope", "info", reason[1]), ("result", "info", reason[0])]
    rows = apr_rows(loan) + fees_rows(loan) + prepayment_rows(loan)
    fired = [name[:-8] for name in dict.fromkeys(r[0] for r in rows if r[1] == "high-cost")]
    if fired:
        rows.append(("result", "high-cost", "HIGH-COST (%s)" % ", ".join(n for n in fired)))
    elif any(r[1] in ("cannot-test", "error") for r in rows):
        rows.append(("result", "info", "cannot test"))
    else:
        rows.append(("result", "info", "not high-cost"))
    return rows
