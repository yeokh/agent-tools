"""Client for `goose serve` ACP-over-WebSocket (unauthenticated)."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Any
from urllib.parse import urlparse, urlunparse

import httpx
import websockets
from websockets.asyncio.client import ClientConnection


def to_ws_acp_url(base_url: str) -> str:
    """Convert http(s)://host:port to ws(s)://host:port/acp."""
    parsed = urlparse(base_url)
    if parsed.scheme in ("ws", "wss"):
        scheme = parsed.scheme
    elif parsed.scheme == "https":
        scheme = "wss"
    else:
        scheme = "ws"
    path = parsed.path.rstrip("/")
    if not path.endswith("/acp"):
        path = f"{path}/acp" if path else "/acp"
    return urlunparse((scheme, parsed.netloc, path, "", "", ""))


def to_http_base(base_url: str) -> str:
    parsed = urlparse(base_url)
    scheme = parsed.scheme
    if scheme in ("ws", "wss"):
        scheme = "https" if scheme == "wss" else "http"
    elif scheme not in ("http", "https"):
        scheme = "http"
    return urlunparse((scheme, parsed.netloc, "", "", "", "")).rstrip("/")


class GooseServeClient:
    """Minimal ACP client for goose serve over WebSocket (no auth)."""

    def __init__(self, base_url: str = "http://127.0.0.1:3284") -> None:
        self.base_url = base_url.rstrip("/")
        self.ws_url = to_ws_acp_url(base_url)
        self._ws: ClientConnection | None = None
        self._next_id = 1
        self._session_id: str | None = None
        self.agent_info: dict[str, Any] = {}
        self.capabilities: dict[str, Any] = {}
        self.init_result: dict[str, Any] = {}
        self.auto_allow = True

    @property
    def session_id(self) -> str | None:
        return self._session_id

    async def status(self) -> str:
        async with httpx.AsyncClient(timeout=5.0) as client:
            r = await client.get(f"{to_http_base(self.base_url)}/status")
            r.raise_for_status()
            return r.text.strip()

    async def connect(self, *, cwd: str | None = None) -> None:
        self._ws = await websockets.connect(self.ws_url, open_timeout=10, max_size=8_000_000)
        init = await self.request(
            "initialize",
            {
                "protocolVersion": 1,
                "clientCapabilities": {},
                "clientInfo": {"name": "a2a-client-goose", "version": "0.1.0"},
            },
        )
        if "error" in init:
            raise RuntimeError(f"initialize failed: {init['error']}")
        self.init_result = init.get("result", {})
        self.agent_info = self.init_result.get("agentInfo", {})
        self.capabilities = self.init_result.get("agentCapabilities", {})
        await self.notify("notifications/initialized", {})
        created = await self.request(
            "session/new",
            {"cwd": cwd or ".", "mcpServers": []},
        )
        if "error" in created:
            raise RuntimeError(f"session/new failed: {created['error']}")
        self._session_id = created["result"]["sessionId"]

    async def close(self) -> None:
        if self._ws is not None:
            await self._ws.close()
            self._ws = None

    async def request(self, method: str, params: dict | None = None) -> dict:
        ws = self._require_ws()
        req_id = self._next_id
        self._next_id += 1
        payload: dict[str, Any] = {"jsonrpc": "2.0", "id": req_id, "method": method}
        if params is not None:
            payload["params"] = params
        await ws.send(json.dumps(payload))
        while True:
            msg = await self._recv()
            if await self._maybe_auto_allow(msg):
                continue
            if msg.get("id") == req_id:
                return msg

    async def notify(self, method: str, params: dict | None = None) -> None:
        ws = self._require_ws()
        payload: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            payload["params"] = params
        await ws.send(json.dumps(payload))

    async def prompt_stream(self, text: str) -> AsyncIterator[str]:
        """Yield agent message / tool status text; completes when prompt returns."""
        if not self._session_id:
            raise RuntimeError("not connected")
        ws = self._require_ws()
        req_id = self._next_id
        self._next_id += 1
        await ws.send(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "method": "session/prompt",
                    "params": {
                        "sessionId": self._session_id,
                        "prompt": [{"type": "text", "text": text}],
                    },
                }
            )
        )
        while True:
            msg = await self._recv()
            if await self._maybe_auto_allow(msg):
                continue
            method = msg.get("method")
            if method == "session/update":
                update = msg.get("params", {}).get("update", {})
                kind = update.get("sessionUpdate", "")
                if kind == "agent_message_chunk":
                    content = update.get("content", {})
                    piece = content.get("text", "") if isinstance(content, dict) else str(content)
                    if piece:
                        yield piece
                elif kind == "tool_call":
                    title = update.get("title", "tool")
                    yield f"\n[tool] {title}\n"
                elif kind == "tool_call_update":
                    status = update.get("status", "")
                    if status in ("completed", "success", "failed"):
                        yield f"[tool {status}]\n"
            if msg.get("id") == req_id:
                if "error" in msg:
                    raise RuntimeError(msg["error"])
                break

    def _require_ws(self) -> ClientConnection:
        if self._ws is None:
            raise RuntimeError("WebSocket not connected")
        return self._ws

    async def _recv(self) -> dict:
        ws = self._require_ws()
        raw = await ws.recv()
        if isinstance(raw, bytes):
            raw = raw.decode()
        return json.loads(raw)

    async def _maybe_auto_allow(self, msg: dict) -> bool:
        if not self.auto_allow:
            return False
        method = msg.get("method")
        if method not in ("session/request_permission", "requestPermission"):
            return False
        req_id = msg.get("id")
        options = msg.get("params", {}).get("options") or []
        option_id = "allow_once"
        for opt in options:
            oid = str(opt.get("optionId", ""))
            if "allow" in oid:
                option_id = oid
                break
        else:
            if options:
                option_id = options[0].get("optionId", "allow_once")
        ws = self._require_ws()
        await ws.send(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {"outcome": {"type": "selected", "optionId": option_id}},
                }
            )
        )
        return True
