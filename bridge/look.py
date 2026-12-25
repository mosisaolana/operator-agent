"""Shows what the market offers, before anything is sent.

    python -m bridge.look --state state/market          # reads the last session Sim Hours opened

Prints which tool does which job. Writes the tools' descriptions and the answers of tools that only read to
look.json in the state folder, which Git ignores. The token is never printed or written there.
"""
import argparse
import json
import re
from pathlib import Path

from .mapping import match
from .world import McpTransport, World, address

READS = re.compile(r"(^|_)(view|list|get|inbox|metrics|search|find|slots|read)(_|$)", re.I)
ACTS = re.compile(r"(^|_)(send|create|update|upsert|submit|book|cancel|request|ask|escalate|end|wait|execute|propose|record|delete|set|post|mark)(_|$)", re.I)


def report(tools: list[dict]) -> str:
    found, missing = match(tools)
    used = {t.name for t in found.values()}
    return "\n".join(["MATCHED", *(f"  {j:17} {t.name}  {t.fields}" for j, t in found.items()), "NOT MATCHED", *(f"  {j:17} {why}" for j, why in missing.items()),
                      "TOOLS WE DO NOT USE", "  " + ", ".join(t["name"] for t in tools if t["name"] not in used)])


def snapshot(world: World) -> dict:
    """Every tool with its fields, and what the ones that only read and need nothing answer."""
    tools, answers = world.tools(), {}
    for t in tools:
        if READS.search(t["name"]) and not ACTS.search(t["name"]) and not (t.get("input_schema") or {}).get("required"):
            try:
                answers[t["name"]] = world.read(t["name"], {})
            except Exception as e:                           # one closed door must not hide the others
                answers[t["name"]] = f"{type(e).__name__}: {e}"[:300]
    return {"tools": tools, "answers": answers}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--state", default="state/market")
    state = Path(ap.parse_args().state)
    secrets = sorted(state.glob("runs/*/world.secret.json"), key=lambda p: p.stat().st_mtime)
    if not secrets:
        raise SystemExit("No session yet. Start a practice run in Sim Hours first.")
    url, token = address(json.loads(secrets[-1].read_text(encoding="utf-8")))
    seen = snapshot(World(McpTransport(url, token), lambda: True))
    text = json.dumps(seen, ensure_ascii=False, indent=1, default=str).replace(token, "[token]")
    (state / "look.json").write_text(text, encoding="utf-8")
    print(report(seen["tools"])); print(f"\nsaved {state / 'look.json'}")


if __name__ == "__main__":
    main()
