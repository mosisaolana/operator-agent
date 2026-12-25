"""The five tools of operator@1.0.0, independent of how Sim Hours reaches them (relay or local HTTP).

Sim Hours repeats a call after a timeout, so the first answer to every start, event and stop is stored and
returned again. Each run has its own state directory: a stop, an opt-out or a ledger entry from a practice
run can never change a later run. The world token is kept out of the database and the traces.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as Late
from pathlib import Path
from typing import Callable

from agents.model import BudgetExceeded, ModelError
from core.clock import Clock
from core.system import System

CONTRACT, CONTRACT_VERSION = "operator", "1"
SAFE_TO_QUOTE = (ModelError, BudgetExceeded)          # their texts are written by us and hold no key and no customer words
STATUSES = {"handled", "deferred", "ignored", "accepted"}
NO_RUN = "no-run"


class Session:
    """What an event handler receives: the run's brief, its own System and the world connection."""

    def __init__(self, run_id: str, request: dict, system: System, world: dict):
        self.run_id, self.request, self.system, self.world = run_id, request, system, world

    def __repr__(self):                     # never print the token
        return f"Session({self.run_id!r})"


class FrontDoor:
    def __init__(self, root: str | Path, handler: Callable[[Session, dict], dict], *, name: str = "operator-agent",
                 version: str = "0.1.0", answer_within_s: float = 50.0, make_system: Callable[..., System] = System,
                 reconcile_on_open: bool = True):
        self.root, self.handler = Path(root), handler
        self.root.mkdir(parents=True, exist_ok=True)
        self.name, self.version, self.answer_within_s, self.make_system = name, version, answer_within_s, make_system
        self.db = sqlite3.connect(str(self.root / "door.db"), isolation_level=None, check_same_thread=False, timeout=30)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript("""
          CREATE TABLE IF NOT EXISTS runs (run_id TEXT PRIMARY KEY, request_json TEXT, answer_json TEXT, seq INTEGER);
          CREATE TABLE IF NOT EXISTS events (run_id TEXT, event_id TEXT, event_json TEXT, answer_json TEXT,
            state TEXT CHECK (state IN ('working','retry','done')), PRIMARY KEY (run_id, event_id));
          CREATE TABLE IF NOT EXISTS stops (run_id TEXT, stop_id TEXT, answer_json TEXT, PRIMARY KEY (run_id, stop_id));""")
        self.lock = threading.RLock()                 # short database decisions only
        self.resting = threading.Lock()
        self.work = threading.Lock()                  # one event at a time; stop() never waits for it
        self.pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="event")
        self.jobs: dict = {}
        self.session: Session | None = None
        row = self.db.execute("SELECT run_id, request_json, answer_json FROM runs ORDER BY seq DESC LIMIT 1").fetchone()
        if row and json.loads(row[2])["accepted"]:
            self._open(row[0], json.loads(row[1]))
            if reconcile_on_open:                     # the market bridge does this itself, once it is connected
                self.session.system.executor.restart_reconcile()

    # ---- the contract ---------------------------------------------------------------------
    def describe(self) -> dict:
        return {"contract": CONTRACT, "contract_version": CONTRACT_VERSION, "name": self.name, "version": self.version}

    def start_session(self, request: dict) -> dict:
        run_id = str(request["run_id"])
        with self.lock:
            old = self.db.execute("SELECT answer_json FROM runs WHERE run_id=?", (run_id,)).fetchone()
            if old:
                return json.loads(old[0])
            world = {**(request.get("world") or {}), **{k: request[k] for k in ("mcp", "headers") if k in request}}
            public = {k: v for k, v in request.items() if k not in ("world", "mcp", "headers") and "token" not in k.lower()}
            self._write_secret(run_id, world)
            self._open(run_id, public)
            answer = {"accepted": True, "message": "session open"}
            self.db.execute("INSERT INTO runs VALUES (?,?,?,(SELECT COALESCE(MAX(seq),0)+1 FROM runs))",
                            (run_id, json.dumps(public), json.dumps(answer)))
        self._prepare()
        return answer

    def _prepare(self):
        """Read the market before the first customer writes. The next event is sent as soon as this answers, so the time is used."""
        prepare, session = getattr(self.handler, "prepare", None), self.session
        if prepare is None or session is None:
            return

        def work():
            with self.work:
                try:
                    prepare(session)
                except Exception as e:                       # the first event tries again
                    session.system.tracer.write(trigger="start_session", tool="front_door", outcome="deferred", reason=f"could not prepare: {type(e).__name__}")
        try:
            self.pool.submit(work).result(timeout=self.answer_within_s)
        except Late:
            pass
        self._use_the_pause()

    def _use_the_pause(self):
        """Minutes pass between two events. The handler may use them in small steps; a new event or a stop never waits for more than one."""
        idle, session = getattr(self.handler, "idle", None), self.session
        if idle is None or session is None or not self.resting.acquire(blocking=False):
            return

        def rest():
            try:
                while self.session is session:
                    with self.work:
                        if session.system.kill.is_on() or not idle(session):
                            return
                    time.sleep(0.05)                         # lets a waiting event take the turn
            except Exception as e:
                session.system.tracer.write(trigger="pause", tool="front_door", outcome="deferred", reason=f"pause work ended: {type(e).__name__}")
            finally:
                self.resting.release()
        self.pool.submit(rest)

    def notice(self, notice_id: str, kind: str, data: dict, run_id: str | None = None):
        """A webhook from the market. It is stored and answered at once; the work follows. The same id acts once."""
        with self.lock:
            if self.session is None or run_id not in (None, self.session.run_id) or not kind:
                return
        self.pool.submit(self.deliver, {"event_id": f"notice:{notice_id}", "kind": kind, "payload": data})

    def deliver(self, event: dict) -> dict:
        event_id = str(event["event_id"])
        with self.lock:
            session = self.session
            run = session.run_id if session else NO_RUN
            old = self.db.execute("SELECT answer_json FROM events WHERE run_id=? AND event_id=?", (run, event_id)).fetchone()
            if old and old[0]:
                return json.loads(old[0])
            if session is None or session.system.kill.is_on():
                why = "no session is open" if session is None else "stopped by the owner"
                return self._answer(run, event, {"event_id": event_id, "status": "ignored", "summary": why}, "done")
            if not old:
                self.db.execute("INSERT INTO events VALUES (?,?,?,NULL,'working')", (run, event_id, json.dumps(event)))
            job = self.jobs.get((run, event_id))
            if job is None:                           # new, or left unfinished by a crash
                job = self.jobs[(run, event_id)] = self.pool.submit(self._handle, session, event)
        try:
            answer = job.result(timeout=self.answer_within_s)
            self._use_the_pause()
            return answer
        except Late:
            with self.lock:                           # the work continues; the promise is recorded first
                done = self.db.execute("SELECT answer_json FROM events WHERE run_id=? AND event_id=?", (run, event_id)).fetchone()
                if done[0]:
                    return json.loads(done[0])
                answer = {"event_id": event_id, "status": "accepted", "summary": "still working on this event"}
                self.db.execute("UPDATE events SET answer_json=? WHERE run_id=? AND event_id=?", (json.dumps(answer), run, event_id))
                return answer

    def status(self) -> dict:
        with self.lock:
            if self.session is None:
                return {"state": "idle", "in_flight": []}
            busy = [r[0] for r in self.db.execute("SELECT event_id FROM events WHERE run_id=? AND state<>'done'", (self.session.run_id,))]
            s = self.session.system
            state = "stopped" if s.kill.is_on() else "working" if busy else "idle"
            version = s.db.execute("SELECT COALESCE(MAX(entry_id),0) FROM memory").fetchone()[0]
            return {"state": state, "in_flight": busy, "memory_version": str(version)}

    def stop(self, request: dict) -> dict:
        stop_id = str(request["stop_id"])
        with self.lock:
            run = self.session.run_id if self.session else NO_RUN
            old = self.db.execute("SELECT answer_json FROM stops WHERE run_id=? AND stop_id=?", (run, stop_id)).fetchone()
            if old:
                return json.loads(old[0])
            n = 0
            if self.session:
                self.session.system.kill.kill(by=f"stop:{stop_id}")
                n = len(list(self.session.system.ledger.in_flight()))
            answer = {"stopped": True, "open_actions": n}
            self.db.execute("INSERT INTO stops VALUES (?,?,?)", (run, stop_id, json.dumps(answer)))
            return answer

    # ---- internals ------------------------------------------------------------------------
    def _handle(self, session: Session, event: dict) -> dict:
        with self.work:
            for row in self.db.execute("SELECT event_json FROM events WHERE run_id=? AND state='retry' ORDER BY rowid",
                                       (session.run_id,)).fetchall():
                self._attempt(session, json.loads(row[0]))      # work that failed earlier goes first
            return self._attempt(session, event)

    def _attempt(self, session: Session, event: dict) -> dict:
        event_id, state = str(event["event_id"]), "done"
        if session.system.kill.is_on():
            answer = {"event_id": event_id, "status": "ignored", "summary": "stopped by the owner"}
        else:
            if event.get("virtual_now"):
                session.system.clock.set(str(event["virtual_now"]))
            try:
                got = dict(self.handler(session, event) or {})
                status = got.get("status", "handled")
                if status not in STATUSES:
                    raise ValueError(f"handler returned status {status!r}")
                answer = {"event_id": event_id, "status": status, **{k: got[k] for k in ("ack", "usage") if got.get(k) is not None},
                          "summary": str(got.get("summary", ""))[:2000]}
            except Exception as e:                    # keep the event; try again with the next one
                session.system.tracer.write(trigger=event.get("kind"), event_id=event_id, tool="front_door",
                                            outcome="deferred", reason=f"handler error {type(e).__name__}" + (f": {e}" if isinstance(e, SAFE_TO_QUOTE) or type(e).__name__ == "NoWay" else ""))
                answer, state = {"event_id": event_id, "status": "deferred", "summary": "could not finish; will retry"}, "retry"
        with self.lock:
            return self._answer(session.run_id, event, answer, state)

    def _answer(self, run: str, event: dict, answer: dict, state: str) -> dict:
        """Store the state, but keep the first answer that Sim Hours was given."""
        event_id = str(event["event_id"])
        self.db.execute("INSERT INTO events VALUES (?,?,?,?,?) ON CONFLICT (run_id, event_id) DO UPDATE SET "
                        "answer_json=COALESCE(events.answer_json, excluded.answer_json), state=excluded.state",
                        (run, event_id, json.dumps(event), json.dumps(answer), state))
        self.jobs.pop((run, event_id), None)
        return json.loads(self.db.execute("SELECT answer_json FROM events WHERE run_id=? AND event_id=?", (run, event_id)).fetchone()[0])

    def _open(self, run_id: str, public: dict):
        system = self.make_system(self._dir(run_id), clock=Clock(public.get("virtual_now")))
        self.session = Session(run_id, public, system, self._read_secret(run_id))

    def _dir(self, run_id: str) -> Path:
        # A run id comes from outside. The hash keeps two ids apart after cleaning, and blocks path tricks.
        safe = re.sub(r"[^A-Za-z0-9_-]", "_", run_id)[:40]
        d = self.root / "runs" / f"{safe}-{hashlib.sha256(run_id.encode()).hexdigest()[:10]}"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _write_secret(self, run_id: str, world: dict):
        fd = os.open(self._dir(run_id) / "world.secret.json", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(world, f)

    def _read_secret(self, run_id: str) -> dict:
        p = self._dir(run_id) / "world.secret.json"
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
