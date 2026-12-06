import io
import json
import os
import unittest
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple, Union

from hoepa_trigger_check.cli import main
from hoepa_trigger_check.model import TABLE
from hoepa_trigger_check.load import load_loans
from hoepa_trigger_check.rules import coverage_rate

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAMPLES = os.path.join(ROOT, "samples")
NL = chr(10)
Doc = Dict[str, Any]


def sample(name: str) -> Doc:
    with open(os.path.join(SAMPLES, name), "r", encoding="utf-8") as handle:
        found: Doc = json.load(handle)
    return found


def loan(lid: str = "L1", **changes: Any) -> Doc:
    base: Doc = {"loan_id": lid, "application_date": "2026-03-02", "threshold_year": 2026, "principal_dwelling": True, "credit_type": "closed_end",
                 "lien": "first", "dwelling_personal_property": False, "exemption": None, "note_amount": "200000.00", "total_loan_amount": "196000.00",
                 "points_and_fees": "1000.00", "rate_terms": {"type": "fixed", "rate": "6.500"}, "coverage_rate": "6.500", "coverage_apr": "7.000",
                 "apor": "6.800", "prepayment_terms": []}
    base.update(changes)
    return base


def term(month: Optional[int], percent: Optional[str] = None, flat: Optional[str] = None, minimum: Optional[str] = None) -> Doc:
    return {"chargeable_until_month": month, "percent_of_prepaid": percent, "flat_amount": flat, "min_amount_prepaid": minimum}


def run(source: Union[Doc, str, bytes], *flags: str) -> Tuple[int, str, str]:
    if isinstance(source, dict):
        source = json.dumps(source if "loans" in source else {"loans": [source]})
    data = source if isinstance(source, bytes) else source.encode("utf-8")
    out, err = io.StringIO(), io.StringIO()
    code = main(list(flags) + ["t.json"], out, err, lambda path: data)
    return code, out.getvalue(), err.getvalue()


def result(out: str, lid: str = "L1") -> str:
    prefix = "t.json:%s result " % lid
    found = [r.split(": ", 1)[1] for r in out.split(NL) if r.startswith(prefix)]
    return found[0]


def rows(out: str, check: str, severity: str, lid: str = "L1") -> List[str]:
    return [r for r in out.split(NL) if r.startswith("t.json:%s %s %s: " % (lid, check, severity))]


def apr_loan(apr: str, **changes: Any) -> Doc:
    return loan(coverage_apr=apr, apor="7.340", **changes)


def fees_loan(note: str, total: str, fees: str, year: int = 2026) -> Doc:
    return loan(note_amount=note, total_loan_amount=total, points_and_fees=fees, threshold_year=year)


