"""Mutate domain model rules in isolated copies and check them with pytest."""

import argparse
import ast
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
MODEL = "domain/models.py"
# The original five regression probes cover code outside the model validators.
SMOKE = (
    (
        "budget-boundary",
        "domain/ranking.py",
        "c.total_rub <= p.budget_rub",
        "c.total_rub < p.budget_rub",
        "tests/test_selection.py::test_hard_constraints",
    ),
    (
        "unknown-nfc",
        "domain/ranking.py",
        "c.nfc_payment is True",
        "c.nfc_payment is not False",
        "tests/test_selection.py::test_hard_constraints",
    ),
    (
        "unavailable-offer",
        "domain/ranking.py",
        "price_matches = c.in_stock and",
        "price_matches =",
        "tests/test_selection.py::test_hard_constraints",
    ),
    (
        "authorization",
        "api/auth.py",
        'if body["role"] != "admin":',
        "if False:",
        "tests/test_api.py::test_role_and_expired_token",
    ),
    (
        "idempotency",
        "adapters/memory.py",
        "if old_digest != fingerprint:",
        "if False:",
        "tests/test_selection.py::test_empty_and_idempotency",
    ),
)
REPLACEMENTS = {
    ast.Eq: ast.NotEq,
    ast.NotEq: ast.Eq,
    ast.Is: ast.IsNot,
    ast.IsNot: ast.Is,
    ast.In: ast.NotIn,
    ast.NotIn: ast.In,
    ast.Lt: ast.LtE,
    ast.LtE: ast.Lt,
    ast.Gt: ast.GtE,
    ast.GtE: ast.Gt,
    ast.Add: ast.Sub,
    ast.Sub: ast.Add,
    ast.And: ast.Or,
    ast.Or: ast.And,
}


def model_mutants(source):
    """One operator per mutant, excluding type hints and model field declarations."""
    tree = ast.parse(source)
    for fn in ast.walk(tree):
        if not isinstance(fn, ast.FunctionDef):
            continue
        for node in ast.walk(fn):
            if isinstance(node, ast.Compare):
                ops = node.ops
            elif isinstance(node, (ast.BoolOp, ast.BinOp, ast.UnaryOp)):
                ops = [node.op]
            else:
                continue
            for index, op in enumerate(ops):
                original = ast.unparse(node)
                if isinstance(op, ast.Not):
                    # Keep the operand's truth value, even for non-boolean fields.
                    operand = node.operand
                    node.operand = ast.UnaryOp(op=ast.Not(), operand=operand)
                elif type(op) in REPLACEMENTS:
                    new = REPLACEMENTS[type(op)]()
                    if isinstance(node, ast.Compare):
                        node.ops[index] = new
                    else:
                        node.op = new
                else:
                    continue
                description = f"{fn.name}:{node.lineno} {original} -> {ast.unparse(node)}"
                yield description, ast.unparse(tree)
                if isinstance(node, ast.Compare):
                    node.ops[index] = op
                else:
                    node.op = op
                    if isinstance(op, ast.Not):
                        node.operand = operand


def run_tests(workdir, targets):
    report = workdir / "report.xml"
    report.unlink(missing_ok=True)
    env = os.environ.copy()
    env.update(
        PYTHONPATH=os.pathsep.join((str(workdir / "src"), env.get("PYTHONPATH", ""))),
        PYTHONDONTWRITEBYTECODE="1",
        PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
        PYTEST_ADDOPTS="",
    )
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-p",
            "pytest_asyncio.plugin",
            "-q",
            "-x",
            "--junitxml=report.xml",
            *targets,
        ],
        cwd=workdir,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    cases = ElementTree.parse(report).findall(".//testcase") if report.exists() else []
    failures = [case.get("name") for case in cases if case.find("failure") is not None]
    if cases and all(case.find("error") is None and case.find("skipped") is None for case in cases):
        if result.returncode == 0 and not failures:
            return None
        if result.returncode == 1 and failures:
            return failures[0]
    raise RuntimeError(f"Invalid pytest run ({result.returncode})\n{result.stdout}\n{result.stderr}")


def check(scope):
    targets = ["tests/test_selection.py", "tests/test_scenarios.py", "-m", "not asyncio"]
    if (ROOT / "tests/unit").is_dir():
        targets.append("tests/unit")
    if scope == "smoke":
        targets = sorted({row[4] for row in SMOKE})
    with TemporaryDirectory() as temp:
        workdir = Path(temp)
        for folder in ("src", "tests"):
            shutil.copytree(ROOT / folder, workdir / folder, ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy(ROOT / "pyproject.toml", workdir)
        baseline = run_tests(workdir, targets)
        if baseline:
            raise RuntimeError(f"Baseline failed: {baseline}")
        package = workdir / "src/techscout"
        if scope == "models":
            path = package / MODEL
            for description, source in model_mutants(path.read_text(encoding="utf-8")):
                path.write_text(source, encoding="utf-8")
                yield description, run_tests(workdir, targets)
        else:
            for label, file, old, new, target in SMOKE:
                path = package / file
                source = path.read_text(encoding="utf-8")
                if source.count(old) != 1:
                    raise RuntimeError(f"Mutation target changed: {label}")
                path.write_text(source.replace(old, new), encoding="utf-8")
                yield label, run_tests(workdir, [target])
                path.write_text(source, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", choices=("models", "smoke"), default="models")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    results = []
    for index, (description, failure) in enumerate(check(args.scope), 1):
        results.append({"id": index, "mutation": description, "killed_by": failure})
        print(f"{index:02d} {failure or 'SURVIVED'} | {description}", flush=True)
    if not results:
        raise RuntimeError("No mutations generated")
    killed = sum(r["killed_by"] is not None for r in results)
    score = 100 * killed / len(results)
    print(f"{args.scope}: {killed}/{len(results)} killed ({score:.2f}%)")
    if args.report:
        args.report.write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    minimum = 100 if args.scope == "smoke" else 70
    return 0 if score >= minimum else 1


if __name__ == "__main__":
    raise SystemExit(main())
