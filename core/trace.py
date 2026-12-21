"""Append-only JSONL trace: one record per step (trigger, agent, context slice, model, cost, action, tier, reason)."""
import json
from pathlib import Path


class Tracer:
    def __init__(self, path: str | Path, clock):
        self.path, self.clock = Path(path), clock
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._n = sum(1 for _ in self.path.open(encoding="utf-8")) if self.path.exists() else 0

    def write(self, **rec) -> str:
        self._n += 1
        rec = {"trace_id": f"t{self._n:06d}", "at": self.clock.now(), **rec}
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, default=str) + "\n")
        return rec["trace_id"]