class HoepaTests(unittest.TestCase):
    def test_table_has_the_thirteen_published_rows(self) -> None:
        expected = {2014: (20000, 1000), 2015: (20391, 1020), 2016: (20350, 1017), 2017: (20579, 1029), 2018: (21032, 1052), 2019: (21549, 1077),
                    2020: (21980, 1099), 2021: (22052, 1103), 2022: (22969, 1148), 2023: (24866, 1243), 2024: (26092, 1305), 2025: (26968, 1348),
                    2026: (27592, 1380)}
        self.assertEqual({year: (int(a), int(b)) for year, (a, b) in TABLE.items()}, expected)

    def test_table_is_data_not_derived_from_the_cpi_rule(self) -> None:
        self.assertEqual(int(Decimal("26968") * Decimal("1.023")), 27588)
        self.assertNotEqual(27588, int(TABLE[2026][0]))

    def test_coverage_rate_examples(self) -> None:
        def derived(terms: Doc) -> Decimal:
            return coverage_rate(load_loans(json.dumps({"loans": [loan(rate_terms=terms)]}))[0].terms)
        index = {"type": "index", "initial_rate": "2.000", "index_at_rate_set": "3.000", "max_margin": "2.000"}
        self.assertEqual(derived(index), Decimal("5"))
        self.assertEqual(derived(dict(index, initial_rate="6.000")), Decimal("6"))
        self.assertEqual(derived({"type": "index", "initial_rate": "1.000", "index_at_rate_set": "3.500", "max_margin": "4.000"}), Decimal("7.5"))
        self.assertEqual(derived({"type": "index", "initial_rate": "8.000", "index_at_rate_set": "3.500", "max_margin": "4.000"}), Decimal("8"))
        self.assertEqual(derived({"type": "other_variable", "max_rate": "5.000"}), Decimal("5"))

    def test_declared_coverage_rate_that_differs_is_an_error(self) -> None:
        index = {"type": "index", "initial_rate": "2.000", "index_at_rate_set": "3.000", "max_margin": "2.000"}
        code, out, _ = run(loan(rate_terms=index, coverage_rate="2.000"))
        self.assertEqual((code, result(out)), (1, "cannot test"))
        self.assertEqual(rows(out, "apr-trigger", "error"), ["t.json:L1 apr-trigger error: coverage_rate: expected 5.000, stated 2.000"])
        self.assertEqual(run(loan(rate_terms=index, coverage_rate="5.000"))[0], 0)

    def test_first_lien_apr_boundary(self) -> None:
        self.assertEqual(result(run(apr_loan("13.840"))[1]), "not high-cost")
        code, out, _ = run(apr_loan("13.841"))
        self.assertEqual((code, result(out)), (1, "HIGH-COST (apr)"))
        self.assertIn("is 6.501 points over APOR 7.340", rows(out, "apr-trigger", "high-cost")[0])

    def test_subordinate_lien_apr_boundary(self) -> None:
        self.assertEqual(result(run(apr_loan("15.840", lien="subordinate"))[1]), "not high-cost")
        self.assertEqual(result(run(apr_loan("15.841", lien="subordinate"))[1]), "HIGH-COST (apr)")

    def test_personal_property_first_lien_margin_switches_at_50000(self) -> None:
        self.assertEqual(result(run(apr_loan("15.000", dwelling_personal_property=True, note_amount="49999.00", total_loan_amount="49999.00"))[1]), "not high-cost")
        self.assertEqual(result(run(apr_loan("15.000", dwelling_personal_property=True, note_amount="50000.00", total_loan_amount="50000.00"))[1]), "HIGH-COST (apr)")

    def test_points_and_fees_five_percent_tier(self) -> None:
        self.assertEqual(result(run(fees_loan("28000.00", "27000.00", "1350.00"))[1]), "not high-cost")
        code, out, _ = run(fees_loan("28000.00", "27000.00", "1350.01"))
        self.assertEqual((code, result(out)), (1, "HIGH-COST (points-fees)"))
        self.assertIn("limit 1350.00 (5% tier, 2026 threshold 27592.00", rows(out, "points-fees-trigger", "high-cost")[0])

    def test_points_and_fees_dollar_cap_below_the_threshold(self) -> None:
        self.assertEqual(result(run(fees_loan("27591.00", "27591.00", "1380.00"))[1]), "not high-cost")
        self.assertEqual(result(run(fees_loan("27591.00", "27591.00", "1380.01"))[1]), "HIGH-COST (points-fees)")

    def test_points_and_fees_eight_percent_below_the_dollar_cap(self) -> None:
        self.assertEqual(result(run(fees_loan("10000.00", "9600.00", "768.00"))[1]), "not high-cost")
        code, out, _ = run(fees_loan("10000.00", "9600.00", "768.01"))
        self.assertEqual(result(out), "HIGH-COST (points-fees)")
        self.assertIn("limit 768.00", out)

    def test_points_and_fees_fractional_cent_limit_is_unrounded(self) -> None:
        code, out, _ = run(fees_loan("30000.10", "30000.10", "1500.00"))
        self.assertEqual(code, 0)
        self.assertIn("1500.00 do not exceed the limit 1500.005", rows(out, "points-fees-trigger", "info")[0])
        code, out, _ = run(fees_loan("30000.10", "30000.10", "1500.01"))
        self.assertEqual((code, result(out)), (1, "HIGH-COST (points-fees)"))
        self.assertIn("1500.01 exceed the limit 1500.005", rows(out, "points-fees-trigger", "high-cost")[0])
        self.assertEqual(run(fees_loan("10000.07", "10000.07", "800.00"))[0], 0)
        code, out, _ = run(fees_loan("10000.07", "10000.07", "800.01"))
        self.assertEqual((code, result(out)), (1, "HIGH-COST (points-fees)"))
        self.assertIn("800.01 exceed the limit 800.0056", rows(out, "points-fees-trigger", "high-cost")[0])

    def test_threshold_year_changes_the_tier(self) -> None:
        self.assertEqual(result(run(fees_loan("27591.00", "27591.00", "1380.00", 2025))[1]), "HIGH-COST (points-fees)")
        self.assertIn("limit 1379.55 (5% tier, 2025 threshold 26968.00", run(fees_loan("27591.00", "27591.00", "1380.00", 2025))[1])
        self.assertEqual(result(run(fees_loan("27591.00", "27591.00", "1380.00", 2026))[1]), "not high-cost")

    def test_discount_point_exclusion_limits(self) -> None:
        def excluded(undiscounted: Optional[str]) -> Doc:
            return loan(note_amount="200000.00", total_loan_amount="200000.00", apor="7.300", coverage_apr="8.000", discount_points_excluded="4000.00", undiscounted_rate=undiscounted)
        self.assertEqual(result(run(excluded("8.300"))[1]), "not high-cost")
        code, out, _ = run(excluded("8.310"))
        self.assertEqual((code, result(out)), (1, "cannot test"))
        self.assertIn("exceed the allowed 2000.00", rows(out, "points-fees-trigger", "error")[0])
        code, out, _ = run(excluded("9.310"))
        self.assertEqual((code, result(out)), (1, "cannot test"))
        self.assertIn("exceed the allowed 0.00", rows(out, "points-fees-trigger", "error")[0])
        code, out, _ = run(loan(note_amount="10000.30", total_loan_amount="10000.30", points_and_fees="100.00", apor="7.300", coverage_apr="8.000",
                                discount_points_excluded="200.01", undiscounted_rate="8.300"))
        self.assertEqual((code, result(out)), (1, "cannot test"))
        self.assertIn("200.01 exceed the allowed 200.006", rows(out, "points-fees-trigger", "error")[0])
        code, out, _ = run(excluded(None))
        self.assertEqual((code, result(out)), (0, "cannot test"))
        self.assertEqual(len(rows(out, "points-fees-trigger", "cannot-test")), 1)

    def test_heloc_prepayment_examples(self) -> None:
        heloc: Doc = {"credit_type": "open_end", "note_amount": "10000.00", "total_loan_amount": "10000.00", "points_and_fees": "100.00"}
        self.assertEqual(result(run(loan(prepayment_terms=[term(36, None, "500.00")], **heloc))[1]), "HIGH-COST (prepayment)")
        self.assertEqual(result(run(loan(prepayment_terms=[term(120, None, "200.00")], **heloc))[1]), "HIGH-COST (prepayment)")
        big: Doc = {"credit_type": "open_end", "note_amount": "150000.00", "total_loan_amount": "150000.00", "points_and_fees": "100.00"}
        self.assertEqual(result(run(loan(prepayment_terms=[term(36, None, "200.00")], **big))[1]), "not high-cost")
        self.assertEqual(result(run(loan(prepayment_terms=[term(36, None, "200.00")], **heloc))[1]), "not high-cost")

    def test_closed_end_prepayment_percent_and_months(self) -> None:
        self.assertEqual(result(run(loan(prepayment_terms=[term(36, "2.000")]))[1]), "not high-cost")
        self.assertEqual(result(run(loan(prepayment_terms=[term(36, "2.010")]))[1]), "HIGH-COST (prepayment)")
        self.assertEqual(result(run(loan(prepayment_terms=[term(37, "1.000")]))[1]), "HIGH-COST (prepayment)")
        self.assertEqual(result(run(loan(prepayment_terms=[term(None, "1.000")]))[1]), "HIGH-COST (prepayment)")

    def test_closed_end_flat_amount_needs_the_minimum_prepaid(self) -> None:
        code, out, _ = run(loan(prepayment_terms=[term(36, None, "300.00")]))
        self.assertEqual((code, result(out)), (0, "cannot test"))
        self.assertEqual(result(run(loan(prepayment_terms=[term(36, None, "300.00", "20000.00")]))[1]), "not high-cost")
        self.assertEqual(result(run(loan(prepayment_terms=[term(36, None, "400.01", "20000.00")]))[1]), "HIGH-COST (prepayment)")

    def test_zero_charge_prepayment_terms_do_not_trigger(self) -> None:
        for zero_term in (
            term(48, "0.000"),
            term(None, "0.000"),
            term(48, None, "0.00"),
            term(None, None, "0.00"),
            term(48, "0.000", "0.00"),
            term(36, "1.000", "0.00"),
        ):
            code, out, _ = run(loan(prepayment_terms=[zero_term]))
            self.assertEqual((code, result(out)), (0, "not high-cost"))
        self.assertEqual(result(run(loan(prepayment_terms=[term(48, "0.000", "1.00", "20000.00")]))[1]), "HIGH-COST (prepayment)")
        self.assertEqual(result(run(loan(prepayment_terms=[term(48, "1.000", "0.00")]))[1]), "HIGH-COST (prepayment)")

    def test_each_exemption_is_exempt(self) -> None:
        names = {"reverse_mortgage": "(i)", "initial_construction": "(ii)", "hfa_creditor": "(iii)", "usda_502_direct": "(iv)"}
        for name, part in names.items():
            code, out, _ = run(loan(exemption=name, points_and_fees="99999.00"))
            self.assertEqual((code, result(out)), (0, "exempt (%s)" % name))
            self.assertIn("1026.32(a)(2)%s" % part, out)

    def test_not_a_principal_dwelling_is_skipped(self) -> None:
        code, out, _ = run(loan(principal_dwelling=False, points_and_fees="99999.00"))
        self.assertEqual((code, result(out)), (0, "out of scope (not secured by the principal dwelling)"))

    def test_application_date_selects_the_scope(self) -> None:
        code, out, _ = run(loan(application_date="2013-12-31"))
        self.assertEqual((code, result(out)), (0, "out of scope (before 2014-01-10)"))
        self.assertEqual(result(run(loan(application_date="2014-01-09"))[1]), "out of scope (before 2014-01-10)")
        self.assertEqual(result(run(loan(application_date="2014-01-10"))[1]), "not high-cost")

    def test_valid_sample_exits_zero(self) -> None:
        code, out, _ = run(sample("valid.json"))
        self.assertEqual(code, 0)
        self.assertEqual([result(out, name) for name in ("v-fixed", "v-arm", "v-heloc", "v-reverse", "v-hfa")],
                         ["not high-cost", "not high-cost", "not high-cost", "exempt (reverse_mortgage)", "exempt (hfa_creditor)"])
        self.assertTrue(out.endswith("files: 1, loans: 5, high-cost: 0, errors: 0" + NL))

    def test_high_cost_sample_lists_the_fired_triggers(self) -> None:
        code, out, _ = run(sample("high-cost.json"))
        self.assertEqual(code, 1)
        self.assertEqual([result(out, name) for name in ("hc-apr", "hc-fees", "hc-prepay", "hc-two")],
                         ["HIGH-COST (apr)", "HIGH-COST (points-fees)", "HIGH-COST (prepayment)", "HIGH-COST (apr, prepayment)"])
        self.assertTrue(out.endswith("files: 1, loans: 4, high-cost: 4, errors: 0" + NL))

    def test_json_output_has_summary_and_findings(self) -> None:
        code, out, _ = run(sample("high-cost.json"), "--json")
        found = json.loads(out)
        self.assertEqual(code, 1)
        self.assertEqual(found["summary"], "files: 1, loans: 4, high-cost: 4, errors: 0")
        self.assertEqual(found["findings"][0]["loan_id"], "hc-apr")

    def test_invalid_inputs_exit_two(self) -> None:
        missing = loan()
        del missing["note_amount"]
        open_end = loan(credit_type="open_end", note_amount="10000.00", total_loan_amount="9000.00")
        cases = [("{bad", "invalid JSON"), (missing, "loan L1 is missing note_amount"),
                 (loan(threshold_year=2027), "threshold_year must be a whole number from 2014 to 2026"),
                 (loan(points_and_fees="-1.00"), "points_and_fees must be a non-negative string such as 12.50"),
                 (open_end, "loan L1: an open_end loan needs total_loan_amount equal to note_amount"),
                 (loan(exemption="other"), "exemption must be one of reverse_mortgage, initial_construction, hfa_creditor, usda_502_direct"),
                 (loan(prepayment_terms=[term(36)]), "prepayment term 1 needs percent_of_prepaid or flat_amount"),
                 (loan(application_date="2026-02-30"), "application_date is not a valid date from 1990 to 2100")]
        for source, message in cases:
            code, out, err = run(source)
            self.assertEqual((code, out), (2, ""))
            self.assertEqual(err, "error: t.json: %s" % message + NL)

    def test_float_nan_nesting_and_duplicate_ids_exit_two(self) -> None:
        self.assertEqual(run(json.dumps({"loans": [loan()]}).replace('"threshold_year": 2026', '"threshold_year": 2026.5'))[0], 2)
        self.assertEqual(run('{"loans": NaN}')[0], 2)
        self.assertEqual(run("[" * 5000 + "]" * 5000)[0], 2)
        self.assertEqual(run({"loans": [loan(), loan()]})[2], "error: t.json: loan ids must be unique" + NL)

    def test_empty_bad_utf8_and_oversized_files_exit_two(self) -> None:
        self.assertEqual(run("   ")[2], "error: t.json: the file is empty" + NL)
        self.assertEqual(run(b"@" + bytes([255]))[2], "error: t.json: the file is not valid UTF-8" + NL)
        self.assertEqual(run(b" " * 200001)[2], "error: t.json: the file is over 200000 bytes" + NL)

    def test_usage_errors_exit_two(self) -> None:
        out, err = io.StringIO(), io.StringIO()
        self.assertEqual(main(["--nope", "x.json"], out, err), 2)
        self.assertEqual(err.getvalue(), "error: expected [--json] FILE..." + NL)
        self.assertEqual(main([], io.StringIO(), io.StringIO()), 2)
        self.assertEqual(main(["--json", "--json", "x.json"], io.StringIO(), io.StringIO()), 2)

    def test_two_files_report_in_order(self) -> None:
        out, err = io.StringIO(), io.StringIO()
        files = {"a.json": json.dumps(sample("valid.json")).encode(), "b.json": json.dumps(sample("high-cost.json")).encode()}
        code = main(["a.json", "b.json"], out, err, lambda path: files[path])
        text = out.getvalue()
        self.assertEqual(code, 1)
        self.assertLess(text.index("a.json:v-fixed"), text.index("b.json:hc-apr"))
        self.assertTrue(text.endswith("files: 2, loans: 9, high-cost: 4, errors: 0" + NL))


if __name__ == "__main__":
    unittest.main()
