"""Injectable clock so the compressed sales week and tests control time."""
from datetime import datetime, timezone


class Clock:
    def __init__(self, fixed: str | None = None):
        self._fixed = fixed

    def now(self) -> str:
        return self._fixed or datetime.now(timezone.utc).isoformat(timespec="seconds")

    def set(self, iso: str):
        self._fixed = iso
