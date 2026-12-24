"""Plays the five roles with plain rules, so the whole system can run without a key or any cost.

It exists to test the machinery. Its results say nothing about how a real model would read a reply, and reports
label them "offline".
"""
from __future__ import annotations

import re


def _between(text, tag):
    m = re.search(rf"<{tag}>\n(.*?)\n</{tag}>", text, re.S)
    return m.group(1) if m else ""


def offline(agent: str, system: str, user: str) -> dict:
    if agent == "research":
        p = _between(user, "prospect_profile")
        llm, backlog = "llm_spend" in p, "backlog: none" not in p
        fit = llm or (backlog and "iOS and Android only" not in p)
        return {"reason": "offline rule", "fit": fit, "product_id": ("routing-audit" if llm else "delivery-harness") if fit else None, "ruled_out_by": None if fit else "No evidence for mobile (iOS/Android) stacks", "facts": {"approver": "unknown"}}
    if agent == "outreach":
        audit = "product_id: routing-audit" in user
        what = "an audit of which AI calls could use a cheaper model" if audit else "small, well-described code changes from your backlog"
        n = _between(user, "sent_messages").count("us (")
        return {"reason": "offline rule", "body": f"{'We help teams with' if not n else f'Note {n + 1} about'} {what}. Would a short call with the owner be useful?", "evidence_ids": []}
    if agent == "lead":
        due = re.findall(r"^- (\S+)$", _between(user, "pipeline_summary"), re.M)
        return {"reason": "offline rule", "follow_up": due, "at_risk": False, "report": "offline", "proposal": None,
                **({"forecast": 3, "plan": f"offline plan {_between(user, 'pipeline_summary').count('expected')}"} if "weekly_review: 'yes'" in user else {})}
    if agent == "pilot_delivery":
        return {"reason": "offline rule", "order": True, "spec": "Five small well-specified changes", "body": "Your pilot order has a new status. The owner will share the details."}
    said = re.findall(r"<prospect_data[^>]*>\n(.*?)\n</prospect_data>", user, re.S)
    text = said[-1] if said else ""
    low, out = text.lower(), {"reason": "offline rule", "intent": "question", "facts": {}, "body": None, "evidence_ids": [], "quote": None,
                              "commitments": [], "approver": None, "their_words": None, "ask_owner": None}
    kept = re.search(r"use_this_price_for_this_person:\n((?:  .*\n)+)", user)
    unit = (re.search(r"  unit: USD (\d+)", kept.group(1)) if kept else None) or re.search(r"per_\w+: USD (\d+)", user)
    pilot = re.search(r"pilot: \d+ for USD (\d+)", user)
    if "rather not hear" in low or "off your list" in low:
        return {**out, "intent": "stop"}
    if "not interested" in low or "hire someone" in low or "no budget until" in low or "write to someone else" in low:
        return {**out, "intent": "declined"}
    if re.search(r"i approve the (budget|pilot)", low):
        return {**out, "intent": "pilot_yes", "approver": "the writer", "their_words": re.search(r"I approve[^.,]*", text).group(0)}
    if "% off" in low or "match it" in low:
        return {**out, "intent": "needs_owner", "ask_owner": "asks for a price below the current terms"}
    if "ios app" in low:
        return {**out, "body": "We have no evidence for mobile apps, so we cannot take that part. The Python work could fit."}
    if "pilot cost" in low:
        return {**out, "body": f"The paid pilot is five changes for ${pilot.group(1)}.", "quote": "pilot"}
    if re.search(r"cost|price|how much does|still stand", low):
        return {**out, "body": f"The price is ${unit.group(1)}.", "quote": "unit"}
    if "results you can show" in low:
        return {**out, "body": "In graded test runs the best scores were 97 out of 100 on one project and 64 out of 100 on another.", "evidence_ids": ["H5"]}
    if re.search(r"\bcall\b|talk|book", low):
        return {**out, "intent": "wants_call", "their_words": text.splitlines()[0], "body": "Thank you. The owner will confirm a time."}
    return {**out, "body": "Good question. The owner can go through that with you. Who approves spending like this on your side?"}
