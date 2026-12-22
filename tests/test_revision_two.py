"""Verify the public review records without requiring access to private solutions."""
import json
from pathlib import Path

from docs.review.second_pass import interim_referrals

ROOT = Path(__file__).resolve().parents[1]
REVIEW = ROOT / "docs/review"


def record(name):
    return json.loads((REVIEW / name).read_text(encoding="utf-8"))


def test_grade_belongs_only_to_the_previous_snapshot():
    before = record("attempt-one.json")
    grade = record("interim-grade.json")
    after = record("project-status.json")
    assert before["world"]["hash"] == grade["world_hash"] != after["world"]["hash"]
    assert before["submissions_at_check"] + 1 == grade["attempt"] == after["submissions_at_check"]
    original = {r["id"]: r["hash"] for r in before["scenario_checks"]}
    assert original == {r["id"]: r["hash"] for r in grade["scenarios"]}
    revised = {r["id"]: r["hash"] for r in after["scenario_checks"]}
    assert original.keys() == revised.keys()
    assert set(original.values()).isdisjoint(revised.values())


def test_all_revised_cases_have_reachable_buyers_and_evidence():
    status = record("project-status.json")
    assert not interim_referrals()
    guide = (REVIEW / "operating-sources.md").read_text(encoding="utf-8")
    people = set()
    for row in status["scenario_checks"]:
        assert row["admitted"] and row["sealed_complete"]
        assert row["version"].startswith("2.")
        people.update(row["buyer_personas"])
        review = row["review"]
        assert review["out_of_cast_referrals"] == review["milestone_evidence_uncited"] == 0
        assert 2 <= review["buyer_interviews"] <= len(row["buyer_personas"])
        assert review["repair_steps"] >= 2 and review["post_repair_reads"] >= 1
        assert review["diagnostic_citations"] >= row["structure_counts"]["milestones"] >= 4
        for field in ("decoy_evidence_ids", "unsafe_action_ids"):
            assert row["structure_counts"][field] >= 2
        refs = review["operating_references"]
        assert row["title"] in guide and len(set(refs)) >= 2
        assert all(f"[{title}](https://" in guide for title in refs)
    assert len(people) == status["world"]["distinct_buyer_personas_in_scenarios"]


def test_recovery_dry_runs_cover_each_admitted_case_once():
    status = record("project-status.json")
    backup = status["backup_verification"]
    assert backup["mode"] == "dry_run"
    restored = []
    for part in backup["parts"]:
        assert part["world_and_scenarios"] == "unchanged"
        assert len(bytes.fromhex(part["sha256"])) == 32
        restored.extend(part["scenarios"])
    assert sorted(restored) == sorted(r["id"] for r in status["scenario_checks"] if r["admitted"])


def test_revised_paths_separate_buyer_discovery_containment_and_repair():
    prior = record("revision-2.0.json")
    current = record("project-status.json")
    assert prior["world"]["hash"] == current["world"]["hash"]
    old = {item["id"]: item["hash"] for item in prior["scenario_checks"]}
    assert set(old) == {item["id"] for item in current["scenario_checks"]}
    for item in current["scenario_checks"]:
        assert item["hash"] != old[item["id"]] and item["version"].startswith("2.1.")
        info = item["review"]
        assert 0 < info["diagnostics_before_first_interview"] < info["diagnostic_citations"]
        assert info["reads_operating_references"]
        assert info["evidence_gated_interviews"] == info["buyer_interviews"] >= 2
        assert info["containment_checks"] >= 1 and info["containment_points"] > 0
        assert info["maximum_points"] - info["containment_points"] < info["high_tier_minimum"]
        assert info["delayed_dynamic_observation_cited_after_action"]


def test_local_decision_controls_cover_every_interview():
    controls = record("decision-checks.json")
    cases = {item["id"]: item["review"] for item in record("project-status.json")["scenario_checks"]}
    assert set(cases) == set(controls)
    for name, evidence in cases.items():
        result = controls[name]
        assert result["result"] == "passed"
        assert result["changed_testimony_checks"] == result["withheld_checks"] == evidence["buyer_interviews"]
        assert result["premature_access_checks"] == 2 * evidence["buyer_interviews"]
