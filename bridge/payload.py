"""Reads event payloads whose exact field names we have not seen. Looks for each fact under the names it may have.
What cannot be read is reported by field name only, so a report never holds a person's words."""
from __future__ import annotations

from typing import Any

from .world import WorldError, unwrap

NAMES = {
    "text": ("text", "body", "body_text", "content", "message", "plain", "snippet"),
    "sender": ("from", "from_address", "sender", "from_email", "sender_email", "email", "address"),
    "person": ("from_person", "from_person_id", "prospect_id", "person_id", "contact_id", "sender_id", "persona_id", "customer_id", "lead_id"),
    "lead": ("lead_id", "account_id", "company_id"),
    "subject": ("subject", "title"),
    "message_id": ("message_id", "mail_id", "content_id", "id"),
    "thread": ("thread_id", "conversation_id", "thread"),
    "approval": ("approval_id", "request_id", "approval_request_id", "id"),
    "decision": ("decision", "outcome", "status", "result", "approved", "verdict"),
    "note": ("note", "reason", "comment", "feedback", "message"),
    "edited": ("edited_body", "edited_text", "edited", "revised_body", "new_body"),
    "order": ("order_id", "pilot_id", "id"),
    "status": ("status", "state", "stage"),
    "channel": ("channel_id", "channel"),
    "kind": ("kind", "type", "event_type"),
    "change": ("change", "text", "summary", "description", "message", "note", "details"),
}
YES, NO = {"approved", "approve", "yes", "accepted", "granted", "true", "ok"}, {"rejected", "refused", "denied", "declined", "no", "false", "reject", "deny"}


def clean(payload: Any) -> dict:
    try:
        p = unwrap(payload)
    except WorldError:
        return {}
    return p if isinstance(p, dict) else {}


def find(payload: dict, fact: str) -> Any:
    """The nearest match wins: this level first, then one level of nested objects."""
    for level in (payload, *(v for v in payload.values() if isinstance(v, dict))):
        for n in NAMES[fact]:
            v = level.get(n)
            if fact in ("sender", "person") and isinstance(v, dict):
                v = v.get("email") or v.get("address") or v.get("id")
            if v not in (None, "", [], {}) and not isinstance(v, dict):
                return v
    return None


def decision(payload: dict) -> bool | None:
    v = find(payload, "decision")
    word = str(v).strip().lower()
    return True if word in YES else False if word in NO else None


def shape(obj: Any, depth: int = 0) -> Any:
    """Field names and types, never values."""
    if isinstance(obj, dict) and depth < 4:
        return {str(k)[:40]: shape(v, depth + 1) for k, v in list(obj.items())[:40]}
    if isinstance(obj, list):
        return [shape(obj[0], depth + 1)] if obj else []
    return type(obj).__name__
