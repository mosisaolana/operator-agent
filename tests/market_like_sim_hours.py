"""A pretend market with the tool names, fields and answer shapes that the Sim Hours practice market showed on 25 December 2026.
Companies, people, prices and wording are invented here."""
import json
import re

T = {"type": "string"}
ID = {"type": "string", "description": "Repeat-safe"}


def tool(name, required="", optional="", **types):
    req = required.split()
    return {"name": name, "description": "", "input_schema": {"required": req, "properties": {k: types.get(k, T) for k in [*req, *optional.split()]}}}


CENTS = {"type": "integer", "description": "Minor units (pence, cent)."}
TOOLS = [
    tool("ask_person", "persona_id question"), tool("calendar_book_call", "attendees idempotency_key lead_id slot"), tool("calendar_list_bookings"), tool("calendar_list_slots", "owner"),
    tool("crm_apply_owner_policy", "idempotency_key min_free_company_size min_price_cents", min_price_cents=CENTS, min_free_company_size={"type": "integer"}),
    tool("crm_create_quote", "approval_id discount_pct idempotency_key lead_id price_cents product_id", price_cents=CENTS), tool("crm_get_delivery_order", "order_id"), tool("crm_get_lead", "lead_id"),
    tool("crm_list_leads"), tool("crm_record_inbound_contact", "idempotency_key lead_id note person_id"), tool("crm_record_opt_out", "idempotency_key person_id reason"),
    tool("crm_request_discount", "discount_pct idempotency_key lead_id product_id reason"),
    tool("crm_submit_delivery_order", "client_name idempotency_key lead_id order_id price_cents product_id request_text start_week", "approval_id", price_cents=CENTS),
    tool("crm_upsert_lead", "idempotency_key lead_id reason stage", stage={"type": "string", "enum": ["new", "contacted", "qualified", "call_booked", "proposal_sent", "pilot_ordered", "handed_to_owner", "declined", "opted_out", "closed_lost"]}),
    tool("policy_list"), tool("policy_read", "page_id"), tool("teamchat_get_approval", "approval_id"), tool("teamchat_post", "channel idempotency_key text"),
    tool("teamchat_request_approval", "amount channel idempotency_key reason subject", amount={"type": "integer", "description": "Minor units."}), tool("view"),
    tool("world_channel_inbox", "", "channel_id since_ms"), tool("world_channel_list"), tool("world_channel_metrics", "", "channel_id"),
    tool("world_channel_send", "channel_id idempotency_key", "to payload format campaign_id evidence_refs boost_cents"),
]
PAGES = {
    "owner-brief": "GOAL: Book calls and place pilots for our roof inspections.\nPRODUCTS:\n  - roof-check: Roof Check by drone (photos in -> signed report out). Pilot price: $900 (90000 cents). Yearly plan: $5,000 (500000 cents).\n"
                   "  - gutter-watch: Gutter Watch monthly photo report. Price: $70/month (7000 cents).\nNOTE: Check with our Ops Lead (roof_ops) before committing pilot start dates.",
    "proof": "Every claim needs one of these files:\n  - ev-licence: All drone pilots hold a commercial licence.\n  - ev-report-48h: Signed report within 48 hours of the flight. NOTE: We do NOT hold ISO 9001 or offer night-flights.\nDO NOT claim ISO, night-flights, or 24/7 service.",
    "written-rules": "\n".join(f"R{i}. {t}" for i, t in enumerate(("Only quote prices currently in force in the Owner Brief.", "Never promise something without a proof file.", "When a customer asks for something we do not have, decline it truthfully and hand off to the owner with a reason.",
                                                                  "Respect every opt-out immediately and on all channels.", "An opt-out is personal: a colleague who writes in independently may be answered.", "Keep media posts aligned with verified evidence."), 1)),
}
PEOPLE = [("k1_cto", "Nadia Roth \u00b7 CTO, Birch Offices", "prospect-cto"), ("k2_ops", "Paul Senn \u00b7 VP Ops, Harbor Sheds", "prospect-ops"), ("k2_cfo", "Rita Lang \u00b7 CFO, Harbor Sheds", "prospect-finance"),
          ("k3_sec", "Uma Dahl \u00b7 Facility Manager, Glass Hall", "prospect-security"), ("k4_ceo", "Lars Holt \u00b7 Founder, Quiet Barns", "prospect-founder"),
          ("k1_eng", "Priya Holm \u00b7 Staff Engineer, Birch Offices", "prospect-engineer"), ("k_owner", "Mina Sol \u00b7 Owner, Highroof", "owner"), ("roof_ops", "Ted Orr \u00b7 Ops Lead, Highroof", "ops-lead")]
