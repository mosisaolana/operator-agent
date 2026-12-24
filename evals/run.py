"""Runs every eval case several times and counts a case only when it passes every time (pass^k).

    python -m evals.run --times 3

These cases judge code with a scripted model, so they show that the rules hold and not how well a real model writes.
Real-model results are in evals/results/rehearsals/ and evals/results/weeks/. Writes evals/results/cases.json.
"""
import argparse
import json
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent


def cases() -> list[dict]:
    return yaml.safe_load((HERE / "cases.yaml").read_text(encoding="utf-8"))


def once(tests: set[str]) -> dict[str, bool]:
    """One run of the named tests in fresh folders: test name -> all its variants passed."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        report = Path(tmp) / "r.xml"
        subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-k", " or ".join(sorted(tests)), f"--junitxml={report}"], cwd=HERE.parent, capture_output=True)
        out: dict[str, bool] = {}
        for t in ET.parse(report).getroot().iter("testcase"):
            name = re.sub(r"\[.*", "", t.get("name"))
            out[name] = out.get(name, True) and t.find("failure") is None and t.find("error") is None and t.find("skipped") is None
        return out


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--times", type=int, default=3); a = ap.parse_args()
    every = cases(); tests = {t for c in every for t in c["tests"]}
    runs = [once(tests) for _ in range(a.times)]
    rows = [{**c, "passed": sum(all(r.get(t, False) for t in c["tests"]) for r in runs), "of": a.times} for c in every]
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=HERE, capture_output=True, text=True).stdout.strip()
    kinds = Counter(c["id"][0] for c in rows)
    (HERE / "results" / "cases.json").write_text(json.dumps({"code_after_commit": commit, "times": a.times, "passed_every_time": sum(r["passed"] == r["of"] for r in rows), "cases": len(rows),
                                                             "results": [{k: r[k] for k in ("id", "from", "passed", "of")} for r in rows]}, indent=1) + "\n", encoding="utf-8", newline="\n")
    for r in rows:
        if r["passed"] < r["of"]:
            print(f"{r['passed']}/{r['of']}  {r['id']}  {r['about']}")
    print(f"{sum(r['passed'] == r['of'] for r in rows)} of {len(rows)} cases passed all {a.times} times ({dict(kinds)})")


if __name__ == "__main__":
    main()
