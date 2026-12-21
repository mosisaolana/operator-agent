"""Idempotency ledger: inbound dedupe and outbound intent -> do -> record.

Outbound protocol (requires durable downstream receipts for crash safety):
 1. begin(key): insert an 'intent' row BEFORE the side effect. If the key is already 'done', skip.
 2. The service is called WITH the key.
 3. complete(key): mark 'done' with the result.
On restart, every 'intent' row is reconciled: ask the service whether the key landed
(lookup_by_key). If it did, mark done; otherwise recheck current policy before a retry with the same key.
"""
from __future__ import annotations

import hashlib
import json


def idem_key(*parts) -> str:
    return hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()[:24]


class Ledger:
    def __init__(self, db, clock):
        self.db, self.clock = db, clock

    # inbound -------------------------------------------------------------------
    def first_time_inbound(self, event_id: str, content: str) -> bool:
        h = hashlib.sha256(content.encode()).hexdigest()[:16]
        cur = self.db.execute("INSERT OR IGNORE INTO inbound_events VALUES (?,?,?)", (event_id, h, self.clock.now()))
        return cur.rowcount == 1

    # outbound ------------------------------------------------------------------
    def state(self, key: str) -> str | None:
        r = self.db.execute("SELECT state FROM outbound_ledger WHERE idem_key=?", (key,)).fetchone()
        return r[0] if r else None

    def begin(self, key: str, tool: str, prospect_id: str | None, action: dict) -> str:
        """Returns 'new' (go ahead), 'done' (skip), or 'intent' (in flight from an earlier run: reconcile first)."""
        cur = self.db.execute(
            "INSERT OR IGNORE INTO outbound_ledger (idem_key, tool, prospect_id, state, action_json, created_at) VALUES (?,?,?,?,?,?)",
            (key, tool, prospect_id, "intent", json.dumps(action, default=str), self.clock.now()))
        return "new" if cur.rowcount == 1 else self.state(key)

    def matches_intent(self, key: str, action: dict) -> bool:
        row = self.db.execute(
            "SELECT action_json FROM outbound_ledger WHERE idem_key=? AND state='intent'", (key,)
        ).fetchone()
        if not row:
            return False
        try:
            return json.dumps(json.loads(row[0]), sort_keys=True, allow_nan=False) == json.dumps(
                action, sort_keys=True, allow_nan=False
            )
        except (TypeError, ValueError):
            return False

    def complete(self, key: str, result: dict):
        self.db.execute("UPDATE outbound_ledger SET state='done', result_json=?, done_at=? WHERE idem_key=?",
                        (json.dumps(result, default=str), self.clock.now(), key))

    def in_flight(self) -> list[dict]:
        return [dict(r) for r in self.db.execute("SELECT * FROM outbound_ledger WHERE state='intent'")]

    def count(self, tool: str | None = None, state: str = "done") -> int:
        q, a = "SELECT COUNT(*) FROM outbound_ledger WHERE state=?", [state]
        if tool:
            q += " AND tool=?"; a.append(tool)
        return self.db.execute(q, a).fetchone()[0]