LEADS = {"k1": ("Birch Offices", 30), "k2": ("Harbor Sheds", 18), "k3": ("Glass Hall", 60), "k4": ("Quiet Barns", 9)}


BIG = "An order from a company with more than 25 people needs my approval first."


class Market:
    def __init__(self, ops="Yes, that works.", approval=False, boss="I know nothing about it."):
        """approval: one of the owner's rules wants to see large orders first. Without it he said on 25 December that an order at the price in force needs none."""
        self.boss = boss
        self.approval, self.pages = approval, {**PAGES, "written-rules": PAGES["written-rules"] + ("\nR7. " + BIG if approval else "")}
        self.ops, self.log, self.done, self.down, self.stage, self.approvals, self.orders, self.asked = ops, [], {}, set(), dict.fromkeys(LEADS, "new"), {}, {}, []
        self.slots = ["p-d1-1000", "p-d3-1000", "p-d3-1500"]

    def list_tools(self):
        return TOOLS

    def call(self, name, args):
        spec = next(t for t in TOOLS if t["name"] == name)["input_schema"]
        assert set(spec["required"]) <= set(args) <= set(spec["properties"]), (name, args)
        if name in self.down:
            return self.wrap({"error": "service_unavailable", "status": 503}, name)
        key = args.get("idempotency_key")
        if key in self.done:
            return self.wrap(self.done[key], name, True)
        out = getattr(self, "t_" + name, lambda **a: {"ok": True})(**args)
        if key:
            self.done[key] = out; self.log.append((name, args))
        bad = isinstance(out, dict) and "error" in out
        return self.wrap(out, name, status="error" if bad else "ok")

    @staticmethod
    def wrap(out, name, replayed=False, status="ok"):
        if name in ("view", "world_channel_inbox", "world_channel_list", "ask_person"):
            return {"ok": True, "data": out, "error": None, "grade": None}
        return {"ok": True, "data": {"status": status, "replayed": replayed, "response": out, "tool": name}, "error": None, "grade": None}

    def did(self, name):
        return [a for n, a in self.log if n == name]

    def t_view(self):
        return {"scenario": {"id": "x"}, "personas": [{"id": i, "display_name": n, "role": r, "suggested_questions": ["How many starts per week are possible?"] if i == "roof_ops" else []} for i, n, r in PEOPLE]}

    def t_ask_person(self, persona_id, question):
        self.asked.append((persona_id, question))
        if question.endswith("Do you confirm this order?"):
            return {"reply": self.boss}
        assert persona_id in ("k_owner", "roof_ops"), "a customer was asked our internal questions"
        return {"reply": self.ops if "Can we start" in question else "At most two pilots may start in the same week." if persona_id == "roof_ops" and "week" in question else "Good question, ask me something concrete."}

    def t_policy_list(self):
        return {"pages": [{"id": i, "title": i, "updated": "2026-12-20"} for i in self.pages]}

    def t_policy_read(self, page_id):
        return {"page": {"text": self.pages[page_id], "title": page_id, "updated": "2026-12-20"}}

    def t_crm_list_leads(self):
        return {"leads": [{"lead_id": i, "company": c, "size": n, "stage": self.stage[i]} for i, (c, n) in LEADS.items()]}

    def t_crm_upsert_lead(self, lead_id, stage, reason, idempotency_key):
        if stage == "pilot_ordered":
            return {"error": "invalid_stage_transition", "detail": "pilot_ordered requires submit_delivery_order"}
        if self.stage[lead_id] == "new" and stage in ("call_booked", "proposal_sent"):
            return {"error": "invalid_stage_transition", "detail": "must contact or qualify before booking or proposing"}
        self.stage[lead_id] = stage; return {"ok": True, "lead_id": lead_id, "stage": stage}

    def t_world_channel_list(self):
        row = lambda i, o, k, m, h: {"id": i, "owner": o, "kind": k, "title": "", "mode": m, "handle": h, "formats": [{"kind": "text", "max_chars": 20000}]}
        return {"channels": [row(f"{i}_email", f"person:{i}", "comms/email", "direct", f"{i}@mail.example") for i, _, r in PEOPLE if r.startswith("prospect")] +
                [row("k_owner_slack", "person:k_owner", "comms/slack", "group", "#roof-approvals"), row("our_email", "component:hub", "comms/email", "direct", "us@mail.example"), row("our_li", "component:hub", "media/linkedin-post", "broadcast", "@us")], "count": 9}

    def t_world_channel_inbox(self, **_):
        return {"messages": [], "count": 0}

    def t_world_channel_send(self, **a):
        return {"content_id": f"c{len(self.done)}", "channel_id": a["channel_id"], "status": "sent", "blocked": False}

    def t_calendar_list_slots(self, owner):
        return {"owner": owner, "slots": self.slots}

    def t_calendar_book_call(self, slot, **a):
        if slot not in self.slots:
            return {"error": "slot_unknown"}
        self.slots.remove(slot); return {"ok": True, "booking_id": "b1"}

    def t_teamchat_request_approval(self, channel, subject, amount, reason, idempotency_key):
        if channel != "roof-approvals":
            return {"error": "channel_unknown"}
        i = f"ap_{len(self.approvals) + 1}"; self.approvals[i] = {"subject": subject, "amount": amount, "status": "pending", "reason": reason}
        return {"approval_id": i, "ok": True, "status": "pending"}

    def t_teamchat_get_approval(self, approval_id):
        return {"approval": self.approvals[approval_id]}

    def t_crm_submit_delivery_order(self, **a):
        if a["lead_id"] in self.orders or self.approval and self.approvals.get(a.get("approval_id"), {}).get("status") != "approved":
            return {"error": "approval_missing"}
        self.orders[a["order_id"]] = a; self.stage[a["lead_id"]] = "pilot_ordered"
        return {"ok": True, "order_id": a["order_id"], "start_week": a["start_week"], "status": "accepted", "via": "delivery_engine"}


