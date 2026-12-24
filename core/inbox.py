"""Durable inbound events. An event is stored whole before anyone acknowledges it.

receive() does its protective work in one transaction: store the event, record a plain request to stop,
reset the unanswered counter. There is no moment where the event is acknowledged and the stop is lost.
It runs during an owner pause, because recording "do not contact me" sends nothing.

Until an event is resolved, the gate (G_INBOX) refuses new contact with that person, so wording the stop
patterns miss still halts outreach until the conversation agent or the owner has read it.
"""
from __future__ import annotations

import hashlib
import json
import re

from .db import tx
from .quarantine import scan

# High precision on purpose. A recorded stop is permanent, so doubtful wording goes to the owner instead (MAYBE_STOP).
_WHO = r"(me|us|my (?:team|company|colleagues?)|our (?:team|company|firm|office|staff))"
STOP = [re.compile(p, re.I) for p in (
    r"\b(stop|quit|cease|discontinue)\s+(contacting|emailing|e-mailing|messaging|mailing|spamming|bothering)\b",
    rf"\b(stop|quit|cease)\s+(writing|calling|texting)\s+(to\s+)?{_WHO}\b",
    r"\b(stop|quit|cease|discontinue)\s+(sending\s+)?(me\s+|us\s+)?(these|this|those|any|more|your|all|e?-?mails?|messages?)(\s+(e?-?mails?|messages?|mailings?|communications?|contact))?\s*(?=[.!,]|$)",
    rf"\b(do not|don'?t|never)\s+(ever\s+)?(contact|email|e-mail|message|mail|write(\s+to)?|call|text)\s+(to\s+)?{_WHO}(\s+(again|any ?more|ever|please))*\s*(?=[.!,;]|$|\band\b|\bor\s+(any(one|body)?|my|our|us)\b)",
    r"\bunsubscribe\b", r"\bopt(ing)?[- ]?(me |us )?out\b",
    r"\b(remove|take|delete)\s+(me|us|my (address|email|e-mail|name|details))\s+(from|off)\b",
    r"\bno more\s+(e?-?mails?|messages?|contact)\b", r"\bleave (me|us) alone\b", r"\blose my (number|email|address)\b",
    r"\b(rather|prefer|want|wish) (to )?not (to )?(hear|be contacted)\b", r"\b(do not|don'?t|never) (want|wish) to (hear|be contacted)\b",
    r"\A\s*(please\s+)?stop(\s+please)?[.!]*\s*\Z",
)]
MAYBE_STOP = re.compile(r"\bspam\w*\b|\bquit it\b|\bgo away\b|\bharass\w*|\bannoy\w*|\benough (already|of this)\b|\bhow did you get my\b|\breport(ing)? (you|this)\b"
                        r"|\b(do not|don'?t|never) (contact|email|e-mail|message|mail|write to|call|text) (me|us) (on|at|here)\b|\bstop (it|this|that)\b"
                        r"|\bwhy (are|do) you keep\b|\bnot (to )?(contact|email|message) (me|us)\b", re.I)
_ENGLISH = set("a an and are as at be but by can cannot could do does for from good have hello help how i if in is it let me my no not of ok okay on one or our "
               "out please price send so soon sounds stop sure team thank thanks that the then there this time to us we what when which who will with work would yes you your need want call talk change changes code budget pilot offer bug bugs small new now next week approve go ahead please day also more than about any some "
               "all sorry he she they his her their its into only just one two three has had been because after before again still very much many other over "
               "new first last back make made take get got give see look like know think want keep start finish cancel order budget cost how where why".split())


def _own_words(text: str) -> str:
    """Ignore quoted lines, so our own footer in a reply is not read as the person's request."""
    return "\n".join(line for line in text.replace("\u2019", "'").splitlines() if not line.lstrip().startswith(">"))


def asks_to_stop(text: str) -> bool:
    return any(p.search(_own_words(text)) for p in STOP)


