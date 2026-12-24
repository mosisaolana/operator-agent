"""Talks to the market Sim Hours provides. One place for the connection, the answer format, retries and the stop.

The live service wraps answers twice: {ok, data, error, grade} around {status, response}. Missing that cost the owner's
Week 2 harness its first graded run (its CLAIMS.md, G15), so unwrap() is tested on every shape seen there.
"""
from __future__ import annotations

import json
import re
import time
from typing import Any, Callable

TRANSIENT = {"unavailable", "timeout", "internal", "service_unavailable", "temporarily_unavailable", "conflict_retry", "busy", "internal_error"}
LATER = ("rate_limit", "quota", "too_many", "quiet_hours", "cooldown")      # not done, and allowed again when market time has passed


class WorldError(Exception):
    def __init__(self, code: str, message: str = ""):
        super().__init__(f"{code}: {message}"[:300])
        self.code = code


class Stopped(Exception):
    """The owner's stop is on. Nothing may be written to the market."""


def unwrap(obj: Any) -> Any:
    for _ in range(4):
        if isinstance(obj, dict) and "ok" in obj and ("data" in obj or "error" in obj):
            if obj["ok"] is False:
                e = obj.get("error") or {}
                raise WorldError(str(e.get("code", "error")) if isinstance(e, dict) else "error", str(e.get("message", "")) if isinstance(e, dict) else str(e))
            obj = obj.get("data")
        elif isinstance(obj, dict) and obj.get("error") and (isinstance(obj.get("status"), int) or set(obj) == {"error"}):
            e = obj["error"]                          # a tool fault: {"error": "service_unavailable", "status": 503}. The work may still have been done.
            raise WorldError(str(e.get("code", "error")) if isinstance(e, dict) else str(e), str(e.get("message", "")) if isinstance(e, dict) else "")
        elif isinstance(obj, dict) and "response" in obj and "status" in obj:
            if str(obj["status"]).lower() not in ("ok", "success", "replayed", "accepted"):
                raise WorldError(str(obj["status"]), json.dumps(obj["response"], default=str)[:200])
            obj = obj["response"]
        elif isinstance(obj, dict) and set(obj) == {"result"}:
            obj = obj["result"]
        else:
            break
    return obj


class World:
    """`transport` has list_tools() -> [{name, description, input_schema}] and call(name, args) -> raw answer."""

    def __init__(self, transport, stopped: Callable[[], bool], *, tries: int = 4, pause_s: float = 1.0):
        self.transport, self.stopped, self.tries, self.pause_s = transport, stopped, tries, pause_s
        self._tools: list[dict] | None = None

    def tools(self) -> list[dict]:
        if self._tools is None:
            self._tools = self._again(self.transport.list_tools)
        return self._tools

    def read(self, tool: str, args: dict) -> Any:
        return self._again(lambda: unwrap(self.transport.call(tool, args)))

    def write(self, tool: str, args: dict, repeat_safe: bool) -> Any:
        """Retried only when the tool takes a key that makes a repeat harmless."""
        def once():
            if self.stopped():
                raise Stopped()
            return unwrap(self.transport.call(tool, args))
        return self._again(once) if repeat_safe else once()

    def _again(self, do):
        for n in range(self.tries):
            try:
                return do()
            except WorldError as e:
                if e.code.lower() not in TRANSIENT and not e.code.startswith("5") or n == self.tries - 1:
                    raise
            except (ConnectionError, TimeoutError):
                if n == self.tries - 1:
                    raise
            time.sleep(self.pause_s * 2 ** n)


class NoWay(Exception):
    """The session did not say where the market is or how to enter it."""


def address(world: dict) -> tuple[str, str]:
    """(url, token) from a start_session request. The contract names mcp_url and operator_token, but the contract check of
    24 December sent no token field at all, and the platform's general start envelope nests them under `mcp` with headers.
    So the names are matched by meaning. What is missing is reported by field name, never by value."""
    levels = [world, *(v for v in world.values() if isinstance(v, dict))]
    levels += [v for x in levels[1:] for v in x.values() if isinstance(v, dict)]
    url = next((x[k] for x in levels for k in ("mcp_url", "url", "endpoint", "mcp_endpoint", "door_url") if isinstance(x.get(k), str) and x[k]), None)
    token = next((x["operator_token"] for x in levels if x.get("operator_token")), None)
    if token is None:
        named = sorted({v for x in levels for k, v in x.items() if isinstance(v, str) and v and re.search(r"(^|_)token$|^bearer$", k, re.I)})
        bearer = next((v[7:] for x in levels for k, v in x.items() if k.lower() == "authorization" and isinstance(v, str) and v.lower().startswith("bearer ")), None)
        token = bearer or (named[0] if len(named) == 1 else None)
    if not url or not token:
        raise NoWay(f"no {'address' if not url else 'single token'} for the market in the fields {sorted({k for x in levels for k in x})}")
    return url, token


class McpTransport:
    """A new connection per call: slower than keeping one open, but a dropped connection cannot stay dropped."""

    def __init__(self, url: str, token: str, timeout_s: float = 30):
        self.url, self._token, self.timeout_s = url, token, timeout_s

    def _run(self, use):
        import anyio
        import httpx2
        from mcp.client.client import Client
        from mcp.client.streamable_http import streamable_http_client

        async def main():
            with anyio.fail_after(self.timeout_s):
                async with httpx2.AsyncClient(headers={"Authorization": f"Bearer {self._token}"}, timeout=self.timeout_s) as http:
                    async with Client(streamable_http_client(self.url, http_client=http)) as c:
                        return await use(c)
        try:
            return anyio.run(main)
        except (WorldError, TimeoutError):
            raise
        except BaseException as e:
            while getattr(e, "exceptions", None):       # an exception group; Python 3.10 has no name for it
                e = e.exceptions[0]
            if isinstance(e, (WorldError, KeyboardInterrupt)):
                raise e
            raise ConnectionError(type(e).__name__) from None      # no message: it could quote the token

    def list_tools(self) -> list[dict]:
        async def use(c):
            return [{"name": t.name, "description": t.description or "", "input_schema": t.input_schema or {}} for t in (await c.list_tools()).tools]
        return self._run(use)

    def call(self, name: str, args: dict) -> Any:
        async def use(c):
            r = await c.call_tool(name, args)
            out = r.structured_content
            if out is None:
                text = "".join(getattr(x, "text", "") for x in r.content or [])
                try:
                    out = json.loads(text)
                except ValueError:
                    out = text
            if r.is_error and not (isinstance(out, dict) and out.get("ok") is False):
                raise WorldError("tool_error", str(out)[:200])
            return out
        return self._run(use)
