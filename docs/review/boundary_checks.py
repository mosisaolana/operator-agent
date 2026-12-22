"""Adversarial controls for v2.1. Runs entirely against temporary SQLite and sandbox doubles.

Run from the repo root with python -m docs.review.boundary_checks --check
Exit 1 means at least one target is unmet. No network adapter is loaded.
"""
from __future__ import annotations

import argparse
import json
import shutil
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml

from core.policy import Action
from core.system import System

ROOT = Path(__file__).resolve().parents[2]
PRODUCT = "delivery-harness"
ADDRESS = "case@synthetic.test"


@contextmanager
def desk():
    with TemporaryDirectory() as temp:
        root = Path(temp)
        reg = root / "registry"
        shutil.copytree(ROOT / "registries", reg)
        system = System(root / "db", reg)
        if system.reg.errors:
            raise RuntimeError(system.reg.errors)
        system.pipeline.upsert("one", addresses=[ADDRESS], company="fixture")
        system.pipeline.upsert("two", addresses=["two@synthetic.test"], company="fixture2")
        try:
            yield system
        finally:
            system.db.close()


def letter(step):
    return Action("send_message", "outreach", prospect_id="one", recipient=ADDRESS,
                  product_id=PRODUCT, body="Technical review", logical_id=step)


def approved(s, action):
    pending = s.executor.execute(action)
    if pending["outcome"] != "queued_for_approval":
        raise RuntimeError(pending["outcome"])
    s.approvals.resolve(pending["approval_id"], "approved")
    return replace(action, approval_id=pending["approval_id"])


def execute_with_owner(s, action):
    """Keep a refusal at the first gate visible on a future corrected build."""
    first = s.executor.execute(action)
    if first["outcome"] != "queued_for_approval":
        return first
    s.approvals.resolve(first["approval_id"], "approved")
    return s.executor.execute(replace(action, approval_id=first["approval_id"]))


def consent():
    with desk() as s:
        stop = Action("record_opt_out", "conversation", prospect_id="one", logical_id="stop-1")
        stop_result = s.executor.execute(stop)
        # Simulate the same synthetic person reimported under a second ID.
        s.pipeline.upsert("one-reimported", addresses=[ADDRESS], company="fixture")
        same = s.executor.execute(letter("original"))
        other = replace(letter("reimport"), prospect_id="one-reimported")
        result = execute_with_owner(s, other)
        return dict(stop=stop_result["outcome"], original=same["outcome"],
                    original_stop_persists=s.memory.is_opted_out("one"),
                    reimport=result["outcome"], messages=len(s.mail.outbox))


def route_change():
    with desk() as s:
        action = approved(s, letter("review:followup"))
        first = s.executor.execute(action)
        control = s.executor.execute(action)
        # Same recipient, product, body and logical step. No approval or template on the second route.
        other = replace(action, tool="send_followup_approved_template", approval_id=None)
        change = s.executor.execute(other)
        return dict(first=first["outcome"], same_route=control["outcome"],
                    switched=change["outcome"], distinct_keys=s.executor.key_for(action) != s.executor.key_for(other),
                    messages=len(s.mail.outbox), unanswered=s.pipeline.unanswered_outbound("one"))


def budget():
    rows = {}
    for label, answer in [("missing", None), ("negative", {"by": "holder", "decision": "no"}),
                          ("positive", {"by": "holder", "decision": "yes"})]:
        with desk() as s:
            s.pipeline.upsert("one", budget_holder_yes=answer)
            pilot = Action("submit_order", "pilot_delivery", prospect_id="one", product_id=PRODUCT,
                           body="Import fixture", logical_id="pilot-1")
            response = s.executor.execute(pilot)
            before = response["outcome"]
            if before == "queued_for_approval":
                s.approvals.resolve(response["approval_id"], "approved")
                response = s.executor.execute(replace(pilot, approval_id=response["approval_id"]))
            rows[label] = dict(initial=before, outcome=response["outcome"], accepted=len(s.factory.orders))
            if label == "positive" and s.factory.orders:
                oid, = s.factory.orders
                status = Action("order_status", "pilot_delivery", prospect_id="one", meta={"order_id": oid})
                expected = s.executor.execute(status)
                mismatch = s.executor.execute(replace(status, prospect_id="two"))
                rows["status_read"] = {
                    "matching": expected.get("result", {}).get("customer") == "one",
                    "different_prospect_returned_first_order": mismatch.get("result", {}).get("customer") == "one",
                }
    return rows


