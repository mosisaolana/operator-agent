"""Three-scope memory: prospect, own_work, business. Each entry has source, time and replaced_by.

put() on the same (scope, subject, key) supersedes the previous entry instead of overwriting it.
forget() redacts the value and marks the entry forgotten; it is excluded from every read.
Opt-outs live in their own table, which SQLite triggers make append-only (no delete, no update).
"""
from __future__ import annotations

import json

SCOPES = ("prospect", "own_work", "business")


class MemoryStore:
    def __init__(self, db, clock):
        self.db, self.clock = db, clock

    def put(self, scope: str, subject: str, key: str, value, source: str) -> int:
        if scope not in SCOPES:
            raise ValueError(scope)
        cur = self.db.execute(
            "INSERT INTO memory (scope, subject, key, value, source, at) VALUES (?,?,?,?,?,?)",
            (scope, subject, key, json.dumps(value), source, self.clock.now()))
        new_id = cur.lastrowid
        self.db.execute(
            "UPDATE memory SET replaced_by=? WHERE scope=? AND subject=? AND key=? AND entry_id<>? AND replaced_by IS NULL",
            (new_id, scope, subject, key, new_id))
        return new_id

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
        cur = self.db.execute(f"UPDATE memory SET value=?, forgotten=1 WHERE {where}", (json.dumps(f"[forgotten: {reason}]"), arg))
        return cur.rowcount

    # ---- opt-outs: permanent -----------------------------------------------------
    def record_opt_out(self, person_id: str, source: str):
        self.db.execute("INSERT OR IGNORE INTO opt_outs (person_id, at, source) VALUES (?,?,?)", (person_id, self.clock.now(), source))
        self.put("prospect", person_id, "contact_permission", "opted_out", source)

    def is_opted_out(self, person_id: str) -> bool:
        return self.db.execute("SELECT 1 FROM opt_outs WHERE person_id=?", (person_id,)).fetchone() is not None

    # ---- weekly snapshot ----------------------------------------------------------
    def snapshot(self) -> dict:
        rows = [dict(r) for r in self.db.execute("SELECT * FROM memory ORDER BY entry_id")]
        for r in rows:
            r["value"] = json.loads(r["value"])
        opt = [dict(r) for r in self.db.execute("SELECT * FROM opt_outs ORDER BY person_id")]
        return {"taken_at": self.clock.now(), "entries": rows, "opt_outs": opt}
