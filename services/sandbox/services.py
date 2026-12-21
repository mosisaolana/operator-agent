"""Sandbox services: mail and Factory contract v1 mock. No network code exists in this module.

Both accept an idempotency key and support lookup_by_key, mirroring what the executor needs
from the real Sim Hours services (to be confirmed against the Sim Hours contract page).
"""
from __future__ import annotations

import itertools


class MailSandbox:
    def __init__(self):
        self.outbox: list[dict] = []
        self._by_key: dict[str, dict] = {}
        self._ids = itertools.count(1)

    def send(self, action, key):
        if key in self._by_key:              # honours idempotency keys
            return self._by_key[key]
        msg = {"message_id": f"m{next(self._ids)}", "to": action.recipient, "body": action.body, "key": key}
        self.outbox.append(msg); self._by_key[key] = msg
        return msg

    def lookup(self, key):
        return self._by_key.get(key)


class FactoryMock:
    """Local stand-in for Factory contract v1 (submit_order, order_status). Field names are placeholders."""

    def __init__(self):
        self.orders: dict[str, dict] = {}
        self._by_key: dict[str, str] = {}
        self._ids = itertools.count(1)

    def submit_order(self, action, key):
        if key in self._by_key:
            return self.orders[self._by_key[key]]
        oid = f"PO-{next(self._ids)}"
        self.orders[oid] = {"order_id": oid, "status": "accepted", "spec": action.body, "customer": action.prospect_id}
        self._by_key[key] = oid
        return self.orders[oid]

    def order_status(self, action, _key=None):
        return self.orders.get(action.meta.get("order_id"), {"status": "unknown"})

    def lookup(self, key):
        oid = self._by_key.get(key)
        return self.orders[oid] if oid else None


def build_services(mail: MailSandbox, factory: FactoryMock, memory, pipeline) -> dict:
    def send(a, k):
        res = mail.send(a, k)
        rec = pipeline.get(a.prospect_id) or {}
        pipeline.upsert(a.prospect_id, unanswered=rec.get("unanswered", 0) + 1, stage="contacted")
        return res

    def lookup_by_key(tool, key):
        if tool in ("send_message", "send_followup_approved_template", "quote_price", "offer_discount"):
            return mail.lookup(key)
        if tool == "submit_order":
            return factory.lookup(key)
        return None

    return {
        "send_message": send, "send_followup_approved_template": send, "quote_price": send, "offer_discount": send,
        "submit_order": factory.submit_order, "order_status": factory.order_status,
        "record_opt_out": lambda a, k: (memory.record_opt_out(a.prospect_id, a.meta.get("source", "reply")), {"ok": True})[1],
        "hand_to_owner": lambda a, k: (pipeline.upsert(a.prospect_id, stage="handed_to_owner", reason=a.meta.get("reason")), {"ok": True})[1],
        "book_call": lambda a, k: (pipeline.upsert(a.prospect_id, stage="call_booked"), {"ok": True})[1],
        "read_memory": lambda a, k: memory.current("prospect", a.prospect_id),
        "write_memory": lambda a, k: memory.put(a.meta["scope"], a.meta["subject"], a.meta["key"], a.meta["value"], a.meta.get("source", a.agent)),
        "draft_message": lambda a, k: {"draft": a.body},
        "ask_owner_staff": lambda a, k: {"asked": a.body},
        "lookup_by_key": lookup_by_key,
    }
