"""Connects our agents to Sim Hours.

    python -m bridge.connect --state state/market --cap 0.50

Needs two environment variables on this computer: SIMHOURS_RELAY_KEY (shown once when the endpoint is registered) and
OPENROUTER_API_KEY. Neither is printed or stored. The program only answers Sim Hours; it cannot start a run by itself.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path

import anyio

from agents.model import Budget, OpenRouter, Price, check_ready
from door.front_door import FrontDoor
from door.relay import DEFAULT_URL, run

from .operator import MarketOperator, make_system


def build(state: Path, model, **kw) -> FrontDoor:
    return FrontDoor(state, MarketOperator(model, **kw), name="operator-agent", version="1.0.0", make_system=make_system, reconcile_on_open=False)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--state", default="state/market"); ap.add_argument("--url", default=DEFAULT_URL); ap.add_argument("--budget-file", default="state/budget.db")
    ap.add_argument("--cap", type=float, default=0.50); ap.add_argument("--model-id", default="deepseek/deepseek-v4.1-flash-1214")
    ap.add_argument("--price-in", type=float, default=0.05); ap.add_argument("--price-out", type=float, default=0.50)
    a = ap.parse_args()
    missing = [k for k in ("SIMHOURS_RELAY_KEY", "OPENROUTER_API_KEY") if not os.environ.get(k, "").strip()]
    if missing:
        raise SystemExit(f"Set {' and '.join(missing)} in this window first.")
    state = Path(a.state); state.mkdir(parents=True, exist_ok=True)
    budget = Budget(a.budget_file, a.cap)
    print(f"model {a.model_id}; spent ${budget.spent():.4f} of ${a.cap:.2f}")
    model = OpenRouter(a.model_id, Price(a.price_in, a.price_out), budget)
    print(check_ready(model), flush=True)
    door = build(state, model)
    anyio.run(run, door, a.url, os.environ["SIMHOURS_RELAY_KEY"].strip())


if __name__ == "__main__":
    main()
