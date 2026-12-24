"""The only way an agent reaches a model. Spending is reserved before a call and settled after it.

The cap is checked and the worst-case price is written in one transaction, so parallel agents cannot
overspend together. A call whose answer is lost keeps its reservation: unknown spending counts as spent.
"""
from __future__ import annotations

import json
import os
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import httpx

URL = "https://openrouter.ai/api/v1/chat/completions"


class BudgetExceeded(Exception):
    """No money left. The caller hands the work to the owner; it does not send a guess."""


class ModelError(Exception):
    """The model gave no usable answer."""


class Unreadable(ModelError):
    """An answer came, but it was cut off or was not a JSON object. Worth one more try."""


# The model thinks before it writes, and the thinking counts. A brief needs far more room than a letter: at 3000 tokens
# one in five readings of a short brief was cut off (rehearsal 4, 24 December).
ROOM = {"owner_reader": 12000}


@dataclass(frozen=True)
class Price:
    """The most we agree to pay, in USD per million tokens."""
    input: float
    output: float

    def of(self, tokens_in: int, tokens_out: int) -> float:
        return (tokens_in * self.input + tokens_out * self.output) / 1e6


class Budget:
    def __init__(self, path: str | Path, cap_usd: float):
        if not cap_usd > 0:
            raise ValueError("the budget cap must be above zero")
        self.cap = cap_usd
        self.db = sqlite3.connect(str(path), isolation_level=None, check_same_thread=False, timeout=30)
        self.db.execute("CREATE TABLE IF NOT EXISTS spend (id INTEGER PRIMARY KEY, agent TEXT, model TEXT, at REAL, usd REAL, "
                        "tokens_in INTEGER, tokens_out INTEGER, state TEXT CHECK (state IN ('reserved','settled')))")

    def spent(self) -> float:
        return self.db.execute("SELECT COALESCE(SUM(usd),0) FROM spend").fetchone()[0]

    def reserve(self, agent: str, model: str, usd: float) -> int:
        cur = self.db.execute("INSERT INTO spend (agent, model, at, usd, state) SELECT ?,?,?,?,'reserved' "
                              "WHERE (SELECT COALESCE(SUM(usd),0) FROM spend) + ? <= ?",
                              (agent, model, time.time(), usd, usd, self.cap))
        if cur.rowcount != 1:
            raise BudgetExceeded(f"spent or reserved ${self.spent():.4f} of ${self.cap:.2f}")
        return cur.lastrowid

    def settle(self, rid: int, usd: float, tokens_in: int, tokens_out: int):
        self.db.execute("UPDATE spend SET usd=?, tokens_in=?, tokens_out=?, state='settled' WHERE id=?", (usd, tokens_in, tokens_out, rid))

    def by_agent(self) -> dict[str, float]:
        return dict(self.db.execute("SELECT agent, SUM(usd) FROM spend GROUP BY agent"))


