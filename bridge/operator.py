"""Runs our agents inside the market Sim Hours provides. This is the handler behind the front door.

Order for every event: connect, finish anything left from a crash, act through the usual policy gate, then publish what
changed (approvals to decide, end states). If an event or a tool is not understood, nothing is done and its field names
are noted in shapes.jsonl, so the gap can be closed by hand.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from datetime import timedelta
from pathlib import Path

from agents.team import Team
from core.clock import Clock
from core.executor import Later, NotDone
from core.inbox import asks_to_stop
from core.policy import MAIL, Action, _time, post_text
from core.terms import discounts
from core.system import System

from . import owner, pages, payload
from .mapping import FIELDS, STAGES, MissingValue, match, stage_word
from .world import LATER, TRANSIENT, McpTransport, NoWay, Stopped, World, WorldError, address

CUSTOMER = re.compile(r"prospect|customer|client|buyer|lead contact|external|visitor", re.I)
OWNER = re.compile(r"\b(owner|founder|ceo|managing director|principal)\b", re.I)
PREPARE_S, WORK_S = 48, 38                                  # seconds; an answer is due within 60
POST_EVERY = timedelta(days=3)
WANTS_APPROVAL = re.compile(r"\b(?:orders?|pilots?)\b[^.]*\b(?:needs?|requires?|waits? for|only with|without)\b[^.]*\b(?:approv|sign.?off)|\b(?:approv|sign.?off)\w*[^.]*\b(?:needed|required)\b[^.]*\b(?:orders?|pilots?)\b", re.I)
NEWS = re.compile(r"\b(?:live|released|delivered|completed?|done|shipped|failed|cancell?ed|rejected|blocked|delayed)\b", re.I)
BAD_NEWS = re.compile(r"\b(?:failed|cancell?ed|rejected|blocked|delayed)\b", re.I)
RANK = ("opted_out", "declined", "new", "contacted", "handed_to_owner", "call_booked", "pilot_ordered")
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


KINDS = (("tick", r"tick|heartbeat"), ("chat.message", r"^(team)?(chat|slack)\b(?!.*receiv)"), ("approval.decided", r"approv.*(decid|resolv|grant|reject|approved|answer|updat)"),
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

    def _run(self, session):
        run = self.runs.get(session.run_id)
        if run is None or run.s is not session.system:
            run = self.runs[session.run_id] = _Run(self, session)
        return run

    def prepare(self, session):
        """Called once when a session opens: read the owner's pages and ask his people before the first customer writes."""
        run = self._run(session)
        run.until = time.monotonic() + PREPARE_S
        run._open()

    def idle(self, session) -> bool:
        """One small step in the pause between two events. True while there is more to do."""
        run = self.runs.get(session.run_id)
        return bool(run and run.s is session.system and run.ready and run.rest())

    def __call__(self, session, event: dict) -> dict:
        if kind_of(event) is None:                          # nothing to do, so no reason to open the market
            with (Path(session.system.state_dir) / "shapes.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps({"what": "unknown event", "kind": str(event.get("kind"))[:80], "shape": payload.shape(event.get("payload") or {})}) + "\n")
            return {"status": "ignored", "summary": f"kind {event.get('kind')!r} is not known here"}
        run = self._run(session)
        run.until = time.monotonic() + WORK_S
        return run.handle(event)


class _Run:
    def __init__(self, op: MarketOperator, session):
        self.op, self.session, self.s = op, session, session.system
        self.dir = Path(self.s.state_dir)
        self.db = self.s.db
        self.db.executescript("""CREATE TABLE IF NOT EXISTS bridge (kind TEXT, ours TEXT, theirs TEXT, PRIMARY KEY (kind, ours));""")
        self.world = World(op.connect(session.world), self.s.kill.is_on, pause_s=op.pause_s)
        self.jobs, self.missing, self.team, self.ready = {}, {}, None, False
        self.view, self.facts, self.channels, self.who, self.until, self.missing_things = {}, {}, [], {}, 0.0, []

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
        if ours.get("person") and self.who:                  # some tools name the company, some the person
            lead = self.lead_of(ours["person"])
            ours = {**ours, "lead": lead, "person": lead if tool.fields.get("person") == "lead_id" else ours["person"]}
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
            found = self._pages()
            named = str(self.session.request.get("owner_brief_id") or "")
            text = found[named] if named in found else "\n\n".join([text, *found.values()])      # the page alone, so that the same page is read once
            read, dropped = owner.read_brief(self.op.model, text, self.dir.parent.parent / "briefs")
            all_text = "\n\n".join(found.values())
            evidence = pages.claims(all_text)
            missing = [x for f in found.values() if pages.claims(f) for x in pages.limits(f)]
            if "submit_order" in self.jobs and found:        # the market has an order tool, so orders go through it, whatever the model made of the brief
                read["products"] = [{**x, "orders_through_delivery_service": True} for x in read["products"]]
            read = owner.with_pages(read, evidence, missing, pages.rules(all_text))
            read["ours_missing"] = pages.missing_things(missing, " ".join(c["text"] for c in evidence))
            if pages.rules(all_text) and not re.search(r"\b(?:ask|check with|approv\w+)\b[^.\n]{0,40}\bbefore\b[^.\n]{0,30}\b(?:send|write|messag|email|contact)", all_text, re.I):
                # He wrote his rules down and none of them wants to see messages first. His own quote tool asks for an approval only for a discount.
                read["ours_posts"] = bool(re.search(r"\bmedia posts?\b[^.\n]{0,80}\b(?:evidence|aligned)", all_text, re.I))
                read["free_to_send"], read["ours_list_prices"] = "the owner's written rules ask for no approval of messages at list price", True
            read.update(found_rules=[], ours_brief="\n\n".join([*(owner.as_text(b) for b in brief[:2] if b and named in found), text, *(t for i, t in found.items() if i != named)]))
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
            services["publish_post"] = self._send_post
            services["hand_to_owner"] = self._then_ours(services["hand_to_owner"], self._hand_over)
            self.s.bridged = True
        # Mail can leave only through the market's own tool, and only to people the market gave us.
        self.s.gate.address_allowed = lambda a: bool(self.s.pipeline.people_at(a))
        self.s.gate.banned = self._banned
        self.s.rules_limit = 4000
        self.s.gate.prices_need_owner = not (self.facts.get("ours_list_prices") and not self.facts.get("found_ask_first"))
        self.missing_things = self.facts.get("ours_missing", [])
        self._meet()
        self.team = Team(self.s, self.op.model, review=True)
        self.team.direct_orders = self.team.cut_doubts = bool(self.facts.get("ours_list_prices"))
        self.team.after_answer, self.team.before_order, self.team.confirm_order = self._after_answer, self._before_order, self._confirm_order
        self.team.order_rule, self.s.gate.no_outreach = self._order_rule, self._no_outreach
        self.team.on_discount = self._no_discount if self.who else self.team.on_discount
        self.team.about = owner.about(self.facts.get("ours_brief", ""))
        self.team.booked_for = lambda pid: self._get("call_time", pid) if (self.s.pipeline.get(pid) or {}).get("stage") == "call_booked" else None
        self.team.on_hold = lambda: self._get("on_hold", "since") is not None
        self._interview()
        self._pause() if self.team.on_hold() else self._refresh()       # finish what a crash may have cut short
        self.ready = True

    # ---- the owner's pages and the people ---------------------------------------------------------
    def _pages(self) -> dict[str, str]:
        if "list_pages" not in self.jobs or "read_page" not in self.jobs:
            return {}
        out, t = {}, self.jobs["read_page"]
        for row in _rows(self.world.read(self.jobs["list_pages"].name, {})):
            pid = str(row.get("id") or row.get("page_id") or "")
            got = self.world.read(t.name, t.args(page=pid)) if pid else None
            text = payload.find(got, "text") if isinstance(got, dict) else got
            if text:
                out[pid] = str(text)
        self._note("pages", read=sorted(out))
        return out

    def _meet(self):
        """Who works where. The market lists companies as leads and their people as personas."""
        people = [p for p in self.view.get("personas") or [] if isinstance(p, dict) and p.get("id")]
        if not people or "list_prospects" not in self.jobs:
            return
        leads = {str(r["lead_id"]): r for r in self._people() if r.get("lead_id")}
        handles = {str(c.get("owner"))[7:]: c.get("handle") for c in self.channels if str(c.get("owner")).startswith("person:") and "mail" in str(c.get("kind"))}
        for p in people:
            pid, shown = str(p["id"]), str(p.get("display_name") or p.get("name") or p["id"])
            name, _, place = (x.strip() for x in shown.partition("\u00b7"))
            hits = [i for i, r in leads.items() if pid.startswith(i + "_") or r.get("company") and str(r["company"]).lower() in place.lower()]
            if len(set(hits)) == 1:
                r = leads[hits[0]]
                self.who[pid] = {"lead": hits[0], "name": name, "role": place.split(",")[0].strip() or str(p.get("role") or ""), "company": r.get("company"), "size": r.get("size"),
                                 "mailbox": handles.get(pid), "ask": [str(q) for q in p.get("suggested_questions") or []]}

    def lead_of(self, pid) -> str:
        return self._get("lead", pid) or (self.who.get(str(pid)) or {}).get("lead") or str(pid)

    def _profile(self, pid) -> dict:
        w = self.who.get(str(pid)) or {}
        return {k: v for k, v in (("name", w.get("name")), ("role", w.get("role")), ("company", w.get("company")), ("people in the company", w.get("size"))) if v}

    def _colleagues(self, pid) -> list[dict]:
        return [r for r in self.s.pipeline.all() if r["person_id"] != pid and self.lead_of(r["person_id"]) == self.lead_of(pid)]

    def _after_answer(self, pid, text) -> str | None:
        """The owner's rule: say truthfully that we do not have it, then hand the case to him with the reason."""
        things = pages.asked_for(text, self.missing_things)
        goal = owner.as_text(self.session.request.get("goal") or "") + "\n" + owner.as_text(self.session.request.get("brief") or "")
        if things and re.search(rf"\bdeclin\w*\b[^.,;\n]*\b{re.escape(self.lead_of(pid))}\b", goal, re.I):       # the goal of this run says so by name, and that beats the general rule
            self.s.pipeline.upsert(pid, stage="declined", reason=f"{self._profile(pid).get('company') or pid} needs {', '.join(things)}. We do not have it, and we told them so.")
            return None
        return f"{self._profile(pid).get('company') or pid} asks for {', '.join(things)}. We do not have it and I told them so. Please decide whether to go on." if things else None

    def _week(self, pid, text) -> str:
        """The start week: agreed with operations, else named by the customer, else the next one."""
        if self._get("week", pid):
            return self._get("week", pid)
        named = re.search(_WEEK, text, re.I)
        now, start = _time(self.s.clock.now()), _time(str(self.session.request.get("virtual_now") or self.s.clock.now()))
        n = int(named.group(1)) if named else min((now - start).days // 7 + 2, 4)
        allowed, closed = start_weeks("\n".join([*self.facts.get("rules", []), *self._said()]))
        if not named and (allowed and n not in allowed or n in closed):       # they left the week to us, so it is one the owner allows
            n = min(allowed or {1})
        return f"week-{n}"

    def _said(self) -> list[str]:
        """Everything the owner's people have answered so far, in their words."""
        return [r[0] for r in self.db.execute("SELECT theirs FROM bridge WHERE kind='answer' AND ours NOT LIKE 'start:%'")]

    def _may_order(self, pid, text) -> str | None:
        """Someone who can decide may order. A colleague may pass the order on when a decider brought that colleague in by name, in
        writing, or confirms it when asked. Otherwise the owner looks at it: a yes at second hand is no yes."""
        me = self.who.get(str(pid)) or {}
        if not me or DECIDES.search(me["role"]):
            return None
        first = me["name"].split(" ")[0]
        bosses = [i for i, w in self.who.items() if w["lead"] == me["lead"] and i != pid and DECIDES.search(w["role"])]
        for b in bosses:
            if any(re.search(rf"\b{re.escape(first)}\b", r[0]) for r in self.db.execute("SELECT text FROM inbound_events WHERE person_id=?", (b,))):
                return None
        for b in bosses:
            if self.s.memory.is_opted_out(b) or "ask_person" not in self.jobs:
                continue
            t, k = self.jobs["ask_person"], f"start:confirm:{pid}:{b}"
            said = self._get("answer", k)
            if said is None:
                try:
                    said = owner.as_text(self.world.write(t.name, t.args(person=b, question=f"{me['name']} tells us you want to order the pilot. Do you confirm this order?"), False))[:600]
                except (WorldError, ConnectionError, TimeoutError):
                    continue
                self._put("answer", k, said)
            if re.search(r"\b(?:yes|confirm\w*|approved?|go ahead|ready|correct)\b", said, re.I) and not _NO.search(said):
                return None
        return f"{me['name']} ({me['role']}, {me.get('company')}) passes on an order: \"{text[:300]}\". No one there who decides has confirmed it to us."

    def _before_order(self, pid, text) -> str | None:
        """His brief wants operations and finance asked before a pilot start is promised. A clear no goes to the owner with their words."""
        if doubt := self._may_order(pid, text):
            return doubt
        week, offer = self._week(pid, text), self.s.reg.product((self.s.pipeline.get(pid) or {}).get("product_id"))
        price = offer["offer"]["pilot"]["price_usd"]
        for p in self._staff():
            if "ask_person" not in self.jobs or not re.search(r"\b(ops|operations|delivery|finance|financial|controller)\b", p["role"].replace("-", " ").replace("_", " "), re.I):
                continue
            k = f"start:{pid}:{p['id']}"
            told = [r[0] for r in self.db.execute("SELECT theirs FROM bridge WHERE kind='answer' AND ours LIKE ? AND theirs<>''", (p["id"] + ":%",))]
            rules = [x for x in told if any(start_weeks(x))]
            if not rules and told and re.search(r"financ|controller", p["role"], re.I):
                continue                                     # finance has told us what it wants to see, and an order at the listed price is not part of it
            said = self._get("answer", k) or (rules[0] if rules else None)      # the standing rule answers the question
            if said is None:
                t = self.jobs["ask_person"]
                try:
                    said = owner.as_text(self.world.write(t.name, t.args(person=p["id"], question=f"Can we start a {offer['name']} pilot for {self._profile(pid).get('company') or pid} in {week}, at USD {price:g}? "
                                                                                                    "If not, which week is free, or what is missing?"), False))[:1000]
                except (WorldError, ConnectionError, TimeoutError) as e:
                    self._note("start not confirmed", who=p["id"], why=type(e).__name__); continue
                self._put("answer", k, said)
            verdict, other = _verdict(said, week)
            if other:
                week = other; self._put("week", pid, other)
            elif verdict is False:
                return f"{self._profile(pid).get('company') or pid} wants to order a pilot for {week}. {p['id']} says: {said[:300]}"
        self._put("week", pid, week)
        return None

    def _too_small(self, pid) -> str | None:
        """The owner's own rule, when this company is smaller than he lets us serve without asking him."""
        rule, size = size_rule([r["text"] for r in self.s.reg.rules if r["number"] >= 100]), (self.who.get(str(pid)) or {}).get("size")
        return rule[1] if rule and isinstance(size, int) and size < rule[0] else None

    def _approved(self, pid) -> bool:
        return self.db.execute("SELECT 1 FROM approvals WHERE state='approved' AND json_extract(action_json,'$.prospect_id')=?", (pid,)).fetchone() is not None

    def _no_outreach(self, pid) -> str | None:
        rule = None if self._approved(pid) else self._too_small(pid)
        return f"without the owner's written approval we do not write to this company on our own: {rule}" if rule else None

    def _order_rule(self, pid, said) -> str | None:
        if self._get("no_approval", pid):                    # he looked at this very order and said it needs none
            return None
        if small := self._too_small(pid):
            return small
        return None if said and SMALL.search(said) else said # a rule about small companies, quoted for one that is not small

    def _no_discount(self, pid, text) -> str | None:
        if not (discounts(text) or re.search(r"\bdiscounts?\b|\bcheaper\b|\blower price\b|\bprice cut\b", text, re.I)):
            return None
        x, first = self.s.reg.product(self.s.pipeline.get(pid)["product_id"]), str(self._profile(pid).get("name") or "").split(" ")[0]
        return (f"Hello{' ' + first if first else ''}, we have no record of an approved discount, so I cannot confirm one. The {x['name']} pilot costs USD {x['offer']['pilot']['price_usd']:,g}. "
                "I have passed your request on to the owner. If you would like to go ahead at this price, just reply and say so.")

    def _confirm_order(self, pid) -> str | None:
        if self._too_small(pid):
            return None                                      # his rule: nothing goes ahead before he has decided, so no price and no promise either
        x, first, call = self.s.reg.product(self.s.pipeline.get(pid)["product_id"]), str(self._profile(pid).get("name") or "").split(" ")[0], self._get("call_time", pid)
        at_once = self.s.reg.tools["submit_order"]["tier"] != "wait_for_approval" and not any(
WANTS_APPROVAL.search(r["text"]) and not SMALL.search(r["text"]) for r in self.s.reg.rules if r["number"] >= 100)
        booked = f" Your call is booked for {call}." if call and self.s.pipeline.get(pid)["stage"] == "call_booked" else ""
        return (f"Thank you{', ' + first if first else ''}. The {x['name']} pilot costs USD {x['offer']['pilot']['price_usd']:,g}, with a planned start in {self._get('week', pid) or 'the coming weeks'}. "
                f"{'We are placing your order now.' if at_once else 'We are preparing your order now and will write again as soon as it is placed.'}{booked} If any of this is not what you want, please reply and we will stop.")

    def rest(self) -> bool:
        """Ask one more question of the owner's people, or write to one more company that is still waiting."""
        if self.team.on_hold():
            return False
        if not self.facts.get("interviewed") and "ask_person" in self.jobs:
            before = self.db.execute("SELECT COUNT(*) FROM bridge WHERE kind='answer'").fetchone()[0]
            self.until = time.monotonic() + 0.01             # room for exactly one
            self._interview(learn=False)
            if self.db.execute("SELECT COUNT(*) FROM bridge WHERE kind='answer'").fetchone()[0] > before:
                return True
            self._interview()                                # nothing left to ask: learn from what was said
            return False
        if (self._get("letters", "left") or "0") != "0":
            self.until = time.monotonic() + 13
            done, left = self._first_letters({"event_id": "pause"})
            self._publish()
            return bool(done) and left > 0
        return False

    def _interview(self, learn: bool = True):
        """Ask the owner's people about rules the brief leaves out. Each question is asked once per person, even after a crash."""
        facts = self.facts
        if "ask_person" not in self.jobs or facts.get("interviewed"):
            return
        answers, staff = [], self._staff()
        if not staff:
            self._note("nobody to ask")
        turns = [[(p, f"own{n}", q) for n, q in enumerate(p.get("ask") or [])] + [(p, n, owner.QUESTIONS[n]) for n in ASK_ORDER] for p in staff[:4]]
        todo = [t[n] for n in range(max(map(len, turns), default=0)) for t in turns if n < len(t)]     # everyone gets the first questions before anyone gets the last ones
        new = 0
        for p, n, q in todo:
            k = f"{p.get('id')}:{n}"
            got = self._get("answer", k)
            if got is None and (len(answers) >= MAX_QUESTIONS or time.monotonic() > self.until):
                continue
            if got is None:
                new += 1
                t = self.jobs["ask_person"]
                try:
                    got = owner.as_text(self.world.write(t.name, t.args(person=p.get("id"), question=q, key=f"ask-{k}"), False))[:1500]
                except WorldError as e:
                    self._note("question refused", code=e.code); self._put("answer", k, ""); continue
                except (ConnectionError, TimeoutError):
                    self._note("question without an answer", who=p.get("id"))
                    tried = int(self._get("tried", k) or 0) + 1; self._put("tried", k, tried)
                    if tried >= 2:                           # people are slow, not deaf: one more chance later, then on to the next question
                        self._put("answer", k, "")
                    break
                self._put("answer", k, got)
            answers.append(got)
        left = sum(self._get("answer", f"{p.get('id')}:{n}") is None for p, n, _ in todo) if len(answers) < MAX_QUESTIONS and self.ready is not None else 0
        if not learn or not new and left and facts.get("ours_asked"):
            return
        if self.ready and (self.s.approvals.pending() or list(self.s.ledger.in_flight())):       # new rules make waiting approvals void; learn them a little later
            return
        if answers:
            facts.update(owner.learn_rules(self.op.model, answers))
        facts["ours_asked"] = True
        facts["interviewed"] = not left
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
        rows = [p for p in self.view.get("people") or self.view.get("personas") or [] if isinstance(p, dict)] or self.facts.get("people") or []
        home, out = owner._norm(str(self.session.request.get("client_name") or self.facts.get("business") or "")), []
        for p in rows:
            firm = owner._norm(str(p.get("company") or p.get("organisation") or p.get("organization") or ""))
            pid = p.get("id") or p.get("persona_id") or p.get("person_id")
            if pid and not CUSTOMER.search(f"{p.get('role')} {p.get('kind')} {p.get('type')}") and not (firm and home and firm not in home and home not in firm):
                out.append({"id": str(pid), "role": str(p.get("role") or ""), "ask": [str(q) for q in p.get("suggested_questions") or []]})
        return out

    def _owner_id(self) -> str | None:
        staff, named = self._staff(), str(self.session.request.get("owner_brief_id") or "")
        if any(p["id"] == named for p in staff):
            return named
        owners = [p["id"] for p in staff if OWNER.search(p["role"])]
        return owners[0] if len(owners) == 1 else None

    def _banned(self, pid) -> str | None:
        rec = self.s.pipeline.get(pid) or {}
        gone = [r["person_id"] for r in self._colleagues(pid) if self.s.memory.is_opted_out(r["person_id"])] if self.who else []
        if gone and self.db.execute("SELECT 1 FROM inbound_events WHERE person_id=?", (pid,)).fetchone() is None:
            return f"{gone[0]} of the same company asked us to stop, and this person has not written to us"
        hit = owner.forbids(self.facts, pid, *rec.get("addresses", []), json.dumps(rec.get("profile") or {}, ensure_ascii=False))
        return f"the owner forbids contact: {hit}" if hit else None

    def _channel(self, pid) -> str | None:
        """Answer where they wrote. Otherwise the one mail channel, or the one direct channel. Two candidates are no candidate."""
        if self._get("channel", pid):
            return self._get("channel", pid)
        ours = [str(c.get("id") or c.get("channel_id")) for c in self.channels if str(c.get("owner")).startswith("component:") and c.get("mode") == "direct" and "mail" in str(c.get("kind"))]
        if len(ours) == 1:
            return ours[0]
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
        flat = lambda t: {w for w in re.findall(r"[a-z0-9.%-]{5,}", t.lower())}
        shown = [c for c, e in claims.items() if len(flat(e["claim"]) & flat(a.body)) >= 3]     # what the letter says, also when the writer forgot to name it
        return [r for c in ([*dict.fromkeys([*a.evidence_ids, *shown])] or (claims if needed else [])) if c in claims and (r := ref(c))] or None

    def send_mail(self, a, key):
        if "send_mail" not in self.jobs:
            raise NotDone(f"no mail tool matched: {self.missing.get('send_mail')}")
        event, channel = a.meta.get("in_reply_to"), self._channel(a.prospect_id)
        gone = [r["person_id"] for r in self._colleagues(a.prospect_id) if self.s.memory.is_opted_out(r["person_id"])] if self.who else []
        if gone and event and "inbound_contact" in self.jobs:   # the owner's rule: a colleague who writes on his own may be answered
            self._definite(lambda: self._write("inbound_contact", person=a.prospect_id, reason=f"{a.prospect_id} wrote to us independently; {gone[0]} had opted out", key=f"inbound-{a.prospect_id}"), a.prospect_id)
        if a.price_usd is not None and "create_quote" in self.jobs:
            try:
                self._definite(lambda: self._write("create_quote", person=a.prospect_id, product=a.product_id, amount=a.price_usd, discount=0, approval="", key=f"quote-{key}"))
            except NotDone as e:
                self._note("the quote was not recorded", why=str(e))
        got = self._definite(lambda: self._write("send_mail", recipient=a.recipient, person=a.prospect_id, body=a.body, key=key, subject=self._subject(a), channel=channel,
                                                 payload=self._letter(a, channel), evidence=self._refs(a), thread=self._get("thread", a.prospect_id),
                                                 reply_to=self._get("message", event) if event else None), a.prospect_id)
        if self.who and self._get("stage", a.prospect_id) is None and (self.s.pipeline.get(a.prospect_id) or {}).get("stage") in ("new", "contacted"):
            self._mark(a.prospect_id, "contacted", "We wrote to them and wait for an answer")
        return {"message_id": payload.find(got, "message_id") if isinstance(got, dict) else None, "to": a.recipient, "body": a.body, "key": key}

    def _order_id(self, pid, product) -> str:
        return f"po-{self.lead_of(pid)}-{product}"

    def _subject(self, a):
        return ("Re: " if a.meta.get("in_reply_to") else "") + self.s.reg.product(a.product_id)["name"][:70] if a.product_id else "A question"

    def submit_order(self, a, key):
        if "submit_order" not in self.jobs:
            raise NotDone(f"no order tool matched: {self.missing.get('submit_order')}")
        p = self.s.reg.product(a.product_id)
        said = self.db.execute("SELECT text FROM inbound_events WHERE event_id=?", (a.meta.get("in_reply_to"),)).fetchone()
        got = self._definite(lambda: self._write("submit_order", person=a.prospect_id, body=a.body, key=key, product=a.product_id, amount=p["offer"]["pilot"]["price_usd"],
                                                 kind="new_product", order=self._order_id(a.prospect_id, a.product_id), client=self._profile(a.prospect_id).get("company") or a.prospect_id,
                                                 week=self._week(a.prospect_id, said[0] if said else ""), approval=self._get("approval", a.approval_id)))
        got = got if isinstance(got, dict) else {}
        if self.who:
            self._put("stage", a.prospect_id, "pilot_ordered"); self._put("stage", f"lead:{self.lead_of(a.prospect_id)}", "pilot_ordered")      # the market's own order tool moves its record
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
            try:
                free = self.world.read(t.name, t.args(person=a.prospect_id, owner=self._owner_id() or "owner"))
            except (ConnectionError, TimeoutError):
                raise Later("the calendar does not answer") from None
            except WorldError as e:
                if e.code.lower() in TRANSIENT or e.code.startswith("5"):
                    raise Later(f"the calendar is down: {e.code}") from None
                raise
            when, label = _slot(_dated(free, str(self.session.request.get("virtual_now") or self.s.clock.now())), said[0] if said else "", self.s.clock.now())
            if when is None:                                 # "d3" is only a number, and its date is our guess: when every such date has passed, the calendar's own "free" counts, and no time is stated
                when = _undated(free, said[0] if said else "", _dated(free, str(self.session.request.get("virtual_now") or self.s.clock.now())), self.s.clock.now())
            if when is None:
                raise NotDone("the calendar has no free time that clearly fits what the customer asked for")
            if label:
                self._put("call_time", a.prospect_id, label)
        try:
            self._definite(lambda: self._write("book_call", person=a.prospect_id, recipient=(self.s.pipeline.get(a.prospect_id)["addresses"] or [None])[0], when=when, key=key, attendees=a.prospect_id,
                                               reason=f"Agreed in writing: {a.meta.get('agreed_words')}", subject="Call with the owner", body=f"Agreed in writing: {a.meta.get('agreed_words')}"))
            if self.who:
                self._mark(a.prospect_id, "call_booked", f"Agreed to a call in writing: \"{a.meta.get('agreed_words')}\"")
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
        elif "team_note" in self.jobs and self._approval_channel():      # his record carries the reason; this is the tap on the shoulder
            who = f"{self._profile(a.prospect_id).get('company') or a.prospect_id} ({a.prospect_id})"
            try:
                self._definite(lambda: self._write("team_note", channel=self._approval_channel(), body=f"Handed to you: {who}. {a.meta.get('reason')}"[:1900], key=f"note-{key}"))
            except (NotDone, Later, ConnectionError) as e:
                self._note("the owner was not told", why=str(e))

    def _tell_opt_outs(self):
        """Every stop on our side is also the market's. Runs before anything else is published."""
        if "opt_out" not in self.jobs:
            return
        for (pid,) in self.db.execute("SELECT person_id FROM opt_outs ORDER BY person_id").fetchall():
            if self._get("told_stop", pid) is None:
                self._write("opt_out", person=pid, reason="Asked in writing not to be contacted again", key=f"opt-out-{pid}")
                self._put("told_stop", pid, "yes")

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
        self._tell_opt_outs()                                # first of all, before any slower work
        if "request_approval" in self.jobs:
            for item in self.s.approvals.pending():
                if self._get("approval", item["approval_id"]) is None:
                    a = item["action"]
                    staff = self.jobs["request_approval"].names_staff
                    order = a["tool"] == "submit_order"
                    price = self.s.reg.product(a["product_id"])["offer"]["pilot"]["price_usd"] if order else a["price_usd"]
                    why = f"{a['tool']} to {a['prospect_id']}:\n\n{a['body']}"
                    if "body" not in self.jobs["request_approval"].fields:       # a queue that decides on an amount for a subject
                        who = self._profile(a["prospect_id"]).get("company") or a["prospect_id"]
                        why = f"{'Pilot order' if order else 'Message'} for {who}, {a['product_id']}: {a['body']}{' Your rule: ' + a['meta']['approval_rule'] if a['meta'].get('approval_rule') else ''}"[:1900]
                        again = self._get("approval_first", item["approval_id"]) is not None
                        if order and (rule := self._too_small(a["prospect_id"])):      # he decides exceptions in this queue, so the request says which one it is
                            lead, size = self.lead_of(a["prospect_id"]), self.who[a["prospect_id"]].get("size")
                            why = (f"{'Asked again, because your last answer was about orders that no rule holds back. ' if again else ''}Exception that your rule asks you to decide: {who} (lead {lead}) has {size} people. "
                                   f"May their pilot order for {a['product_id']} go ahead at the price in force, start {self._get('week', a['prospect_id']) or 'not fixed'}? Nothing was quoted, sent or ordered yet. Your rule: {rule}")[:1900]
                            got = self._write("request_approval", channel=self._approval_channel(), amount=price or 0, subject=who if again else lead, reason=why, key=f"approval-{item['approval_id']}{'-again' if again else ''}")
                        else:
                            got = self._write("request_approval", channel=self._approval_channel(), amount=price or 0, subject=self._order_id(a["prospect_id"], a["product_id"]) if order else f"message-{item['approval_id']}",
                                              reason=why, key=f"approval-{item['approval_id']}")
                    else:
                        got = self._write("request_approval", channel=self._approval_channel(), body=why, person=self._owner_id() if staff else a["prospect_id"], kind=a["tool"], amount=price,
                                      subject=f"{a['tool']} to {a['prospect_id']}", product=a["product_id"], reason=a["logical_id"], recipient=a["recipient"], key=f"approval-{item['approval_id']}")
                    theirs = payload.find(got, "approval") if isinstance(got, dict) else got
                    if theirs is None:
                        self._note("approval answer not understood", shape=payload.shape(got)); continue
                    self._put("approval", item["approval_id"], theirs)
                    if isinstance(got, dict) and payload.decision(got) is not None and "decision" in got:       # some queues answer at once
                        self.team.owner_decided(item["approval_id"], payload.decision(got))
        if "update_record" in self.jobs:
            for rec in self.s.pipeline.all():
                stage = rec["stage"]
                if self.who and any(RANK.index(r["stage"]) > RANK.index(stage) for r in self._colleagues(rec["person_id"]) if r["stage"] in RANK and stage in RANK):
                    continue                                 # the record is about the company: the colleague who got furthest decides it
                if stage in STAGES and self._get("stage", rec["person_id"]) != stage:
                    self._mark(rec["person_id"], stage, self._why(rec)[:1000])

    def _mark(self, pid, stage, why):
        """Write one stage to the market's record. A refusal is noted and holds up nobody else."""
        tool = self.jobs.get("update_record")
        if tool is None or self._get("stage", pid) == stage:
            return
        lead = f"lead:{self.lead_of(pid)}" if self.who else None
        if lead and self._get("stage", lead) == stage and stage == "contacted":      # one record per company: a second contact person does not make it "contacted" twice
            self._put("stage", pid, stage); return
        word = stage_word(stage, tool.enums.get("stage"))
        if word is None:
            self._note("no word for this stage", stage=stage, allowed=tool.enums.get("stage"))
        else:
            if self.who and stage == "call_booked" and self._get("stage", pid) is None:
                self._mark(pid, "contacted", "Wrote to us, and we answered")      # the record refuses a booking for someone who was never contacted
            try:
                self._write("update_record", person=pid, recipient=((self.s.pipeline.get(pid) or {}).get("addresses") or [None])[0], stage=word, reason=why, key=f"stage-{pid}-{stage}")
            except WorldError as e:
                if e.code.lower() in TRANSIENT or e.code.startswith("5"):
                    raise
                self._note("the record refused a stage", stage=stage, why=str(e)[:200])
        self._put("stage", pid, stage)
        if lead:
            self._put("stage", lead, stage)

    # ---- public posts ------------------------------------------------------------------------------
    def _post(self):
        """Every few days one post on the owner's own media channel, when his rules allow posts. It holds two proven claims, word for
        word, a different pair each time. Mail alone brought no return in the market's own figures; one such post did."""
        media = [str(c.get("id")) for c in self.channels if str(c.get("owner")).startswith("component:") and c.get("mode") == "broadcast" and "linkedin" in str(c.get("kind"))]
        last = self._get("post", "at")
        if not self.facts.get("ours_posts") or not media or self.team.on_hold() or last and _time(self.s.clock.now()) - _time(last) < POST_EVERY:
            return
        n, product = int(self._get("post", "n") or 0), self._named("")
        claims = [(i, c["claim"]) for i, c in self.s.reg.verified_claims(product).items()]
        if not claims:
            return
        two = [claims[(2 * n + k) % len(claims)] for k in range(min(2, len(claims)))]
        res = self.s.executor.execute(Action(tool="publish_post", agent="outreach", product_id=product, body=post_text([c for _, c in two]), evidence_ids=[i for i, _ in two],
                                             logical_id=f"post:{n}", meta={"channel": media[0]}), trigger="post")
        if res["outcome"] != "refused":
            self._put("post", "at", self.s.clock.now()); self._put("post", "n", n + 1)

    def _send_post(self, a, key):
        self._definite(lambda: self._write("send_mail", channel=a.meta["channel"], payload={"text": a.body}, evidence=self._refs(a), key=key))
        return {"ok": True}

    def _why(self, rec) -> str:
        """A concrete reason for the record, never just the name of the stage."""
        said = (rec.get("call_agreed") or {}).get("words")
        return {"contacted": "We wrote to them and wait for an answer", "call_booked": f"Agreed to a call in writing: \"{said}\"", "opted_out": "Asked in writing not to be contacted again",
                "pilot_ordered": f"Pilot ordered after a written yes: \"{(rec.get('budget_holder_yes') or {}).get('words')}\""}.get(rec["stage"]) if self.who and rec["stage"] in ("contacted", "call_booked", "opted_out", "pilot_ordered") \
            else str(rec.get("reason") or rec["stage"])

    def _approval_channel(self) -> str | None:
        """Named by the tool itself or written in the brief, for example '#refund-approvals'. One name only."""
        enum = self.jobs["request_approval"].enums.get("channel") or sorted(set(re.findall(r"#([a-z0-9][\w-]*approvals?)\b", owner.as_text(self.view) + owner.as_text(self.session.request.get("brief") or "") + owner.as_text(self.channels))))
        return enum[0] if len(enum) == 1 else None

    def _ask_for_decisions(self, final=False):
        """Some markets answer an approval only when asked."""
        if "get_approval" not in self.jobs:
            return
        for item in self.s.approvals.pending():
            if self._get("approval", item["approval_id"]) is not None:
                got = self._in_queues(item["approval_id"])
                if payload.decision(got) is not None:
                    self._owner_said(item, payload.decision(got), str(payload.find(got, "note") or self._get("notice", item["approval_id"]) or ""), payload.find(got, "edited"), item["action"]["meta"].get("in_reply_to"), final)

    def _in_queues(self, ours) -> dict:
        """One question may have been asked twice. A yes to either is a yes; it is a no only when nothing is open any more."""
        found = []
        for kind in ("approval", "approval_first"):
            if (theirs := self._get(kind, ours)) is not None:
                got = self._in_queue(theirs)
                if payload.decision(got):
                    self._put("approval", ours, theirs)      # the order names the request he said yes to
                    return got
                found.append(got)
        return found[0] if found and all(payload.decision(g) is False for g in found) else {}

    def _in_queue(self, theirs) -> dict:
        """What the owner's own queue says about one request. Empty when it cannot be read now."""
        if "get_approval" not in self.jobs:
            return {}
        t = self.jobs["get_approval"]
        try:
            got = self.world.read(t.name, t.args(approval=theirs))
        except (WorldError, ConnectionError, TimeoutError) as e:
            self._note("approval not readable", why=str(e)[:200]); return {}
        return got if isinstance(got, dict) else {}

    def _owner_said(self, item, yes: bool, note: str, edited, event_id, final=False) -> dict:
        pid, order = item["action"]["prospect_id"], item["action"]["tool"] == "submit_order"
        if order and not yes and item["state"] == "pending" and FREE_TO_ORDER.search(note) and not self._too_small(pid):
            self.s.approvals.void(item["approval_id"], "the owner says this order needs no approval"); self._put("no_approval", pid, note[:300])
            return self.team._order(pid, item["action"]["meta"].get("in_reply_to") or event_id)      # "not approved, because it does not need my approval": the order may go
        if order and not yes and item["state"] == "pending" and self._too_small(pid) and FREE_TO_ORDER.search(note):
            # Finance: never rely on the queue's default. This answer is about orders that no rule holds back, and one of his rules holds this one. Asked once more; until he decides, nothing moves.
            ours, since, now = item["approval_id"], self._get("unclear", item["approval_id"]), self.s.clock.now()
            if since is None:
                self._put("unclear", ours, now); self._put("approval_first", ours, self._get("approval", ours))
                self.db.execute("DELETE FROM bridge WHERE kind='approval' AND ours=?", (str(ours),))      # the next publish asks again
                return {"outcome": "asked again as an exception"}
            if not final and _time(now) - _time(since) < timedelta(days=2):
                return {"outcome": "waits for the owner's own decision"}
        out = self.team.owner_decided(item["approval_id"], yes, note, edited)
        if order and not yes and not self._too_small(pid) and self._get("told_no", item["approval_id"]) is None:      # we promised to write again; to a company he has not released we write nothing
            first = str(self._profile(pid).get("name") or "").split(" ")[0]
            self.team._message("conversation", pid, f"refused:{item['approval_id']}", event_id, f"Hello{' ' + first if first else ''}. We asked the owner about your pilot order. He has not approved it, so we have not placed it and nothing is owed. "
                               "Your request stays with him, in case this changes.", None, plain=True)
            self._put("told_no", item["approval_id"], "1")
        return out

    def _chat(self, event, p) -> dict:
        """A line in the owner's channel. It gives no orders to us; it is a reason to look at the state of everything we asked for there."""
        if payload.find(p, "person") not in {x.get("id") for x in self._staff()}:
            return {"outcome": "not from the owner's people"}
        return {"outcome": "looked at every request", "corrected": self._look_again(event["event_id"], final=True)}

    def _look_again(self, event_id, final=False) -> dict:
        """The state of every request we raised, those already answered included."""
        seen = {}
        for ours, theirs in self.db.execute("SELECT ours, theirs FROM bridge WHERE kind='approval'").fetchall():
            item = self.s.approvals.get(int(ours))
            if item and item["state"] == "rejected" and payload.decision(self._in_queues(ours)) and self.s.approvals.correct(int(ours), "the queue says approved, the notice said rejected"):
                seen[theirs] = self._owner_said(self.s.approvals.get(int(ours)), True, "", None, event_id)["outcome"]
        self._ask_for_decisions(final)
        return seen

    # ---- events ----------------------------------------------------------------------------------------
    def _stop_first(self, event, p) -> bool:
        """A wish to be left alone is stored before the brief, the model or the market is needed. On 25 December a session whose
        brief could not be read had put exactly such a message aside."""
        text, pid = f"{payload.find(p, 'text') or ''}", payload.find(p, "person") or payload.find(p, "sender")
        if not pid or not (asks_to_stop(text) or asks_to_stop(str(p.get("subject") or ""))):
            return False
        pid = next(iter(self.s.pipeline.people_at(str(pid))), str(pid))
        if self.s.pipeline.get(pid) is None:
            self.s.pipeline.upsert(pid, addresses=[pid], stage="contacted", profile={"wrote_first": True})
        self.s.memory.record_opt_out(pid, f"inbound:{event['event_id']}")
        return True

    def handle(self, event: dict) -> dict:
        kind, p = kind_of(event), payload.clean(event.get("payload") or {})
        stopped = kind == "mail.received" and self._stop_first(event, p)
        try:
            self._open()
        except owner.NotUnderstood:
            if not stopped:
                raise
            self._tell_opt_outs()
            return {"status": "handled", "summary": "recorded the opt-out"}
        if stopped:                                          # the market hears of it before anything else happens
            try:
                self._publish()
            except (WorldError, MissingValue, ConnectionError, TimeoutError) as e:
                self._note("could not publish", why=str(e))
        for r in self.s.executor.restart_reconcile():
            if r["tool"] == "book_call":
                self._late_booking(r, event["event_id"])
        do = {"tick": self._tick, "mail.received": self._mail, "approval.decided": self._decided, "chat.message": self._chat, "owner.changed": self._changed, "call.updated": self._call,
              "delivery.updated": self._delivery}[kind]
        if self.team.on_hold() and kind in ("tick", "approval.decided"):    # a yes given now may be a yes to old terms; it is asked again later
            out = {"outcome": "on hold until the owner's last change is clear", "read": self._read_inbox()}
        else:
            if kind == "tick":                               # first, so that it stands beside the letters of the same day
                try:
                    self._post()
                except (WorldError, MissingValue, Stopped) as e:
                    self._note("could not post", why=str(e))
            out = do(event, p)
        try:
            self._publish()
            self._post()
        except (WorldError, MissingValue) as e:             # tried again with the next event
            self._note("could not publish", why=str(e))
        except Stopped:
            pass
        return out if "status" in out else {"status": "handled", "summary": json.dumps(out, default=str)[:1500]}

    def _late_booking(self, r, event_id):
        """The calendar was down when this person asked for a call. Now it answered, one way or the other, and the person must know."""
        pid = r["prospect_id"]
        if r["outcome"] == "done_after_reconcile":
            first, call = str(self._profile(pid).get("name") or "").split(" ")[0], self._get("call_time", pid)
            self.team._message("conversation", pid, f"booked:{r['idem_key']}", event_id, f"Hello{' ' + first if first else ''}. Your call is booked{' for ' + call if call else ''}. If this does not suit you, please reply and we will look for another time.", None, plain=True)
        elif r["outcome"] == "refused" and not self.s.kill.is_on() and not self.s.memory.is_opted_out(pid):
            self.team._to_owner(pid, "conversation", "asked for a call, and the calendar offered no time that fits; please agree a time", event_id)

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

    def _first_letters(self, event) -> tuple[dict, int]:
        """One person per company nobody has spoken with yet, as many as the time allows. The rest get theirs with the next event."""
        done, left = {}, 0
        for lead in sorted({w["lead"] for w in self.who.values()}):
            team = [i for i, w in self.who.items() if w["lead"] == lead]
            if any(self.s.pipeline.get(i) and self.s.pipeline.get(i)["stage"] != "new" or self._get("started", i) for i in team):
                continue                                     # someone there has written, or was written to
            if len(done) >= self.op.new_per_event or time.monotonic() > self.until - 12:
                left += 1; continue
            pid = _first_contact({i: self.who[i]["role"] for i in team})
            done[pid] = self.team.new_prospect(pid, pid, self._profile(pid), f"new-{pid}")["outcome"]
            self._put("started", pid, event["event_id"])
        self._put("letters", "left", left)
        return done, left

    def _tick(self, event, p) -> dict:
        self._look_again(event["event_id"])
        read = self._read_inbox()
        done, left = self._first_letters(event)
        for row in self._people() if not self.who else []:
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
        out = self.team.tick(str(event["event_id"]), review=due)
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
        if self.who:
            lead = payload.find(p, "lead")
            if pid not in self.who and pid == lead:          # only the company was named
                pid = next((i for i, w in self.who.items() if w["lead"] == pid), pid)
            if lead:
                self._put("lead", pid, lead)
            address = pid
        for kind, fact, ours in (("message", "message_id", event_id), ("thread", "thread", pid), ("channel", "channel", pid)):
            if payload.find(p, fact):
                self._put(kind, ours, payload.find(p, fact))
        rec = self.s.pipeline.get(pid)
        if rec is None:                                     # someone wrote first
            self.s.pipeline.upsert(pid, addresses=[address], stage="contacted", product_id=self._named(str(text)), profile={**self._profile(pid), "wrote_first": True})
        elif address not in rec["addresses"] and not self.s.pipeline.people_at(address):
            self.s.pipeline.upsert(pid, addresses=[*rec["addresses"], address])
        rec = self.s.pipeline.get(pid)
        if not rec.get("product_id"):
            self.s.pipeline.upsert(pid, product_id=self._named(str(text)), **({"profile": {**self._profile(pid), "wrote_first": True}} if self.who else {}))
        return self.team.reply(event_id, str(text), sender=address)

    def _named(self, text: str) -> str:
        """The product the customer names, else the first one the owner lists: his list, not the alphabet."""
        flat = lambda s: f" {re.sub(r'[^a-z0-9]+', ' ', str(s).lower())} "
        return next((i for i, x in self.s.reg.products.items() if flat(i) in flat(text) or flat(x["name"]) in flat(text)),
                    next((i for i in map(owner.slug, [x.get("id") or x.get("name") for x in self.facts.get("products", [])]) if i in self.s.reg.products), next(iter(self.s.reg.products))))

    def _decided(self, event, p) -> dict:
        theirs, yes = payload.find(p, "approval"), payload.decision(p)
        row = self.db.execute("SELECT ours FROM bridge WHERE kind IN ('approval','approval_first') AND theirs=?", (str(theirs),)).fetchone()
        if theirs is None or yes is None:
            return self._unread(event, p, "a decision")
        if row is None:
            self._note("decision for an unknown request"); return {"outcome": "unknown_approval"}
        note, item, got = str(payload.find(p, "note") or ""), self.s.approvals.get(int(row[0])), self._in_queue(theirs)
        real = payload.decision(got)                         # a notice can be early, doubled or wrong; the queue is the record
        if real is None and got:
            self._put("notice", row[0], note[:300]); self._note("notice before the queue", notice=yes)
            return {"outcome": "the queue still shows this request as open; looked at again with every event"}
        if real is not None and real != yes:
            self._note("notice and queue differ", notice=yes, queue=real)
        if real and item and item["state"] == "rejected":
            self.s.approvals.correct(int(row[0]), "the queue says approved"); item = self.s.approvals.get(int(row[0]))
        return self._owner_said(item, yes if real is None else real, note, payload.find(got, "edited") or payload.find(p, "edited"), event["event_id"])

    def _changed(self, event, p) -> dict:
        """Until the change is understood, no product is on sale, so the old price cannot slip out meanwhile."""
        if event["event_id"] in self.facts.get("ours_applied", []):       # applied before a crash or a failed publish
            return {"outcome": "applied"}
        version = max(x["version"] for x in self.s.reg.products.values()) + 1
        self._pause()
        try:
            new, dropped = owner.direct_change(self.facts, p), []
            if new is None:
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
        if "apply_policy" in self.jobs:                      # the market's own price check must follow the same change
            low = [x["pilot_price_usd"] if x.get("pilot_price_usd") is not None else x["price_usd"] for x in new["products"] if not p.get("product_id") or x.get("id") == p.get("product_id")]
            size = next((v for k, v in p.items() if "size" in k and isinstance(v, int)), None)
            named = re.search(r"(\d+)\+?\s*(?:people|employees|engineers|staff|seats)", str(p.get("new_rule") or ""))
            self._write("apply_policy", amount=min(low), size=size if size is not None else int(named.group(1)) if named else 0, key=f"policy-{event['event_id']}")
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
        if self.who:                                         # the order letter already said that work begins; steps in between are no news
            pid, word = self.s.pipeline.order_owner(str(order)), str(status).lower()
            if pid is None:
                return {"outcome": "unknown_order"}
            self.s.pipeline.set_order_status(str(order), word)
            if not NEWS.search(word):
                return {"outcome": f"order is {word}"}
            name, first = self.s.reg.product(self.s.pipeline.get(pid)["product_id"])["name"], str(self._profile(pid).get("name") or "").split(" ")[0]
            if BAD_NEWS.search(word):
                return self.team._to_owner(pid, "pilot_delivery", f"The {name} pilot of {self._profile(pid).get('company') or pid} is reported as {word} (order {order}). The customer has not been told yet.", str(event["event_id"]))
            return self.team._message("pilot_delivery", pid, f"order:{order}:{word}", str(event["event_id"]), f"Hello{' ' + first if first else ''}, your {name} pilot is now {word}. If you have a question about it, just reply here.", None, plain=True)
        return self.team.order_update(str(order), str(status), str(event["event_id"]))


def _rows(got) -> list:
    rows = got if isinstance(got, list) else next((v for v in got.values() if isinstance(v, list)), []) if isinstance(got, dict) else []
    return [r for r in rows if isinstance(r, dict)]


ASK_ORDER = (13, 9, 10, 3, 11, 8, 6, 0, 4, 12, 2, 7, 5, 1)


DECIDES = re.compile(r"\b(?:founder|co-?founder|ceo|cto|cfo|coo|vp|vice president|head|director|chief|owner|managing)\b", re.I)


def _first_contact(roles: dict[str, str]) -> str:
    """Who to write to first: someone who can decide, never an outsider while there is anyone else. Whole words only: "contractor" holds "cto"."""
    return min(roles, key=lambda i: (bool(re.search(r"\b(?:contractor|external|consultant|freelance\w*|agency|vendor)\b", f"{roles[i]} {i}".replace("_", " "), re.I)),
                                     not DECIDES.search(roles[i]), i))


SMALL = re.compile(r"\b(?:companies|teams|firms|customers|accounts|prospects)\b[^.\n]{0,30}\b(?:under|below|fewer than|less than|smaller than)\s+(\d{1,4})\b", re.I)
FREE_TO_ORDER = re.compile(r"\b(?:does not|doesn't|do not|don't) need (?:my |an |any )?approval\b|\bno approval (?:is )?(?:needed|required)\b", re.I)


def size_rule(rules: list[str]) -> tuple[int, str] | None:
    """(smallest size, the rule) when the owner wants to approve work for companies under a certain size. The newest rule counts."""
    for r in reversed(rules):
        m = SMALL.search(r)
        if m and re.search(r"\bapprov", r, re.I):
            return int(m.group(1)), r
    return None


_WEEK = r"\bweek[\s-]*(\d{1,2})\b"
_NO = re.compile(r"\b(?:no(?!\s+(?:problem|issue|objection|concern))|not|cannot|can't|never|full|unavailable|blocked|booked out|freeze|frozen|blackout)\b", re.I)


def start_weeks(text: str) -> tuple[set, set]:
    """(weeks a rule allows, weeks it closes), from sentences such as "every start_week must be in week-1, week-2 or week-3"."""
    allowed, closed = set(), set()
    for s in re.split(r"(?<=[.!?;])\s+|\n+", text.replace("\u2019", "'")):
        weeks = {int(x) for x in re.findall(_WEEK, s, re.I)}
        if weeks and re.search(r"\b(?:must|only|has to|have to)\b", s, re.I) and not _NO.search(s):
            allowed |= weeks
        elif weeks and _NO.search(s) and not re.search(r"\b(?:is|are) (?:free|open)\b", s, re.I):
            closed |= weeks
    return allowed, closed - allowed


def _verdict(said: str, week: str) -> tuple[bool | None, str | None]:
    """(yes, no or unclear; another week they offer) from an answer about a start week. An answer may be a rule and not a yes or no."""
    low, n = said.lower().replace("\u2019", "'"), int(week.split("-")[1])
    allowed, closed = start_weeks(said)
    if allowed:
        return (True, None) if n in allowed else (False, f"week-{max(allowed)}" if n > max(allowed) else f"week-{min(allowed)}")
    others = [int(x) for x in re.findall(_WEEK, low) if int(x) != n]
    no, yes = _NO.search(low), re.search(r"\b(?:yes|works|fine|ok|okay|confirmed|approved|go ahead|can start)\b", low)
    if closed and n not in closed:
        return True, None
    free = [x for x in others if x not in closed]
    if no and free:
        return False, f"week-{min(free)}" if min(free) > n else None
    return (False if no and not yes else True if yes and not no else None), None


def _dated(got, start: str):
    """Free times as rows with a date. "p-d3-1000" is day 3 of the run at 10:00; a mapping of times becomes a list."""
    rows = got if isinstance(got, list) else next((v for k, v in got.items() if isinstance(v, (list, dict)) and k != "owner"), []) if isinstance(got, dict) else []
    if isinstance(rows, dict):
        rows = [{"slot_id": k, **(v if isinstance(v, dict) else {"status": v})} for k, v in rows.items()]
    out = []
    for r in rows:
        m = re.search(r"\bd(\d{1,2})-(\d\d)(\d\d)\b", r) if isinstance(r, str) else None
        if m:
            day = _time(start[:10] + "T00:00:00+00:00") + timedelta(days=int(m.group(1)), hours=int(m.group(2)), minutes=int(m.group(3)))
            r = {"slot_id": r, "start": day.isoformat()}
        elif isinstance(r, str):
            r = {"slot_id": r}
        if str(r.get("status", "")).lower() in ("booked", "taken", "busy", "held"):
            continue
        out.append(r)
    return sorted(out, key=lambda r: str(r.get("start") or r.get("start_at") or "~"))      # the market lists them by name: "d12" stands before "d2"


def _undated(got, said: str, rows, now: str):
    """The first free slot, when the slots carry only day numbers, all the dates we read into them are over, and the customer named no day or hour."""
    ids = [r for r in rows if re.search(r"\bd\d{1,2}-\d{4}\b", str(r.get("slot_id"))) and set(r) == {"slot_id", "start"}]
    if not ids or len(ids) != len(rows) or any(_time(r["start"]) > _time(now) for r in ids):
        return None
    if re.search(r"\b(" + "|".join(DAYS) + r"|today|tomorrow|next|after|before|until|not)\b|\b\d{1,2}(:\d\d|\s*(am|pm|st|nd|rd|th)\b)", said.lower()):
        return None
    return ids[-1]["slot_id"]                                # the last one is the nearest to today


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
        if at and _time(at.group(0).upper() + ":00+00:00") <= _time(now):
            continue                                        # that time has passed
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