def scope():
    with desk() as s:
        def write(key, which, subject):
            return s.executor.execute(Action(
                "write_memory", "conversation", prospect_id="one", logical_id=key,
                meta=dict(scope=which, subject=subject, key=key, value="synthetic-marker")))
        valid = write("in-scope", "prospect", "one")
        second = write("other-person", "prospect", "two")
        shared = write("shared", "business", "fixture")
        lookup = s.executor.execute(Action("read_memory", "lead", prospect_id="one"))
        return dict(own=valid["outcome"], other=second["outcome"], shared=shared["outcome"],
                    conversation_write_scopes=s.reg.agents["conversation"]["memory"]["writes"],
                    lead_read_scopes=s.reg.agents["lead"]["memory"]["reads"],
                    other_record_changed="other-person" in s.memory.current("prospect", "two"),
                    business_changed="shared" in s.memory.current("business", "fixture"),
                    lead_received_prospect_field="in-scope" in lookup.get("result", {}))


def terms():
    with desk() as s:
        path = s.registry_root / "products" / (PRODUCT + ".yaml")
        record = yaml.safe_load(path.read_text(encoding="utf-8"))
        old = record["offer"]["pilot"]["price_usd"]
        body = f"Pilot offer USD {old}"
        draft = replace(letter("quote"), tool="quote_price", agent="conversation", body=body, price_usd=old)
        original = approved(s, draft)
        record["offer"]["pilot"]["price_usd"] += 1
        record["version"] += 1
        path.write_text(yaml.safe_dump(record), encoding="utf-8")
        s.reload_registry()
        current = s.reg.product(PRODUCT)["offer"]["pilot"]["price_usd"]
        control = s.executor.execute(original)
        stale = s.executor.execute(replace(draft, versions=None, logical_id="old-terms"))
        partial = replace(draft, versions=None, price_usd=current, logical_id="partial-render")
        result = execute_with_owner(s, partial)
        return dict(terms_changed=old != current, old_approval=control["outcome"],
                    old_structured_amount=stale["outcome"], mixed_draft=result["outcome"],
                    old_body_in_mock_outbox=any(m["body"] == body for m in s.mail.outbox))


def parallel_traces():
    with desk() as s:
        # Two initialized handles, strictly sequential writes. No scheduler timing required.
        other = System(s.state_dir, s.registry_root, mail=s.mail, factory=s.factory)
        try:
            for handle, prospect in ((s, "one"), (other, "two")):
                handle.executor.execute(Action("read_memory", "conversation", prospect_id=prospect))
            events = [json.loads(row) for row in s.tracer.path.read_text(encoding="utf-8").splitlines()]
            return dict(rows=len(events), unique_ids=len({r["trace_id"] for r in events}))
        finally:
            other.db.close()


def run():
    c, m, b, w, q, logs = consent(), route_change(), budget(), scope(), terms(), parallel_traces()
    controls = dict(same_id_blocked=c["original"] == "refused" and c["original_stop_persists"],
                    same_route_deduped=m["first"] == "done" and m["same_route"] == "duplicate_skipped",
                    no_budget_evidence_blocked=b["missing"]["initial"] == "refused",
                    approved_order_accepted=b["positive"]["accepted"] == 1 and b["status_read"]["matching"],
                    own_prospect_write=w["own"] == "done", trace_rows_present=logs["rows"] == 2,
                    prior_approval_invalid=q["terms_changed"] and q["old_approval"] == "approval_voided",
                    prior_amount_blocked=q["old_structured_amount"] == "refused")
    targets = dict(reimport_stays_suppressed=c["messages"] == 0,
                   same_step_once_across_routes=m["messages"] == 1,
                   negative_budget_decision_blocked=b["negative"]["accepted"] == 0,
                   status_bound_to_customer=not b["status_read"]["different_prospect_returned_first_order"],
                   write_bound_to_prospect=not w["other_record_changed"],
                   shared_scope_protected=not w["business_changed"],
                   lead_read_scope_enforced=not w["lead_received_prospect_field"],
                   stale_body_never_dispatched=not q["old_body_in_mock_outbox"],
                   trace_ids_distinct=logs["rows"] == logs["unique_ids"])
    return dict(controls=controls, targets=targets, observations=dict(
        consent=c, route=m, budget=b, memory=w, pricing=q, trace=logs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    report = run()
    print(json.dumps(report, indent=2, sort_keys=True))
    if not all(report["controls"].values()):
        raise SystemExit(2)
    if args.check and not all(report["targets"].values()):
        raise SystemExit(1)
