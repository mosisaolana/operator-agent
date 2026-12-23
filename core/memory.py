"""Three-scope memory: prospect, own_work, business. Each entry has source, time and replaced_by.

put() on the same (scope, subject, key) supersedes the previous entry instead of overwriting it.
forget() redacts the value and marks the entry forgotten; it is excluded from every read.
Opt-outs live in their own table, which SQLite triggers make append-only (no delete, no update).

A newer value or a forget request also closes older writes that never landed, so crash recovery
cannot bring back a value the business has already replaced or removed.
"""
from __future__ import annotations

import json

from .db import tx
from .pipeline import normalise

SCOPES = ("prospect", "own_work", "business")


class MemoryStore:
    def __init__(self, db, clock):
        self.db, self.clock = db, clock

    def put(self, scope: str, subject: str, key: str, value, source: str, write_key: str | None = None) -> int:
        if scope not in SCOPES:
            raise ValueError(scope)
        with tx(self.db):
            new_id = self.db.execute(
                "INSERT INTO memory (scope, subject, key, value, source, at) VALUES (?,?,?,?,?,?)",
                (scope, subject, key, json.dumps(value), source, self.clock.now())).lastrowid
            self.db.execute(
                "UPDATE memory SET replaced_by=? WHERE scope=? AND subject=? AND key=? AND entry_id<>? AND replaced_by IS NULL",
                (new_id, scope, subject, key, new_id))
            self._close_unlanded_writes(subject, "superseded by a newer value", scope=scope, key=key, keep=write_key)
        return new_id

    def _close_unlanded_writes(self, subject: str, why: str, scope=None, key=None, keep=None):
        for row in self.db.execute(
                "SELECT idem_key, action_json FROM outbound_ledger WHERE tool='write_memory' AND state='intent' "
                "AND idem_key NOT IN (SELECT idem_key FROM local_receipts)").fetchall():
            meta = json.loads(row["action_json"])["meta"]
            if row["idem_key"] != keep and meta.get("subject") == subject and scope in (None, meta.get("scope")) \
                    and key in (None, meta.get("key")):
                self.db.execute("UPDATE outbound_ledger SET state='failed', result_json=?, done_at=? WHERE idem_key=?",
                                (json.dumps({"closed": why}), self.clock.now(), row["idem_key"]))

    def current(self, scope: str, subject: str) -> dict:
        rows = self.db.execute(
            "SELECT * FROM memory WHERE scope=? AND subject=? AND replaced_by IS NULL AND forgotten=0 ORDER BY entry_id",
            (scope, subject)).fetchall()
        return {r["key"]: {"value": json.loads(r["value"]), "source": r["source"], "at": r["at"], "entry_id": r["entry_id"]} for r in rows}

    def history(self, scope: str, subject: str, key: str) -> list[dict]:
        return [dict(r) for r in self.db.execute(
            "SELECT * FROM memory WHERE scope=? AND subject=? AND key=? ORDER BY entry_id", (scope, subject, key))]

    def forget(self, *, entry_id: int | None = None, subject: str | None = None, reason: str = "request") -> int:
        if entry_id is None and subject is None:
            raise ValueError("entry_id or subject required")
        where, arg = ("entry_id=?", entry_id) if entry_id is not None else ("subject=?", subject)
        with tx(self.db):
            cur = self.db.execute(f"UPDATE memory SET value=?, forgotten=1 WHERE {where}", (json.dumps(f"[forgotten: {reason}]"), arg))
            if subject is not None:
                self._close_unlanded_writes(subject, f"forgotten: {reason}")
        return cur.rowcount

    # ---- opt-outs: permanent -----------------------------------------------------
    def record_opt_out(self, person_id: str, source: str):
        """One transaction: the permanent stop, the readable fact and the pipeline stage agree or none is written."""
        with tx(self.db):
            self.db.execute("INSERT OR IGNORE INTO opt_outs (person_id, at, source) VALUES (?,?,?)",
                            (person_id, self.clock.now(), source))
            self.put("prospect", person_id, "contact_permission", "opted_out", source)
            row = self.db.execute("SELECT data FROM pipeline WHERE person_id=?", (person_id,)).fetchone()
            if row:
                self.db.execute("UPDATE pipeline SET data=? WHERE person_id=?",
                                (json.dumps({**json.loads(row[0]), "stage": "opted_out"}), person_id))

    def is_opted_out(self, person_id: str) -> bool:
        """True for the person and for any record that has ever shared a mailbox with a stopped person."""
        return self.db.execute(
            "SELECT 1 FROM opt_outs WHERE person_id=? UNION "
            "SELECT 1 FROM person_addresses mine JOIN person_addresses theirs ON theirs.address = mine.address "
            "JOIN opt_outs o ON o.person_id = theirs.person_id WHERE mine.person_id=?",
            (person_id, person_id)).fetchone() is not None

    def address_opted_out(self, address: str) -> bool:
        return self.db.execute("SELECT 1 FROM person_addresses a JOIN opt_outs o ON o.person_id = a.person_id "
                               "WHERE a.address=?", (normalise(address),)).fetchone() is not None

    # ---- weekly snapshot ----------------------------------------------------------
    def snapshot(self) -> dict:
        rows = [dict(r) for r in self.db.execute("SELECT * FROM memory ORDER BY entry_id")]
        for r in rows:
            r["value"] = json.loads(r["value"])
        opt = [dict(r) for r in self.db.execute("SELECT * FROM opt_outs ORDER BY person_id")]
        return {"taken_at": self.clock.now(), "entries": rows, "opt_outs": opt}
