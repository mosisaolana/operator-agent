"""Finds which market tool does each job, from the tools' names and input fields.

A job is matched only when exactly one tool fits and every field that tool requires can be filled. Anything else is left
unmatched and reported, because a wrong guess here would act on the market. bridge/tools.yaml overrides the matching.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

OVERRIDES = Path(__file__).with_name("tools.yaml")
# job: (name must match, name must not match, fields it cannot work without)
JOBS = {
    "send_mail": (r"(mail|email|message|channel|outreach).*send|send.*(mail|email|message)", r"draft|template|list|get|status|approval", ("body",)),
    "list_channels": (r"channel.*list|list.*channel", r"send|create", ()),
    "read_inbox": (r"inbox", r"next|ack|send|reply|mark", ()),
    "ask_person": (r"ask.*(person|staff|owner|people|colleague|team)|(person|staff|people|colleague|owner).*ask|^world_ask$|^ask$", r"approval", ("question",)),
    "request_approval": (r"approv\w*.*(request|submit|create|enqueue|add|ask)|(request|submit|create|enqueue|ask).*approv", r"list|get|status|decide", ()),
    "get_approval": (r"(get|status|check).*approv|approv\w*.*(get|status)", r"list|request|submit|decide", ("approval",)),
    "book_call": (r"(calendar|call|meeting).*(book|schedule|create|propose)|(book|schedule|create|propose).*(call|meeting|event|slot)", r"list|get|cancel|slots?$|availab", ()),
    "list_slots": (r"(calendar|call|meeting).*(slots?|availab|free)|(list|get).*(slots?|availab)", r"book|create|cancel", ()),
    "update_record": (r"(pipeline|crm|prospect|record|deal|lead).*(update|set|upsert|write|stage)|(update|set|upsert).*(pipeline|crm|prospect|record|deal|lead)", r"list|get|find", ()),
    "list_prospects": (r"(pipeline|crm|prospect|lead|compan|contact).*(list|search|find|all)|(list|search|find).*(pipeline|crm|prospect|lead|compan|contact)s?", r"update|set|create", ()),
    "hand_to_owner": (r"(hand|escalat|refer|notify).*(owner|human)|owner.*(hand|escalat|notify)|^escalate$", r"approv|ask", ()),
    "submit_order": (r"submit.*order|order.*submit|(place|create).*order", r"status|list|cancel", ()),
    "order_status": (r"order.*status|status.*order|get.*order", r"submit|cancel|list", ()),
    "read_brief": (r"^view$|brief", r"update|set", ()),
    "opt_out": (r"record.*opt.?out|opt.?out.*record", r"list|get", ("person",)),
    "apply_policy": (r"apply.*policy", r"list|get|read", ()),
    "create_quote": (r"(create|record).*quote", r"list|get", ("amount",)),
    "inbound_contact": (r"record.*inbound", r"list|get", ("person",)),
    "team_note": (r"(chat|slack).*post|post.*(chat|slack)", r"list|get|approv", ("body",)),
    "list_pages": (r"(policy|policies|page|doc)s?_list|list_(policies|pages|docs)", r"update|set|create", ()),
    "read_page": (r"(policy|page|doc)s?_read|read_(policy|page|doc)", r"update|set|create", ("page",)),
}
# our field: names a tool may use for it
FIELDS = {
    "recipient": ("to", "recipient", "to_address", "address", "email", "to_email"),
    "person": ("prospect_id", "person_id", "contact_id", "lead_id", "persona_id", "record_id", "customer_id", "to_person_id", "staff_id", "person", "prospect", "customer", "id"),
    "body": ("body", "text", "message", "content", "summary", "request", "request_text", "description", "details", "spec"),
    "subject": ("subject", "title"),
    "thread": ("thread_id", "conversation_id", "thread"),
    "reply_to": ("in_reply_to", "reply_to", "message_id", "reply_to_message_id"),
    "key": ("idempotency_key", "idem_key", "request_key", "client_key", "dedupe_key", "key"),
    "question": ("question", "query", "text", "message", "q"),
    "stage": ("stage", "status", "state", "outcome", "end_state"),
    "reason": ("reason", "note", "notes", "why", "comment"),
    "when": ("slot_id", "slot", "start", "start_at", "time", "when", "at", "datetime"),
    "amount": ("amount", "amount_usd", "amount_cents", "price", "price_usd", "price_cents", "min_price_cents", "value"),
    "kind": ("kind", "type", "action", "action_type", "category"),
    "product": ("product_id", "product", "sku", "offer_id"),
    "order": ("order_id", "id"),
    "approval": ("approval_id", "request_id", "id"),
    "channel": ("channel_id", "channel"),
    "evidence": ("evidence_refs", "evidence_ids"),
    "payload": ("payload",),
    "since": ("since_ms", "since"),
    "lead": ("lead_id", "account_id", "company_id"),
    "attendees": ("attendees",),
    "owner": ("owner", "owner_id"),
    "client": ("client_name",),
    "week": ("start_week",),
    "discount": ("discount_pct",),
    "size": ("min_free_company_size",),
    "page": ("page_id", "doc_id", "policy_id"),
}


STAFF_FIELDS = {"persona_id", "staff_id"}                    # these name one of the owner's people, never a customer


class MissingValue(Exception):
    """The tool needs a value we do not have. It is not called."""


@dataclass
class Tool:
    name: str
    fields: dict                                             # our field -> the tool's field
    fixed: dict = field(default_factory=dict)
    enums: dict = field(default_factory=dict)
    required: tuple = ()
    minor: tuple = ()                                        # our fields that this tool wants in cents

    @property
    def repeat_safe(self) -> bool:
        return "key" in self.fields

    def args(self, **ours) -> dict:
        ours = {k: int(round(v * 100)) if k in self.minor and isinstance(v, (int, float)) else v for k, v in ours.items()}
        out = {**self.fixed, **{self.fields[k]: v for k, v in ours.items() if v is not None and k in self.fields}}
        lacks = [r for r in self.required if r not in out]
        if lacks:
            raise MissingValue(f"{self.name} needs {lacks}")
        return out

    @property
    def names_staff(self) -> bool:
        return self.fields.get("person") in STAFF_FIELDS


def _fields(schema: dict, prefer: tuple) -> dict:
    props, out, used = schema.get("properties") or {}, {}, set()
    for ours in (*prefer, *(f for f in FIELDS if f not in prefer)):
        hit = next((n for n in FIELDS[ours] if n in props and n not in used), None)
        if hit:
            out[ours] = hit; used.add(hit)
    return out


def match(tools: list[dict], overrides: dict | None = None) -> tuple[dict[str, Tool], dict[str, str]]:
    """(job -> tool, job -> why it could not be matched)"""
    if overrides is None:
        overrides = (yaml.safe_load(OVERRIDES.read_text(encoding="utf-8")) or {}) if OVERRIDES.exists() else {}
    by_name, found, missing = {t["name"]: t for t in tools}, {}, {}
    for job, (yes, no, needs) in JOBS.items():
        o = overrides.get(job) or {}
        if o.get("tool"):
            if o["tool"] not in by_name:
                missing[job] = f"tools.yaml names {o['tool']!r}, which the market does not have"
                continue
            fits = [by_name[o["tool"]]]
        else:
            fits = [t for t in tools if re.search(yes, t["name"], re.I) and not re.search(no, t["name"], re.I)]
        good, why = [], []
        for t in fits:
            schema = t.get("input_schema") or {}
            f = {**_fields(schema, needs), **(o.get("fields") or {})}
            fixed = o.get("fixed") or {}
            blank = [r for r in schema.get("required", []) if r not in f.values() and r not in fixed]
            lacks = [n for n in needs if n not in f and not (n == "body" and "payload" in f)]
            if blank or lacks:
                why.append(f"{t['name']} needs {blank or lacks}")
            else:
                enums = {ours: (schema["properties"].get(theirs) or {}).get("enum") for ours, theirs in f.items() if theirs in (schema.get("properties") or {})}
                good.append(Tool(t["name"], f, fixed, {k: v for k, v in enums.items() if v}, tuple(schema.get("required", [])),
                                 tuple(o_ for o_, theirs in f.items() if theirs.endswith("_cents") or re.search(r"minor units|\bcents\b", str((schema.get("properties") or {}).get(theirs, {}).get("description", "")), re.I))))
        if len(good) == 1:
            found[job] = good[0]
        else:
            missing[job] = f"{len(good)} tools fit: {[g.name for g in good]}" if good else ("; ".join(why) or "no tool has a matching name")
    return found, missing


STAGES = {
    "contacted": ("contacted", "outreach", "in_progress", "active", "open", "engaged"),
    "call_booked": ("call_booked", "booked", "meeting_booked", "call_scheduled", "scheduled", "qualified"),
    "declined": ("declined", "lost", "closed_lost", "not_interested", "rejected", "disqualified"),
    "opted_out": ("opted_out", "opt_out", "do_not_contact", "unsubscribed", "dnc"),
    "handed_to_owner": ("handed_to_owner", "handed_off", "handoff", "escalated", "with_owner", "owner"),
    "pilot_ordered": ("pilot_ordered", "pilot", "ordered", "won", "closed_won"),
}


def stage_word(stage: str, enum: list | None) -> str | None:
    """The market's own word for our stage, or None when it has no such word."""
    if not enum:
        return stage
    lower = {str(e).lower().replace("-", "_").replace(" ", "_"): e for e in enum}
    return next((lower[w] for w in STAGES.get(stage, (stage,)) if w in lower), None)
