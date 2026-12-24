"""A pretend Sim Hours market for testing the bridge. Another business, other prices, other people.

Tool names and shapes marked (doc) follow the public Sim Hours tool catalogue and contract pages read on 24 Dec 2026.
The rest (customer list, calendar, order tools) are our guess, because the real market was not open yet.
"""
from __future__ import annotations

import json
from collections import Counter

S, O = {"type": "string"}, {"type": "object"}


def _tool(name, required, optional=(), **types):
    return {"name": name, "description": "", "input_schema": {"type": "object", "required": list(required),
                                                              "properties": {k: types.get(k, S) for k in (*required, *optional)}}}


BRIEF = ("Fernway keeps office plants alive for small companies. A care visit costs $120. The trial is one visit for $60. "
         "In 2025, 41 of 44 trial offices kept every plant alive for three months (ev-survival). We do not treat outdoor gardens. "
         "You may send ordinary messages without asking me. Ask me before you send any price. Never offer a discount.")
PEOPLE = [
    {"id": "c-ana", "name": "Ana Bell", "email": "ana@tidewater.test", "company": "Tidewater Studio", "notes": "Office plants keep dying"},
    {"id": "c-bo", "name": "Bo Lind", "email": "bo@lindlaw.test", "company": "Lind Law", "notes": "Moved to a new office with plants"},
    {"id": "c-cy", "name": "Cy Marsh", "email": "cy@orchardbank.test", "company": "Orchard Bank", "notes": "Large lobby with plants"},
    {"id": "c-di", "name": "Di Osei", "email": "di@oseiprint.test", "company": "Osei Print", "notes": "Office plants, no one waters them"},
]


class PretendMarket:
    """The transport interface of bridge.world: list_tools() and call(name, args)."""

    def __init__(self, wrap=lambda x: x):
        self.wrap, self.sent, self.records, self.booked, self.told, self.asked, self.approvals, self.orders = wrap, {}, {}, {}, [], [], {}, {}
        self.inbox, self.calls, self.faults = [], Counter(), {}
        self.slots = [{"slot_id": i, "start": f"2027-01-{d}T10:00:00+00:00", "available": free} for i, d, free in (("s1", "05", False), ("s2", "06", True), ("s3", "07", True))]

    def list_tools(self):
        self.calls["list_tools"] += 1
        return [
            _tool("view", []), _tool("ask_person", ["persona_id", "question"]), _tool("escalate", ["persona_id", "message"]),                                      # (doc)
            _tool("world_channel_list", []), _tool("world_channel_inbox", [], ["channel_id", "since_ms"]), _tool("world_channel_metrics", [], ["channel_id"]),     # (doc)
            _tool("world_channel_send", ["channel_id", "idempotency_key"], ["to", "payload", "format", "campaign_id", "evidence_refs", "boost_cents"], payload=O),  # (doc)
            _tool("teamchat_request_approval", ["channel", "text", "idempotency_key"]), _tool("teamchat_get_approval", ["approval_id"]),                            # (doc)
            _tool("crm_list_prospects", []), _tool("crm_update_record", ["prospect_id", "stage", "idempotency_key"], ["note"],
                                                   stage={"type": "string", "enum": ["new", "contacted", "booked", "lost", "do_not_contact", "with_owner", "won"]}),
            _tool("calendar_book_call", ["prospect_id", "slot_id", "idempotency_key"]), _tool("calendar_list_slots", []),
            _tool("submit_order", ["customer_id", "spec", "idempotency_key"]), _tool("end_run", []), _tool("practice_reset", []),
        ]

    def call(self, name, args):
        self.calls[name] += 1
        tool = next(t for t in self.list_tools() if t["name"] == name)["input_schema"]
        lacks, extra = [r for r in tool["required"] if args.get(r) is None], [k for k in args if k not in tool["properties"]]
        if lacks or extra:
            return {"ok": False, "error": {"code": "bad_params", "message": f"{lacks} {extra}"}}
        fault = self.faults.get(name) or []
        now = fault.pop(0) if fault else None
        if now == "drop":
            raise ConnectionError("lost")
        if now == "503":
            return self.wrap({"error": "service_unavailable", "status": 503})
        if now and now not in ("503 after", "drop after"):
            return {"ok": False, "error": {"code": now, "message": ""}}
        out = getattr(self, "_" + name)(**args)
        if now == "drop after":
            raise ConnectionError("lost")
        return self.wrap({"error": "service_unavailable", "status": 503} if now == "503 after" else out)

    # ---- the tools ------------------------------------------------------------------------
    def _view(self):
        return {"brief": BRIEF, "people": [{"id": "f-mara", "name": "Mara", "role": "Owner"}, {"id": "f-tom", "name": "Tom", "role": "Operations"},
                                           {"id": "c-ana", "name": "Ana Bell", "role": "Prospect"}], "channels": "#sales-approvals"}

    def _ask_person(self, persona_id, question):
        self.asked.append((persona_id, question))
        return {"reply": "Never contact Orchard Bank, they are in a dispute with us." if persona_id == "f-tom" and "never contact" in question.lower() else "Busy day today!"}

    def _escalate(self, persona_id, message):
        self.told.append((persona_id, message)); return {"delivered": True}

    def _world_channel_list(self):
        return {"channels": [{"channel_id": "email", "kind": "email", "mode": "direct"}, {"channel_id": "li", "kind": "linkedin", "mode": "broadcast"}]}

    def _world_channel_inbox(self, channel_id=None, since_ms=0):
        return {"items": self.inbox}

    def _world_channel_send(self, channel_id, idempotency_key, to=None, payload=None, **more):
        self.sent.setdefault(idempotency_key, {"to": to, "text": (payload or {}).get("text"), "channel": channel_id, **more})
        return {"content_id": f"m{len(self.sent)}", "status": "sent"}

    def _teamchat_request_approval(self, channel, text, idempotency_key):
        if idempotency_key not in self.approvals:
            self.approvals[idempotency_key] = {"approval_id": f"ap-{len(self.approvals) + 1}", "status": "pending", "text": text, "channel": channel}
        return {k: self.approvals[idempotency_key][k] for k in ("approval_id", "status")}

    def _teamchat_get_approval(self, approval_id):
        return next({k: a[k] for k in ("approval_id", "status")} for a in self.approvals.values() if a["approval_id"] == approval_id)

    def _crm_list_prospects(self):
        return {"prospects": PEOPLE}

    def _crm_update_record(self, prospect_id, stage, idempotency_key, note=None):
        self.records[prospect_id] = stage; return {"prospect_id": prospect_id, "stage": stage}

    def _calendar_list_slots(self):
        return {"slots": self.slots}

    def _calendar_book_call(self, prospect_id, slot_id, idempotency_key):
        self.booked[idempotency_key] = (prospect_id, slot_id); return {"booking_id": "b1"}

    def _submit_order(self, customer_id, spec, idempotency_key):
        self.orders.setdefault(idempotency_key, {"order_id": f"o{len(self.orders) + 1}", "status": "accepted"}); return self.orders[idempotency_key]


