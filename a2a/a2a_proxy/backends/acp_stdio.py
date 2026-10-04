"""Generic ACP stdio backend (Goose, Cursor, and other ACP CLIs)."""

from __future__ import annotations

import asyncio
import json
import os
import queue
import subprocess
import threading
from collections.abc import AsyncIterator
from typing import Any

from a2a_proxy.backends import BackendEvent


class AcpStdioBackend:
    """Talks JSON-RPC 2.0 over a line-delimited stdio ACP agent process."""

    def __init__(self, cmd: list[str], *, auto_allow: bool = True) -> None:
        if not cmd:
            raise ValueError("cmd must be a non-empty argv list")
        self._cmd = list(cmd)
        self._auto_allow = auto_allow
        self._proc: subprocess.Popen[str] | None = None
        self._req_id = 0
        self._lock = threading.Lock()
        self._response_queues: dict[int, queue.Queue] = {}
        self._event_q: queue.Queue = queue.Queue()
        self._session_id: str | None = None
        self._alive = False
        self._reader: threading.Thread | None = None
        self._stderr: threading.Thread | None = None

    async def start(self, cwd: str) -> None:
        await asyncio.to_thread(self._start_sync, cwd)

    def _start_sync(self, cwd: str) -> None:
        self._proc = subprocess.Popen(
            self._cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
            cwd=cwd or None,
            env=os.environ.copy(),
        )
        self._alive = True
        self._reader = threading.Thread(target=self._read_loop, daemon=True)
        self._stderr = threading.Thread(target=self._stderr_loop, daemon=True)
        self._reader.start()
        self._stderr.start()

        init = self._request_sync(
            "initialize",
            {
                "protocolVersion": "v1",
                "clientCapabilities": {},
                "clientInfo": {"name": "a2a-proxy", "version": "0.1.0"},
            },
            timeout=60.0,
        )
        if "error" in init:
            raise RuntimeError(f"ACP initialize failed: {init['error']}")

        # Some agents expect an initialized notification.
        self._write({"jsonrpc": "2.0", "method": "initialized", "params": {}})

        created = self._request_sync(
            "session/new",
            {"cwd": cwd or os.getcwd(), "mcpServers": []},
            timeout=60.0,
        )
        if "error" in created:
            raise RuntimeError(f"ACP session/new failed: {created['error']}")
        self._session_id = created.get("result", {}).get("sessionId")
        if not self._session_id:
            raise RuntimeError(f"ACP session/new missing sessionId: {created}")

    async def prompt(self, text: str) -> AsyncIterator[BackendEvent]:
        if not self._session_id:
            raise RuntimeError("backend not started")

        # Drain stale events from a previous turn.
        while True:
            try:
                self._event_q.get_nowait()
            except queue.Empty:
                break

        async def run_prompt() -> dict:
            return await asyncio.to_thread(
                self._request_sync,
                "session/prompt",
                {
                    "sessionId": self._session_id,
                    "prompt": [{"type": "text", "text": text}],
                },
                600.0,
            )

        task = asyncio.create_task(run_prompt())
        try:
            while not task.done():
                try:
                    event = await asyncio.to_thread(self._event_q.get, True, 0.05)
                except queue.Empty:
                    await asyncio.sleep(0)
                    continue
                yield event
            result = task.result()
            # Flush remaining events
            while True:
                try:
                    yield self._event_q.get_nowait()
                except queue.Empty:
                    break
            if "error" in result:
                err = result["error"]
                msg = err.get("message", str(err)) if isinstance(err, dict) else str(err)
                yield BackendEvent(kind="error", text=msg)
            else:
                stop = result.get("result", {}).get("stopReason", "endTurn")
                yield BackendEvent(kind="done", text=stop)
        except Exception as exc:  # noqa: BLE001
            if not task.done():
                task.cancel()
            yield BackendEvent(kind="error", text=str(exc))

    async def cancel(self) -> None:
        if self._session_id and self._proc and self._proc.poll() is None:
            await asyncio.to_thread(
                self._write,
                {
                    "jsonrpc": "2.0",
                    "method": "session/cancel",
                    "params": {"sessionId": self._session_id},
                },
            )

    async def close(self) -> None:
        self._alive = False
        proc = self._proc
        self._proc = None
        if not proc:
            return
        await asyncio.to_thread(self._terminate, proc)

    def _terminate(self, proc: subprocess.Popen[str]) -> None:
        try:
            proc.terminate()
            proc.wait(timeout=5)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass

    # ── stdio plumbing ──────────────────────────────────────────────────────

    def _read_loop(self) -> None:
        assert self._proc and self._proc.stdout
        for raw in self._proc.stdout:
            if not self._alive:
                break
            raw = raw.strip()
            if not raw:
                continue
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                continue
            self._dispatch(msg)

    def _stderr_loop(self) -> None:
        assert self._proc and self._proc.stderr
        for line in self._proc.stderr:
            line = line.rstrip()
            if line:
                print(f"[acp] {line}", flush=True)

    def _dispatch(self, msg: dict[str, Any]) -> None:
        msg_id = msg.get("id")
        has_method = "method" in msg

        if has_method and msg_id is None:
            self._handle_notification(msg)
        elif has_method and msg_id is not None:
            self._handle_server_request(msg)
        elif msg_id is not None:
            with self._lock:
                q = self._response_queues.get(msg_id)
            if q:
                q.put(msg)

    def _handle_notification(self, msg: dict[str, Any]) -> None:
        method = msg.get("method", "")
        if method != "session/update":
            return
        update = msg.get("params", {}).get("update", {})
        kind = update.get("sessionUpdate", "")
        if kind == "agent_message_chunk":
            content = update.get("content", {})
            text = content.get("text", "") if isinstance(content, dict) else str(content)
            if text:
                self._event_q.put(BackendEvent(kind="text", text=text))
        elif kind == "tool_call":
            title = update.get("title", "tool")
            self._event_q.put(BackendEvent(kind="tool", title=title, text=title))

    def _handle_server_request(self, msg: dict[str, Any]) -> None:
        method = msg.get("method", "")
        req_id = msg.get("id")
        if method in ("session/request_permission", "requestPermission") and self._auto_allow:
            params = msg.get("params", {})
            options = params.get("options") or []
            option_id = "allow_once"
            for opt in options:
                oid = opt.get("optionId", "")
                if "allow" in str(oid):
                    option_id = oid
                    break
            else:
                if options:
                    option_id = options[0].get("optionId", "allow_once")
            self._write(
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {"outcome": {"type": "selected", "optionId": option_id}},
                }
            )
        else:
            # Reject unknown server requests so the agent does not hang.
            self._write(
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32601, "message": f"Unsupported method: {method}"},
                }
            )

    def _request_sync(self, method: str, params: dict | None, timeout: float) -> dict:
        with self._lock:
            self._req_id += 1
            req_id = self._req_id
            q: queue.Queue = queue.Queue()
            self._response_queues[req_id] = q

        payload: dict[str, Any] = {"jsonrpc": "2.0", "method": method, "id": req_id}
        if params is not None:
            payload["params"] = params
        self._write(payload)

        try:
            return q.get(timeout=timeout)
        except queue.Empty:
            return {"error": {"code": -32000, "message": f"Timed out waiting for {method}"}}
        finally:
            with self._lock:
                self._response_queues.pop(req_id, None)

    def _write(self, msg: dict[str, Any]) -> None:
        if not self._proc or not self._proc.stdin:
            raise RuntimeError("ACP process is not running")
        self._proc.stdin.write(json.dumps(msg) + "\n")
        self._proc.stdin.flush()
