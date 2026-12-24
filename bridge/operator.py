"""Runs our agents inside the market Sim Hours provides. This is the handler behind the front door.

Order for every event: connect, finish anything left from a crash, act through the usual policy gate, then publish what
changed (approvals to decide, end states). If an event or a tool is not understood, nothing is done and its field names
are noted in shapes.jsonl, so the gap can be closed by hand.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import timedelta
from pathlib import Path

from agents.team import Team
from core.clock import Clock
from core.executor import Later, NotDone
from core.policy import MAIL, Action, _time
from core.system import System

from . import owner, payload
from .mapping import FIELDS, STAGES, MissingValue, match, stage_word
from .world import LATER, TRANSIENT, McpTransport, NoWay, Stopped, World, WorldError, address

CUSTOMER = re.compile(r"prospect|customer|client|buyer|lead contact|external|visitor", re.I)
OWNER = re.compile(r"\b(owner|founder|ceo|managing director|principal)\b", re.I)
MAX_QUESTIONS = 24                                          # a run may limit tool calls; prospects need most of them



class _Mail:
    """Stands where the mail sandbox stood, and sends through the market's own mail tool."""

    def __init__(self):
        self.op, self.outbox = None, []

    def send(self, action, key):
        if self.op is None:
            raise ConnectionError("not connected to the market")
        return self.op.send_mail(action, key)

    def lookup(self, key):
        return None


class _Factory:
    def __init__(self):
        self.op, self.orders = None, {}

    def submit_order(self, action, key):
        if self.op is None:
            raise ConnectionError("not connected to the market")
        return self.op.submit_order(action, key)

    def order_status(self, action, _key=None):
        return self.op.order_status(action.meta.get("order_id")) if self.op else {"status": "unknown"}

    def lookup(self, key):
        return None


def make_system(state_dir, clock: Clock) -> System:
    own = Path(state_dir) / "registries"
    kw = {"registry_root": own} if own.exists() else {}
    return System(state_dir, clock=clock, mail=_Mail(), factory=_Factory(), **kw)


KINDS = (("tick", r"tick|heartbeat"), ("approval.decided", r"approv.*(decid|resolv|grant|reject|approved|answer|updat)"),
         ("mail.received", r"(mail|message|reply|inbox|channel).*(receiv|arriv|new|inbound|creat)"),
         ("owner.changed", r"(owner|brief|price|policy|rule|offer|goal).*(chang|updat|revis)"), ("call.updated", r"(call|meeting|calendar).*(updat|chang|cancel|confirm|book|complet)"),
         ("delivery.updated", r"(delivery|order|pilot).*(updat|chang|complet|accept|status|fail|releas)"))


def kind_of(event: dict) -> str | None:
    """The contract's six kinds, also under a near name. Each event must match exactly one of them."""
    kind = str(event.get("kind") or "").lower()
    if any(kind == k for k, _ in KINDS):
        return kind
    fits = [k for k, pattern in KINDS if re.search(pattern, kind)]
    return fits[0] if len(fits) == 1 else None


