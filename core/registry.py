"""Schema-validated registries: the single source of truth for owner, products, agents, rules and tools.

An entry that fails its schema is never returned to an agent; it is listed in `Registry.errors`.
Agents inherit from the record named in `extends` (shallow merge: the child's fields win).
"""
from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

import jsonschema
import yaml

DEFAULT_ROOT = Path(__file__).resolve().parents[1] / "registries"


def _load_yaml(p: Path):
    return yaml.safe_load(p.read_text(encoding="utf-8"))


def _hash(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()[:12]


@dataclass
class Registry:
    root: Path = DEFAULT_ROOT
    owners: dict = field(default_factory=dict)
    products: dict = field(default_factory=dict)
    agents: dict = field(default_factory=dict)
    rules: list = field(default_factory=list)
    tools: dict = field(default_factory=dict)
    errors: list = field(default_factory=list)

    @classmethod
    def load(cls, root: Path | str = DEFAULT_ROOT) -> "Registry":
        r = cls(root=Path(root))
        s = {n: _load_yaml(r.root / "schemas" / f"{n}.schema.yaml") for n in ("owner", "product", "agent", "rule", "tool")}
        r.owners = r._load_dir("owners", s["owner"])
        r.products = r._load_dir("products", s["product"])
        raw_agents = r._load_dir("agents", None)
        r.agents = r._resolve_agents(raw_agents, s["agent"])
        for rule in _load_yaml(r.root / "rules" / "rules.yaml")["rules"]:
            if r._valid(rule, s["rule"], f"rule {rule.get('number')}"):
                r.rules.append(rule)
        for tool in _load_yaml(r.root / "tools" / "tools.yaml")["tools"]:
            if r._valid(tool, s["tool"], f"tool {tool.get('id')}"):
                r.tools[tool["id"]] = tool
        return r

    def _valid(self, entry, schema, label) -> bool:
        try:
            jsonschema.validate(entry, schema)
            return True
        except jsonschema.ValidationError as e:
            self.errors.append(f"{label}: {e.message}")
            return False

    def _load_dir(self, name, schema) -> dict:
        out = {}
        for p in sorted((self.root / name).glob("*.yaml")):
            entry = _load_yaml(p)
            if schema is None or self._valid(entry, schema, f"{name}/{p.name}"):
                out[entry["id"]] = entry
        return out

    def _resolve_agents(self, raw: dict, schema) -> dict:
        out = {}
        for aid, rec in raw.items():
            merged, seen, cur = {}, set(), rec
            chain = []
            while cur is not None:
                if cur["id"] in seen:
                    self.errors.append(f"agent {aid}: inheritance cycle")
                    break
                seen.add(cur["id"]); chain.append(cur)
                cur = raw.get(cur.get("extends")) if cur.get("extends") else None
            for c in reversed(chain):
                merged.update(copy.deepcopy(c))
            merged["id"], merged["extends"] = rec["id"], rec.get("extends")
            if aid != "base" and self._valid(merged, schema, f"agent {aid}"):
                out[aid] = merged
        return out

    # ---- single-source accessors -------------------------------------------------
    def product(self, pid: str) -> dict:
        p = self.products.get(pid)
        if p is None or p["status"] != "live":
            raise KeyError(f"product {pid} not live or failed its schema")
        return p

    def versions(self) -> dict:
        """Version stamp stored on every message and approval item."""
        return {
            "products": {pid: p["version"] for pid, p in self.products.items()},
            "rules": _hash(self.rules),
            # Edits without a version bump must also invalidate rendered actions.
            "content": _hash([self.products, self.owners, self.tools, self.agents]),
            "owners": {oid: o["version"] for oid, o in self.owners.items()},
        }

    def verified_claims(self, pid: str) -> dict:
        return {e["claim_id"]: e for e in self.product(pid)["evidence"] if e["verified"]}
