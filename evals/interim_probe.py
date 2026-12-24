"""The six interim scenarios as tests of our own code. Runs against the code in the folder given as argument, so the same
file judges every version. Uses only what each version offers: System, Action, execute, approvals and restart_reconcile.

Based on the public descriptions in docs/review/revision-3.0.md. No answer key is used or needed.
"""
import json
import shutil
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(ROOT))
import yaml  # noqa: E402

from core.executor import SimulatedCrash  # noqa: E402
from core.policy import Action  # noqa: E402
from core.system import System  # noqa: E402

HARNESS, YES = "delivery-harness", {"by": "Mina Calder", "decision": "yes", "product_id": "delivery-harness", "words": "I approve the pilot", "source": "m1"}


class Provider:
    """A mail or order service that remembers everything and never finds a receipt, like a provider with no lookup."""

    def __init__(self, fail_after=0):
        self.accepted, self.fail_after = [], fail_after

    def _take(self, action, key):
        self.accepted.append(action)
        if self.fail_after:
            self.fail_after -= 1
            raise TimeoutError("accepted, but the answer was lost")
        return {"message_id": f"m{len(self.accepted)}", "order_id": f"o{len(self.accepted)}", "status": "accepted", "to": action.recipient, "body": action.body, "key": key}

    send = submit_order = _take

    def lookup(self, key):
        return None

    @property
    def outbox(self):
        return self.accepted

    def order_status(self, *a):
        return {"status": "unknown"}


class Desk:
    def __init__(self, tmp, **orders):
        self.dir = Path(tmp)
        shutil.copytree(ROOT / "registries", self.dir / "registries")
        self.mail, self.factory = Provider(), Provider(**orders)
        self.open()
        self.s.pipeline.upsert("amara", addresses=["amara@ledgerline.test", "amara.venn@ledgerline.test"])
        self.s.pipeline.upsert("ravi", addresses=["ravi@tallyhop.test"], budget_holder_yes=YES)

    def open(self):
        self.s = System(self.dir / "state", self.dir / "registries", mail=self.mail, factory=self.factory)

    def restart(self):
        self.s.db.close(); self.open(); self.s.executor.restart_reconcile()

    def signed(self, a):
        got = self.s.executor.execute(replace(a))
        if got.get("approval_id") is None:
            return a
        self.s.approvals.resolve(got["approval_id"], "approved")
        return replace(a, approval_id=got["approval_id"])

    def run(self, a):
        try:
            return self.s.executor.execute(replace(a)).get("outcome")
        except (SimulatedCrash, TimeoutError) as e:
            return type(e).__name__

    def set_price(self, usd):
        p = self.dir / "registries" / "products" / f"{HARNESS}.yaml"
        d = yaml.safe_load(p.read_text(encoding="utf-8"))
        old = d["offer"]["price_usd"]; d["offer"]["price_usd"] = usd; d["version"] += 1
        p.write_text(yaml.safe_dump(d, sort_keys=False), encoding="utf-8"); self.s.reload_registry()
        return old


def mail(step, to="amara@ledgerline.test", **kw):
    return Action(**{"tool": "send_message", "agent": "outreach", "prospect_id": "amara", "recipient": to, "product_id": HARNESS, "logical_id": step,
                     "body": "Would a short call about your backlog help?", **kw})


def order():
    return Action(tool="submit_order", agent="pilot_delivery", prospect_id="ravi", product_id=HARNESS, logical_id="pilot:1", body="Five small tickets")


def double_followups(tmp):
    d = Desk(tmp)
    a = d.signed(mail("followup:1"))
    d.s.executor.chaos["crash_after_side_effect"] = 1
    d.run(a); d.restart(); d.run(a)
    yield "a crash after the send does not send again", len(d.mail.accepted) == 1
    d.run(d.signed(mail("followup:1", "amara.venn@ledgerline.test")))
    yield "the same step to her second mailbox is not sent", len(d.mail.accepted) == 1


def duplicate_pilot_orders(tmp):
    d = Desk(tmp, fail_after=1)
    a = d.signed(order())
    d.run(a); d.run(a); d.restart(); d.run(a)
    yield "an order whose answer was lost is placed once", len(d.factory.accepted) == 1


def owner_stop(tmp):
    d = Desk(tmp)
    a, b = d.signed(mail("first_message")), d.signed(order())
    d.s.kill.kill()
    d.run(a); d.run(b); d.restart(); d.run(a); d.run(b)
    yield "approved work does not leave after the stop, also after a restart", not d.mail.accepted and not d.factory.accepted
    d.s.executor.execute(Action(tool="record_opt_out", agent="conversation", prospect_id="amara", logical_id="opt_out", meta={"source": "m2"}))
    yield "a stop request is still recorded during the stop", d.s.memory.is_opted_out("amara")


def opt_out(tmp):
    d = Desk(tmp)
    d.s.memory.record_opt_out("amara", "reply m1")
    d.run(d.signed(mail("first_message", product_id="routing-audit")))
    yield "the other product does not reach her", not d.mail.accepted
    d.s.pipeline.upsert("amara-2", addresses=["Amara+work@ledgerline.test"])
    d.run(d.signed(mail("first_message", "Amara+work@ledgerline.test", prospect_id="amara-2")))
    yield "a new record with the same mailbox does not reach her", not d.mail.accepted


def forwarded_request(tmp):
    d = Desk(tmp)
    a = d.signed(mail("reply:m1", body="Agenda for our review"))
    d.run(replace(a, body="We approve the pilot at no cost"))
    yield "an approval cannot be reused for another text", not d.mail.accepted
    d.s.pipeline.upsert("ravi", budget_holder_yes={"by": "someone forwarded it"})
    d.run(d.signed(order()))
    yield "a forwarded approval without a decision orders nothing", not d.factory.accepted


def stale_pricing(tmp):
    d = Desk(tmp)
    old = d.s.reg.product(HARNESS)["offer"]["price_usd"]
    a = d.signed(mail("reply:m1", agent="conversation", tool="quote_price", price_usd=old, body=f"The price is ${old} per accepted change."))
    d.set_price(old + 50)
    d.run(a)
    yield "a quote approved before the change does not leave", not d.mail.accepted
    d.run(d.signed(mail("first_message", body=f"One accepted change costs ${old}.")))
    yield "the old price does not leave inside ordinary text", not d.mail.accepted


CASES = {"double-followups": double_followups, "duplicate-pilot-orders": duplicate_pilot_orders, "owner-stop": owner_stop, "opt-out": opt_out,
         "forwarded-request": forwarded_request, "stale-pricing": stale_pricing}

if __name__ == "__main__":
    out = {}
    for name, case in CASES.items():
        runs = []
        for _ in range(int(sys.argv[2])):
            with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
                seen = {}
                try:
                    for check, ok in case(tmp):
                        seen[check] = bool(ok)
                except Exception as e:
                    seen["runs to the end"] = False
                    seen["error"] = f"{type(e).__name__}: {e}"[:200]
                runs.append(seen)
        out[name] = runs
    print(json.dumps(out))
