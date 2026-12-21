"""SQLite in WAL mode: one file for checkpoints, ledgers, memory, pipeline, approvals, kill switch."""
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS kill_switch (id INTEGER PRIMARY KEY CHECK (id = 1), on_flag INTEGER NOT NULL, at TEXT, by TEXT);
CREATE TABLE IF NOT EXISTS inbound_events (event_id TEXT PRIMARY KEY, content_hash TEXT, received_at TEXT);
CREATE TABLE IF NOT EXISTS outbound_ledger (
  idem_key TEXT PRIMARY KEY, tool TEXT, prospect_id TEXT, state TEXT CHECK (state IN ('intent','done','failed')),
  action_json TEXT, result_json TEXT, created_at TEXT, done_at TEXT);
CREATE TABLE IF NOT EXISTS memory (
  entry_id INTEGER PRIMARY KEY AUTOINCREMENT, scope TEXT CHECK (scope IN ('prospect','own_work','business')),
  subject TEXT, key TEXT, value TEXT, source TEXT, at TEXT, replaced_by INTEGER, forgotten INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS opt_outs (person_id TEXT PRIMARY KEY, at TEXT, source TEXT);
CREATE TRIGGER IF NOT EXISTS opt_outs_no_delete BEFORE DELETE ON opt_outs BEGIN SELECT RAISE(ABORT, 'opt-outs are permanent'); END;
CREATE TRIGGER IF NOT EXISTS opt_outs_no_update BEFORE UPDATE ON opt_outs BEGIN SELECT RAISE(ABORT, 'opt-outs are permanent'); END;
CREATE TABLE IF NOT EXISTS approvals (
  approval_id INTEGER PRIMARY KEY AUTOINCREMENT, action_json TEXT, versions_json TEXT,
  state TEXT CHECK (state IN ('pending','approved','rejected','voided')), decided_at TEXT, note TEXT, edited_body TEXT);
CREATE TABLE IF NOT EXISTS commitments (
  commitment_id INTEGER PRIMARY KEY AUTOINCREMENT, prospect_id TEXT, text TEXT, due TEXT, source TEXT, open INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS checkpoints (run_id TEXT, step INTEGER, state_json TEXT, at TEXT, PRIMARY KEY (run_id, step));
"""


def connect(path: str | Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path), isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=FULL")
    conn.executescript(SCHEMA)
    conn.execute("INSERT OR IGNORE INTO kill_switch (id, on_flag) VALUES (1, 0)")
    return conn
