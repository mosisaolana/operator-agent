"""Owner approvals queue. Each item stores the registry versions it was rendered under.

One pending item per exact request, and a rejection is final for that exact request. Without both, the same
draft can sit in the queue twice and an approval on one copy outlives a rejection on the other.
"""
import hashlib
import json

from .db import tx


def digest(action: dict) -> str:
    """Identity of what the owner is asked to decide. Bookkeeping fields do not make it a new question."""
    shown = {k: v for k, v in action.items() if k not in ("approval_id", "versions")}
    return hashlib.sha256(json.dumps(shown, sort_keys=True, default=str).encode()).hexdigest()


class Approvals:
    def __init__(self, db, clock):
        self.db, self.clock = db, clock

    def enqueue(self, action: dict, versions: dict) -> int:
        stamp, d = json.dumps(versions, sort_keys=True), digest(action)
        with tx(self.db):
            for row in self.db.execute("SELECT approval_id, versions_json FROM approvals WHERE digest=? AND state='pending'", (d,)).fetchall():
                if row["versions_json"] == stamp:
                    return row["approval_id"]
                self.void(row["approval_id"], "registry changed before a decision")
            return self.db.execute("INSERT INTO approvals (action_json, versions_json, digest, state) VALUES (?,?,?,'pending')",
                                   (json.dumps(action, default=str), stamp, d)).lastrowid

    def was_rejected(self, action: dict) -> bool:
        return self.db.execute("SELECT 1 FROM approvals WHERE digest=? AND state='rejected'", (digest(action),)).fetchone() is not None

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

    def resolve(self, approval_id: int, decision: str, note: str = "", edited_body: str | None = None) -> bool:
        """Returns False when the item was already decided or voided. The first decision stands."""
        if decision not in ("approved", "rejected"):
            raise ValueError(decision)
        return self.db.execute(
            "UPDATE approvals SET state=?, decided_at=?, note=?, edited_body=? WHERE approval_id=? AND state='pending'",
            (decision, self.clock.now(), note, edited_body, approval_id)).rowcount == 1

    def correct(self, approval_id: int, note: str) -> bool:
        """The owner's own queue shows another decision than the notice we stored. The item is open again, to be decided from the queue."""
        return self.db.execute("UPDATE approvals SET state='pending', decided_at=NULL, note=? WHERE approval_id=? AND state='rejected'", (note, approval_id)).rowcount == 1

    def void(self, approval_id: int, note: str):
        self.db.execute("UPDATE approvals SET state='voided', decided_at=?, note=? WHERE approval_id=? AND state<>'rejected'",
                        (self.clock.now(), note, approval_id))

    # ---- templates the owner trusts for sending without a per-message approval ----------------
    def trust_template(self, template_id: str, product_id: str, body: str):
        """Owner action. There is deliberately no agent tool for this."""
        self.db.execute("INSERT OR REPLACE INTO trusted_templates VALUES (?,?,?,?)", (template_id, product_id, body, self.clock.now()))

    def template_matches(self, template_id: str | None, product_id: str | None, body: str) -> bool:
        return self.db.execute("SELECT 1 FROM trusted_templates WHERE template_id=? AND product_id=? AND body=?",
                               (template_id, product_id, body)).fetchone() is not None
