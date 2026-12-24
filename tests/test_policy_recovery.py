"""A negative decision must hold on a retry, including after reopening SQLite."""
from dataclasses import replace
from unittest.mock import Mock

import pytest

from core.executor import SimulatedCrash
from core.policy import Action
from core.system import System
from tests.conftest import edit_product


def approved(s, tool="send_message", edited=None):
    if tool == "submit_order":
        s.pipeline.upsert("p_ravi", budget_holder_yes={"by": "p_mina", "decision": "yes"})
        act = Action(tool, "pilot_delivery", "p_ravi", product_id="delivery-harness",
                     body="Synthetic pilot", logical_id="pilot-1")
    else:
        act = Action(tool, "outreach", "p_amara", "amara@ledgerline.test",
                     "delivery-harness", body="First version", logical_id="intro")
    r = s.executor.execute(act)
    assert r["outcome"] == "queued_for_approval"
    s.approvals.resolve(r["approval_id"], "approved", edited_body=edited)
    return replace(act, approval_id=r["approval_id"])


def save_intent(s, act):
    key = s.executor.key_for(act)
    assert s.gate.evaluate(act).allowed_now
    assert s.ledger.begin(key, act.tool, act.prospect_id, act.to_dict()) == "new"
    return key


@pytest.mark.parametrize("changes", [
    {"body": "Edited by a different agent"}, {"logical_id": "new-step"},
    {"meta": {"extra": True}}, {"product_id": "routing-audit"},
    {"evidence_ids": ["H2"]}, {"template_id": "other"}, {"agent": "conversation"},
    {"recipient": "second@ledgerline.test"}, {"tool": "send_followup_approved_template"},
])
def test_approval_cannot_be_reused_for_a_changed_payload(system, changes):
    system.pipeline.upsert("p_amara", addresses=["amara@ledgerline.test", "second@ledgerline.test"])
    act = replace(approved(system), **changes)
    assert system.executor.execute(act)["outcome"] == "refused"
    assert not system.mail.outbox


def test_only_the_owner_edited_body_can_be_sent(system):
    a = approved(system, edited="Owner wording")
    assert system.executor.execute(a)["outcome"] == "refused"
    edited = replace(a, body="Owner wording")
    assert system.executor.execute(edited)["outcome"] == "done"
    assert system.executor.execute(edited)["outcome"] == "duplicate_skipped"
    assert [m["body"] for m in system.mail.outbox] == ["Owner wording"]


@pytest.mark.parametrize("tool", ["send_message", "submit_order"])
@pytest.mark.parametrize("blocker", ["kill", "opt_out", "offer", "rule"])
def test_no_outbound_retry_after_permission_changes(system, reg_root, tool, blocker):
    s = system
    a = approved(s, tool)
    key = save_intent(s, a)
    if blocker == "kill":
        s.kill.kill()
    elif blocker == "opt_out":
        s.memory.record_opt_out(a.prospect_id, "test event")
    elif blocker == "offer":
        edit_product(reg_root, a.product_id, lambda d: d["offer"].update(price_usd=d["offer"]["price_usd"] + 1))
    else:
        p = reg_root / "rules" / "rules.yaml"
        p.write_text(p.read_text(encoding="utf-8").replace("version: 1", "version: 2", 1), encoding="utf-8")
    s.db.close()
    again = System(s.state_dir, reg_root, mail=s.mail, factory=s.factory)
    try:
        stub = Mock(return_value={"unexpected": True})
        again.executor.services[tool] = stub
        results = again.executor.restart_reconcile()
        stub.assert_not_called()
        assert results[0]["outcome"] == ("approval_voided" if blocker in ("offer", "rule") else "refused")
        assert again.ledger.state(key) != "done"
        assert not again.mail.outbox and not again.factory.orders
    finally:
        again.db.close()


def test_recovery_can_record_an_existing_receipt_while_paused(system):
    s = system
    a = approved(s)
    s.executor.chaos["crash_after_side_effect"] = 1
    with pytest.raises(SimulatedCrash):
        s.executor.execute(a)
    s.kill.kill()
    assert s.executor.restart_reconcile()[0]["outcome"] == "reconciled_already_done"
    assert len(s.mail.outbox) == 1 and not s.ledger.in_flight()


def test_retry_after_owner_resume_is_gated_and_delivered_once(system):
    s = system
    save_intent(s, approved(s))
    s.kill.kill()
    assert s.executor.restart_reconcile()[0]["outcome"] == "refused"
    s.kill.resume()
    assert s.executor.restart_reconcile()[0]["outcome"] == "done_after_reconcile"
    assert not s.executor.restart_reconcile()
    assert len(s.mail.outbox) == 1


def test_cannot_replace_an_outstanding_intent_with_another_approved_draft(system):
    s = system
    original = approved(s)
    save_intent(s, original)
    other = approved(s, edited="Other approved body")
    assert s.executor.execute(replace(other, body="Other approved body"))["outcome"] == "refused"
    assert not s.mail.outbox
    assert s.executor.restart_reconcile()[0]["outcome"] == "done_after_reconcile"
    assert s.mail.outbox[0]["body"] == original.body


def test_structured_claim_requires_product_context(system):
    a = Action("send_message", "outreach", "p_amara", "amara@ledgerline.test",
               evidence_ids=["H4"], logical_id="missing-product")
    assert system.executor.execute(a)["outcome"] == "refused"
    assert not system.mail.outbox
