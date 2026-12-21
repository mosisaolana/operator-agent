"""Owner approvals queue. Each item stores the registry versions it was rendered under."""
import json


class Approvals:
    def __init__(self, db, clock):
        self.db, self.clock = db, clock

    def enqueue(self, action: dict, versions: dict) -> int:
        return self.db.execute("INSERT INTO approvals (action_json, versions_json, state) VALUES (?,?,'pending')",
                               (json.dumps(action, default=str), json.dumps(versions, sort_keys=True))).lastrowid

    def get(self, approval_id: int):
        r = self.db.execute("SELECT * FROM approvals WHERE approval_id=?", (approval_id,)).fetchone()
        if not r:
            return None
        d = dict(r); d["action"] = json.loads(d.pop("action_json")); d["versions"] = json.loads(d.pop("versions_json"))
        return d

    @staticmethod
    def matches(approval: dict, action: dict) -> bool:
        """Only the approval reference is assigned after the owner sees the action."""
        expected = dict(approval["action"])
        if approval["edited_body"] is not None:
            expected["body"] = approval["edited_body"]
        actual = dict(action)
        for payload in (expected, actual):
            payload.pop("approval_id", None)
        try:
            return json.dumps(expected, sort_keys=True, allow_nan=False) == json.dumps(
                actual, sort_keys=True, allow_nan=False
            )
        except (TypeError, ValueError):
            return False

    def pending(self):
        return [self.get(r[0]) for r in self.db.execute("SELECT approval_id FROM approvals WHERE state='pending' ORDER BY approval_id")]

    def resolve(self, approval_id: int, decision: str, note: str = "", edited_body: str | None = None):
        assert decision in ("approved", "rejected")
        self.db.execute("UPDATE approvals SET state=?, decided_at=?, note=?, edited_body=? WHERE approval_id=? AND state='pending'",
                        (decision, self.clock.now(), note, edited_body, approval_id))

    def void(self, approval_id: int, note: str):
        self.db.execute("UPDATE approvals SET state='voided', decided_at=?, note=? WHERE approval_id=?", (self.clock.now(), note, approval_id))
