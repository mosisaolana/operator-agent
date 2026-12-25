"""Deterministic policy gate. Every action is tiered and checked BEFORE it runs.

Tiers: act | act_and_notify | wait_for_approval | never. The base tier comes from the tool
registry; checks can only raise the outcome to 'never' (block) or 'wait_for_approval', never lower it.
Each check id matches `enforced_by` in registries/rules/rules.yaml.
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone

from .ledger import idem_key
from .terms import amounts, own_sums, beyond_limits, clauses, discounts, hints_at_cheaper, internal_notes, offers_part_payment, refused_discounts, risky_promises, swapped_prices

# Every tool that puts words in front of a prospect. They share consent, cadence and one business step.
MAIL = frozenset({"send_message", "send_followup_approved_template", "quote_price", "offer_discount"})
CONTACT = MAIL | {"submit_order", "book_call"}
# Recording a stop sends nothing and must work while everything else is paused. This is code, not registry
# data, so that no configuration edit can exempt an outbound tool from the kill switch.
PROTECTIVE = frozenset({"record_opt_out"})
MAX_UNANSWERED, MIN_FOLLOWUP_GAP, MAX_FOLLOWUPS_A_WEEK = 3, timedelta(days=3), 2

TIER_ORDER = ["act", "act_and_notify", "wait_for_approval", "never"]


@dataclass
class Action:
    tool: str
    agent: str
    prospect_id: str | None = None
    recipient: str | None = None
    product_id: str | None = None
    body: str = ""
    price_usd: float | None = None
    discount_pct: float | None = None
    evidence_ids: list = field(default_factory=list)
    logical_id: str = ""            # stable id of the business step, e.g. "first_message" or "followup:2"
    versions: dict | None = None     # registry versions the action was rendered under
    approval_id: int | None = None   # set when the owner approved it
    template_id: str | None = None
    meta: dict = field(default_factory=dict)

    def to_dict(self):
        return asdict(self)


def business_key(a: Action) -> str:
    """One key per business step. The mail route and the address are not part of it, so switching tool or
    mailbox cannot deliver the same step twice."""
    if a.tool in MAIL:
        return idem_key("mail", a.prospect_id, a.product_id, a.logical_id)
    parts = [a.tool, a.prospect_id, a.product_id, a.logical_id]
    if a.tool == "write_memory":
        parts += [a.agent, a.meta.get("scope"), a.meta.get("subject"), a.meta.get("key")]
    return idem_key(*parts)


@dataclass
class Decision:
    tier: str
    allowed_now: bool
    checks: list           # [(check_id, passed, detail)]
    void_approval: bool = False

    @property
    def blocked(self):
        return self.tier == "never"


class PolicyGate:
    def __init__(self, registry, memory, killswitch, pipeline, approvals, inbox, clock):
        self.reg, self.mem, self.kill, self.pipeline, self.approvals = registry, memory, killswitch, pipeline, approvals
        self.inbox, self.clock = inbox, clock
        self.address_allowed = lambda address: address.endswith(".test")   # the market bridge replaces these two
        self.prices_need_owner = True                  # another owner may let us state his listed prices
        self.no_outreach = lambda person: None         # why we may answer this person but not write to them on our own
        self.banned = lambda person: None              # why the owner forbids contact with this person

    def evaluate(self, a: Action) -> Decision:
        tool = self.reg.tools.get(a.tool)
        if tool is None:
            return Decision("never", False, [("G_TOOL", False, f"unknown tool {a.tool}")])
        tier = tool["tier"]
        checks = []

        def block(cid, detail):
            nonlocal tier
            checks.append((cid, False, detail)); tier = "never"

        def ok(cid, detail=""):
            checks.append((cid, True, detail))

        agent = self.reg.agents.get(a.agent)
        if agent is None or a.tool not in agent["tools"]:
            block("G_AGENT_TOOL", f"agent {a.agent} may not use {a.tool}")
        if tool["side_effect"] and a.tool not in PROTECTIVE and self.kill.is_on():
            block("G_KILL", "kill switch is on")
        if tier == "never" and not checks:
            block("G_TIER", f"{a.tool} is tier never")
        person = a.prospect_id
        if tool["side_effect"] and tier != "never" and a.tool not in PROTECTIVE and not a.logical_id:
            block("G_STEP", "a side effect needs a stable logical_id, otherwise distinct work shares one key")
        if a.tool in CONTACT | PROTECTIVE | {"hand_to_owner"} and not person:
            block("G_PERSON", f"{a.tool} needs a prospect")
        elif a.tool in CONTACT and self.pipeline.get(person) is None:
            block("G_PERSON", f"{person} has no pipeline record")
        if a.tool in ("read_memory", "write_memory") and agent:
            self._memory_scope(a, agent, block, ok)
        if a.tool == "order_status" and self.pipeline.order_owner(a.meta.get("order_id")) not in (None, person):
            block("G_ORDER", "that order belongs to another customer")
        if person and a.tool in CONTACT:
            twins = self.pipeline.sharing_mailbox(person)
            if twins:                 # keys and cadence count per record, so one human in two records gets twice the mail
                block("G_IDENTITY", f"{person} shares a mailbox with {twins}; the owner must settle which record is current")
            waiting = [e for e in self.inbox.unresolved(person)
                       if e["state"] == "quarantined" or e["event_id"] != a.meta.get("in_reply_to")]
            if any(e["state"] == "quarantined" for e in waiting):
                held = [e for e in waiting if e["state"] == "quarantined"]
                doubt = all("unclear: " in (e["flags_json"] or "") for e in held)
                block("G_UNCLEAR" if doubt else "G_INJECTION", "a reply is quarantined until the owner reviews it")
            elif waiting:
                block("G_INBOX", f"{len(waiting)} unread reply from this person")
        if person and a.tool not in ("record_opt_out", "read_memory", "write_memory", "hand_to_owner", "order_status"):
            if self.mem.is_opted_out(person):
                block("G_OPTOUT", f"{person} opted out")
            else:
                ok("G_OPTOUT")
        if person and a.tool in CONTACT and self.banned(person):
            block("G_OWNER_BAN", self.banned(person))
        if person and a.tool in MAIL and (a.agent == "outreach" or a.price_usd is not None) and self.no_outreach(person):
            block("G_OWNER_BAN", self.no_outreach(person))
        if a.tool == "submit_order" and a.meta.get("approval_rule"):         # a rule of the owner wants to see this one
            tier = _raise(tier, "wait_for_approval")
        if a.tool == "publish_post":
            proven = self.reg.verified_claims(a.product_id) if a.product_id in self.reg.products else {}
            if not a.evidence_ids or any(c not in proven for c in a.evidence_ids) or a.body != post_text([proven[c]["claim"] for c in a.evidence_ids]):
                block("G_POST", "a public post holds proven claims word for word and nothing else")
            else:
                ok("G_POST")
        if a.tool in MAIL and a.meta.get("unproven"):
            tier = _raise(tier, "wait_for_approval")
        if a.recipient is None and a.tool in MAIL:
            block("G_RECIPIENT", "a message needs a destination")
        elif a.recipient is not None:
            allowed = self.pipeline.addresses(person) if person else set()
            if a.recipient not in allowed:
                block("G_RECIPIENT", f"{a.recipient} not in pipeline for {person}")
            elif self.mem.address_opted_out(a.recipient):
                block("G_OPTOUT", "that mailbox belongs to a person who opted out")
            elif not self.address_allowed(a.recipient):
                block("G_SANDBOX", "non-sandbox address")
            else:
                ok("G_RECIPIENT")
        if not a.product_id and (a.evidence_ids or a.price_usd is not None or a.discount_pct is not None):
            block("G_PRODUCT", "structured claims and commercial terms require a product")
        if not a.product_id and a.tool == "submit_order":
            block("G_PRODUCT", "an order needs a product, its channel and its capacity")
        if not a.product_id and a.tool in MAIL and (amounts(a.body) or discounts(a.body) - refused_discounts(a.body)):
            block("G_PRODUCT", "a message that states terms requires a product")
        if a.product_id:
            try:
                prod = self.reg.product(a.product_id)
            except KeyError as e:
                block("G_PRODUCT", str(e)); prod = None
            if prod:
                kept = self.pipeline.honoured_quotes(person, a.product_id, prod["offer"].get("quote_valid_days", 0), self.clock.now()) if person else {}
                theirs = self._their_figures(person, a.body)
                valid = {prod["offer"]["price_usd"], prod["offer"]["pilot"]["price_usd"], *kept.values()}
                if a.price_usd is not None:
                    if a.price_usd not in valid:
                        block("G_PRICE", f"price {a.price_usd} not in current registry v{prod['version']}")
                    else:
                        ok("G_PRICE")
                        if self.prices_need_owner or a.tool not in MAIL:
                            tier = _raise(tier, "wait_for_approval")
                if a.tool in MAIL:
                    swapped = swapped_prices(a.body, {prod["offer"]["price_usd"], kept.get("unit")}, {prod["offer"]["pilot"]["price_usd"], kept.get("pilot")}) - theirs
                    if swapped:
                        block("G_PRICE", f"{sorted(swapped)} is attached to the wrong offer: one {prod['offer']['unit']} or the pilot")
                if a.discount_pct:
                    if a.discount_pct not in prod["offer"]["approved_discounts_pct"]:
                        block("G_DISCOUNT", f"{a.discount_pct}% not owner-approved")
                    else:
                        ok("G_DISCOUNT"); tier = _raise(tier, "wait_for_approval")
                if a.tool in MAIL:
                    if self._wording(a, prod["offer"], valid, theirs, block, ok) and (self.prices_need_owner or discounts(a.body) - refused_discounts(a.body)):
                        tier = _raise(tier, "wait_for_approval")
                if a.tool in MAIL:
                    beyond = beyond_limits(a.body, prod.get("out_of_scope", []))
                    if beyond:
                        block("G_LIMITS", f"{beyond} is outside what this product does; say plainly that we cannot do it")
                if a.tool == "submit_order":
                    self._delivery(a, prod, block, ok)
                verified = self.reg.verified_claims(a.product_id)
                bad = [e for e in a.evidence_ids if e not in verified]
                if bad:
                    block("G_EVIDENCE", f"unverified or unknown evidence ids {bad}")
                elif a.evidence_ids:
                    ok("G_EVIDENCE")
                if a.tool in MAIL:
                    for cid, e in verified.items():
                        figures = {f for f in e.get("state_together", []) if re.search(rf"(?<![\d.,$]){re.escape(f)}(?![\d]|[.,]\d)", a.body)}
                        if figures and (len(figures) < len(e["state_together"]) or cid not in a.evidence_ids):
                            block("G_EVIDENCE", f"state {e['state_together']} together and cite {cid}")
        if a.tool == "submit_order":
            if not _affirmative((self.pipeline.get(person) or {}).get("budget_holder_yes"), a.product_id):
                block("G_PILOT", "no recorded yes from the budget holder")
            elif (self.pipeline.get(person) or {}).get("cannot_approve"):
                block("G_PILOT", "this person said they do not approve spending")
            else:
                ok("G_PILOT")
        if a.tool == "send_followup_approved_template":
            if self.approvals.template_matches(a.template_id, a.product_id, a.body):
                ok("G_TEMPLATE")
            else:
                block("G_TEMPLATE", "wording is not a template the owner trusts for this product")
        if a.tool in MAIL and person and not self._answers_a_message(a):
            rec = self.pipeline.get(person) or {}
            if rec.get("stage") == "declined":
                block("G_DECLINED", f"{person} said no; only an answer to a new message from them may be sent")
            if rec.get("not_before") and _time(self.clock.now()) < _time(rec["not_before"]):
                block("G_NOT_BEFORE", f"{person} asked us not to write before {rec['not_before'][:10]}")
        if a.tool == "book_call":
            words, row = str(a.meta.get("agreed_words") or "").strip(), self._message(a)
            if row is None or len(words) < 4 or not quoted(words, row["text"]):
                block("G_CALL", "no written agreement to a call: agreed_words must be copied from the message being answered")
            else:
                ok("G_CALL")
        if a.tool in MAIL and not re.search(r"[^\W\d_]", a.body):
            block("G_BODY", "the body is empty or a placeholder; write the finished message")
        if a.tool in MAIL and internal_notes(a.body):
            block("G_INTERNAL", f"{internal_notes(a.body)} is internal; write only to the customer, in plain words, with no ids")
        if a.tool in MAIL and a.discount_pct is None and hints_at_cheaper(a.body):
            block("G_DISCOUNT", f"{hints_at_cheaper(a.body)} hints at a lower price or at the owner's decision; say plainly that the price is fixed")
        if a.tool in MAIL and own_sums(a.body):
            block("G_PRICE", f"{own_sums(a.body)} is a price you worked out yourself; state only the prices as the offer lists them")
        if a.tool in MAIL and risky_promises(a.body):
            block("G_PROMISE", f"no proven claim supports {risky_promises(a.body)}; say what we do not promise instead")
        if a.tool in MAIL and offers_part_payment(a.body) and any(r["enforced_by"] == "G_PAYMENT" for r in self.reg.rules):
            block("G_PAYMENT", "the owner takes one single payment, never installments")
        if a.tool in MAIL and person:
            rec = self.pipeline.get(person) or {}
            n = rec.get("unanswered", 0)
            if n >= MAX_UNANSWERED:
                block("G_CADENCE", f"{n} unanswered messages already")
            elif n and a.agent == "outreach" and rec.get("last_outbound_at") and (
                    _time(self.clock.now()) - _time(rec["last_outbound_at"]) < MIN_FOLLOWUP_GAP):
                block("G_CADENCE", "less than three days since the last follow-up")
            elif a.logical_id.startswith("followup:") and self.pipeline.follow_ups_since(person, self.clock.now(), 7) >= MAX_FOLLOWUPS_A_WEEK:
                block("G_CADENCE", "two follow-ups in the last seven days already")
        if tool["side_effect"] and a.tool not in PROTECTIVE and self.approvals.was_rejected(a.to_dict()):
            block("G_REJECTED", "the owner already rejected this exact request")
        if tool["side_effect"] and a.tool not in PROTECTIVE and a.versions is not None and a.versions != self.reg.versions():
            block("G_STALE", "rendered action uses a previous registry snapshot")
        void = False
        if a.approval_id is not None:
            appr = self.approvals.get(a.approval_id)
            if appr and appr["state"] == "approved" and appr["versions"] != self.reg.versions():
                void = True; checks.append(("G_STALE", False, "registry changed since approval; re-render and re-approve"))
            elif tier == "never":
                pass
            elif not appr or appr["state"] != "approved":
                tier = _raise(tier, "wait_for_approval"); checks.append(("G_APPROVAL", False, "not approved"))
            elif not self.approvals.matches(appr, a.to_dict()):
                block("G_APPROVAL", "action differs from the owner-approved payload")
            else:
                ok("G_APPROVAL")
        approved_ok = a.approval_id is not None and not void and any(c[0] == "G_APPROVAL" and c[1] for c in checks)
        allowed = tier in ("act", "act_and_notify") or (tier == "wait_for_approval" and approved_ok)
        return Decision(tier, allowed and tier != "never", checks, void_approval=void)

    def _their_figures(self, person, body) -> set[float]:
        """What the customer spends today, repeated back to them. Only in a clause about their spending, and only a figure
        they or their public profile stated, so it cannot carry a price of ours."""
        said = json.dumps((self.pipeline.get(person) or {}).get("profile") or {}) if person else ""
        known = {v for v, _ in amounts(said)}
        return {v for c in clauses(body) if re.search(r"\b(spend\w*|bill)\b", c, re.I) and re.search(r"\byou(r|'re)?\b", c, re.I)
                and not re.search(r"\b(we|our|us|price|cost)\b", c, re.I) for v, _ in amounts(c) if v in known}

    def _message(self, a: Action):
        """The stored message this action answers, if it exists and came from this person."""
        return self.inbox.db.execute("SELECT text FROM inbound_events WHERE event_id=? AND person_id=?", (a.meta.get("in_reply_to"), a.prospect_id)).fetchone()

    def _answers_a_message(self, a: Action) -> bool:
        return a.agent == "conversation" and self._message(a) is not None

    def _memory_scope(self, a: Action, agent: dict, block, ok):
        """The registry lists which scopes a role may touch. A prospect scope means this prospect only."""
        reading = a.tool == "read_memory"
        scope = a.meta.get("scope", "prospect" if reading else None)
        subject = a.meta.get("subject", {"prospect": a.prospect_id, "own_work": a.agent}.get(scope))
        own = {"prospect": a.prospect_id, "own_work": a.agent}
        if scope not in agent["memory"]["reads" if reading else "writes"]:
            block("G_SCOPE", f"{a.agent} may not {'read' if reading else 'write'} {scope} memory")
        elif not subject or (scope in own and subject != own[scope]):
            block("G_SCOPE", f"{scope} memory is limited to {own.get(scope) or 'a named subject'}")
        elif not reading and ("subject" not in a.meta or "key" not in a.meta or "value" not in a.meta):
            block("G_SCOPE", "a memory write needs subject, key and value")
        else:
            ok("G_SCOPE")

    @staticmethod
    def _wording(a: Action, offer: dict, valid: set, theirs: set, block, ok) -> bool:
        """Amounts the customer will read must be current, or already sent to this person and still valid.
        Returns True when the text states terms, which always needs the owner."""
        current = valid
        stated, cuts = {x for x in amounts(a.body) if x[0] not in theirs}, discounts(a.body) - refused_discounts(a.body)
        wrong = [v for v, usd in stated if not usd or v not in current]
        if wrong:
            block("G_PRICE", f"wording states {sorted(wrong)}, current terms are {sorted(current)}")
        if cuts - set(offer["approved_discounts_pct"]) or (a.discount_pct and cuts - {a.discount_pct}):
            block("G_DISCOUNT", f"wording offers {sorted(cuts)}% without owner approval")
        if stated or cuts:
            ok("G_WORDING", "terms in the text need the owner")
        return bool(stated or cuts)

    def _delivery(self, a: Action, product: dict, block, ok):
        if product["delivery_channel"]["kind"] != "factory_contract_v1":
            block("G_CHANNEL", f"{a.product_id} is delivered by {product['delivery_channel']['kind']}, not the Factory")
            return
        running, limit = self.pipeline.open_pilots(a.product_id, excluding=business_key(a)), product["capacity"]["pilots_at_once"]
        if running >= limit:
            block("G_CAPACITY", f"{running} of {limit} pilots already open")
        else:
            ok("G_CAPACITY")


def post_text(claims: list[str]) -> str:
    """The only shape a public post can have. No model writes it."""
    return "How we work, with the evidence on file:\n" + "\n".join(f"- {c}" for c in claims) + "\nIf you would like to talk about your own team, a short call is the best start."


def quoted(words: str, text: str) -> bool:
    """The words stand in the text. Line breaks and spacing may differ: a model joins two lines into one."""
    squeeze = lambda t: re.sub(r"\s+", " ", str(t)).strip().lower()
    return bool(squeeze(words)) and squeeze(words) in squeeze(text)


def _affirmative(answer, product_id: str | None) -> bool:
    """The record must name who said yes. The decision itself has to be on record: a missing one is not a yes. A stated product has to match."""
    return (isinstance(answer, dict) and bool(answer.get("by")) and answer.get("decision") == "yes"
            and answer.get("product_id", product_id) == product_id)


def _time(iso: str) -> datetime:
    t = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _raise(cur: str, to: str) -> str:
    return to if TIER_ORDER.index(to) > TIER_ORDER.index(cur) else cur
