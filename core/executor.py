"""The single choke point for side effects. No tool runs except through execute().

Decision and intent are one transaction: the gate is evaluated, the intent row is written and the dispatch
is marked while this process holds the database write lock. A stop, a pause or another worker's order is
therefore either visible to the gate or happens after the dispatch decision. Then: service call with the
idempotency key -> ledger done plus pipeline bookkeeping in one transaction -> trace.

Recovery records receipts, retries only what was never dispatched, and holds what might have happened.
"""
from __future__ import annotations

import json

from .db import tx
from .policy import CONTACT, PROTECTIVE, Action, business_key

# Effects outside this database. Their receipts can be lost, so a missing one proves nothing.
EXTERNAL = CONTACT - {"book_call"}


class NotDone(Exception):
    """The outside service answered and definitely did not do it. The step is closed, not left uncertain."""


class Later(Exception):
    """The outside service did not do it, but will allow it later. The step stays open and is tried again."""


class SimulatedCrash(Exception):
    """Raised by tests/chaos to kill the process between a side effect and its ledger record."""


class Executor:
    def __init__(self, registry, gate, ledger, approvals, services: dict, tracer, killswitch, chaos=None):
        self.reg, self.gate, self.ledger, self.approvals = registry, gate, ledger, approvals
        self.services, self.tracer, self.kill = services, tracer, killswitch
        self.chaos = chaos or {}
        self.db = ledger.db

    def key_for(self, a: Action) -> str:
        return business_key(a)

    def execute(self, a: Action, trigger: str = "", context: dict | None = None, model: dict | None = None) -> dict:
        if a.versions is None:
            a.versions = self.reg.versions()
        tool = self.reg.tools.get(a.tool) or {"side_effect": False, "tier": "never"}
        key, res = self.key_for(a), None
        base = dict(trigger=trigger, agent=a.agent, tool=a.tool, prospect_id=a.prospect_id, tier=tool["tier"],
                    checks=[], context=context or {}, model=model or {}, versions=a.versions)
        with tx(self.db):
            if tool["side_effect"] and a.tool not in PROTECTIVE and self.ledger.state(key) == "done":
                step = "done"                     # asked and answered: no gate noise, no second approval
            else:
                d = self.gate.evaluate(a)
                base.update(tier=d.tier, checks=d.checks)
                if d.void_approval:
                    self.approvals.void(a.approval_id, "registry changed after approval")
                    step = "voided"
                elif d.blocked:
                    step = "refused"
                elif not d.allowed_now:
                    aid, step = self.approvals.enqueue(a.to_dict(), self.reg.versions()), "queued"
                elif not tool["side_effect"]:
                    step = "read"
                elif a.tool in PROTECTIVE:
                    # Idempotent and local, so effect and record commit together and a retry always succeeds.
                    res = self.services[a.tool](a, key)
                    self.ledger.begin(key, a.tool, a.prospect_id, a.to_dict())
                    self.ledger.complete(key, res)
                    step = "recorded"
                else:
                    step = self.ledger.begin(key, a.tool, a.prospect_id, a.to_dict())
                    if step == "new":
                        self.ledger.mark_dispatched(key)
        notify = "done_notify_owner" if base["tier"] == "act_and_notify" else "done"
        if step == "done":
            self.tracer.write(**base, outcome="duplicate_skipped", idem_key=key, reason="ledger says done")
            return {"outcome": "duplicate_skipped", "idem_key": key}
        if step == "voided":
            self.tracer.write(**base, outcome="approval_voided", reason="stale registry versions")
            return {"outcome": "approval_voided"}
        if step == "refused":
            self.tracer.write(**base, outcome="refused", reason="; ".join(c[2] for c in d.checks if not c[1]))
            return {"outcome": "refused", "checks": d.checks}
        if step == "queued":
            self.tracer.write(**base, outcome="queued_for_approval", approval_id=aid, reason="tier wait_for_approval")
            return {"outcome": "queued_for_approval", "approval_id": aid}
        if step == "recorded":
            self.tracer.write(**base, outcome=notify, idem_key=key, result=res, reason="protective write")
            return {"outcome": notify, "idem_key": key, "result": res}
        if step == "read":
            res = self.services[a.tool](a, None)
            self.tracer.write(**base, outcome="done", result=res, reason="read-only")
            return {"outcome": "done", "result": res}
        if step == "failed":
            self.tracer.write(**base, outcome="refused", idem_key=key, reason="this step was closed and will not run")
            return {"outcome": "refused", "checks": d.checks}
        if step == "intent":
            return self._reconcile_one(key, a, base, retry=False)
        return self._dispatch(key, a, base, notify, "passed gate")

    def _dispatch(self, key, a: Action, base, outcome: str, reason: str) -> dict:
        """The intent is already marked dispatched. From here a failure means 'unknown', not 'did not happen'."""
        try:
            res = self.services[a.tool](a, key)
        except NotDone as e:
            self.ledger.clear_dispatch(key)
            self.ledger.close(key, f"refused by the service: {e}")
            self.tracer.write(**{**base, "tier": "never"}, outcome="refused", idem_key=key, reason=f"the service refused it: {e}")
            return {"outcome": "refused", "checks": [("G_SERVICE", False, str(e))]}
        except Later as e:
            self.ledger.clear_dispatch(key)
            self.tracer.write(**base, outcome="postponed", idem_key=key, reason=f"the service said later: {e}")
            return {"outcome": "postponed", "idem_key": key}
        except Exception as e:
            if a.tool not in EXTERNAL:
                self.ledger.clear_dispatch(key)       # local effects roll back as a whole
                self.ledger.discard(key)
                raise
            self.tracer.write(**base, outcome="held_uncertain", idem_key=key, reason=f"service error {type(e).__name__}")
            return {"outcome": "held_uncertain", "idem_key": key}
        if self.chaos.get("crash_after_side_effect"):
            self.chaos["crash_after_side_effect"] -= 1
            raise SimulatedCrash(key)
        self._complete(key, a, res)
        self.tracer.write(**base, outcome=outcome, idem_key=key, result=res, reason=reason)
        return {"outcome": outcome, "idem_key": key, "result": res}

    def _complete(self, key, a: Action, res):
        with tx(self.db):
            if self.ledger.complete(key, res):
                self.services["on_complete"](a, key, res)

    def _reconcile_one(self, key, a: Action, base, retry: bool) -> dict:
        # Internal bookkeeping can close a landed intent even during an owner pause.
        # A missing receipt is never permission to repeat an outbound operation.
        if self.key_for(a) != key or not self.ledger.matches_intent(key, a.to_dict()):
            self.tracer.write(**{**base, "tier": "never"}, idem_key=key, outcome="refused",
                              reason="ledger payload mismatch or intent already closed")
            return {"outcome": "refused"}
        landed = self.services["lookup_by_key"](a.tool, key)
        if landed is not None:
            self._complete(key, a, landed)
            self.tracer.write(**base, outcome="reconciled_already_done", idem_key=key, reason="service had key")
            return {"outcome": "reconciled_already_done", "idem_key": key}
        if a.tool in EXTERNAL and self.ledger.dispatched(key) and not (retry and self.services.get("repeat_safe", lambda t: False)(a.tool)):
            self.tracer.write(**base, outcome="held_uncertain", idem_key=key,
                              reason="dispatched earlier and no receipt found; owner must confirm before any resend")
            return {"outcome": "held_uncertain", "idem_key": key}
        if not retry:                                 # another worker may be between intent and effect
            self.tracer.write(**base, outcome="in_flight", idem_key=key, reason="left for restart reconciliation")
            return {"outcome": "in_flight", "idem_key": key}
        with tx(self.db):
            decision = self.gate.evaluate(a)
            base = dict(base, tier=decision.tier, checks=decision.checks, versions=a.versions)
            if decision.void_approval:
                self.approvals.void(a.approval_id, "registry changed before retry")
                self.ledger.discard(key)              # frees the step for a freshly approved draft
            elif decision.allowed_now:
                self.ledger.mark_dispatched(key)
            elif any(c[0] == "G_OPTOUT" and not c[1] for c in decision.checks):
                self.ledger.close(key, "person opted out")
        if decision.void_approval:
            self.tracer.write(**base, idem_key=key, outcome="approval_voided",
                              reason="owner must approve current terms")
            return {"outcome": "approval_voided"}
        if not decision.allowed_now:
            self.tracer.write(**base, idem_key=key, outcome="refused",
                              reason="retry withheld by policy or kill switch")
            return {"outcome": "refused", "checks": decision.checks}
        return self._dispatch(key, a, base, "done_after_reconcile", "never dispatched before")

    def restart_reconcile(self) -> list[dict]:
        out = []
        for row in self.ledger.in_flight():
            a = Action(**json.loads(row["action_json"]))
            out.append({**self._reconcile_one(row["idem_key"], a, dict(trigger="restart", agent=a.agent, tool=a.tool,
                                                                         prospect_id=a.prospect_id, tier="n/a", checks=[]), retry=True), "tool": a.tool, "prospect_id": a.prospect_id})
        return out

    # ---- owner decisions on effects nobody can confirm ------------------------------------
    def uncertain(self) -> list[dict]:
        return [r for r in self.ledger.in_flight() if r["dispatched_at"] and r["tool"] in EXTERNAL]

    def resolve_uncertain(self, key: str, landed: bool, receipt: dict | None = None) -> dict:
        """Owner only. Say whether the effect happened. 'No' allows one gated retry at the next reconcile."""
        row = next((r for r in self.uncertain() if r["idem_key"] == key), None)
        if row is None:
            return {"outcome": "refused"}
        a = Action(**json.loads(row["action_json"]))
        if landed:
            self._complete(key, a, receipt or {"confirmed_by": "owner"})
        else:
            self.ledger.clear_dispatch(key)
        outcome = "confirmed_landed" if landed else "released_for_retry"
        self.tracer.write(trigger="owner_decision", agent=a.agent, tool=a.tool, prospect_id=a.prospect_id, idem_key=key,
                          outcome=outcome, reason="owner resolved an uncertain effect")
        return {"outcome": outcome, "idem_key": key}
