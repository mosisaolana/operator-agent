"""Connect out to Sim Hours through its relay, so this computer needs no public address.

The message handling follows the relay loop from the owner's Week 2 harness (scripts/relay.py there, read at
commit b2622e2), rewritten for MCP 2.x and calling the front door directly. The caller passes the relay key to
run(). The key is never printed or stored here.

An item is acknowledged only after its work is finished: if this process dies first, Sim Hours hands the item
out again and the front door returns the stored first answer.
"""
from __future__ import annotations

import json
import time
from typing import Any, Awaitable, Callable

import anyio

from .front_door import FrontDoor

DEFAULT_URL = "https://simhours.10academy.org/api/mcp/relay"
Call = Callable[[str, dict], Awaitable[Any]]


def log(msg: str):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def answer(door: FrontDoor, item: dict) -> tuple[dict | None, dict | None]:
    """(output, error) for one inbox item. Errors name the problem and never echo values."""
    tool = item.get("tool") or ("describe" if item.get("kind") == "health" else None)
    args = item.get("args") if isinstance(item.get("args"), dict) else {}
    if set(args) <= {"name", "arguments"} and isinstance(args.get("arguments"), dict):
        args = args["arguments"]
    calls = {"describe": lambda: door.describe(), "status": lambda: door.status(), "start_session": lambda: door.start_session(args),
             "deliver": lambda: door.deliver(args), "stop": lambda: door.stop(args)}
    if item.get("kind") == "webhook":                       # the owner's decisions arrive this way, not through deliver
        body = item.get("body") if isinstance(item.get("body"), dict) else {}
        door.notice(str(item.get("webhook_id") or item["message_id"]), str(body.get("type") or item.get("type") or ""), body.get("data") if isinstance(body.get("data"), dict) else {}, item.get("run_id"))
        return {}, None
    if item.get("kind") not in ("call", "health") or tool not in calls:
        return None, {"code": "unknown_tool", "message": f"kind {item.get('kind')!r}, tool {tool!r} is not part of operator@1.0.0"}
    try:
        return calls[tool](), None
    except KeyError as e:
        return None, {"code": "bad_input", "message": f"missing field {e.args[0]!r}"}
    except Exception as e:
        return None, {"code": "operator_error", "message": type(e).__name__}


def unpack(result) -> Any:
    """A tool result as data: structured content when given, otherwise the JSON in its text parts."""
    out = result.structured_content
    if out is None:
        text = "".join(getattr(c, "text", "") for c in result.content or [])
        try:
            out = json.loads(text) if text.strip() else {}
        except ValueError:
            return text
    return out["result"] if isinstance(out, dict) and set(out) == {"result"} else out


async def pump(door: FrontDoor, call: Call, *, wait_s: float = 20, parallel: int = 8, stop_after: int | None = None):
    """Poll the inbox and answer items side by side, so a stop is never held up by a slow event."""
    busy, slots, taken = set(), anyio.Semaphore(parallel), 0

    async def work(item: dict):
        mid = item["message_id"]
        try:
            async with slots if item.get("tool") != "stop" else _free():
                output, error = await anyio.to_thread.run_sync(answer, door, item)
            log(f"{item.get('tool') or item.get('kind')}: {'error ' + error['code'] if error else 'answered'}")
            await call("endpoint_inbox_ack", {"message_id": mid})
            await call("endpoint_reply", {"message_id": mid, **({"error": error} if error else {"output": output})})
        finally:
            busy.discard(mid)

    async with anyio.create_task_group() as tg:
        while stop_after is None or taken < stop_after:
            got = await call("endpoint_inbox_next", {"wait_s": min(wait_s, 25)})
            item = got.get("item", got) if isinstance(got, dict) else None
            if not isinstance(item, dict) or not item.get("message_id") or item["message_id"] in busy:
                await anyio.sleep(0.01)
                continue
            busy.add(item["message_id"]); taken += 1
            tg.start_soon(work, item)


class _free:
    async def __aenter__(self): return self
    async def __aexit__(self, *a): return False


async def run(door: FrontDoor, url: str, key: str):
    import httpx2
    from mcp.client.client import Client
    from mcp.client.streamable_http import streamable_http_client
    while True:
        try:
            async with httpx2.AsyncClient(headers={"Authorization": f"Bearer {key}"}, timeout=60) as http:
                async with Client(streamable_http_client(url, http_client=http)) as c:
                    async def call(name: str, args: dict):
                        r = await c.call_tool(name, args)
                        if r.is_error:
                            raise RuntimeError(f"relay refused {name}")
                        return unpack(r)
                    log("connected to the Sim Hours relay; waiting")
                    await pump(door, call)
        except Exception as e:
            log(f"relay connection lost ({type(e).__name__}); trying again in 3 s")
            await anyio.sleep(3)
