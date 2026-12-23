"""Idempotency ledger: inbound dedupe and outbound intent -> do -> record.

Outbound protocol (requires durable downstream receipts for crash safety):
 1. begin(key): insert an 'intent' row BEFORE the side effect. If the key is already 'done', skip.
 2. The service is called WITH the key.
 3. complete(key): mark 'done' with the result.
On restart, every 'intent' row is reconciled: ask the service whether the key landed (lookup_by_key).
 - Receipt found: mark done.
 - No receipt and never dispatched: recheck current policy, then retry with the same key.
 - No receipt but dispatched_at is set: the effect may have happened. Hold it for the owner, never resend.
"""
from __future__ import annotations

import hashlib
import json
import uuid


def idem_key(*parts) -> str:
    return hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()[:24]


class Ledger:
    def __init__(self, db, clock):
        self.db, self.clock = db, clock
        self.instance = uuid.uuid4().hex      # one per process start

    # inbound -------------------------------------------------------------------
    def first_time_inbound(self, event_id: str, content: str) -> bool:
        """Claim an event. A claim left unfinished by an earlier process can be taken over, a finished one cannot.

        Delivery is therefore at least once and handlers must be idempotent. Prefer Inbox.receive for replies:
        it knows the person and records a stop in the same transaction.
        """
        h = hashlib.sha256(content.encode()).hexdigest()[:16]
        cur = self.db.execute("INSERT OR IGNORE INTO inbound_events (event_id, content_hash, received_at, claimed_by) VALUES (?,?,?,?)",
                              (event_id, h, self.clock.now(), self.instance))
        if cur.rowcount == 1:
            return True
        return self.db.execute("UPDATE inbound_events SET claimed_by=? WHERE event_id=? AND state='pending' AND claimed_by<>?",
                               (self.instance, event_id, self.instance)).rowcount == 1

    def finish_inbound(self, event_id: str):
        self.db.execute("UPDATE inbound_events SET state='processed', processed_at=? WHERE event_id=?", (self.clock.now(), event_id))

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

    def mark_dispatched(self, key: str):
        self.db.execute("UPDATE outbound_ledger SET dispatched_at=? WHERE idem_key=? AND state='intent'", (self.clock.now(), key))

    def dispatched(self, key: str) -> bool:
        r = self.db.execute("SELECT dispatched_at FROM outbound_ledger WHERE idem_key=?", (key,)).fetchone()
        return bool(r and r[0])

    def clear_dispatch(self, key: str):
        self.db.execute("UPDATE outbound_ledger SET dispatched_at=NULL WHERE idem_key=? AND state='intent'", (key,))

    def discard(self, key: str):
        """Drop an intent that never left this process, so a corrected draft can use the same business step."""
        self.db.execute("DELETE FROM outbound_ledger WHERE idem_key=? AND state='intent' AND dispatched_at IS NULL", (key,))

    def close(self, key: str, why: str):
        """End an undispatched intent for good."""
        self.db.execute("UPDATE outbound_ledger SET state='failed', result_json=?, done_at=? "
                        "WHERE idem_key=? AND state='intent' AND dispatched_at IS NULL",
                        (json.dumps({"closed": why}), self.clock.now(), key))

    def complete(self, key: str, result: dict) -> bool:
        """True only for the call that closes the intent, so follow-on bookkeeping runs once."""
        return self.db.execute("UPDATE outbound_ledger SET state='done', result_json=?, done_at=? WHERE idem_key=? AND state='intent'",
                               (json.dumps(result, default=str), self.clock.now(), key)).rowcount == 1

    def in_flight(self) -> list[dict]:
        return [dict(r) for r in self.db.execute("SELECT * FROM outbound_ledger WHERE state='intent'")]

    def count(self, tool: str | None = None, state: str = "done") -> int:
        q, a = "SELECT COUNT(*) FROM outbound_ledger WHERE state=?", [state]
        if tool:
            q += " AND tool=?"; a.append(tool)
        return self.db.execute(q, a).fetchone()[0]