class OpenRouter:
    def __init__(self, model: str, price: Price, budget: Budget, *, max_output: int = 3000, timeout_s: float = 25, pause_s: float = 1.0, patience_s: float = 180,
                 key_env: str = "OPENROUTER_API_KEY", client: httpx.Client | None = None):
        self.model, self.price, self.budget, self.max_output = model, price, budget, max_output
        self.pause_s, self.timeout_s, self.patience_s = pause_s, timeout_s, patience_s
        self.key_env, self.http = key_env, client or httpx.Client(timeout=timeout_s)

    def ask(self, agent: str, system: str, user: str) -> tuple[dict, dict]:
        """Return (the model's JSON object, usage for the trace). An unreadable answer gets one more try with twice the room."""
        room = max(self.max_output, ROOM.get(agent, 0))
        try:
            return self._ask(agent, system, user, room)
        except Unreadable:
            return self._ask(agent, system, user, room * 2, {"reasoning": {"effort": "low"}})

    def _ask(self, agent: str, system: str, user: str, room: int, more: dict | None = None) -> tuple[dict, dict]:
        key = (os.environ.get(self.key_env) or "").strip()        # a pasted key often brings a space or a line break
        if not key:
            raise ModelError(f"set {self.key_env} first")
        # One token is at least one byte, so the byte count can only overestimate the input.
        ceiling = self.price.of(len((system + user).encode()) + 200, room)
        rid, started = self.budget.reserve(agent, self.model, ceiling), time.monotonic()
        body = {"model": self.model, "max_tokens": room, **(more or {}), "temperature": 0, "response_format": {"type": "json_object"},
                "provider": {"max_price": {"prompt": self.price.input, "completion": self.price.output}},
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        waited, pause, slow = 0.0, self.pause_s, 2
        while True:
            try:
                r = self.http.post(URL, json=body, headers={"Authorization": f"Bearer {key}"},
                                   timeout=max(self.timeout_s, room / 100))     # about 270 tokens a second were measured
            except httpx.HTTPError as e:
                if isinstance(e, (httpx.ConnectError, httpx.ConnectTimeout)) and waited < self.patience_s:
                    if waited == 0:
                        print("the connection to the model is down; waiting for it", flush=True)
                    time.sleep(pause); waited += max(pause, 1); pause = min(pause * 2, 20)      # an outage of a minute is normal, a lost customer is not
                    continue
                if isinstance(e, (httpx.ConnectError, httpx.ConnectTimeout, httpx.LocalProtocolError)):
                    self.budget.settle(rid, 0.0, 0, 0)               # nothing ever left this computer
                if isinstance(e, (httpx.RemoteProtocolError, httpx.ReadError)):
                    raise Unreadable(type(e).__name__) from None  # broken off half-way: the cost is unknown and counts as spent, one more try
                raise ModelError(type(e).__name__) from None      # otherwise the cost is unknown and the reservation stays
            if r.status_code != 429 or not slow:
                break
            slow -= 1; time.sleep(self.pause_s * 2)
        if r.status_code != 200:
            if r.status_code in (400, 401, 402, 403, 404, 429):   # refused before any work was done
                self.budget.settle(rid, 0.0, 0, 0)
            raise ModelError(f"HTTP {r.status_code}")
        try:
            data = r.json(); u = data.get("usage") or {}
            tin, tout = int(u.get("prompt_tokens") or 0), int(u.get("completion_tokens") or 0)
            usd = float(u["cost"]) if u.get("cost") is not None else self.price.of(tin, tout) if tin else ceiling
            self.budget.settle(rid, usd, tin, tout)
            out = _json(data["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError, ValueError, AttributeError):
            cut = "tout" in locals() and tout >= room
            raise Unreadable("the answer was cut off: it needed more room" if cut else "the answer was not a JSON object") from None
        if not isinstance(out, dict):
            raise Unreadable("the answer was not a JSON object")
        return out, {"name": data.get("model", self.model), "tokens_in": tin, "tokens_out": tout, "usd": usd,
                     "ms": round((time.monotonic() - started) * 1000)}


def _json(text: str) -> dict:
    """Some models wrap the object in a code fence or a sentence. Take the outermost object and nothing else."""
    try:
        return json.loads(text)
    except ValueError:
        return json.loads(text[text.index("{"):text.rindex("}") + 1])


def check_ready(model) -> str:
    """One tiny question before a run, so a bad key or a missing connection costs no time. The key is never shown."""
    patience, model.patience_s = getattr(model, "patience_s", 0), 0       # somebody is watching: say at once that there is no connection
    try:
        _, u = model.ask("preflight", 'Answer with the JSON object {"ready": true}.', "Ready?")
    except (ModelError, BudgetExceeded) as e:
        why = {"HTTP 401": "OpenRouter does not accept this key", "HTTP 402": "OpenRouter says there is no credit left", "ConnectError": "this computer cannot reach OpenRouter; check the internet",
               "ConnectTimeout": "OpenRouter did not answer; check the internet", "LocalProtocolError": "the key contains a character that a key cannot have; copy it again"}.get(str(e), "")
        raise SystemExit(f"The model is not usable yet: {e}. {why}".strip()) from None
    finally:
        model.patience_s = patience
    return f"model answered in {u['ms']} ms for ${u['usd']:.6f}"


class ScriptedModel:
    """A stand-in for tests. Its results are never reported as model performance."""

    def __init__(self, answer: Callable[[str, str, str], dict]):
        self.answer = answer

    def ask(self, agent: str, system: str, user: str) -> tuple[dict, dict]:
        return self.answer(agent, system, user), {"name": "scripted", "tokens_in": 0, "tokens_out": 0, "usd": 0.0, "ms": 0}
