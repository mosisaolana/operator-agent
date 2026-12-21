"""Pipeline records: one per prospect person. Stage, end state, addresses, budget-holder yes, counters."""
import json

END_STATES = {"call_booked", "declined", "opted_out", "handed_to_owner", "pilot_ordered"}


class Pipeline:
    def __init__(self, db):
        self.db = db
        db.execute("CREATE TABLE IF NOT EXISTS pipeline (person_id TEXT PRIMARY KEY, data TEXT)")

    def upsert(self, person_id: str, **fields):
        rec = self.get(person_id) or {"person_id": person_id, "addresses": [], "stage": "new", "unanswered": 0}
        rec.update(fields)
        self.db.execute("INSERT OR REPLACE INTO pipeline VALUES (?,?)", (person_id, json.dumps(rec)))
        return rec

    def get(self, person_id):
        r = self.db.execute("SELECT data FROM pipeline WHERE person_id=?", (person_id,)).fetchone()
        return json.loads(r[0]) if r else None

    def addresses(self, person_id) -> set:
        rec = self.get(person_id)
        return set(rec["addresses"]) if rec else set()

    def unanswered_outbound(self, person_id) -> int:
        rec = self.get(person_id)
        return rec.get("unanswered", 0) if rec else 0

    def all(self):
        return [json.loads(r[0]) for r in self.db.execute("SELECT data FROM pipeline ORDER BY person_id")]
