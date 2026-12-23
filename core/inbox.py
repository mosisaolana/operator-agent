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

# High precision on purpose. A recorded stop is permanent, so doubtful wording is left pending instead.
STOP = [re.compile(p, re.I) for p in (
    r"\b(stop|quit|cease)\s+(contacting|emailing|e-mailing|messaging|mailing|writing( to)?|calling|sending)\b",
    r"\b(do not|don'?t|never)\s+(contact|email|e-mail|message|mail|write( to)?|call)\s+(me|us)\b",
    r"\bunsubscribe\b", r"\bopt(ing)?[- ]?(me |us )?out\b",
    r"\b(remove|take)\s+(me|us|my (address|email))\s+(from|off)\b",
    r"\A\s*stop[.!]*\s*\Z",
)]


def asks_to_stop(text: str) -> bool:
    """Ignore quoted lines, so our own footer in a reply is not read as the person's request."""
    text = text.replace("\u2019", "'")
    own = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith(">"))
    return any(p.search(own) for p in STOP)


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
            old = self.db.execute("SELECT content_hash FROM inbound_events WHERE event_id=?", (event_id,)).fetchone()
            outcome = "new" if old is None else "duplicate" if old[0] == digest else "conflict"
            if stop:                                # honoured even when an event id is reused with new content
                for p in sorted(people):
                    self.memory.record_opt_out(p, f"inbound:{event_id}")
            if outcome == "new":
                state = "processed" if stop else "quarantined" if flags else "pending"
                owner = person_id or min(people)
                self.db.execute(
                    "INSERT INTO inbound_events (event_id, content_hash, received_at, state, person_id, sender, text, "
                    "flags_json, processed_at, disposition) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (event_id, digest, self.clock.now(), state, owner, sender, text, json.dumps(flags),
                     self.clock.now() if stop else None, "opt_out_recorded" if stop else None))
                for p in people:
                    if self.pipeline.get(p):
                        self.pipeline.upsert(p, unanswered=0)
        self.tracer.write(trigger="reply_received", event_id=event_id, tool="inbox", prospect_id=person_id or min(people),
                          outcome=f"inbound_{outcome}", stop_recorded=stop, quarantine_flags=len(flags),
                          reason="stored before acknowledgement")
        return {"outcome": outcome, "stop_recorded": stop, "flags": flags, "people": sorted(people)}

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
