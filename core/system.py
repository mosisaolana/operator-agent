"""Wire the core together. Used by tests, the sales-week runner and the API."""
from __future__ import annotations

from pathlib import Path

from services.sandbox.services import FactoryMock, MailSandbox, build_services

from .approvals import Approvals
from .clock import Clock
from .db import connect
from .executor import Executor
from .inbox import Inbox
from .killswitch import KillSwitch
from .ledger import Ledger
from .memory import MemoryStore
from .pipeline import Pipeline
from .policy import PolicyGate
from .registry import DEFAULT_ROOT, Registry
from .trace import Tracer


class System:
    def __init__(self, state_dir: str | Path, registry_root: str | Path = DEFAULT_ROOT, clock: Clock | None = None,
                 mail: MailSandbox | None = None, factory: FactoryMock | None = None, chaos: dict | None = None):
        self.state_dir = Path(state_dir); self.state_dir.mkdir(parents=True, exist_ok=True)
        self.registry_root = Path(registry_root)
        self.clock = clock or Clock()
        self.db = connect(self.state_dir / "state.db")
        self.reg = Registry.load(self.registry_root)
        self.memory, self.ledger = MemoryStore(self.db, self.clock), Ledger(self.db, self.clock)
        self.kill, self.approvals, self.pipeline = KillSwitch(self.db, self.clock), Approvals(self.db, self.clock), Pipeline(self.db)
        self.mail, self.factory = mail or MailSandbox(self.state_dir / "sandbox.db"), factory or FactoryMock(self.state_dir / "sandbox.db")
        self.tracer = Tracer(self.state_dir / "traces.jsonl", self.clock)
        self.inbox = Inbox(self.db, self.clock, self.memory, self.pipeline, self.tracer)
        self.gate = PolicyGate(self.reg, self.memory, self.kill, self.pipeline, self.approvals, self.inbox, self.clock)
        self.executor = Executor(self.reg, self.gate, self.ledger, self.approvals,
                                 build_services(self.mail, self.factory, self.memory, self.pipeline, self.clock),
                                 self.tracer, self.kill, chaos=chaos)

    def reload_registry(self):
        """Owner changed a price or rule: every component sees the new entry on the very next action."""
        self.reg = Registry.load(self.registry_root)
        self.gate.reg = self.reg
        self.executor.reg = self.reg
