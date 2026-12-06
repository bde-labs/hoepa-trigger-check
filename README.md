# hoepa-trigger-check

Test whether a made-up mortgage meets the federal HOEPA high-cost triggers.

[![Checks](https://github.com/bde-labs/hoepa-trigger-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/hoepa-trigger-check/actions/workflows/checks.yml) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

## Quickstart

Run directly with `uvx` or install with `pipx` (Python 3.9+, zero dependencies):

```sh
# Run without installing. Pass a file on your machine.
uvx --from git+https://github.com/bde-labs/hoepa-trigger-check hoepa-trigger-check path/to/loans.json

# Or install as a CLI command, then pass a local file
pipx install git+https://github.com/bde-labs/hoepa-trigger-check
hoepa-trigger-check path/to/loans.json

# Or clone the repository and run on a bundled sample
git clone https://github.com/bde-labs/hoepa-trigger-check.git && cd hoepa-trigger-check
python3 -B -m hoepa_trigger_check samples/valid.json
```

`uvx` and `pipx` do not ship the bundled samples. Pass a file that already exists on your machine. After you clone the repository, the bundled sample prints:

```
samples/valid.json:v-fixed apr-trigger info: not covered: coverage APR 7.000 is 0.200 points over APOR 6.800 (trigger: more than 6.5)
samples/valid.json:v-fixed points-fees-trigger info: not covered: points and fees 7000.00 do not exceed the limit 9800.00 (5% tier, 2026 threshold 27592.00, note 200000.00)
samples/valid.json:v-fixed prepayment-trigger info: not covered: 0 prepayment term(s), none beyond month 36 or above 2%
samples/valid.json:v-fixed result info: not high-cost
samples/valid.json:v-arm apr-trigger info: not covered: coverage APR 7.000 is 0.200 points over APOR 6.800 (trigger: more than 6.5)
samples/valid.json:v-arm points-fees-trigger info: not covered: points and fees 7000.00 do not exceed the limit 9800.00 (5% tier, 2026 threshold 27592.00, note 200000.00)
samples/valid.json:v-arm prepayment-trigger info: not covered: 1 prepayment term(s), none beyond month 36 or above 2%
samples/valid.json:v-arm result info: not high-cost
samples/valid.json:v-heloc apr-trigger info: not covered: coverage APR 7.000 is 0.200 points over APOR 6.800 (trigger: more than 6.5)
samples/valid.json:v-heloc points-fees-trigger info: not covered: points and fees 1000.00 do not exceed the limit 7500.00 (5% tier, 2026 threshold 27592.00, note 150000.00)
samples/valid.json:v-heloc prepayment-trigger info: not covered: 1 prepayment term(s), none beyond month 36 or above 2%
samples/valid.json:v-heloc result info: not high-cost
samples/valid.json:v-reverse scope info: exempt: reverse_mortgage, 1026.32(a)(2)(i)
samples/valid.json:v-reverse result info: exempt (reverse_mortgage)
samples/valid.json:v-hfa scope info: exempt: hfa_creditor, 1026.32(a)(2)(iii)
samples/valid.json:v-hfa result info: exempt (hfa_creditor)
files: 1, loans: 5, high-cost: 0, errors: 0
```

An offline tester that says whether a **made-up** mortgage would count as a federal high-cost mortgage under HOEPA (Regulation Z, 12 CFR 1026.32(a)), and why.

**This is an engineering demo on made-up data. It is not legal advice and not a compliance review.** A "not high-cost" result does not mean a loan complies with any law. State high-cost laws are not tested.

## Run it

From this folder:

    python3 -B -m hoepa_trigger_check [--json] FILE...
    bash check

Standard library only, Python 3.9 or later, `decimal.Decimal` for all money and rates, no network. The tool only reads files.

## Input

Each file is JSON `{"loans": [...]}`. A loan has `loan_id`, `application_date`, `threshold_year`, `principal_dwelling`, `credit_type` (closed_end or open_end), `lien` (first or subordinate), `dwelling_personal_property`, `exemption`, `note_amount`, `total_loan_amount`, `points_and_fees`, `rate_terms`, `coverage_rate`, `coverage_apr`, `apor` and `prepayment_terms`; optionally `discount_points_excluded` with `undiscounted_rate`. Money and rates are decimal strings.

Points and fees, the total loan amount, the coverage APR and the APOR are **inputs**: the tool does not classify fees, compute an APR or download tables. `threshold_year` is an input too: the caller says which year's figures apply, because which transaction date selects the year is not decided here.

## What it checks

1. **scope**: loans not secured by the principal dwelling, the four exemptions (reverse mortgage, initial construction, HFA creditor, USDA Section 502 Direct) and applications before 2014-01-10 are skipped with an info line.
2. **apr-trigger**: the coverage rate is derived (fixed rate; the larger of the initial rate and index plus the highest margin; or the highest possible rate), and the coverage APR is compared with the APOR: more than 6.5 points, or more than 8.5 for a subordinate lien or a small personal-property first lien. Equal is not covered.
3. **points-fees-trigger**: the tier is picked on the note amount against the year's threshold and the percentage is applied to the total loan amount: 5% at or above the threshold, else the lesser of 8% or the year's dollar trigger. Discount points are excluded only within the allowance that the undiscounted rate permits.
4. **prepayment-trigger**: a penalty that can be charged after month 36, or above 2% of the amount prepaid. Exactly 36 months and exactly 2% are not covered.

Output is one line per finding, `<file>:<loan_id> <check> <severity>: <message>`, a result line per loan and a summary. Exit 1 if any loan is high-cost or has an error, 0 otherwise, 2 for unreadable or invalid input.

## Limits

The threshold table (2014 to 2026) is data, not derived from the CPI rule. The Federal Register preamble says total loan amount picks the tier, while the regulation and its comment say the note amount; this tool follows the regulation and a test pins it. Not covered: the pre-2014 test, the Title I rate substitute, HOEPA disclosures and restrictions, and state laws.

## Contributing

Bug reports and sanitized fixtures are welcome. Open an [issue](https://github.com/bde-labs/hoepa-trigger-check/issues) or start a [discussion](https://github.com/bde-labs/hoepa-trigger-check/discussions). Run `bash check` from the repository root to verify all tests offline.
