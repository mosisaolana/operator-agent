"""Read-only audit of policy decisions using temporary state and a blocking stub.

Run from the repository root with python -m docs.review.review_safety.
This is an audit probe, separate from pytest. No mail or orders are sent.
"""
import json
from dataclasses import replace
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from core.policy import Action
from core.system import System


def inspect_recovery(blocker):
    with TemporaryDirectory() as state:
        s = System(state)
        person, address = "test-lead", "probe@synthetic.test"
        s.pipeline.upsert(person, addresses=[address])
        proposed = Action(tool="send_message", agent="outreach", prospect_id=person,
                          recipient=address, product_id="delivery-harness", body="A draft", logical_id="initial")
        queued = s.executor.execute(proposed)
        assert queued["outcome"] == "queued_for_approval"
        s.approvals.resolve(queued["approval_id"], "approved")
        approved = replace(proposed, approval_id=queued["approval_id"])
        assert s.gate.evaluate(approved).allowed_now
        changed = replace(approved, body="A different message")
        decision = s.gate.evaluate(changed)
        key = s.executor.key_for(approved)
        assert s.ledger.begin(key, approved.tool, person, approved.to_dict()) == "new"
        if blocker == "kill":
            s.kill.kill()
        else:
            s.memory.record_opt_out(person, source="synthetic reply")
        s.db.close()

        restarted = System(state)
        try:
            expected = restarted.gate.evaluate(approved)
            assert expected.blocked
            stub = Mock(side_effect=RuntimeError("STOP before simulated send"))
            restarted.executor.services["send_message"] = stub
            try:
                restarted.executor.restart_reconcile()
            except RuntimeError as exc:
                if str(exc) != "STOP before simulated send":
                    raise
            return {"blocker": blocker, "changed_body_accepted_by_gate": decision.allowed_now,
                    "fresh_policy_tier": expected.tier, "restart_reached_blocking_stub": stub.called,
                    "sandbox_mail_count": len(restarted.mail.outbox)}
        finally:
            restarted.db.close()


if __name__ == "__main__":
    print(json.dumps([inspect_recovery(reason) for reason in ("kill", "opt_out")], indent=2))
