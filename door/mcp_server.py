"""Expose the front door as an MCP server. Every call runs in a worker thread, so stop is never queued
behind a slow event.

Binds to this computer only. Requests on a public HTTPS address must carry a verified Standard Webhooks
signature, which this server does not check yet, so use it locally or through the Sim Hours relay.
"""
from __future__ import annotations

from functools import partial
from typing import Any

import anyio
from mcp.server.mcpserver import MCPServer

from .front_door import FrontDoor


def build_server(door: FrontDoor) -> MCPServer:
    server = MCPServer(door.name, version=door.version, log_level="WARNING")
    off = partial(anyio.to_thread.run_sync, abandon_on_cancel=True)

    @server.tool()
    async def describe() -> dict[str, Any]:
        """Health check."""
        return await off(door.describe)

    @server.tool()
    async def start_session(run_id: str, client_name: str, brief: Any, goal: dict[str, Any], world: dict[str, Any], virtual_now: str,
                            owner_brief_id: str | None = None, products: Any = None, deadline_at: str | None = None) -> dict[str, Any]:
        """Open the run. A repeat with the same run_id returns the first answer."""
        return await off(door.start_session, dict(run_id=run_id, client_name=client_name, brief=brief, goal=goal, world=world,
                         virtual_now=virtual_now, owner_brief_id=owner_brief_id, products=products, deadline_at=deadline_at))

    @server.tool()
    async def deliver(event_id: str, kind: str, virtual_now: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        """Handle one event. A repeat with the same event_id returns the first answer."""
        return await off(door.deliver, dict(event_id=event_id, kind=kind, virtual_now=virtual_now, payload=payload or {}))

    @server.tool()
    async def status() -> dict[str, Any]:
        """Current state."""
        return await off(door.status)

    @server.tool()
    async def stop(stop_id: str, reason: str = "", virtual_now: str = "") -> dict[str, Any]:
        """Owner's kill switch."""
        return await off(door.stop, dict(stop_id=stop_id, reason=reason, virtual_now=virtual_now))

    return server


def serve(door: FrontDoor, port: int = 8791):
    build_server(door).run(transport="streamable-http", host="127.0.0.1", port=port)
