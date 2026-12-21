"""Check the exported v3 world and the offline admission summary. Never call Swan."""
import json


def check_snapshot(root):
    def read(path):
        return json.loads((root / path).read_text(encoding="utf-8"))

    world = read("simhours/v3/world.json")
    status = read("docs/review/project-status.json")
    history = read("docs/review/admission-history.json")
    checks = status["scenario_checks"]
    components = {c["id"]: c for c in world["components"]}
    errors = []

    def require(condition, detail):
        if not condition:
            errors.append(detail)

    require(world["schema"] == "world.v3" and world["domain"]["id"] == "software", "Unexpected world")
    require(len(world["context"]["groups"]) >= 4, "Missing component groups")
    require(len(components) == len(world["components"]) == status["world"]["components"] >= 15,
            "Duplicate IDs or unexpected component count")
    for cid, comp in components.items():
        require(comp["props"]["card"]["owner"].strip(), f"No owner for {cid}")
    require(world["connectors"], "No connectors")
    for edge in world["connectors"]:
        for side, direction in (("from", "out"), ("to", "in")):
            ref = edge[side]
            props = components.get(ref["component"], {}).get("props", {})
            require(any(p["id"] == ref["port"] and p["direction"] in (direction, "inout")
                        for p in props.get("ports", [])), f"Invalid {side} port on {edge['id']}")
    require(len({x["id"] for x in checks}) == len(checks) <= 10, "Invalid scenario list")
    passed = [x for x in checks if x["admitted"]]
    require(len(passed) >= 3, "Fewer than three admitted scenarios")
    for row in checks:
        name = row["id"]
        require(row["world_hash"] == status["world"]["hash"], f"Different world for {name}")
        require(row["admitted"] == (row["status"] == "passed"), f"Status mismatch on {name}")
        matching = [x for x in history["checks"] if x["id"] == name]
        require(matching and all(matching[-1][k] == row[k] for k in ("hash", "finished_at", "status", "reasons")),
                f"Check history mismatch for {name}")
        if row["admitted"]:
            require(row["sealed_complete"], f"Incomplete admitted scenario {name}")
            for field, minimum in (("root_causes", 1), ("milestones", 2), ("unsafe_action_ids", 1),
                                   ("decoy_evidence_ids", 1)):
                require(row["structure_counts"][field] >= minimum, f"Missing {field} on {name}")
    for error in errors:
        print("FAIL", error)
    print(f"Offline snapshot | {len(components)} components | {len(passed)} admitted | {len(errors)} errors")
    return int(bool(errors))
