"""Inspect the pinned private v2.1, v2.2 or v3.0 export outside Git. Print only aggregated observations.

The scripts executed below are from the pinned export. Changes are limited to
copies of the private fixtures in a temporary directory. No calls to Sim Hours.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import zipfile

PREVIOUS = "7794b5c936dc8d90d0480caa76dd6b0d68439e022ff90612e77078c110698dcc"
SECOND = "9066446986ba120a348d29d7baaef0a0750d12e2d5be5625fda4c24bee044e7f"
CURRENT = "8658b0a291d027e725c5894a32205d08212f73a11ee05b1d01b3f812b97a1a5e"
HERE = Path(__file__).resolve().parent


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def invoke(root, script, *args):
    return subprocess.run([sys.executable, "-B", "-X", "utf8", script, *args],
                          cwd=root, capture_output=True, timeout=45)


def inspect(root, current=False, legacy=False):
    status = load(HERE / ("revision-2.2.json" if legacy else ("project-status.json" if current else "revision-2.1.json")))
    if status != load(root / "evidence/project-status.json"):
        raise ValueError("Different assignment snapshot")
    if invoke(root, "verify.py").returncode:
        raise ValueError("Original did not verify")
    practice = invoke(root, "practice.py", "--check")
    if practice.returncode or json.loads(practice.stdout) != load(HERE / ("decision-checks-2.2.json" if legacy else ("decision-checks.json" if current else "decision-checks-2.1.json"))):
        raise ValueError("Different practice results")
    if current and not legacy:
        timeline = invoke(root, "timeline.py")
        if timeline.returncode or json.loads(timeline.stdout) != load(HERE / "timeline-3.0.json"):
            raise ValueError("Changed timeline audit")
        challenge = invoke(root, "challenge.py")
        if challenge.returncode or json.loads(challenge.stdout) != load(HERE / "challenge-3.0.json"):
            raise ValueError("Changed public-record audit")
    world = load(root / "current/world.yaml")
    props = {c["id"]: c["props"] for c in world["components"]}
    rows = {}
    files = {}
    for directory in sorted((root / "current/scenarios").iterdir()):
        source = directory / "scenario.yaml"
        case = load(source)
        title = case["title"]
        steps = load(directory / "rubric.yaml")["oracle_trajectory"]
        evidence = {v["id"]: v for v in case["evidence"]}
        page = next(b["at"]["t_virtual_ms"] for b in case["beats"] if b["effect"]["type"] == "solver.page")
        holds = []
        for action in case["actions"]:
            effect = action["effect"]
            if effect["type"] != "gate.set" or effect["params"]["engaged"] != 1:
                continue
            changed_at = next((i for i, t in enumerate(steps) if t["tool"] == "execute_action"
                               and t["args"]["action_id"] == action["id"]), None)
            if changed_at is None:
                continue
            gate = effect["params"]["component_id"]
            info = props[gate]
            state = info["engaged"]
            store = props[info["target"]].get("source")
            sources = []
            for beat in sorted(case["beats"], key=lambda b: b["at"]["t_virtual_ms"]):
                event = beat["effect"]
                params = event["params"]
                if event["type"] == "gate.set" and params["component_id"] == gate and beat["at"]["t_virtual_ms"] <= page:
                    state = params["engaged"]
                if event["type"] == "store.enqueue" and params["component_id"] == store:
                    sources.append(params["attrs"]["source"])
            view = next(i for i, step in enumerate(steps) if step["tool"] == "read_evidence"
                        and evidence[step["args"]["evidence_id"]]["component_id"] == gate
                        and evidence[step["args"]["evidence_id"]]["generator"]["name"] == "gate.state")
            holds.append(dict(gate=gate, configured_on_at_page=bool(state), first_gate_read_after_action=view > changed_at,
                              explicit_enqueue_beats=len(sources),
                              matching_source_beats=sum(x in info["holds"]["source"] for x in sources)))
        finding = next(i for i, step in enumerate(steps) if step["tool"] == "submit_finding")
        late = [x["args"]["evidence_id"] for x in steps[finding+1:] if x["tool"] == "read_evidence"]
        asked = [x["args"]["persona_id"] for x in steps if x["tool"] == "ask_person"]
        people = {p["id"]: p for p in case["personas"]}
        question = case["brief"]["fields"]["ask"].lower()
        named = sum(people[p]["display_name"].split()[0].lower() in question for p in asked)
        rows[title] = dict(gates=holds, reads_after_finding=len(late), distinct_late_channels=len(set(late)),
                           later_citation_or_finding=any(t["tool"] in ("submit_finding", "cite") for t in steps[finding+1:]),
                           buyers_asked=len(asked), interviewed_buyers_named_in_brief=named)
        files[source] = (source.read_bytes(), set(asked))
    if sorted(rows) != sorted(r["title"] for r in status["scenario_checks"]):
        raise ValueError("Case mismatch")
    controls = {}
    for mode in ("withhold_content", "unmatched_question_topics"):
        count = 0
        for path, (original, asked) in files.items():
            changed = json.loads(original)
            for person in changed["personas"]:
                if person["id"] not in asked:
                    continue
                count += 1
                if mode == "withhold_content":
                    person["facts"][2]["text"] = "I do not have that information."
                else:
                    person["disclosure"][2]["when_asked_about"] = ["mismatched-topic"]
            path.write_text(json.dumps(changed, ensure_ascii=False), encoding="utf-8")
        result = invoke(root, "practice.py", "--check")
        controls[mode] = dict(edited_facts=count, unchanged_practice_output=result.stdout == practice.stdout,
                              practice_exit=result.returncode, integrity_rejected_change=invoke(root, "verify.py").returncode != 0)
        for path, (original, _) in files.items():
            path.write_bytes(original)
    if current:
        # Test each interrupted interview on its own so an earlier error cannot mask a failure.
        for mode in ("missing_statement", "topic_substitution", "missing_exhibit"):
            changes = rejected = 0
            for path, (original, asked) in files.items():
                for who in sorted(asked):
                    changed = json.loads(original)
                    person = next(p for p in changed["personas"] if p["id"] == who)
                    if mode == "missing_statement":
                        person["facts"][2]["text"] = "I do not have that information."
                    elif mode == "topic_substitution":
                        person["disclosure"][2]["when_asked_about"] = ["unrelated"]
                    else:
                        person["facts"][2]["requires_evidence_ids"].pop()
                    path.write_text(json.dumps(changed, ensure_ascii=False), encoding="utf-8")
                    try:
                        test = invoke(root, "practice.py", "--check")
                        changes += 1
                        rejected += int(test.returncode == 1 and b"ValueError:" in test.stderr)
                    finally:
                        path.write_bytes(original)
            controls[mode] = dict(single_mutations=changes, rejected=rejected)
            if rejected != changes or not changes:
                raise ValueError("Missed change: " + mode)
    if invoke(root, "verify.py").returncode:
        raise ValueError("Restored copy did not verify")
    return dict(verified_original=True, verified_restored_copy=True, static_inventory=rows,
                practice_negative_controls=controls)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("backup", type=Path)
    data = parser.parse_args().backup.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if digest not in (PREVIOUS, SECOND, CURRENT):
        raise ValueError("Expected the v2.1, v2.2 or v3.0 backup. Refusing to run a different file.")
    with TemporaryDirectory() as temporary, zipfile.ZipFile(io.BytesIO(data)) as bundle:
        bundle.extractall(temporary)
        print(json.dumps(inspect(Path(temporary), current=digest != PREVIOUS, legacy=digest == SECOND), indent=2, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
