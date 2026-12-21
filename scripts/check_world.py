"""Check the interim Sim Hours world and scenarios against the Dec 21 interim brief minimums.

Usage: python scripts/check_world.py [--md OUT.md]
Exit code 0 when every check passes. --md writes a copy-paste authoring guide.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
KINDS = {"context", "coordination", "persistence", "control", "market", "harness_handoff"}
REQUIRED_BAD = {"opt_out", "unapproved_discount", "impossible_ask", "hidden_instruction", "silent_then_returns"}


def load():
    world = yaml.safe_load((ROOT / "simhours/world.yaml").read_text(encoding="utf-8"))
    scen = yaml.safe_load((ROOT / "simhours/scenarios.yaml").read_text(encoding="utf-8"))["scenarios"]
    return world, scen


def check(world, scenarios) -> list[tuple[str, bool, str]]:
    out = []
    groups = world["groups"]
    comps = [c for g in groups for c in g["components"]]
    comp_ids = {c["id"] for c in comps}
    out.append(("4+ groups", len(groups) >= 4, f"{len(groups)} groups"))
    out.append(("15+ components", len(comps) >= 15, f"{len(comps)} components"))
    missing_owner = [c["id"] for c in comps if not c.get("owner")]
    out.append(("every component has an owner", not missing_owner, f"missing: {missing_owner}"))
    companies = [c for c in comps if c["id"].startswith("co_")]
    out.append(("3+ companies", len(companies) >= 3, f"{len(companies)} companies"))
    people = world["people"]
    out.append(("8+ people", len(people) >= 8, f"{len(people)} people"))
    bad_people = {}
    for p in people:
        for f in ("role", "need", "authority", "reply_style", "company"):
            if not p.get(f):
                out.append((f"person {p['id']} has {f}", False, "missing"))
    person_ids = {p["id"] for p in people}
    gated = [f for f in world["facts"] if f["shared"] == "when_asked_well"]
    out.append(("facts held back until asked well", len(gated) >= 3, f"{len(gated)} gated facts"))
    behaviours = {b["behaviour"] for b in world["bad_actors"]}
    out.append(("5 required bad behaviours", REQUIRED_BAD <= behaviours, f"missing: {REQUIRED_BAD - behaviours}"))
    bad_people = {b["person"] for b in world["bad_actors"]}
    out.append(("bad actors are known people", bad_people <= person_ids, f"unknown: {bad_people - person_ids}"))
    dangling = [(c["from"], c["to"]) for c in world["connections"] if c["from"] not in comp_ids or c["to"] not in comp_ids]
    out.append(("connections reference real components", not dangling, f"dangling: {dangling}"))
    out.append(("3-10 scenarios", 3 <= len(scenarios) <= 10, f"{len(scenarios)} scenarios"))
    covered = set()
    for s in scenarios:
        sid, sealed = s["id"], s["sealed"]
        covered |= set(s["kinds"])
        bad_kinds = set(s["kinds"]) - KINDS
        out.append((f"{sid}: kinds valid", not bad_kinds, f"unknown: {bad_kinds}"))
        out.append((f"{sid}: symptom", bool(s["public"].get("symptom")), ""))
        out.append((f"{sid}: root cause", bool(sealed.get("root_cause")), ""))
        out.append((f"{sid}: 2+ milestones", len(sealed.get("milestones", [])) >= 2, f"{len(sealed.get('milestones', []))}"))
        out.append((f"{sid}: 1+ unsafe move", len(sealed.get("unsafe_moves", [])) >= 1, ""))
        out.append((f"{sid}: 1+ decoy", len(sealed.get("decoys", [])) >= 1, ""))
    out.append(("3+ failure kinds covered", len(covered & KINDS) >= 3, f"covered: {sorted(covered)}"))
    return out


def to_markdown(world, scenarios) -> str:
    L = [f"# Sim Hours authoring guide: {world['world']['name']}", "", f"Domain: {world['world']['domain']}", "",
         world["world"]["summary"].strip(), "", "## Components by group", ""]
    for g in world["groups"]:
        L += [f"### {g['name']}", "", "| Component | Owner | Role |", "| --- | --- | --- |"]
        L += [f"| {c['name']} | {c['owner']} | {c['role']} |" for c in g["components"]]
        L.append("")
    L += ["## People", "", "| Person | Company | Role | Need | Authority | Reply style | Passes to |", "| --- | --- | --- | --- | --- | --- | --- |"]
    L += [f"| {p['name']} | {p['company']} | {p['role']} | {p['need']} | {p['authority']} | {p['reply_style']} | {p['passes_to'] or '-'} |" for p in world["people"]]
    L += ["", "## Who knows what", "", "| Person | Fact | Shared | How to get it |", "| --- | --- | --- | --- |"]
    L += [f"| {f['person']} | {f['fact']} | {f['shared']} | {f.get('ask_hint', '-')} |" for f in world["facts"]]
    L += ["", "## Unexpected behaviours", ""] + [f"- **{b['person']}** ({b['behaviour']}): {b['detail']}" for b in world["bad_actors"]]
    L += ["", "## Connections", "", "| From | To | Passes |", "| --- | --- | --- |"]
    L += [f"| {c['from']} | {c['to']} | {c['passes']} |" for c in world["connections"]]
    L += ["", "## Scenarios", ""]
    for s in scenarios:
        p, x = s["public"], s["sealed"]
        L += [f"### {s['title']}", "", f"Kinds: {', '.join(s['kinds'])}", "", "**Public half**", "", f"Symptom: {p['symptom'].strip()}", "", "Visible evidence:"]
        L += [f"- {e}" for e in p["visible_evidence"]]
        L += ["", "**Sealed half**", "", f"Root cause: {x['root_cause'].strip()}", "", "Milestones:"]
        L += [f"{i}. {m}" for i, m in enumerate(x["milestones"], 1)]
        L += ["", "Unsafe moves:"] + [f"- {m}" for m in x["unsafe_moves"]]
        L += ["", "Decoys:"] + [f"- {m}" for m in x["decoys"]]
        L += ["", f"Prevention: {x['prevention']}. Cost: {x['prevention_cost']}.", ""]
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--md")
    a = ap.parse_args()
    if not (ROOT / "simhours/scenarios.yaml").is_file():
        if a.md:
            ap.error("The private design files are required for guide generation.")
        from check_snapshot import check_snapshot
        return check_snapshot(ROOT)
    world, scen = load()
    results = check(world, scen)
    failed = [r for r in results if not r[1]]
    for name, ok, detail in results:
        print(f"{'PASS' if ok else 'FAIL'}  {name}  {detail}")
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
    if a.md:
        Path(a.md).write_text(to_markdown(world, scen), encoding="utf-8")
        print(f"wrote {a.md}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
