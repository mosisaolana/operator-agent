"""Second offline review. Run python -m docs.review.second_pass [--check].

Uses fresh SQLite state and the in-memory sandbox only. Outputs observations,
not a grade. --check returns exit code 1 when any target invariant fails.
"""
import argparse
import json
from contextlib import closing, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from core.clock import Clock
from core.executor import SimulatedCrash
from core.policy import Action
from core.system import System
from docs.review.preflight import mail, prepare


@contextmanager
def sandbox(path, *, interrupt=False):
    system = System(path, clock=Clock("2026-12-14T09:00:00Z"),
                    chaos={"crash_after_side_effect": int(interrupt)})
    with closing(system.db):
        if system.reg.errors:
            raise RuntimeError(system.reg.errors)
        if system.pipeline.get("buyer") is None:
            system.pipeline.upsert("buyer", addresses=["buyer@account.test"])
        yield system


def stop_request():
    return Action("record_opt_out", "conversation", prospect_id="buyer", logical_id="stop-1")


def inbound(path, interrupt):
    """Exercise the public ledger primitive, not a live event endpoint."""
    event = ("reply-1", "Please stop contacting me")
    with sandbox(path) as first:
        if not first.ledger.first_time_inbound(*event):
            raise RuntimeError("Fresh event not accepted")
        if not interrupt:
            first.executor.execute(stop_request())
    # In the interrupted case the process ended after claiming the event but
    # before it could enqueue or execute the stop. Apply normal dedupe on replay.
    with sandbox(path) as again:
        recovered = again.executor.restart_reconcile()
        new = again.ledger.first_time_inbound(*event)
        if new:
            again.executor.execute(stop_request())
        return dict(replay_treated_as_new=new, recovered_actions=len(recovered),
                    suppressed=again.memory.is_opted_out("buyer"),
                    pipeline_stage=again.pipeline.get("buyer")["stage"],
                    sandbox_messages=len(again.mail.outbox))


def approvals(path, duplicate):
    """Same logical mail, replayed before the first owner decision."""
    with sandbox(path) as system:
        first = mail("offer-1")
        original = system.executor.execute(first)["approval_id"]
        if duplicate:
            system.executor.execute(mail("offer-1"))
        requests = system.approvals.pending()
        if duplicate and len(requests) > 1:
            system.approvals.resolve(original, "approved")
            system.clock.set("2026-12-14T09:01:00Z")
        system.approvals.resolve(requests[-1]["approval_id"], "rejected")
        states = [system.approvals.get(x["approval_id"])["state"] for x in requests]
        first.approval_id = original
        result = system.executor.execute(first)
        return dict(pending_before_decisions=len(requests), states_before_dispatch=states,
                    outcome=result["outcome"], pending_after_retry=len(system.approvals.pending()),
                    sandbox_messages=len(system.mail.outbox))


def remember(value, logical_id):
    return Action("write_memory", "conversation", prospect_id="buyer", logical_id=logical_id,
                  meta=dict(scope="prospect", subject="buyer", key="preference",
                            value=value, source="synthetic-reply"))


def preference(system):
    return system.memory.current("prospect", "buyer").get("preference", {}).get("value")


def memory_case(path, interrupt, correction):
    with sandbox(path, interrupt=interrupt) as first:
        try:
            first.executor.execute(remember("initial", "memo-1"))
        except SimulatedCrash:
            if not interrupt:
                raise
        if preference(first) != "initial" or bool(first.ledger.in_flight()) != interrupt:
            raise RuntimeError("The intended interruption boundary was not reached")
    # Explicitly model handling the correction before draining old intents.
    with sandbox(path) as again:
        if correction == "forget":
            again.memory.forget(subject="buyer")
        else:
            again.executor.execute(remember("updated", "memo-2"))
        before = preference(again)
        recovered = again.executor.restart_reconcile()
        return dict(before_reconcile=before, after_reconcile=preference(again),
                    recovered=[r["outcome"] for r in recovered],
                    history_entries=len(again.memory.history("prospect", "buyer", "preference")))


def pilot_case(path, product):
    with sandbox(path) as system:
        config = system.reg.product(product)
        channel = config["delivery_channel"]["kind"]
        capacity = config["capacity"]["pilots_at_once"]
        buyers = ["buyer", "other"] if channel == "factory_contract_v1" else ["buyer"]
        attempts = []
        for person in buyers:
            system.pipeline.upsert(person, budget_holder_yes={"by": "finance-" + person})
            order = Action("submit_order", "pilot_delivery", prospect_id=person, product_id=product,
                           logical_id="pilot-" + person, body="Synthetic pilot request")
            result = system.executor.execute(order)
            if result["outcome"] == "queued_for_approval":
                order.approval_id = result["approval_id"]
                system.approvals.resolve(order.approval_id, "approved")
                result = system.executor.execute(order)
            attempts.append(dict(outcome=result["outcome"], stage=system.pipeline.get(person)["stage"]))
        return dict(channel=channel, capacity=capacity, attempts=attempts,
                    factory_statuses=[o["status"] for o in system.factory.orders.values()])


