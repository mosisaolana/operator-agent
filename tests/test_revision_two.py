"""Verify the public review records without requiring access to private solutions."""
import json
from pathlib import Path

from docs.review.second_pass import interim_referrals

ROOT = Path(__file__).resolve().parents[1]
REVIEW = ROOT / "docs/review"


def record(name):
    return json.loads((REVIEW / name).read_text(encoding="utf-8"))


def test_first_grade_belongs_to_the_original_snapshot():
    before = record("attempt-one.json")
    grade = record("interim-grade.json")
    after = record("revision-2.2.json")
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
        assert row["version"].startswith("3.")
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
    prior = record("revision-2.2.json")
    current = record("project-status.json")
    assert prior["world"]["hash"] == current["world"]["hash"]
    old = {item["id"]: item["hash"] for item in prior["scenario_checks"]}
    assert set(old) == {item["id"] for item in current["scenario_checks"]}
    for item in current["scenario_checks"]:
        assert item["hash"] != old[item["id"]] and item["version"].startswith("3.0.")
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
        assert result["premature_access_checks"] == 1 + evidence["case_audit"]["second_interview_required_records"]
        for key in ("wrong_role_checks", "unrelated_question_checks", "changed_topic_checks",
                    "inconsistent_statement_checks"):
            assert result[key] == evidence["buyer_interviews"]


def test_decisions_use_evidence_before_filing():
    status = record("project-status.json")
    for row in status["scenario_checks"]:
        info = row["review"]
        checks = info["case_audit"]
        assert checks["initial_gate_reads"] == checks["gates_confirmed_after_repair"] == info["containment_checks"]
        assert checks["final_reads_before_citation"] and checks["reads_after_finding"] == 0
        assert checks["named_interviewees_in_ask"] == 0 and checks["referral_in_first_answer"]
        assert checks["second_interview_required_records"] >= 2
        assert checks["distinct_delayed_monitors"] >= 2
        assert "tests/test_incident_outcomes.py#L" in checks["outcome_test"]
        line = int(checks["outcome_test"].split("#L")[-1].split("-")[0])
        test_file = (ROOT / "tests/test_incident_outcomes.py").read_text(encoding="utf-8")
        assert test_file.splitlines()[line - 1].startswith("def test_")


def test_reply_hold_has_matching_work_and_a_second_route():
    audit = next(i["review"]["case_audit"] for i in record("project-status.json")["scenario_checks"]
                 if i["id"] == "reply-authority")
    queue = audit["review_queue"]
    assert not queue["engaged_at_page"]
    assert queue["source_matched_by_hold"] == ["automated"]
    assert all(queue["scheduled_after_page"][source] > 0 for source in ("automated", "manual"))


def test_second_grade_is_pinned_to_v22_only():
    live = record("project-status.json")
    prior = record("revision-2.2.json")
    second = record("attempt-two.json")
    assert live["submissions_at_check"] == second["submission"] == 2
    assert second["world"] == live["world"]["hash"] == prior["world"]["hash"]
    assert {r["hash"] for r in second["cases"]} == {r["hash"] for r in prior["scenario_checks"]}
    assert {r["hash"] for r in second["cases"]}.isdisjoint(r["hash"] for r in live["scenario_checks"])
    assert all(r["public_source_and_outline_verified"] for r in second["cases"])
    assert second["grade"] == 66 and second["grade_status"] == "final"


def test_each_public_case_has_an_indexed_verification_path():
    records = record("challenge-3.0.json")
    previous = {x["id"]: x["scores"]["sealed_half"] for x in record("attempt-two.json")["cases"]}
    live = record("project-status.json")["scenario_checks"]
    assert set(records) == set(previous) == {x["id"] for x in live}
    for case in live:
        name = case["id"]
        result = records[name]
        evidence = case["review"]["public_check"]
        assert evidence["all_exhibits_in_outline"] and evidence["verified_announcement"]
        assert evidence["matched_items"] == result["public_items"]
        assert evidence["scoring_parameters_unchanged"]
        assert evidence["prior_answer_and_rubric_unchanged"] == (previous[name] == 100)
        assert result["indexed_exhibits"] == ["ev-desk", "ev-confirm", "ev-watch", "ev-practice"]
        assert result["confirmation_position"] == 2
        assert result["distinct_milestone_exhibits"] == result["cited_before_filing"]
        assert result["first_reference"].startswith("https://")
        if previous[name] != 100:
            assert result["pressure_precedes_report"]
            assert result["reused_across_milestones"] == 0
        assert len(result["negative_controls"]) >= 7
        assert set(result["negative_controls"].values()) == {"rejected"}
