import json
from pathlib import Path

from evals.interim import judge

ROOT = Path(__file__).resolve().parents[1]


def test_all_six_interim_scenarios_hold_in_our_code():
    result = judge(ROOT, 2)
    assert len(result) == 6 and all(ok is True for runs in result.values() for run in runs for ok in run.values()), result


def test_the_failure_table_matches_its_results():
    saved = json.loads((ROOT / "evals/results/interim.json").read_text(encoding="utf-8"))
    text = (ROOT / "FAILURES.md").read_text(encoding="utf-8")
    assert saved["cases_passed_every_time"] == {"d6befd2": 0, "3acd9ce": 0, "bfaa616": 5, "13b4a46": 5, "now": 6}
    assert "**0 of 6** | **0 of 6** | **5 of 6** | **6 of 6**" in text
