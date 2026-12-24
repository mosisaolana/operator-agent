"""Judges several versions of our code with the six interim scenarios, several times each (pass^k).

    python -m evals.interim --times 5 --versions d6befd2 3acd9ce bfaa616 13b4a46 now

Every version is checked out into its own temporary folder; `now` is the code you are looking at. No model is called.
A case passes only when every check in it holds in every run. Writes evals/results/interim.json and prints the table.
"""
import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT, HERE = Path(__file__).resolve().parents[1], Path(__file__).resolve().parent


def judge(folder: Path, times: int) -> dict:
    r = subprocess.run([sys.executable, str(HERE / "interim_probe.py"), str(folder), str(times)], capture_output=True, text=True, cwd=folder)
    if r.returncode:
        raise SystemExit(r.stderr[-2000:])
    return json.loads(r.stdout)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--times", type=int, default=5); ap.add_argument("--versions", nargs="+", default=["now"])
    ap.add_argument("--out", default=str(HERE / "results" / "interim.json")); a = ap.parse_args()
    results = {}
    for v in a.versions:
        if v == "now":
            results[v] = judge(ROOT, a.times)
            continue
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            subprocess.run(["git", "-C", str(ROOT), "worktree", "add", "--detach", f"{tmp}/code", v], check=True, capture_output=True)
            try:
                results[v] = judge(Path(tmp) / "code", a.times)
            finally:
                subprocess.run(["git", "-C", str(ROOT), "worktree", "remove", "--force", f"{tmp}/code"], capture_output=True)
    checks = {(case, c): None for r in results.values() for case, runs in r.items() for run in runs for c in run if c != "error"}
    table = [{"case": case, "check": c, **{v: f"{sum(run.get(c, False) for run in r[case])}/{a.times}" for v, r in results.items()}} for case, c in checks]
    passed = {v: sum(all(ok for run in runs for c, ok in run.items() if c != "error") for runs in r.values()) for v, r in results.items()}
    Path(a.out).write_text(json.dumps({"times": a.times, "cases_passed_every_time": passed, "checks": table}, indent=1) + "\n", encoding="utf-8")
    for row in table:
        print("  ".join(row[v] for v in results), "", row["case"], "|", row["check"])
    print("cases passed every time:", ", ".join(f"{v} {n}/6" for v, n in passed.items()))


if __name__ == "__main__":
    main()