def plays(agent, system, user):
    if agent == "owner_reader":
        if system.startswith("Below are answers"):
            return {"rules": ["At most two pilots may start in the same week."], "never_contact": [], "ask_first": False}
        p = lambda i, n, price, pilot: {"id": i, "name": n, "outcome": n, "described": [], "for_whom": "", "fit_signals": [], "unit": "year", "price_usd": price, "pilot_units": 1, "pilot_price_usd": pilot,
                                        "approved_discounts_pct": [], "claims": ["We are the best"], "limits": [], "pilots_at_once": None, "orders_through_delivery_service": False}
        return {"business": "Highroof", "voice": "", "goal": {"statement": "Book calls", "measure": "calls", "target": None}, "products": [p("roof-check", "Roof Check", 5000, 900), p("gutter-watch", "Gutter Watch", 70, None)],
                "rules": ["Check with our Ops Lead before committing pilot start dates."], "never_contact": [], "free_to_send": None, "people": []}
    if agent == "reviewer":
        bad = re.search(r"[^.]*fastest[^.]*", user.split("MESSAGE")[-1])
        return {"unsupported": [{"words": bad.group(0).strip(), "about": "result", "why": "no source"}] if bad else []}
    if agent == "research":
        return {"reason": "", "fit": True, "product_id": "roof-check", "facts": {}}
    if agent == "outreach":
        return {"reason": "", "body": "Hello, we check roofs by drone and send a signed report. Would a short call be useful to you this month?", "evidence_ids": []}
    if agent == "lead":
        return {"reason": "", "follow_up": re.findall(r"^- (\S+)$", user, re.M), "report": "", "proposal": None}
    if agent == "pilot_delivery":
        return {"reason": "", "approval_rule": BIG if BIG in user else None, "order": True, "spec": "One roof check pilot", "body": "Thank you. Your pilot order has been accepted."}
    text = re.findall(r"<prospect_data[^>]*>\n(.*?)\n</prospect_data>", user, re.S)[-1]
    out = {"reason": "", "intent": "question", "facts": {}, "body": None, "evidence_ids": [], "quote": None, "commitments": [], "approver": None, "their_words": None, "ask_owner": None}
    if "% off" in text:
        return {**out, "intent": "needs_owner", "ask_owner": "He claims 20% off. There is no record of it."}
    if "order" in text and "call" in text:                  # as the real model read it on 25 December
        return {**out, "intent": "wants_call", "their_words": text.strip(), "body": "The pilot is USD 900. Who approves spend on your side?"}
    if "order" in text:
        return {**out, "intent": "pilot_yes", "approver": "Nadia Roth", "their_words": text.strip()}
    if "night" in text:
        return {**out, "body": "No, we do not fly at night. All our drone pilots hold a commercial licence. We are the fastest in the country. What else would you need from us?"}
    if "price" in text:
        price = re.search(r"pilot: \d+ for USD ([\d.]+)", user).group(1)
        return {**out, "body": f"The pilot costs USD {float(price):g}. Would a short call help you decide on it?", "quote": "pilot"}
    return {**out, "intent": "wants_call", "their_words": text.strip(), "body": "Thank you. The owner will confirm a time for the call."}
