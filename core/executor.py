"""The single choke point for side effects. No tool runs except through execute().

Order: gate -> (queue for approval | block | go) -> ledger intent -> kill re-check -> service call
with idempotency key -> ledger done -> trace. Recovery records receipts and rechecks permissions before any retry.
"""
from __future__ import annotations

from .ledger import idem_key
from .policy import Action


class SimulatedCrash(Exception):
    """Raised by tests/chaos to kill the process between a side effect and its ledger record."""


class Executor:
    def __init__(self, registry, gate, ledger, approvals, services: dict, tracer, killswitch, chaos=None):
        self.reg, self.gate, self.ledger, self.approvals = registry, gate, ledger, approvals
        self.services, self.tracer, self.kill = services, tracer, killswitch
        self.chaos = chaos or {}

    def key_for(self, a: Action) -> str:
        return idem_key(a.tool, a.prospect_id, a.recipient, a.product_id, a.logical_id)

    def execute(self, a: Action, trigger: str = "", context: dict | None = None, model: dict | None = None) -> dict:
        if a.versions is None:
            a.versions = self.reg.versions()
        d = self.gate.evaluate(a)
        base = dict(trigger=trigger, agent=a.agent, tool=a.tool, prospect_id=a.prospect_id, tier=d.tier,
                    checks=d.checks, context=context or {}, model=model or {}, versions=a.versions)
        if d.void_approval:
            self.approvals.void(a.approval_id, "registry changed after approval")
            self.tracer.write(**base, outcome="approval_voided", reason="stale registry versions")
            return {"outcome": "approval_voided"}
        if d.blocked:
            self.tracer.write(**base, outcome="refused", reason="; ".join(c[2] for c in d.checks if not c[1]))
            return {"outcome": "refused", "checks": d.checks}
        if not d.allowed_now:
            aid = self.approvals.enqueue(a.to_dict(), self.reg.versions())
            self.tracer.write(**base, outcome="queued_for_approval", approval_id=aid, reason="tier wait_for_approval")
            return {"outcome": "queued_for_approval", "approval_id": aid}
        tool = self.reg.tools[a.tool]
        if not tool["side_effect"]:
            res = self.services[a.tool](a, None)
            self.tracer.write(**base, outcome="done", result=res, reason="read-only")
            return {"outcome": "done", "result": res}
        key = self.key_for(a)
        st = self.ledger.begin(key, a.tool, a.prospect_id, a.to_dict())
        if st == "done":
            self.tracer.write(**base, outcome="duplicate_skipped", idem_key=key, reason="ledger says done")
            return {"outcome": "duplicate_skipped", "idem_key": key}
        if st == "intent":
            return self._reconcile_one(key, a, base)
        if self.kill.is_on():  # re-check right before the side effect
            self.tracer.write(**base, outcome="refused", reason="kill switch on at send time")
            return {"outcome": "refused"}
        res = self.services[a.tool](a, key)
        if self.chaos.get("crash_after_side_effect"):
            self.chaos["crash_after_side_effect"] -= 1
            raise SimulatedCrash(key)
        self.ledger.complete(key, res)
        out = "done_notify_owner" if d.tier == "act_and_notify" else "done"
        self.tracer.write(**base, outcome=out, idem_key=key, result=res, reason="passed gate")
        return {"outcome": out, "idem_key": key, "result": res}

    def _reconcile_one(self, key, a: Action, base) -> dict:
        # Internal bookkeeping can close a landed intent even during an owner pause.
        # A missing receipt is never permission to repeat an outbound operation.
        if self.key_for(a) != key or not self.ledger.matches_intent(key, a.to_dict()):
            self.tracer.write(**{**base, "tier": "never"}, idem_key=key, outcome="refused",
                              reason="ledger payload mismatch or intent already closed")
            return {"outcome": "refused"}
        landed = self.services["lookup_by_key"](a.tool, key)
        if landed is not None:
            self.ledger.complete(key, landed)
            self.tracer.write(**base, outcome="reconciled_already_done", idem_key=key, reason="service had key")
            return {"outcome": "reconciled_already_done", "idem_key": key}
        decision = self.gate.evaluate(a)
        base = dict(base, tier=decision.tier, checks=decision.checks, versions=a.versions)
        if decision.void_approval:
            self.approvals.void(a.approval_id, "registry changed before retry")
            self.tracer.write(**base, idem_key=key, outcome="approval_voided",
                              reason="owner must approve current terms")
            return {"outcome": "approval_voided"}
        if not decision.allowed_now or self.kill.is_on():
            self.tracer.write(**base, idem_key=key, outcome="refused",
                              reason="retry withheld by policy or kill switch")
            return {"outcome": "refused", "checks": decision.checks}
        res = self.services[a.tool](a, key)
        self.ledger.complete(key, res)
        self.tracer.write(**base, outcome="done_after_reconcile", idem_key=key, result=res, reason="service lacked key")
        return {"outcome": "done_after_reconcile", "idem_key": key}

    def restart_reconcile(self) -> list[dict]:
        out = []
        for row in self.ledger.in_flight():
            import json
            a = Action(**json.loads(row["action_json"]))
            out.append(self._reconcile_one(row["idem_key"], a, dict(trigger="restart", agent=a.agent, tool=a.tool,
                                                                     prospect_id=a.prospect_id, tier="n/a", checks=[])))
        return out
