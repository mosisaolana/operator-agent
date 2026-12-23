"""Append-only JSONL trace: one record per step (trigger, agent, context slice, model, cost, action, tier, reason)."""
import json
import uuid
from pathlib import Path


class Tracer:
    def __init__(self, path: str | Path, clock):
        self.path, self.clock = Path(path), clock
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, **rec) -> str:
        # Random ids: a line counter repeats as soon as two processes share the file.
        rec = {"trace_id": f"t-{uuid.uuid4().hex}", "at": self.clock.now(), **rec}
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, default=str) + "\n")
        return rec["trace_id"]
