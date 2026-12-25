"""Persisted kill switch. The gate reads it before every side effect, so a restart keeps it on."""
import threading



class KillSwitch:
    def __init__(self, db, clock):
        self.db, self.clock, self.reading = db, clock, threading.Lock()

    def is_on(self) -> bool:
        with self.reading:                                   # a stop, an event and the pause between events may ask at the same moment
            return bool(self.db.execute("SELECT on_flag FROM kill_switch WHERE id=1").fetchone()[0])

    def kill(self, by: str = "owner"):
        self.db.execute("UPDATE kill_switch SET on_flag=1, at=?, by=? WHERE id=1", (self.clock.now(), by))

    def resume(self, by: str = "owner"):
        self.db.execute("UPDATE kill_switch SET on_flag=0, at=?, by=? WHERE id=1", (self.clock.now(), by))