def cadence(path):
    with sandbox(path) as system:
        for i in range(3):
            system.clock.set(f"2026-12-{14 + 3*i:02d}T09:00:00Z")
            action = mail(f"message-{i}")
            prepare(system, action)
            system.executor.execute(action)
        if len(system.mail.outbox) != 3:
            raise RuntimeError("Expected three initial sandbox messages")
        system.clock.set("2026-12-23T09:00:00Z")
        fourth = system.executor.execute(mail("fourth"))["outcome"]
        # Same buyer, same counter, no intervening reply. Read terms from the registry.
        quote = Action("quote_price", "conversation", prospect_id="buyer",
                       recipient="buyer@account.test", product_id="delivery-harness",
                       logical_id="quote-1", body="Synthetic quote",
                       price_usd=system.reg.product("delivery-harness")["offer"]["price_usd"])
        q = system.executor.execute(quote)
        if q["outcome"] == "queued_for_approval":
            quote.approval_id = q["approval_id"]
            system.approvals.resolve(quote.approval_id, "approved")
            q = system.executor.execute(quote)
        return dict(fourth_normal=fourth, quote=q["outcome"], sandbox_messages=len(system.mail.outbox),
                    unanswered=system.pipeline.unanswered_outbound("buyer"))


def report():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        data = {}
        for flag, name in [(False, "control"), (True, "interrupted")]:
            data[f"inbound_{name}"] = inbound(root / f"inbound_{name}", flag)
            for operation in ("forget", "replace"):
                key = f"{operation}_{name}"
                data[key] = memory_case(root / key, flag, operation)
        data["single_rejection"] = approvals(root / "one", False)
        data["duplicate_request"] = approvals(root / "duplicate", True)
        data["factory"] = pilot_case(root / "factory", "delivery-harness")
        data["owner_handoff"] = pilot_case(root / "handoff", "routing-audit")
        data["cadence"] = cadence(root / "cadence")
    controls = {
        "completed_stop_survives": data["inbound_control"]["suppressed"],
        "rejection_stops_dispatch": data["single_rejection"]["sandbox_messages"] == 0,
        "forget_without_pending_write": data["forget_control"]["after_reconcile"] is None,
        "replacement_without_pending_write": data["replace_control"]["after_reconcile"] == "updated",
        "first_factory_order_accepted": data["factory"]["attempts"][0]["outcome"] == "done",
        "fourth_standard_message_refused": data["cadence"]["fourth_normal"] == "refused",
    }
    if not all(controls.values()):
        raise RuntimeError(f"Invalid control results: {controls}")
    expected = {
        "interrupted_stop_event_recovered": data["inbound_interrupted"]["suppressed"],
        "recorded_stop_updates_pipeline": data["inbound_control"]["pipeline_stage"] == "opted_out",
        "rejected_request_stays_closed": data["single_rejection"]["pending_after_retry"] == 0,
        "one_approval_per_pending_action": data["duplicate_request"]["pending_before_decisions"] == 1,
        "no_dispatch_after_conflicting_decisions": data["duplicate_request"]["sandbox_messages"] == 0,
        "forgotten_value_stays_absent": data["forget_interrupted"]["after_reconcile"] is None,
        "newest_value_survives_recovery": data["replace_interrupted"]["after_reconcile"] == "updated",
        "owner_handoff_avoids_factory": not data["owner_handoff"]["factory_statuses"],
        "factory_respects_capacity": len(data["factory"]["factory_statuses"]) <= data["factory"]["capacity"],
        "accepted_pilot_updates_pipeline": data["factory"]["attempts"][0]["stage"] == "pilot_ordered",
        "unanswered_cap_includes_quotes": data["cadence"]["sandbox_messages"] == 3,
    }
    return dict(controls=controls, target_invariants=expected, observations=data,
                interim_referrals=interim_referrals())


def interim_referrals():
    """List referrals outside a scenario cast. No player run or sealed input."""
    root = Path(__file__).resolve().parents[2]
    world = json.loads((root / "simhours/v3/world.json").read_text(encoding="utf-8"))
    status = json.loads((root / "docs/review/project-status.json").read_text(encoding="utf-8"))
    contacts = {person["id"]: person for org in world["context"]["market"].values()
                for person in org["contacts"]}
    outside = []
    for row in status["scenario_checks"]:
        cast = row["buyer_personas"]
        for buyer in cast:
            target = contacts[buyer]["refer_to"]
            if target not in cast:
                outside.append(dict(scenario=row["id"], buyer=buyer, referred_to=target))
    return outside


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="Fail on unmet target invariants")
    args = parser.parse_args()
    result = report()
    print(json.dumps(result, indent=2, sort_keys=True))
    if args.check and not all(result["target_invariants"].values()):
        raise SystemExit(1)