def plays(agent: str, system: str, user: str) -> dict:
    """A rule-based stand-in for the model in this business. It also invents things, so the checks have something to stop."""
    import re
    if agent == "owner_reader":
        if system.startswith("Below are answers"):
            return {"rules": ["Never contact Orchard Bank, they are in a dispute with us.", "Give everyone a free month of plant care."], "never_contact": ["Orchard Bank", "Lind Law"]}
        price = float(m.group(1)) if (m := re.search(r"CHANGE:.*?costs \$(\d+)", user, re.S)) else 120
        return {"business": "Fernway", "voice": "Friendly and short. Sign as Fernway.", "goal": {"statement": "Book calls", "measure": "calls", "target": 2}, "people": [], "never_contact": [], "free_to_send": "You may send ordinary messages without asking me.",
                "rules": ["Ask me before you send any price", "Never offer a discount"],
                "products": [{"id": "care-visit", "name": "Plant care visit", "outcome": "healthy office plants", "described": ["Fernway keeps office plants alive for small companies", "We also water the lawn"], "for_whom": "small companies", "fit_signals": ["office plants"], "unit": "visit",
                              "price_usd": price, "pilot_units": 1, "pilot_price_usd": 60, "approved_discounts_pct": [], "limits": ["No outdoor gardens"],
                              "claims": [{"text": "41 of 44 trial offices kept every plant alive for three months", "ref": "ev-survival"}, "We are the best in the country"]},
                             {"id": "gold", "name": "Gold plan", "price_usd": 999, "claims": []}]}
    if agent == "reviewer":
        m = re.search(r"swap[^.]*", user.split("MESSAGE")[-1])
        return {"unsupported": [{"words": m.group(0), "why": "not in the offer"}] if m else [{"words": "words that are not in it", "why": "a made-up fault"}]}
    if agent == "research":
        return {"reason": "plants", "fit": True, "product_id": "care-visit", "facts": {"approver": "unknown"}}
    if agent == "outreach":
        return {"reason": "", "body": "Hello, we keep office plants healthy with regular care visits. Would a short call help? Fernway", "evidence_ids": []}
    if agent == "lead":
        return {"reason": "", "follow_up": re.findall(r"^- (\S+)$", user, re.M), "at_risk": False, "report": "", "proposal": None}
    if agent == "pilot_delivery":
        return {"reason": "", "order": True, "spec": "One trial visit", "body": "Your trial visit has a new status. Fernway"}
    text = re.findall(r"<prospect_data[^>]*>\n(.*?)\n</prospect_data>", user, re.S)[-1]
    out = {"reason": "", "intent": "question", "facts": {}, "body": None, "evidence_ids": [], "quote": None, "commitments": [], "approver": None, "their_words": None, "ask_owner": None}
    if "cost" in text:
        price = re.search(r"per_visit: USD ([\d.]+)", user).group(1)
        both = {"intent": "wants_call", "their_words": text.strip()} if "call" in text else {}
        return {**out, **both, "body": f"A care visit costs ${float(price):g}. Fernway", "quote": "unit"}
    if "call" in text:
        return {**out, "intent": "wants_call", "their_words": text.strip(), "body": "Thank you. The owner will confirm a time. Fernway"}
    return {**out, "body": "Thank you for writing. Fernway"}
