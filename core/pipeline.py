"""Pipeline records: one per prospect person. Stage, end state, addresses, budget-holder yes, counters.

Every address a person has ever had is kept in person_addresses, which cannot be edited or deleted.
Consent checks read that history, so replacing or deleting a record does not detach it from a stop.
"""
import json
from datetime import datetime, timedelta, timezone

from .db import tx

END_STATES = {"call_booked", "declined", "opted_out", "handed_to_owner", "pilot_ordered"}
CLOSED_PILOT = {"released", "failed", "cancelled"}


def normalise(address: str) -> str:
    """Case, spaces and +tags do not make a different mailbox."""
    local, _, domain = address.strip().lower().partition("@")
    return f"{local.split('+', 1)[0]}@{domain}"


def _utc(iso: str) -> datetime:
    t = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


class Pipeline:
    def __init__(self, db):
        self.db = db

    def upsert(self, person_id: str, **fields):
        with tx(self.db):
            rec = self.get(person_id) or {"person_id": person_id, "addresses": [], "stage": "new", "unanswered": 0}
            rec.update(fields)
            if self.db.execute("SELECT 1 FROM opt_outs WHERE person_id=?", (person_id,)).fetchone():
                rec["stage"] = "opted_out"          # a reimport or later step cannot reopen a stopped person
            self.db.execute("INSERT OR REPLACE INTO pipeline VALUES (?,?)", (person_id, json.dumps(rec)))
            self.remember_addresses(person_id, rec["addresses"])
        return rec

    def remember_addresses(self, person_id: str, addresses):
        self.db.executemany("INSERT OR IGNORE INTO person_addresses VALUES (?,?)",
                            [(person_id, normalise(x)) for x in addresses])

    def get(self, person_id):
        r = self.db.execute("SELECT data FROM pipeline WHERE person_id=?", (person_id,)).fetchone()
        return json.loads(r[0]) if r else None

    def addresses(self, person_id) -> set:
        rec = self.get(person_id)
        return set(rec["addresses"]) if rec else set()

    def people_at(self, address: str) -> list[str]:
        return [r[0] for r in self.db.execute(
            "SELECT person_id FROM person_addresses WHERE address=? ORDER BY person_id", (normalise(address),))]

    def sharing_mailbox(self, person_id) -> list[str]:
        """Other current records with one of this person's addresses. Clearing the address on one resolves it."""
        mine = {normalise(x) for x in self.addresses(person_id)}
        return [r["person_id"] for r in self.all()
                if r["person_id"] != person_id and mine & {normalise(x) for x in r["addresses"]}]

    def unanswered_outbound(self, person_id) -> int:
        rec = self.get(person_id)
        return rec.get("unanswered", 0) if rec else 0

    # ---- prices this person has already received ---------------------------------------------
    def honoured_quotes(self, person_id: str, product_id: str, valid_days: int, now: str) -> dict[str, float]:
        """The lowest still-valid price sent to this person, by kind. The validity is read from the current registry."""
        out: dict[str, float] = {}
        for r in self.db.execute("SELECT kind, price_usd, sent_at FROM quotes WHERE person_id=? AND product_id=?", (person_id, product_id)):
            if valid_days and _utc(now) - _utc(r["sent_at"]) <= timedelta(days=valid_days):
                out[r["kind"]] = min(r["price_usd"], out.get(r["kind"], r["price_usd"]))
        return out

    def follow_ups_since(self, person_id: str, now: str, days: int) -> int:
        rows = self.db.execute("SELECT action_json, COALESCE(dispatched_at, done_at) AS at FROM outbound_ledger "
                               "WHERE prospect_id=? AND state<>'failed'", (person_id,)).fetchall()
        return sum(1 for r in rows if r["at"] and json.loads(r["action_json"])["logical_id"].startswith("followup:")
                   and _utc(now) - _utc(r["at"]) < timedelta(days=days))

    # ---- pilots -------------------------------------------------------------------
    def open_pilots(self, product_id: str, excluding: str | None = None) -> int:
        """Accepted pilots still running, plus orders in flight whose outcome is not known yet."""
        accepted = self.db.execute("SELECT COUNT(*) FROM pilots WHERE product_id=? AND is_open=1 AND idem_key IS NOT ?",
                                   (product_id, excluding)).fetchone()[0]
        flying = [r for r in self.db.execute(
            "SELECT idem_key, action_json FROM outbound_ledger WHERE tool='submit_order' AND state='intent'")
            if r["idem_key"] != excluding and json.loads(r["action_json"]).get("product_id") == product_id]
        return accepted + len(flying)

    def order_owner(self, order_id) -> str | None:
        r = self.db.execute("SELECT person_id FROM pilots WHERE order_id=?", (str(order_id),)).fetchone()
        return r[0] if r else None

    def set_order_status(self, order_id, status: str):
        self.db.execute("UPDATE pilots SET status=?, is_open=? WHERE order_id=?",
                        (status, int(status not in CLOSED_PILOT), str(order_id)))

    def all(self):
        return [json.loads(r[0]) for r in self.db.execute("SELECT data FROM pipeline ORDER BY person_id")]
