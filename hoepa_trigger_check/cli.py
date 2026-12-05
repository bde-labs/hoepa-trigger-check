import json
import sys
from typing import Callable, List, NamedTuple, Optional, TextIO

from .load import load_loans
from .model import MAX_FILE_BYTES, Finding, InputError
from .rules import check_loan

USAGE = "expected [--json] FILE..."
Reader = Callable[[str], bytes]
NL = chr(10)


class Options(NamedTuple):
    as_json: bool
    files: List[str]


def read_file(path: str) -> bytes:
    try:
        with open(path, "rb") as handle:
            return handle.read(MAX_FILE_BYTES + 1)
    except OSError:
        raise InputError("cannot read the file")


def parse_args(argv: List[str]) -> Options:
    as_json = False
    files: List[str] = []
    for arg in argv:
        if arg == "--json" and not as_json:
            as_json = True
        elif arg.startswith("--"):
            raise InputError(USAGE)
        else:
            files.append(arg)
    if not files:
        raise InputError(USAGE)
    return Options(as_json, files)


def decode(raw: bytes) -> str:
    if len(raw) > MAX_FILE_BYTES:
        raise InputError("the file is over %d bytes" % MAX_FILE_BYTES)
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise InputError("the file is not valid UTF-8")
    text = text[1:] if text.startswith(chr(0xFEFF)) else text
    if text.strip() == "":
        raise InputError("the file is empty")
    return text


def main(argv: List[str], out: Optional[TextIO] = None, err: Optional[TextIO] = None, reader: Reader = read_file) -> int:
    out = out if out is not None else sys.stdout
    err = err if err is not None else sys.stderr
    current = ""
    found: List[Finding] = []
    count = 0
    try:
        options = parse_args(argv)
        for path in options.files:
            current = path
            for loan in load_loans(decode(reader(path))):
                count += 1
                found.extend(Finding(path, loan.loan_id, c, s, m) for c, s, m in check_loan(loan))
    except InputError as problem:
        err.write("error: %s%s%s" % (current + ": " if current else "", problem, NL))
        return 2
    high = sum(1 for f in found if f.check == "result" and f.severity == "high-cost")
    errors = sum(1 for f in found if f.severity == "error")
    line = "files: %d, loans: %d, high-cost: %d, errors: %d" % (len(options.files), count, high, errors)
    if options.as_json:
        rows = [{"file": f.file, "loan_id": f.loan_id, "check": f.check, "severity": f.severity, "message": f.message} for f in found]
        out.write(json.dumps({"summary": line, "findings": rows}, indent=2) + NL)
    else:
        out.write("".join("%s:%s %s %s: %s" % (f.file, f.loan_id, f.check, f.severity, f.message) + NL for f in found) + line + NL)
    return 1 if high or errors else 0


def main_cli() -> int:
    return main(sys.argv[1:])
