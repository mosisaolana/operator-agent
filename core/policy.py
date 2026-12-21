"""Deterministic policy gate. Every action is tiered and checked BEFORE it runs.

Tiers: act | act_and_notify | wait_for_approval | never. The base tier comes from the tool
registry; checks can only raise the outcome to 'never' (block) or 'wait_for_approval', never lower it.
Each check id matches `enforced_by` in registries/rules/rules.yaml.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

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
    def __init__(self, registry, memory, killswitch, pipeline, approvals):
        self.reg, self.mem, self.kill, self.pipeline, self.approvals = registry, memory, killswitch, pipeline, approvals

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
        if tool["side_effect"] and self.kill.is_on():
            block("G_KILL", "kill switch is on")
        if tier == "never" and not checks:
            block("G_TIER", f"{a.tool} is tier never")
        person = a.prospect_id
        if person and a.tool not in ("record_opt_out", "read_memory", "write_memory", "hand_to_owner", "order_status"):
            if self.mem.is_opted_out(person):
                block("G_OPTOUT", f"{person} opted out")
            else:
                ok("G_OPTOUT")
        if a.recipient is not None:
            allowed = self.pipeline.addresses(person) if person else set()
            if a.recipient not in allowed:
                block("G_RECIPIENT", f"{a.recipient} not in pipeline for {person}")
            elif not a.recipient.endswith(".test"):
                block("G_SANDBOX", "non-sandbox address")
            else:
                ok("G_RECIPIENT")
        if not a.product_id and (a.evidence_ids or a.price_usd is not None or a.discount_pct is not None):
            block("G_PRODUCT", "structured claims and commercial terms require a product")
        if a.product_id:
            try:
                prod = self.reg.product(a.product_id)
            except KeyError as e:
                block("G_PRODUCT", str(e)); prod = None
            if prod:
                if a.price_usd is not None:
                    if a.price_usd not in (prod["offer"]["price_usd"], prod["offer"]["pilot"]["price_usd"]):
                        block("G_PRICE", f"price {a.price_usd} not in current registry v{prod['version']}")
                    else:
                        ok("G_PRICE"); tier = _raise(tier, "wait_for_approval")
                if a.discount_pct:
                    if a.discount_pct not in prod["offer"]["approved_discounts_pct"]:
                        block("G_DISCOUNT", f"{a.discount_pct}% not owner-approved")
                    else:
                        ok("G_DISCOUNT"); tier = _raise(tier, "wait_for_approval")
                verified = self.reg.verified_claims(a.product_id)
                bad = [e for e in a.evidence_ids if e not in verified]
                if bad:
                    block("G_EVIDENCE", f"unverified or unknown evidence ids {bad}")
                elif a.evidence_ids:
                    ok("G_EVIDENCE")
        if a.tool == "submit_order":
            rec = self.pipeline.get(person) or {}
            if not rec.get("budget_holder_yes"):
                block("G_PILOT", "no recorded yes from the budget holder")
            else:
                ok("G_PILOT")
        if a.tool in ("send_message", "send_followup_approved_template") and person:
            n = self.pipeline.unanswered_outbound(person)
            if n >= 3:
                block("G_CADENCE", f"{n} unanswered messages already")
        if tool["side_effect"] and a.versions is not None and a.versions != self.reg.versions():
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


def _raise(cur: str, to: str) -> str:
    return to if TIER_ORDER.index(to) > TIER_ORDER.index(cur) else cur
