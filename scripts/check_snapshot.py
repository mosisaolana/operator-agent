"""Check the exported v3 world and the offline admission summary. Never call Swan."""
import hashlib
import json

import yaml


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
    meta = status["world"]
    data = (root / "simhours/v3/world.json").read_bytes().replace(b"\r\n", b"\n")
    require(hashlib.sha256(data).hexdigest() == meta["local_sha256"], "Local world file changed")
    require(world["version"] == meta["version"], "World version mismatch")
    teams = {c["props"].get("team") for c in components.values()}
    require(teams == set(world["context"]["groups"]) == set(meta["groups"]), "Group mismatch")
    require(len({e["id"] for e in world["connectors"]}) == len(world["connectors"])
            == meta["connectors"] > 0, "Missing or duplicate connectors")
    edges = {(e["from"]["component"], e["to"]["component"]) for e in world["connectors"]}
    require(set(components) == {node for pair in edges for node in pair}, "Isolated or unknown component")
    for pair in [("agent-registry", "lead-agent"), ("policy-gate", "mail-sender"),
                 ("product-registry", "policy-gate"), ("product-registry", "pilot-policy"),
                 ("approvals-queue", "pilot-policy"), ("pilot-policy", "pilot-delivery-agent"),
                 ("review-hold", "review-writer"), ("review-writer", "review-journal")]:
        require(pair in edges, f"Missing connection {pair}")
    market = world["context"]["market"]
    require(set(market) == {k for k, c in components.items() if c["props"]["team"] == "market"},
            "Market companies do not match the graph")
    contacts = set()
    for org, company in market.items():
        require(("mail-sandbox", org) in edges and (org, "reply-inbox") in edges, f"No reply path for {org}")
        require(company["budget"].strip() and company["contacts"], f"No buying context for {org}")
        ids = {p["id"] for p in company["contacts"]}
        require(not ids.intersection(contacts) and len(ids) == len(company["contacts"]),
                f"Duplicate contact at {org}")
        contacts.update(ids)
        for person in company["contacts"]:
            require(person["refer_to"] in ids - {person["id"]}, f"Bad referral at {org}")
            require(all(person[key].strip() for key in ("role", "need", "authority", "discovery_topic")),
                    f"Missing contact context at {org}")

    registry = {}
    for path in sorted((root / "registries/agents").glob("[!_]*.yaml")):
        cfg = yaml.safe_load(path.read_text(encoding="utf-8"))
        registry[cfg["id"]] = dict(role=cfg["role"], version=cfg["version"], tools=cfg["tools"],
                                   recipe=[i["name"] for i in cfg["context_recipe"]["sources"]],
                                   context_tokens=cfg["budget"]["context_tokens"])
    # The world is a dated snapshot. A role edited since then carries a higher version and may only have gained tools or context.
    saved = world["context"]["agent_registry"]
    require(set(registry) == set(saved) and all(
        now == saved[k] or (now["version"] > saved[k]["version"] and set(saved[k]["tools"]) <= set(now["tools"])
                            and set(saved[k]["recipe"]) <= set(now["recipe"])
                            and (now["role"], now["context_tokens"]) == (saved[k]["role"], saved[k]["context_tokens"]))
        for k, now in registry.items()), "World agent configuration drift")
    require(status["can_submit"] and status["green"] and status["checklist"]
            and all(x["ok"] for x in status["checklist"]), "Recorded checklist incomplete")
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
    print(f"Offline snapshot | {len(components)} components | {len(edges)} directed pairs | {len(contacts)} contacts | {len(passed)} admitted | {len(errors)} errors")
    return int(bool(errors))
