"""Sandbox services: mail and Factory contract v1 mock. No network code exists in this module.

Both stand in for systems outside the operator. Given a path they keep receipts in their own SQLite file,
because a real mail relay or Factory does not forget accepted work when our process restarts. Without a path
they forget everything on restart, which is how tests model a downstream that lost its receipts.

A connection is opened per call and closed again, so Windows can delete a temporary state directory.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

from core.db import tx
from core.policy import MAIL


class _Receipts:
    """Accepted requests by idempotency key. The primary key makes acceptance atomic across processes."""

    def __init__(self, path: str | Path | None, table: str):
        self._path, self._table, self._lock = path, table, threading.Lock()
        self._memory = None if path else sqlite3.connect(":memory:", check_same_thread=False, isolation_level=None)

    @contextmanager
    def _open(self):
        with self._lock:
            conn = self._memory or sqlite3.connect(str(self._path), isolation_level=None, timeout=30)
            try:
                conn.execute(f"CREATE TABLE IF NOT EXISTS {self._table} (n INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT UNIQUE, body TEXT)")
                yield conn
            finally:
                if conn is not self._memory:
                    conn.close()

    def accept(self, key: str, body: dict) -> dict:
        with self._open() as c:
            c.execute(f"INSERT OR IGNORE INTO {self._table} (key, body) VALUES (?,?)", (key, json.dumps(body)))
            return self._row(c.execute(f"SELECT n, key, body FROM {self._table} WHERE key=?", (key,)).fetchone())

    def find(self, key: str) -> dict | None:
        with self._open() as c:
            row = c.execute(f"SELECT n, key, body FROM {self._table} WHERE key=?", (key,)).fetchone()
            return self._row(row) if row else None

    def all(self) -> list[dict]:
        with self._open() as c:
            return [self._row(r) for r in c.execute(f"SELECT n, key, body FROM {self._table} ORDER BY n")]

    @staticmethod
    def _row(r) -> dict:
        return {"n": r[0], "key": r[1], **json.loads(r[2])}


class MailSandbox:
    def __init__(self, path: str | Path | None = None):
        self._receipts = _Receipts(path, "mail")

    @staticmethod
    def _message(r: dict) -> dict:
        return {"message_id": f"m{r['n']}", "to": r["to"], "body": r["body"], "key": r["key"]}

    @property
    def outbox(self) -> list[dict]:
        return [self._message(r) for r in self._receipts.all()]

    def send(self, action, key):
        return self._message(self._receipts.accept(key, {"to": action.recipient, "body": action.body}))

    def lookup(self, key):
        r = self._receipts.find(key)
        return self._message(r) if r else None


class FactoryMock:
    """Local stand-in for Factory contract v1 (submit_order, order_status). Field names are placeholders."""

    def __init__(self, path: str | Path | None = None):
        self._receipts = _Receipts(path, "orders")

    @staticmethod
    def _order(r: dict) -> dict:
        return {"order_id": f"PO-{r['n']}", "status": "accepted", "spec": r["spec"], "customer": r["customer"]}

    @property
    def orders(self) -> dict[str, dict]:
        return {o["order_id"]: o for o in map(self._order, self._receipts.all())}

    def submit_order(self, action, key):
        return self._order(self._receipts.accept(key, {"spec": action.body, "customer": action.prospect_id}))

    def order_status(self, action, _key=None):
        order = self.orders.get(action.meta.get("order_id"))
        # Same answer for "no such order" and "someone else's order", so a guess reveals nothing.
        return order if order and order["customer"] == action.prospect_id else {"status": "unknown"}

    def lookup(self, key):
        r = self._receipts.find(key)
        return self._order(r) if r else None


def build_services(mail: MailSandbox, factory: FactoryMock, memory, pipeline, clock) -> dict:
    db = pipeline.db

    def local(effect):
        """Effect and receipt commit together, so a crash leaves both or neither."""
        def run(a, k):
            with tx(db):
                res = effect(a, k)
                db.execute("INSERT OR IGNORE INTO local_receipts VALUES (?,?)", (k, json.dumps(res, default=str)))
            return res
        return run

    def lookup_by_key(tool, key):
        if tool in MAIL:
            return mail.lookup(key)
        if tool == "submit_order":
            return factory.lookup(key)
        row = db.execute("SELECT result_json FROM local_receipts WHERE idem_key=?", (key,)).fetchone()
        return {"receipt": json.loads(row[0])} if row else None

    def on_complete(a, key, res):
        """Bookkeeping that must happen exactly once per effect, whether first run or recovery."""
        if a.tool in MAIL:
            rec = pipeline.get(a.prospect_id) or {}
            pipeline.upsert(a.prospect_id, unanswered=rec.get("unanswered", 0) + 1, last_outbound_at=clock.now(),
                            stage="contacted" if rec.get("stage", "new") == "new" else rec["stage"])
            # A promise or a quote exists once the customer has been sent it, so it is recorded with the receipt.
            made = [(c["text"], c.get("due")) for c in a.meta.get("commitments", [])]
            if a.price_usd is not None:
                v = ((a.versions or {}).get("products") or {}).get(a.product_id)
                quote = a.meta.get("quote") or {}
                days = quote.get("valid_days")
                for kind, usd in (quote.get("prices") or {quote.get("kind", "unit"): a.price_usd}).items():
                    db.execute("INSERT OR IGNORE INTO quotes VALUES (?,?,?,?,?,?,?)",
                               (f"{key}:{kind}", a.prospect_id, a.product_id, kind, usd, v, clock.now()))
                made.append((f"Quoted USD {a.price_usd:g} for {a.product_id} (registry v{v}) on {clock.now()[:10]}" + (f", good for {days} days" if days else ""), None))
            db.executemany("INSERT INTO commitments (prospect_id, text, due, source) VALUES (?,?,?,?)",
                           [(a.prospect_id, text, due, f"sent:{key}") for text, due in made])
        elif a.tool == "submit_order":
            db.execute("INSERT OR IGNORE INTO pilots (idem_key, person_id, product_id, order_id, status) VALUES (?,?,?,?,?)",
                       (key, a.prospect_id, a.product_id, res.get("order_id"), res.get("status")))
            pipeline.upsert(a.prospect_id, stage="pilot_ordered")

    def order_status(a, _k):
        res = factory.order_status(a)
        if res["status"] != "unknown":
            pipeline.set_order_status(res["order_id"], res["status"])
        return res

    def read_memory(a, _k):
        scope = a.meta.get("scope", "prospect")
        return memory.current(scope, a.meta.get("subject", a.prospect_id if scope == "prospect" else a.agent))

    return {
        **{tool: mail.send for tool in MAIL},
        "submit_order": factory.submit_order, "order_status": order_status,
        "record_opt_out": lambda a, k: (memory.record_opt_out(a.prospect_id, a.meta.get("source", "reply")), {"ok": True})[1],
        "hand_to_owner": local(lambda a, k: (pipeline.upsert(a.prospect_id, stage="handed_to_owner", reason=a.meta.get("reason")), {"ok": True})[1]),
        "book_call": local(lambda a, k: (pipeline.upsert(a.prospect_id, stage="call_booked", call_agreed={"words": a.meta.get("agreed_words"), "message": a.meta.get("in_reply_to")}), {"ok": True})[1]),
        "propose_to_owner": local(lambda a, k: (db.execute("INSERT OR IGNORE INTO proposals (idem_key, agent, what, why, at) VALUES (?,?,?,?,?)",
                                                           (k, a.agent, a.meta["what"], a.meta["why"], clock.now())), {"ok": True})[1]),
        "read_memory": read_memory,
        "write_memory": local(lambda a, k: memory.put(a.meta["scope"], a.meta["subject"], a.meta["key"], a.meta["value"],
                                                      a.meta.get("source", a.agent), write_key=k)),
        "draft_message": lambda a, k: {"draft": a.body},
        "ask_owner_staff": local(lambda a, k: {"asked": a.body}),
        "lookup_by_key": lookup_by_key, "on_complete": on_complete,
    }
