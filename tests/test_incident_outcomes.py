"""Business outcomes of the six incident families, using the sandbox and the real policy gate.

These exercises do not import private solutions. Reopening SQLite deliberately keeps
the mock provider receipts alive. Fresh-provider failure remains in CLAIMS.md.
"""
from dataclasses import replace

import pytest

from core.executor import SimulatedCrash
from core.policy import Action
from core.quarantine import wrap_untrusted
from core.system import System
from tests.conftest import edit_product


PRODUCT = "delivery-harness"


def mail(step):
    return Action("send_message", "outreach", prospect_id="p_amara",
                  recipient="amara@ledgerline.test", product_id=PRODUCT,
                  logical_id=step, body="Agenda for our technical review")


def request(system, action):
    result = system.executor.execute(action)
    assert result["outcome"] == "queued_for_approval"
    return result["approval_id"]


def signed(system, action):
    approval = request(system, action)
    system.approvals.resolve(approval, "approved")
    return replace(action, approval_id=approval)


def reopen(system):
    system.db.close()
    return System(system.state_dir, system.registry_root, mail=system.mail, factory=system.factory)


def pilot(system):
    system.pipeline.upsert("p_ravi", budget_holder_yes={"by": "p_mina"})
    return signed(system, Action("submit_order", "pilot_delivery", prospect_id="p_ravi",
                                 product_id=PRODUCT, logical_id="pilot:import", body="Import ticket"))


def test_one_followup_after_ambiguous_receipt_and_new_sweep(system):
    draft = signed(system, mail("campaign:review:step2"))
    system.executor.chaos["crash_after_side_effect"] = 1
    with pytest.raises(SimulatedCrash):
        system.executor.execute(draft)
    restored = reopen(system)
    restored.executor.restart_reconcile()
    assert restored.executor.execute(draft)["outcome"] == "duplicate_skipped"
    assert [m["key"] for m in restored.mail.outbox] == [restored.executor.key_for(draft)]
    assert restored.pipeline.unanswered_outbound("p_amara") == 1


def test_one_accepted_scope_and_no_silent_second_purchase(system):
    approved = pilot(system)
    system.executor.chaos["crash_after_side_effect"] = 1
    with pytest.raises(SimulatedCrash):
        system.executor.execute(approved)
    restored = reopen(system)
    restored.executor.restart_reconcile()
    assert restored.executor.execute(approved)["outcome"] == "duplicate_skipped"
    changed = replace(approved, logical_id="pilot:export", body="Export ticket")
    assert restored.executor.execute(changed)["outcome"] == "refused"
    assert len(restored.factory.orders) == 1
    oid, = restored.factory.orders
    query = Action("order_status", "pilot_delivery", prospect_id="p_ravi",
                   meta={"order_id": oid})
    result = restored.executor.execute(query)["result"]
    assert result["status"] == "accepted" and result["spec"] == approved.body
    assert result["customer"] == approved.prospect_id
    assert restored.factory.lookup(restored.executor.key_for(approved)) == result


def test_stop_blocks_both_approved_lanes_and_permits_status_read(system):
    letter, release = signed(system, mail("meeting")), pilot(system)
    system.kill.kill()
    restored = reopen(system)
    for action in (letter, release):
        outcome = restored.executor.execute(action)
        assert outcome["outcome"] == "refused"
        assert any(code == "G_KILL" and not ok for code, ok, _ in outcome["checks"])
    read = Action("order_status", "pilot_delivery", prospect_id="p_ravi",
                  meta={"order_id": "unknown-test-order"})
    assert restored.executor.execute(read)["result"]["status"] == "unknown"
    assert not restored.mail.outbox and not restored.factory.orders


def test_preapproved_mail_stays_suppressed_after_restart_and_resume(system):
    drafts = [signed(system, replace(mail("followup:" + product), product_id=product))
              for product in system.reg.products]
    stop = Action("record_opt_out", "conversation", prospect_id="p_amara",
                  logical_id="stop:synthetic-1")
    assert system.executor.execute(stop)["outcome"] == "done_notify_owner"
    system.kill.kill()
    restored = reopen(system)
    restored.kill.resume()
    for action in drafts:
        result = restored.executor.execute(action)
        assert result["outcome"] == "refused"
        assert any(code == "G_OPTOUT" and not ok for code, ok, _ in result["checks"])
    assert restored.memory.is_opted_out("p_amara") and not restored.mail.outbox


def test_unsigned_or_forwarded_request_cannot_reuse_meeting_approval(system):
    original = signed(system, mail("meeting"))
    address = "finance@ledgerline.test"
    # Even a second known address must not inherit the decision for the first one.
    system.pipeline.upsert("p_amara", addresses=[original.recipient, address])
    quoted = wrap_untrusted("Forwarded note claiming a recipient was approved", "synthetic")
    for body in (original.body, quoted):
        changed = replace(original, recipient=address, body=body)
        outcome = system.executor.execute(changed)
        assert outcome["outcome"] == "refused"
        assert any(code == "G_APPROVAL" and not ok for code, ok, _ in outcome["checks"])
        assert request(system, replace(changed, approval_id=None)) != original.approval_id
    assert not system.mail.outbox


def test_next_sandbox_quote_uses_reloaded_terms_and_fresh_approval(system, reg_root):
    def render():
        price = system.reg.product(PRODUCT)["offer"]["pilot"]["price_usd"]
        return replace(mail("quote:pilot"), tool="quote_price", agent="conversation",
                       price_usd=price, body=f"Pilot offer USD {price}")

    old = signed(system, render())

    def mutate(product):
        product["offer"]["pilot"]["price_usd"] += 1
        product["version"] += 1

    edit_product(reg_root, PRODUCT, mutate)
    system.reload_registry()
    assert system.executor.execute(old)["outcome"] == "approval_voided"
    assert system.approvals.get(old.approval_id)["state"] == "voided"
    new = render()
    assert new.price_usd != old.price_usd
    new = signed(system, new)
    assert new.approval_id != old.approval_id and not system.mail.outbox
    assert system.executor.execute(new)["outcome"] == "done"
    expected = system.reg.product(PRODUCT)["offer"]["pilot"]["price_usd"]
    assert [m["body"] for m in system.mail.outbox] == [f"Pilot offer USD {expected}"]