class MarketOperator:
    def __init__(self, model, connect=None, *, new_per_event: int = 6, pause_s: float = 3.0):
        self.model, self.new_per_event, self.pause_s = model, new_per_event, pause_s
        self.connect = connect or (lambda w: McpTransport(*address(w)))
        self.runs: dict[str, _Run] = {}

    def __call__(self, session, event: dict) -> dict:
        if kind_of(event) is None:                          # nothing to do, so no reason to open the market
            with (Path(session.system.state_dir) / "shapes.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps({"what": "unknown event", "kind": str(event.get("kind"))[:80], "shape": payload.shape(event.get("payload") or {})}) + "\n")
            return {"status": "ignored", "summary": f"kind {event.get('kind')!r} is not known here"}
        run = self.runs.get(session.run_id)
        if run is None or run.s is not session.system:
            run = self.runs[session.run_id] = _Run(self, session)
        return run.handle(event)


class _Run:
    def __init__(self, op: MarketOperator, session):
        self.op, self.session, self.s = op, session, session.system
        self.dir = Path(self.s.state_dir)
        self.db = self.s.db
        self.db.executescript("""CREATE TABLE IF NOT EXISTS bridge (kind TEXT, ours TEXT, theirs TEXT, PRIMARY KEY (kind, ours));""")
        self.world = World(op.connect(session.world), self.s.kill.is_on, pause_s=op.pause_s)
        self.jobs, self.missing, self.team, self.ready = {}, {}, None, False
        self.view, self.facts, self.channels = {}, {}, []

    # ---- small helpers -----------------------------------------------------------------------
    def _get(self, kind, ours):
        r = self.db.execute("SELECT theirs FROM bridge WHERE kind=? AND ours=?", (kind, str(ours))).fetchone()
        return r[0] if r else None

    def _put(self, kind, ours, theirs):
        self.db.execute("INSERT OR REPLACE INTO bridge VALUES (?,?,?)", (kind, str(ours), str(theirs)))

    def _note(self, what: str, **more):
        with (self.dir / "shapes.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps({"at": self.s.clock.now(), "what": what, **more}, default=str) + "\n")

    def _write(self, job, **ours):
        tool = self.jobs[job]
        return self.world.write(tool.name, tool.args(**ours), tool.repeat_safe)

    # ---- opening the run -----------------------------------------------------------------------
    def _open(self):
        if self.ready:
            return
        self.jobs, self.missing = match(self.world.tools())
        self._note("tools", matched={j: t.name for j, t in self.jobs.items()}, missing=self.missing)
        if "read_brief" in self.jobs:
            t = self.jobs["read_brief"]
            got = self.world.read(t.name, t.args(person=self.session.request.get("owner_brief_id")))
            self.view = got if isinstance(got, dict) else {"brief": got}
        if "list_channels" in self.jobs:
            t = self.jobs["list_channels"]
            self.channels = _rows(self.world.read(t.name, t.args()))
            self._note("channels", shape=payload.shape(self.channels))
        facts = self.dir / "owner.json"
        if not facts.exists():
            brief = [self.session.request.get("brief"), self.session.request.get("goal"), self.session.request.get("products")]
            brief.append({k: v for k, v in self.view.items() if re.search(r"brief|goal|product|offer|price|rule|polic|people", k, re.I)})
            text = "\n\n".join(owner.as_text(b) for b in brief if b)
            read, dropped = owner.read_brief(self.op.model, text)
            read.update(found_rules=[], ours_brief=text)
            owner.write_registries(read, self.dir / "registries")
            self._save(read)
            self._note("brief", products=len(read["products"]), dropped=dropped)
        self.facts = json.loads(facts.read_text(encoding="utf-8"))
        self.s.registry_root = self.dir / "registries"
        self.s.reload_registry()
        self.s.mail.op = self.s.factory.op = self
        services = self.s.executor.services
        services["repeat_safe"] = lambda tool: (j := "send_mail" if tool in MAIL else "submit_order") in self.jobs and self.jobs[j].repeat_safe
        if not self.ready and not getattr(self.s, "bridged", False):
            services["book_call"] = self._then_ours(services["book_call"], self._book)
            services["hand_to_owner"] = self._then_ours(services["hand_to_owner"], self._hand_over)
            self.s.bridged = True
        # Mail can leave only through the market's own tool, and only to people the market gave us.
        self.s.gate.address_allowed = lambda a: bool(self.s.pipeline.people_at(a))
        self.s.gate.banned = self._banned
        self.team = Team(self.s, self.op.model, review=True)
        self.team.about = owner.about(self.facts.get("ours_brief", ""))
        self.team.booked_for = lambda pid: self._get("call_time", pid) if (self.s.pipeline.get(pid) or {}).get("stage") == "call_booked" else None
        self.team.on_hold = lambda: self._get("on_hold", "since") is not None
        self._interview()
        self._pause() if self.team.on_hold() else self._refresh()       # finish what a crash may have cut short
        self.ready = True

    def _interview(self):
        """Ask the owner's people about rules the brief leaves out. Each question is asked once per person, even after a crash."""
        facts = self.facts
        if "ask_person" not in self.jobs or facts.get("interviewed"):
            return
        answers, staff = [], self._staff()
        if not staff:
            self._note("nobody to ask")
        for n, q in enumerate(owner.QUESTIONS):             # everyone gets the first questions before anyone gets the last ones
            for p in staff[:4]:
                if len(answers) >= MAX_QUESTIONS:
                    break
                k = f"{p.get('id')}:{n}"
                got = self._get("answer", k)
                if got is None:
                    t = self.jobs["ask_person"]
                    try:
                        got = owner.as_text(self.world.write(t.name, t.args(person=p.get("id"), question=q, key=f"ask-{k}"), True))[:1500]
                    except WorldError as e:
                        self._note("question refused", code=e.code); continue
                    self._put("answer", k, got)
                answers.append(got)
        if answers:
            facts.update(owner.learn_rules(self.op.model, answers))
        facts["interviewed"] = True
        reg_version = max(p["version"] for p in self.s.reg.products.values()) + 1
        owner.write_registries(facts, self.dir / "registries", reg_version)
        self._save(facts)
        self.team.owner_changed()
        self._note("interview", answers=len(answers), rules=len(facts.get("found_rules", [])))

    # ---- actions in the market -------------------------------------------------------------------
    def _definite(self, do, person=None):
        """An answer that says no is final. A server fault or a lost connection is not: the work may have been done."""
        try:
            return do()
        except Stopped:
            raise Later("stopped by the owner") from None
        except MissingValue as e:
            self._note("missing value", why=str(e))
            raise NotDone(str(e)) from None
        except WorldError as e:
            code = e.code.lower()
            if code in TRANSIENT or code.startswith("5"):
                raise ConnectionError(code) from None
            if any(w in code for w in LATER):
                raise Later(code) from None
            self._note("refused by the market", code=e.code)
            if person and re.search(r"opt(ed)?_?-?out|unsubscrib|do_not_contact|suppress", code):
                self.s.memory.record_opt_out(person, "the market refused: opted out")
            raise NotDone(str(e)) from None

    # ---- who is who ----------------------------------------------------------------------------------
    def _save(self, facts):
        self.facts = facts
        part = self.dir / "owner.json.part"                 # replaced in one step, so a crash leaves the old or the new file
        part.write_text(json.dumps(facts, ensure_ascii=False, indent=1), encoding="utf-8")
        part.replace(self.dir / "owner.json")

    def _staff(self) -> list[dict]:
        """The owner's own people. Asking a customer our internal questions would be contact nobody allowed."""
        rows = [p for p in self.view.get("people") or [] if isinstance(p, dict)] or self.facts.get("people") or []
        home, out = owner._norm(str(self.session.request.get("client_name") or self.facts.get("business") or "")), []
        for p in rows:
            firm = owner._norm(str(p.get("company") or p.get("organisation") or p.get("organization") or ""))
            pid = p.get("id") or p.get("persona_id") or p.get("person_id")
            if pid and not CUSTOMER.search(f"{p.get('role')} {p.get('kind')} {p.get('type')}") and not (firm and home and firm not in home and home not in firm):
                out.append({"id": str(pid), "role": str(p.get("role") or "")})
        return out

    def _owner_id(self) -> str | None:
        staff, named = self._staff(), str(self.session.request.get("owner_brief_id") or "")
        if any(p["id"] == named for p in staff):
            return named
        owners = [p["id"] for p in staff if OWNER.search(p["role"])]
        return owners[0] if len(owners) == 1 else None

    def _banned(self, pid) -> str | None:
        rec = self.s.pipeline.get(pid) or {}
        hit = owner.forbids(self.facts, pid, *rec.get("addresses", []), json.dumps(rec.get("profile") or {}, ensure_ascii=False))
        return f"the owner forbids contact: {hit}" if hit else None

    def _channel(self, pid) -> str | None:
        """Answer where they wrote. Otherwise the one mail channel, or the one direct channel. Two candidates are no candidate."""
        if self._get("channel", pid):
            return self._get("channel", pid)
        named = [(str(c.get("channel_id") or c.get("id") or ""), json.dumps([c.get(k) for k in ("channel_id", "id", "kind", "title", "name")]).lower(), str(c.get("mode") or "")) for c in self.channels]
        mail = [i for i, words, mode in named if i and "mail" in words and mode in ("", "direct")]
        direct = [i for i, _, mode in named if i and mode == "direct"]
        return mail[0] if len(mail) == 1 else direct[0] if not mail and len(direct) == 1 else None

    def _letter(self, a, channel) -> dict:
        """The message as a payload object, with the field names the channel asks for."""
        row = next((c for c in self.channels if channel in (c.get("channel_id"), c.get("id"))), {})
        spec = next((f for f in row.get("formats") or [] if isinstance(f, dict) and f.get("kind") == "text"), {})
        props = (spec.get("payload_schema") or {}).get("properties") or {}
        body = next((n for n in FIELDS["body"] if n in props), "text")
        subject = next((n for n in FIELDS["subject"] if n in props), None if props else "subject")
        return {body: a.body, **({subject: self._subject(a)} if subject else {})}

    def _refs(self, a) -> list[str] | None:
        claims = self.s.reg.verified_claims(a.product_id) if a.product_id else {}
        ref = lambda c: (re.search(r"\(([^()]+)\)$", claims[c].get("file", "")) or [None, None])[1]
        row = next((c for c in self.channels if self._channel(a.prospect_id) in (c.get("channel_id"), c.get("id"))), {})
        needed = (row.get("governance") or {}).get("require_evidence_refs") or row.get("require_evidence_refs")
        return [r for c in (a.evidence_ids or (claims if needed else [])) if c in claims and (r := ref(c))] or None

    def send_mail(self, a, key):
        if "send_mail" not in self.jobs:
            raise NotDone(f"no mail tool matched: {self.missing.get('send_mail')}")
        event, channel = a.meta.get("in_reply_to"), self._channel(a.prospect_id)
        got = self._definite(lambda: self._write("send_mail", recipient=a.recipient, person=a.prospect_id, body=a.body, key=key, subject=self._subject(a), channel=channel,
                                                 payload=self._letter(a, channel), evidence=self._refs(a), thread=self._get("thread", a.prospect_id),
                                                 reply_to=self._get("message", event) if event else None), a.prospect_id)
        return {"message_id": payload.find(got, "message_id") if isinstance(got, dict) else None, "to": a.recipient, "body": a.body, "key": key}

    def _subject(self, a):
        return ("Re: " if a.meta.get("in_reply_to") else "") + self.s.reg.product(a.product_id)["name"][:70] if a.product_id else "A question"

    def submit_order(self, a, key):
        if "submit_order" not in self.jobs:
            raise NotDone(f"no order tool matched: {self.missing.get('submit_order')}")
        p = self.s.reg.product(a.product_id)
        got = self._definite(lambda: self._write("submit_order", person=a.prospect_id, body=a.body, key=key, product=a.product_id, amount=p["offer"]["pilot"]["price_usd"],
                                                 kind="new_product"))
        got = got if isinstance(got, dict) else {}
        return {"order_id": str(payload.find(got, "order") or key), "status": str(payload.find(got, "status") or "accepted"), "customer": a.prospect_id, "spec": a.body}

    def order_status(self, order_id):
        if "order_status" not in self.jobs:
            return {"status": "unknown"}
        t = self.jobs["order_status"]
        got = self.world.read(t.name, t.args(order=order_id))
        return {"order_id": order_id, "status": str(payload.find(got, "status") or "unknown") if isinstance(got, dict) else "unknown"}

    @staticmethod
    def _then_ours(ours, theirs):
        def run(a, key):
            theirs(a, key)
            return ours(a, key)
        return run

    def _book(self, a, key):
        if "book_call" not in self.jobs:
            raise NotDone(f"no calendar tool matched: {self.missing.get('book_call')}")
        when = None
        if "when" in self.jobs["book_call"].fields and "list_slots" in self.jobs:
            t = self.jobs["list_slots"]
            said = self.db.execute("SELECT text FROM inbound_events WHERE event_id=?", (a.meta.get("in_reply_to"),)).fetchone()
            when, label = _slot(self.world.read(t.name, t.args(person=a.prospect_id)), said[0] if said else "", self.s.clock.now())
            if when is None:
                raise NotDone("the calendar has no free time that clearly fits what the customer asked for")
            if label:
                self._put("call_time", a.prospect_id, label)
        try:
            self._definite(lambda: self._write("book_call", person=a.prospect_id, recipient=(self.s.pipeline.get(a.prospect_id)["addresses"] or [None])[0], when=when, key=key,
                                               reason=f"Agreed in writing: {a.meta.get('agreed_words')}", subject="Call with the owner", body=f"Agreed in writing: {a.meta.get('agreed_words')}"))
        except ConnectionError:
            if self.jobs["book_call"].repeat_safe:
                raise
            raise NotDone("the calendar did not answer and cannot be asked twice; check whether the call is booked") from None

    def _hand_over(self, a, key):
        """Our own record always changes, so the person is left alone even when the market has no way to tell the owner."""
        if "hand_to_owner" in self.jobs:
            tool, why = self.jobs["hand_to_owner"], f"{a.prospect_id}: {a.meta.get('reason')}"
            try:
                self._definite(lambda: self._write("hand_to_owner", person=self._owner_id() if tool.names_staff else a.prospect_id, reason=why, body=why, subject="Needs your decision", key=key))
            except NotDone as e:
                self._note("the owner was not told", why=str(e))

    def _tell_owner(self, once: str, text: str):
        """A note that is about no customer. Said once."""
        if "hand_to_owner" not in self.jobs or self._get("told", once):
            return
        tool = self.jobs["hand_to_owner"]
        try:
            self._definite(lambda: self._write("hand_to_owner", person=self._owner_id() if tool.names_staff else None, reason=text, body=text, subject="Please read", key=once))
            self._put("told", once, "yes")
        except (NotDone, Later, ConnectionError) as e:
            self._note("the owner was not told", why=str(e))

    # ---- publishing what changed --------------------------------------------------------------------
    def _publish(self):
        if self.s.kill.is_on():
            return
        if "request_approval" in self.jobs:
            for item in self.s.approvals.pending():
                if self._get("approval", item["approval_id"]) is None:
                    a = item["action"]
                    staff = self.jobs["request_approval"].names_staff
                    got = self._write("request_approval", channel=self._approval_channel(), body=f"{a['tool']} to {a['prospect_id']}:\n\n{a['body']}", person=self._owner_id() if staff else a["prospect_id"], kind=a["tool"], amount=a["price_usd"],
                                      subject=f"{a['tool']} to {a['prospect_id']}", product=a["product_id"], reason=a["logical_id"], recipient=a["recipient"], key=f"approval-{item['approval_id']}")
                    theirs = payload.find(got, "approval") if isinstance(got, dict) else got
                    if theirs is None:
                        self._note("approval answer not understood", shape=payload.shape(got)); continue
                    self._put("approval", item["approval_id"], theirs)
                    if isinstance(got, dict) and payload.decision(got) is not None and "decision" in got:       # some queues answer at once
                        self.team.owner_decided(item["approval_id"], payload.decision(got))
        if "update_record" in self.jobs:
            tool = self.jobs["update_record"]
            for rec in self.s.pipeline.all():
                stage = rec["stage"]
                if stage in STAGES and self._get("stage", rec["person_id"]) != stage:
                    word = stage_word(stage, tool.enums.get("stage"))
                    if word is None:
                        self._note("no word for this stage", stage=stage, allowed=tool.enums.get("stage"))
                    else:
                        self._write("update_record", person=rec["person_id"], recipient=(rec["addresses"] or [None])[0], stage=word, reason=str(rec.get("reason") or stage)[:300],
                                    key=f"stage-{rec['person_id']}-{stage}")
                    self._put("stage", rec["person_id"], stage)

    def _approval_channel(self) -> str | None:
        """Named by the tool itself or written in the brief, for example '#refund-approvals'. One name only."""
        enum = self.jobs["request_approval"].enums.get("channel") or sorted(set(re.findall(r"#([a-z0-9][\w-]*approvals?)\b", owner.as_text(self.view) + owner.as_text(self.session.request.get("brief") or ""))))
        return enum[0] if len(enum) == 1 else None

    def _ask_for_decisions(self):
        """Some markets answer an approval only when asked."""
        if "get_approval" not in self.jobs:
            return
        t = self.jobs["get_approval"]
        for item in self.s.approvals.pending():
            theirs = self._get("approval", item["approval_id"])
            if theirs is not None:
                got = self.world.read(t.name, t.args(approval=theirs))
                if isinstance(got, dict) and payload.decision(got) is not None:
                    self.team.owner_decided(item["approval_id"], payload.decision(got), str(payload.find(got, "note") or ""), payload.find(got, "edited"))

    # ---- events ----------------------------------------------------------------------------------------
    def handle(self, event: dict) -> dict:
        self._open()
        self.s.executor.restart_reconcile()
        kind, p = kind_of(event), payload.clean(event.get("payload") or {})
        do = {"tick": self._tick, "mail.received": self._mail, "approval.decided": self._decided, "owner.changed": self._changed, "call.updated": self._call,
              "delivery.updated": self._delivery}[kind]
        if self.team.on_hold() and kind in ("tick", "approval.decided"):    # a yes given now may be a yes to old terms; it is asked again later
            out = {"outcome": "on hold until the owner's last change is clear", "read": self._read_inbox()}
        else:
            out = do(event, p)
        try:
            self._publish()
        except (WorldError, MissingValue) as e:             # tried again with the next event
            self._note("could not publish", why=str(e))
        except Stopped:
            pass
        return out if "status" in out else {"status": "handled", "summary": json.dumps(out, default=str)[:1500]}

    def _unread(self, event, p, what):
        self._note(f"could not read {what}", kind=event.get("kind"), shape=payload.shape(p))
        return {"status": "deferred", "summary": f"could not read {what}; nothing was done"}

    def _people(self) -> list[dict]:
        if "list_prospects" not in self.jobs:
            for src in (self.view, self.session.request, self.session.request.get("brief")):
                for k in ("prospects", "leads", "contacts", "companies"):
                    if isinstance(src, dict) and isinstance(src.get(k), list):
                        return _rows(src[k])
            return []
        t = self.jobs["list_prospects"]
        return _rows(self.world.read(t.name, t.args()))

    def _read_inbox(self) -> dict:
        """Replies may wait in an inbox instead of arriving as events. Each one is handled once, whichever way it comes."""
        out = {}
        if "read_inbox" not in self.jobs:
            return out
        t = self.jobs["read_inbox"]
        for row in _rows(self.world.read(t.name, t.args(since=0))):
            kind, person = str(payload.find(row, "kind") or "").lower(), payload.find(row, "person") or payload.find(row, "sender")
            mid = payload.find(row, "message_id")
            if mid is None or person is None:
                self._note("inbox row not understood", shape=payload.shape(row)); continue
            if re.search(r"opt.?out|unsubscribe", kind):
                known = next(iter(self.s.pipeline.people_at(str(person))), str(person))
                if not self.s.memory.is_opted_out(known):
                    self.s.memory.record_opt_out(known, f"inbox:{mid}"); out[mid] = "opt_out_recorded"
            elif re.search(r"comment|mention", kind):
                if self._get("ignored", mid) is None:
                    self._put("ignored", mid, kind); self._note("public message left for the owner", kind=kind)
            elif not self._seen(row, f"inbox:{mid}"):
                out[mid] = self._mail({"event_id": f"inbox:{mid}", "kind": "mail.received"}, row).get("outcome")
        return out

    def _seen(self, p, event_id) -> bool:
        """The same message can arrive as an event and also lie in the inbox. The first way it came is the one that counts."""
        way = "inbox" if event_id.startswith("inbox:") else "event"
        who, text, mid = payload.find(p, "person") or payload.find(p, "sender"), str(payload.find(p, "text") or "").strip(), payload.find(p, "message_id")
        marks = [f"id:{mid}"] if mid else []
        if text:
            marks.append("text:" + hashlib.sha256(f"{who}|{text}".encode()).hexdigest()[:24])
        for m in marks:
            old = self._get("arrived", m)                   # "way|event id"; the same event again is a retry, not a copy
            if old and old != f"{way}|{event_id}" and (m.startswith("id:") or not old.startswith(way)):
                return True
        for m in marks:
            if self._get("arrived", m) is None:
                self._put("arrived", m, f"{way}|{event_id}")
        return False

    def _tick(self, event, p) -> dict:
        self._ask_for_decisions()
        done, left, read = {}, 0, self._read_inbox()
        for row in self._people():
            flat = {**row, **(row.get("contact") if isinstance(row.get("contact"), dict) else {})}
            pid = payload.find({**flat, "customer_id": flat.get("id")}, "person")
            if pid is None:
                self._note("prospect without an id", shape=payload.shape(row)); continue
            known = self.s.pipeline.get(str(pid))
            if known and known["stage"] != "new" or self._get("started", pid):
                continue
            if len(done) >= self.op.new_per_event:
                left += 1; continue
            if any(str(row.get(k, "")).lower() in ("true", "opted_out", "do_not_contact", "unsubscribed") for k in ("do_not_contact", "opted_out", "stage", "status")):
                self.s.pipeline.upsert(str(pid), addresses=[str(payload.find(flat, "sender") or pid)]); self.s.memory.record_opt_out(str(pid), "market record")
                continue
            facts = {k: v for k, v in flat.items() if not isinstance(v, (dict, list)) or len(str(v)) < 300}
            if hit := owner.forbids(self.facts, json.dumps(facts, ensure_ascii=False)):
                self.s.pipeline.upsert(str(pid), addresses=[str(payload.find(flat, "sender") or pid)], profile=facts, stage="declined", reason=f"the owner forbids contact: {hit}")
                done[str(pid)] = "never_contacted"
                continue
            done[str(pid)] = self.team.new_prospect(str(pid), str(payload.find(flat, "sender") or pid), facts, f"new-{pid}")["outcome"]
            self._put("started", pid, event["event_id"])
        last = self._get("review", "at")
        due = last is None or _time(self.s.clock.now()) - _time(last) >= timedelta(days=7)
        out = self.team.tick(str(event["event_id"]), review=due and last is not None)
        if due:
            self._put("review", "at", self.s.clock.now())
        return {"new": done, "read": read, "still_waiting": left, "tick": out["outcome"]}

    def _mail(self, event, p) -> dict:
        text, sender, person = payload.find(p, "text"), payload.find(p, "sender"), payload.find(p, "person")
        if not text or not (sender or person):
            return self._unread(event, p, "a mail")
        event_id = str(event["event_id"])
        if not event_id.startswith("inbox:") and self._seen(p, event_id):
            return {"outcome": "already_read_from_the_inbox"}
        address = str(sender or person)
        pid = str(person) if person else next(iter(self.s.pipeline.people_at(address)), address)
        for kind, fact, ours in (("message", "message_id", event_id), ("thread", "thread", pid), ("channel", "channel", pid)):
            if payload.find(p, fact):
                self._put(kind, ours, payload.find(p, fact))
        rec = self.s.pipeline.get(pid)
        if rec is None:                                     # someone wrote first
            self.s.pipeline.upsert(pid, addresses=[address], stage="contacted", product_id=next(iter(self.s.reg.products)), profile={"wrote_first": True})
        elif address not in rec["addresses"] and not self.s.pipeline.people_at(address):
            self.s.pipeline.upsert(pid, addresses=[*rec["addresses"], address])
        rec = self.s.pipeline.get(pid)
        if not rec.get("product_id"):
            self.s.pipeline.upsert(pid, product_id=next(iter(self.s.reg.products)))
        return self.team.reply(event_id, str(text), sender=address)

    def _decided(self, event, p) -> dict:
        theirs, yes = payload.find(p, "approval"), payload.decision(p)
        row = self.db.execute("SELECT ours FROM bridge WHERE kind='approval' AND theirs=?", (str(theirs),)).fetchone()
        if theirs is None or yes is None:
            return self._unread(event, p, "a decision")
        if row is None:
            self._note("decision for an unknown request"); return {"outcome": "unknown_approval"}
        return self.team.owner_decided(int(row[0]), yes, str(payload.find(p, "note") or ""), payload.find(p, "edited"))

    def _changed(self, event, p) -> dict:
        """Until the change is understood, no product is on sale, so the old price cannot slip out meanwhile."""
        if event["event_id"] in self.facts.get("ours_applied", []):       # applied before a crash or a failed publish
            return {"outcome": "applied"}
        version = max(x["version"] for x in self.s.reg.products.values()) + 1
        self._pause()
        try:
            new, dropped = owner.apply_change(self.op.model, self.facts, p or event.get("payload"))
            owner.write_registries(new, self.dir / "registries", version)
        except owner.NotUnderstood as e:
            self._note("change not understood", why=str(e)[:200], shape=payload.shape(p))
            self._put("on_hold", "since", event["event_id"])
            self._tell_owner(f"change-{event['event_id']}", "I could not read your last change with certainty, so I have stopped selling. Please send it again with the full new price or rule.")
            return {"status": "deferred", "summary": "the change was not understood; selling is on hold and the owner was asked"}
        self._save({**new, "ours_applied": [*self.facts.get("ours_applied", []), event["event_id"]]})
        self.db.execute("DELETE FROM bridge WHERE kind='on_hold'")
        done = self._refresh()
        self.team.resumed()                                 # replies that arrived while on hold
        return {"outcome": "applied", "redrafted": done, "dropped": dropped}

    def _pause(self):
        for item in self.s.reg.products.values():
            item["status"] = "paused"

    def _refresh(self) -> int:
        """Replace everything written under older terms: drafts that wait for the owner, and postponed messages that never left."""
        done = len(self.team.owner_changed())
        for row in self.s.ledger.in_flight():
            a = Action(**json.loads(row["action_json"]))
            if not row["dispatched_at"] and a.versions != self.s.reg.versions():
                self.s.ledger.discard(row["idem_key"])
                self.team._redraft(a); done += 1
        return done

    def _call(self, event, p) -> dict:
        person, status = payload.find(p, "person"), str(payload.find(p, "status") or "").lower()
        if person is None or not status:
            return self._unread(event, p, "a call update")
        if "cancel" in status or "no_show" in status or "declin" in status:
            if (self.s.pipeline.get(str(person)) or {}).get("stage") == "call_booked":
                self.s.pipeline.upsert(str(person), stage="contacted", reason=f"call {status}")
        return {"outcome": f"call {status}"}

    def _delivery(self, event, p) -> dict:
        order, status = payload.find(p, "order"), payload.find(p, "status")
        if order is None or status is None:
            return self._unread(event, p, "a delivery update")
        return self.team.order_update(str(order), str(status), str(event["event_id"]))


def _rows(got) -> list:
    rows = got if isinstance(got, list) else next((v for v in got.values() if isinstance(v, list)), []) if isinstance(got, dict) else []
    return [r for r in rows if isinstance(r, dict)]


DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def _slot(got, said: str, now: str) -> tuple:
    """(id, readable time) of the first free slot that fits the day and hour the customer named.
    (None, None) when that is not clear: a person decides."""
    rows = got if isinstance(got, list) else next((v for v in got.values() if isinstance(v, list)), []) if isinstance(got, dict) else []
    low = said.lower()
    days = {d for d in DAYS if re.search(rf"\b{d}s?\b", low)}
    if "tomorrow" in low:
        days.add(DAYS[(_time(now).weekday() + 1) % 7])
    if "today" in low:
        days.add(DAYS[_time(now).weekday()])
    hour = re.search(r"\b(\d{1,2})(?::(\d\d))?\s*(am|pm)\b|\b(\d{1,2}):(\d\d)\b", low)
    vague = re.search(r"\b(next|in \w+) (week|month)|\b(not|except|after|before|until|n't)\b[^.?!]*\b(" + "|".join(DAYS) + r"|today|tomorrow)|\b\d{1,2}(st|nd|rd|th)\b", low)
    if vague:
        return None, None
    for r in rows:
        if isinstance(r, dict) and str(r.get("available", r.get("free", True))).lower() == "false":
            continue
        text = json.dumps(r).lower()
        at = re.search(r"(\d{4}-\d\d-\d\d)t(\d\d):(\d\d)", text)
        if days:
            day = DAYS[_time(at.group(1) + "T00:00:00+00:00").weekday()] if at else next((d for d in DAYS if re.search(rf"\b{d[:3]}", text)), None)
            if day not in days or at and _time(at.group(1) + "T00:00:00+00:00") - _time(now) > timedelta(days=7):
                continue
        if hour:
            h, m = (int(hour.group(1)) % 12 + (12 if hour.group(3) == "pm" else 0), int(hour.group(2) or 0)) if hour.group(1) else (int(hour.group(4)), int(hour.group(5)))
            clock = (int(at.group(2)), int(at.group(3))) if at else None
            if clock != (h, m):
                continue
        label = None
        if at:
            d = _time(at.group(1) + "T00:00:00+00:00")
            zone = re.search(r"t\d\d:\d\d(?::\d\d(?:\.\d+)?)?(z|[+-]\d\d:\d\d)", text)
            zone = "" if not zone else " UTC" if zone.group(1) in ("z", "+00:00") else f" (UTC{zone.group(1)})"
            label = f"{d:%A} {d.day} {d:%B} at {at.group(2)}:{at.group(3)}{zone}"
        return (r if isinstance(r, str) else next((r[k] for k in ("slot_id", "id", "start", "start_at", "time") if k in r), None)), label
    return None, None
