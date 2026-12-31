"""Enforce independent statement and branch thresholds on coverage.py JSON."""

import json
from pathlib import Path
import sys


def main(report):
    totals = json.loads(Path(report).read_text(encoding="utf-8"))["totals"]
    checks = [
        ("Statements", totals["covered_lines"], totals["num_statements"], 95),
        ("Branches", totals["covered_branches"], totals["num_branches"], 85),
    ]
    passed = True
    for name, covered, total, minimum in checks:
        if total <= 0:
            raise ValueError(f"Empty coverage report for {name}")
        ok = covered * 100 >= total * minimum
        print(
            f"{name}: {covered}/{total} ({100 * covered / total:.2f}%), minimum {minimum}%"
            f" — {'PASS' if ok else 'FAIL'}"
        )
        passed = passed and ok
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
