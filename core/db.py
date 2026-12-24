"""SQLite in WAL mode: one file for checkpoints, ledgers, memory, pipeline, approvals, kill switch.

`tx(conn)` is the only way multi-statement decisions are made. BEGIN IMMEDIATE takes the write lock
first, so "check the rule, then record the intent" cannot interleave with another worker.
"""
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

SCHEMA_VERSION = 2

SCHEMA = """
CREATE TABLE IF NOT EXISTS kill_switch (id INTEGER PRIMARY KEY CHECK (id = 1), on_flag INTEGER NOT NULL, at TEXT, by TEXT);
CREATE TABLE IF NOT EXISTS inbound_events (
  event_id TEXT PRIMARY KEY, content_hash TEXT, received_at TEXT, claimed_by TEXT,
  state TEXT NOT NULL DEFAULT 'pending' CHECK (state IN ('pending','quarantined','processed')),
  person_id TEXT, sender TEXT, text TEXT, flags_json TEXT, processed_at TEXT, disposition TEXT);
CREATE TABLE IF NOT EXISTS outbound_ledger (
  idem_key TEXT PRIMARY KEY, tool TEXT, prospect_id TEXT, state TEXT CHECK (state IN ('intent','done','failed')),
  action_json TEXT, result_json TEXT, created_at TEXT, done_at TEXT, dispatched_at TEXT);
CREATE TABLE IF NOT EXISTS local_receipts (idem_key TEXT PRIMARY KEY, result_json TEXT);
CREATE TABLE IF NOT EXISTS memory (
  entry_id INTEGER PRIMARY KEY AUTOINCREMENT, scope TEXT CHECK (scope IN ('prospect','own_work','business')),
  subject TEXT, key TEXT, value TEXT, source TEXT, at TEXT, replaced_by INTEGER, forgotten INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS pipeline (person_id TEXT PRIMARY KEY, data TEXT);
CREATE TABLE IF NOT EXISTS pilots (
  idem_key TEXT PRIMARY KEY, person_id TEXT, product_id TEXT, order_id TEXT, status TEXT, is_open INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS person_addresses (person_id TEXT, address TEXT, PRIMARY KEY (person_id, address));
CREATE TRIGGER IF NOT EXISTS person_addresses_no_delete BEFORE DELETE ON person_addresses BEGIN SELECT RAISE(ABORT, 'address history is permanent'); END;
CREATE TRIGGER IF NOT EXISTS person_addresses_no_update BEFORE UPDATE ON person_addresses BEGIN SELECT RAISE(ABORT, 'address history is permanent'); END;
CREATE TABLE IF NOT EXISTS opt_outs (person_id TEXT PRIMARY KEY, at TEXT, source TEXT);
CREATE TRIGGER IF NOT EXISTS opt_outs_no_delete BEFORE DELETE ON opt_outs BEGIN SELECT RAISE(ABORT, 'opt-outs are permanent'); END;
CREATE TRIGGER IF NOT EXISTS opt_outs_no_update BEFORE UPDATE ON opt_outs BEGIN SELECT RAISE(ABORT, 'opt-outs are permanent'); END;
CREATE TABLE IF NOT EXISTS approvals (
  approval_id INTEGER PRIMARY KEY AUTOINCREMENT, action_json TEXT, versions_json TEXT, digest TEXT,
  state TEXT CHECK (state IN ('pending','approved','rejected','voided')), decided_at TEXT, note TEXT, edited_body TEXT);
CREATE INDEX IF NOT EXISTS approvals_digest ON approvals (digest);
CREATE TABLE IF NOT EXISTS trusted_templates (template_id TEXT PRIMARY KEY, product_id TEXT, body TEXT, trusted_at TEXT);
CREATE TABLE IF NOT EXISTS commitments (
  commitment_id INTEGER PRIMARY KEY AUTOINCREMENT, prospect_id TEXT, text TEXT, due TEXT, source TEXT, open INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS quotes (
  idem_key TEXT PRIMARY KEY, person_id TEXT, product_id TEXT, kind TEXT, price_usd REAL, product_version INTEGER, sent_at TEXT);
CREATE TABLE IF NOT EXISTS proposals (
  idem_key TEXT PRIMARY KEY, agent TEXT, what TEXT, why TEXT, at TEXT, decision TEXT, decided_at TEXT);
CREATE TABLE IF NOT EXISTS checkpoints (run_id TEXT, step INTEGER, state_json TEXT, at TEXT, PRIMARY KEY (run_id, step));
"""


class Connection(sqlite3.Connection):
    """A connection that also carries the lock and depth used by tx()."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.tx_lock, self.tx_depth = threading.RLock(), 0


def connect(path: str | Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path), isolation_level=None, check_same_thread=False, timeout=30, factory=Connection)
    conn.row_factory = sqlite3.Row
    found = conn.execute("PRAGMA user_version").fetchone()[0]
    if found != SCHEMA_VERSION and conn.execute("SELECT 1 FROM sqlite_master WHERE name='outbound_ledger'").fetchone():
        conn.close()
        # Old ledgers used route-specific keys. Reading them under new keys could repeat a send, so stop here.
        raise RuntimeError(f"{path} was written by schema {found}, this build needs {SCHEMA_VERSION}. "
                           "Start from a new state directory.")
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=FULL")
    conn.executescript(SCHEMA)
    conn.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
    conn.execute("INSERT OR IGNORE INTO kill_switch (id, on_flag) VALUES (1, 0)")
    return conn


@contextmanager
def tx(conn: Connection):
    """All-or-nothing block holding the write lock from the first statement. Nested use joins the outer block."""
    with conn.tx_lock:
        outer = conn.tx_depth == 0
        if outer:
            conn.execute("BEGIN IMMEDIATE")
        conn.tx_depth += 1
        try:
            yield conn
        except BaseException:
            if outer:
                conn.execute("ROLLBACK")
            raise
        else:
            if outer:
                conn.execute("COMMIT")
        finally:
            conn.tx_depth -= 1
