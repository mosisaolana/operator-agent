"""Local synthetic cases for the interim review. Run python -m docs.review.preflight."""
import json
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from core.executor import SimulatedCrash
from core.policy import Action
from core.system import System


def mail(step):
    return Action("send_message", "outreach", prospect_id="buyer", recipient="buyer@account.test",
                  product_id="delivery-harness", logical_id=step, body="Synthetic discovery request")


def prepare(system, action):
    queued = system.executor.execute(action)
    if queued["outcome"] != "queued_for_approval":
        raise RuntimeError(queued["outcome"])
    action.approval_id = queued["approval_id"]
    system.approvals.resolve(action.approval_id, "approved")


def pause_case(path, paused):
    system = System(path)
    with closing(system.db):
        system.pipeline.upsert("buyer", addresses=["buyer@account.test"])
        pending = mail("first")
        prepare(system, pending)
        if paused:
            system.kill.kill()
        stop = Action("record_opt_out", "conversation", prospect_id="buyer", logical_id="stop")
        decision = system.executor.execute(stop)["outcome"]
    # No upstream replay. Check whether the stop itself survived and blocks existing approval.
    reopened = System(path)
    with closing(reopened.db):
        persisted = reopened.memory.is_opted_out("buyer")
        if paused:
            reopened.kill.resume()
        outcome = reopened.executor.execute(pending)["outcome"]
        return dict(stop=decision, suppression_persisted=persisted,
                    approved_message=outcome, sandbox_messages=len(reopened.mail.outbox))


def restart_case(path, tool, fresh):
    initial = System(path, chaos={"crash_after_side_effect": 1})
    with closing(initial.db):
        initial.pipeline.upsert("buyer", addresses=["buyer@account.test"], budget_holder_yes={"by": "finance"})
        action = (mail("first") if tool == "send_message" else
                  Action("submit_order", "pilot_delivery", prospect_id="buyer",
                         product_id="delivery-harness", logical_id="pilot", body="Synthetic pilot"))
        prepare(initial, action)
        try:
            initial.executor.execute(action)
        except SimulatedCrash:
            pass
        else:
            raise RuntimeError("Expected interruption after service acceptance")
        key = initial.executor.key_for(action)
        before = initial.executor.services["lookup_by_key"](tool, key) is not None
    services = {} if fresh else dict(mail=initial.mail, factory=initial.factory)
    reopened = System(path, **services)
    with closing(reopened.db):
        lookup = reopened.executor.services["lookup_by_key"]
        on_start = lookup(tool, key) is not None
        outcome = reopened.executor.restart_reconcile()
        return dict(receipt_before_crash=before, receipt_at_restart=on_start,
                    reconciliation=[x["outcome"] for x in outcome],
                    new_receipt_in_restarted_service=not on_start and lookup(tool, key) is not None,
                    unanswered=reopened.pipeline.unanswered_outbound("buyer"))


def missing_recipient(path):
    system = System(path)
    with closing(system.db):
        system.pipeline.upsert("buyer", addresses=["buyer@account.test"])
        action = mail("incomplete")
        action.recipient = None
        result = system.executor.execute(action)
        first = result["outcome"]
        if first == "queued_for_approval":
            action.approval_id = result["approval_id"]
            system.approvals.resolve(action.approval_id, "approved")
            result = system.executor.execute(action)
        return dict(first=first, final=result["outcome"], sandbox_messages=len(system.mail.outbox),
                    missing_destination=any(m["to"] is None for m in system.mail.outbox))


def report():
    with TemporaryDirectory() as folder:
        root = Path(folder)
        results = {"opt_out_running": pause_case(root / "running", False),
                   "opt_out_paused": pause_case(root / "paused", True),
                   "missing_recipient": missing_recipient(root / "missing")}
        for tool in ("send_message", "submit_order"):
            for fresh in (False, True):
                name = tool + ("_fresh_services" if fresh else "_retained_services")
                results[name] = restart_case(root / name, tool, fresh)
        return results


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, sort_keys=True))
