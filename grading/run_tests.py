#!/usr/bin/env python3
"""ITCS317 minitok autograder.

Runs the canonical unittest suites, applies grading/weights.json, verifies
that the canonical test files have not been modified, and writes a score
summary (to $GITHUB_STEP_SUMMARY when running in CI, else stdout).

Exit code: 0 always (the score is data, not a build failure), except exit 3
if test-file integrity verification fails — that IS a CI failure.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEIGHTS = json.loads((ROOT / "grading" / "weights.json").read_text())
CHECKSUMS_FILE = ROOT / "grading" / "checksums.json"
LOG_FILE = ROOT / "grading" / ".last_run.txt"

# Make the student package (minitok/) importable regardless of how this
# script is invoked (`python grading/run_tests.py` puts grading/ on sys.path).
sys.path.insert(0, str(ROOT))

CANONICAL_FILES = [
    "tests/test_spec.py",
    "tests/test_regex_compiler.py",
    "tests/test_automata.py",
    "tests/test_tokenizer_cli.py",
    "tests/test_bpe_bonus.py",
    "grading/weights.json",
    ".github/workflows/classroom.yml",
    "grading/run_tests.py",
]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_integrity() -> list[str]:
    """Return a list of tampered files (empty if clean). No-op if the
    checksum manifest is absent on local dev runs; in CI it is required."""
    if not CHECKSUMS_FILE.exists():
        if os.environ.get("GITHUB_ACTIONS") == "true":
            return ["grading/checksums.json (missing)"]
        print("note: grading/checksums.json not found; skipping integrity check")
        return []
    expected = json.loads(CHECKSUMS_FILE.read_text())
    bad = []
    for rel, want in expected.items():
        p = ROOT / rel
        if not p.exists() or sha256(p) != want:
            bad.append(rel)
    return bad


def _node_id_str(raw: str) -> str:
    # 'test_spec.TestSpecLoading.test_x' (ids are relative to tests/)
    return raw[len("tests."):] if raw.startswith("tests.") else raw


def _node_id(case) -> str:
    raw = case.id() if callable(getattr(case, "id", None)) else str(case)
    return _node_id_str(raw)


class _TrackingResult(unittest.TextTestResult):
    """Records which tests actually started running."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.started: set[str] = set()

    def startTest(self, test):
        self.started.add(_node_id(test))
        super().startTest(test)


def _iter_cases(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from _iter_cases(item)
        else:
            yield item


def run_suite(test_file: str, log) -> dict[str, str]:
    """Run one test module; return {node_id: 'pass'|'fail'|'error'|'skip'}.

    Tests that cannot be collected (e.g. the module fails to import) are
    absent from the result and therefore count as 'error' in main()."""
    loader = unittest.TestLoader()
    suite = loader.discover(str(ROOT / "tests"), pattern=Path(test_file).name,
                            top_level_dir=str(ROOT / "tests"))
    # Collect ids BEFORE running: TestSuite.run() drops references to the
    # tests it has executed, so walking the suite afterwards yields None.
    all_nodes = [_node_id(c) for c in _iter_cases(suite)]

    log.write(f"\n===== {test_file} =====\n")
    runner = unittest.TextTestRunner(stream=log, verbosity=2,
                                     resultclass=_TrackingResult)
    result = runner.run(suite)

    # Only tests that actually started can pass; tests skipped over because
    # setUpClass/setUpModule raised never start and count as 'error'.
    out: dict[str, str] = {n: ("pass" if n in result.started else "error")
                           for n in all_nodes}
    for case, _tb in result.failures:
        out[_node_id(case)] = "fail"
    for case, _tb in result.errors:
        if isinstance(case, unittest.case.TestCase):
            out[_node_id(case)] = "error"
        else:
            # Class/module fixture failure (unittest's _ErrorHolder), e.g.
            # "tearDownClass (test_x.TestFoo)": fail every test under it.
            m = re.search(r"\((.+)\)", str(case))
            scope = _node_id_str(m.group(1)) if m else ""
            for n in all_nodes:
                if scope and (n == scope or n.startswith(scope + ".")):
                    out[n] = "error"
    for case, _why in result.skipped:
        out[_node_id(case)] = "skip"
    return out


def main() -> int:
    tampered = verify_integrity()
    if tampered:
        msg = ("INTEGRITY FAILURE: canonical files modified: "
               + ", ".join(tampered))
        print(msg, file=sys.stderr)
        if (GITHUB_SUMMARY := os.environ.get("GITHUB_STEP_SUMMARY")):
            Path(GITHUB_SUMMARY).write_text(f"## ❌ {msg}\n")
        return 3

    base_results: dict[str, str] = {}
    with open(LOG_FILE, "w") as log:
        for tf in ["tests/test_spec.py", "tests/test_regex_compiler.py",
                   "tests/test_automata.py", "tests/test_tokenizer_cli.py"]:
            base_results.update(run_suite(tf, log))
        bonus_results = run_suite("tests/test_bpe_bonus.py", log)

    earned = total = 0
    lines = ["| Test | Result | Points |", "|---|---|---|"]
    for node, pts in WEIGHTS["base"].items():
        status = base_results.get(node, "error")
        got = pts if status == "pass" else 0
        earned += got
        total += pts
        mark = {"pass": "✅", "fail": "❌", "error": "💥", "skip": "⏭️"}[status]
        lines.append(f"| `{node}` | {mark} {status} | {got}/{pts} |")

    bonus_nodes = WEIGHTS["bonus_tests"]
    bonus_passed = sum(1 for n in bonus_nodes if bonus_results.get(n) == "pass")
    bonus_ok = bonus_passed == len(bonus_nodes)

    lines += [
        "",
        f"## Base score (Parts A1–A4): **{earned} / {total}**",
        f"## Bonus tests (BPE from scratch): **{bonus_passed}/{len(bonus_nodes)} passed**"
        + (" — bonus CI gate: PASS ✅" if bonus_ok else " — bonus CI gate: not yet"),
        "",
        "Reminder: Part B (tiktoken report, 30 pts) is graded manually from this repo.",
        "Pairs: keep CONTRIBUTIONS.md up to date. The bonus also requires the Part B",
        "comparison section discussing your scratch BPE vs tiktoken (see README §Bonus).",
    ]
    summary = "\n".join(lines)
    print(summary)

    in_ci = os.environ.get("GITHUB_ACTIONS") == "true"
    details = LOG_FILE.read_text()
    if in_ci:
        print("::group::Test details (failures and tracebacks)")
    print("\n" + details)
    if in_ci:
        print("::endgroup::")
        # The job stays green (the score is data); make the score visible
        # on the run page via annotations instead.
        score = f"Base score {earned}/{total}, bonus {bonus_passed}/{len(bonus_nodes)}"
        if earned == total:
            print(f"::notice title=Autograder score::{score} — all base tests pass")
        else:
            print(f"::warning title=Autograder score::{score} — "
                  f"{sum(1 for n in WEIGHTS['base'] if base_results.get(n) != 'pass')} "
                  "base tests not passing. Open the job summary for details.")

    if (GITHUB_SUMMARY := os.environ.get("GITHUB_STEP_SUMMARY")):
        Path(GITHUB_SUMMARY).write_text("## ITCS317 minitok autograder\n\n" + summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