def not_english(text: str) -> bool:
    own = _own_words(text)
    letters = [c for c in own if c.isalpha()]
    if letters and sum(ord(c) > 0x24F for c in letters) / len(letters) > 0.3:
        return True
    words = re.findall(r"[^\W\d_]+", own.lower())
    return len(words) >= 4 and sum(w in _ENGLISH for w in words) / len(words) < 0.2


def unclear(text: str) -> str | None:
    """Why this message must wait for the owner, or None. Silence costs a day; a wrong message costs trust."""
    if MAYBE_STOP.search(_own_words(text)):
        return "it may be a request to stop"
    return "it is not in English" if not_english(text) else None


class Inbox:
    def __init__(self, db, clock, memory, pipeline, tracer):
        self.db, self.clock, self.memory, self.pipeline, self.tracer = db, clock, memory, pipeline, tracer

    def receive(self, event_id: str, text: str, *, sender: str | None = None, person_id: str | None = None) -> dict:
        digest = hashlib.sha256(json.dumps([person_id, sender, text]).encode()).hexdigest()[:16]
        with tx(self.db):
            people = {person_id} if person_id else set()
            if sender:
                people.update(self.pipeline.people_at(sender))
                if not people:                      # unknown sender: still remember the address
                    people = {f"address:{sender.strip().lower()}"}
                    self.pipeline.remember_addresses(next(iter(people)), [sender])
            if not people:
                raise ValueError("an inbound event needs a sender or a person_id")
            stop, flags = asks_to_stop(text), scan(text)
            doubt = None if stop or flags else unclear(text)
            old = self.db.execute("SELECT content_hash FROM inbound_events WHERE event_id=?", (event_id,)).fetchone()
            outcome = "new" if old is None else "duplicate" if old[0] == digest else "conflict"
            if stop:                                # honoured even when an event id is reused with new content
                for p in sorted(people):
                    self.memory.record_opt_out(p, f"inbound:{event_id}")
            if outcome == "new":
                state = "processed" if stop else "quarantined" if flags or doubt else "pending"
                owner = person_id or min(people)
                self.db.execute(
                    "INSERT INTO inbound_events (event_id, content_hash, received_at, state, person_id, sender, text, "
                    "flags_json, processed_at, disposition) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (event_id, digest, self.clock.now(), state, owner, sender, text, json.dumps(flags + ([f"unclear: {doubt}"] if doubt else [])),
                     self.clock.now() if stop else None, "opt_out_recorded" if stop else None))
                for p in people:
                    if self.pipeline.get(p):
                        self.pipeline.upsert(p, unanswered=0)
        self.tracer.write(trigger="reply_received", event_id=event_id, tool="inbox", prospect_id=person_id or min(people),
                          outcome=f"inbound_{outcome}", stop_recorded=stop, quarantine_flags=len(flags),
                          reason="stored before acknowledgement")
        return {"outcome": outcome, "stop_recorded": stop, "flags": flags, "unclear": doubt, "people": sorted(people)}

    def unresolved(self, person_id: str | None = None) -> list[dict]:
        """Open events, including those of any record sharing a mailbox with this person."""
        rows = self.db.execute("SELECT * FROM inbound_events WHERE state<>'processed' AND person_id IS NOT NULL ORDER BY rowid")
        if person_id is None:
            return [dict(r) for r in rows]
        same = {person_id} | {r[0] for r in self.db.execute(
            "SELECT b.person_id FROM person_addresses a JOIN person_addresses b ON a.address=b.address WHERE a.person_id=?",
            (person_id,))}
        return [dict(r) for r in rows if r["person_id"] in same]

    def resolve(self, event_id: str, disposition: str, *, by_owner: bool = False) -> bool:
        """An agent closes an ordinary event. Only the owner closes a quarantined one."""
        allowed = ("pending", "quarantined") if by_owner else ("pending",)
        cur = self.db.execute(
            f"UPDATE inbound_events SET state='processed', processed_at=?, disposition=? WHERE event_id=? "
            f"AND state IN ({','.join('?' * len(allowed))})", (self.clock.now(), disposition, event_id, *allowed))
        return cur.rowcount == 1
