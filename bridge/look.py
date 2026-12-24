"""Shows which market tool does which job, before anything is sent.

    python -m bridge.look --state state/market          # reads the last session Sim Hours opened

Prints names only: no token, no message text. A job in the second list needs a line in bridge/tools.yaml.
"""
import argparse
import json
from pathlib import Path

from .mapping import match
from .world import McpTransport, World


def report(tools: list[dict]) -> str:
    found, missing = match(tools)
    used = {t.name for t in found.values()}
    return "\n".join(["MATCHED", *(f"  {j:17} {t.name}  {t.fields}" for j, t in found.items()), "NOT MATCHED", *(f"  {j:17} {why}" for j, why in missing.items()),
                      "TOOLS WE DO NOT USE", "  " + ", ".join(t["name"] for t in tools if t["name"] not in used)])


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--state", default="state/market")
    secrets = sorted(Path(ap.parse_args().state).glob("runs/*/world.secret.json"), key=lambda p: p.stat().st_mtime)
    if not secrets:
        raise SystemExit("No session yet. Start a practice run in Sim Hours first.")
    w = json.loads(secrets[-1].read_text(encoding="utf-8"))
    print(report(World(McpTransport(w["mcp_url"], w["operator_token"]), lambda: True).tools()))
