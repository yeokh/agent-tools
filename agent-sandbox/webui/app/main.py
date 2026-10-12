"""agentctl web UI: the agentctl.sh commands over HTTP/WebSocket, plus a browser terminal.

  GET    /api/sandboxes                      list           (agentctl list)
  POST   /api/sandboxes {agent,name?,mode}   mode=persistent|warm   (new | claim)
  POST   /api/sandboxes/{n}/pause|resume
  DELETE /api/sandboxes/{n}
  WS     /api/sandboxes/{n}/pty?mode=shell|agent   exec PTY      (shell | agent)
  POST   /api/sandboxes/{n}/run  multipart file    headless run   (run, goose only)
  *      /api/sandboxes/{n}/web/...                ttyd reverse proxy (web)

No authentication: anyone who can reach this service gets shells in the sandboxes.
Keep it on a ClusterIP service and use `oc port-forward`, or put an auth proxy in front.
"""
from __future__ import annotations

import asyncio
import json
import re
import threading
from pathlib import Path
from typing import Any

import httpx
import websockets
from fastapi import FastAPI, File, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from kubernetes.stream import stream

from . import k8s

app = FastAPI(title="agentctl web")
STATIC = Path(__file__).parent / "static"


@app.exception_handler(k8s.UserError)
async def _user_error(_: Request, e: k8s.UserError) -> JSONResponse:
    return JSONResponse({"detail": str(e)}, status_code=e.status)


@app.get("/healthz")
def healthz() -> PlainTextResponse:
    return PlainTextResponse("ok")


# --- lifecycle ------------------------------------------------------------------------

@app.get("/api/sandboxes")
async def list_sandboxes() -> dict[str, Any]:
    return {"namespace": k8s.NS, "items": await asyncio.to_thread(k8s.list_all)}


@app.post("/api/sandboxes")
async def create(payload: dict[str, Any]) -> dict[str, Any]:
    agent, name = payload.get("agent", ""), payload.get("name") or None
    if payload.get("mode", "persistent") == "warm":
        n, sb = await asyncio.to_thread(k8s.claim, agent, name)
        return {"name": n, "sandbox": sb, "kind": "claim"}
    n = await asyncio.to_thread(k8s.new, agent, name)
    return {"name": n, "sandbox": n, "kind": "sandbox"}


@app.post("/api/sandboxes/{name}/pause")
async def pause(name: str) -> dict[str, str]:
    await asyncio.to_thread(k8s.set_mode, name, "Suspended")
    return {"name": name, "mode": "Suspended"}


@app.post("/api/sandboxes/{name}/resume")
async def resume(name: str) -> dict[str, str]:
    await asyncio.to_thread(k8s.set_mode, name, "Running")
    return {"name": name, "mode": "Running"}


@app.delete("/api/sandboxes/{name}")
async def remove(name: str) -> dict[str, str]:
    await asyncio.to_thread(k8s.delete, name)
    return {"deleted": name}


# --- terminal (shell / agent) over pod exec -------------------------------------------

@app.websocket("/api/sandboxes/{name}/pty")
async def pty(ws: WebSocket, name: str, mode: str = "shell") -> None:
    await ws.accept()
    try:
        pod = await asyncio.to_thread(k8s.resolve, name)
        cmd = ["bash"]
        if mode == "agent":
            cmd = k8s.AGENT_CMD[await asyncio.to_thread(k8s.agent_of_pod, pod)]
        resp = await asyncio.to_thread(
            lambda: stream(k8s.core.connect_get_namespaced_pod_exec, pod, k8s.NS, command=cmd,
                           stdin=True, stdout=True, stderr=True, tty=True, _preload_content=False))
    except Exception as e:  # noqa: BLE001 - show any failure in the terminal
        await ws.send_text(f"\r\n[agentctl] {e}\r\n")
        await ws.close(code=1011)
        return

    loop, q, lock, stop = asyncio.get_running_loop(), asyncio.Queue(), threading.Lock(), threading.Event()

    def reader() -> None:
        try:
            while not stop.is_set() and resp.is_open():
                with lock:
                    resp.update(timeout=0.2)
                    out = resp.read_stdout() if resp.peek_stdout() else ""
                    err = resp.read_stderr() if resp.peek_stderr() else ""
                if out or err:
                    loop.call_soon_threadsafe(q.put_nowait, out + err)
        finally:
            loop.call_soon_threadsafe(q.put_nowait, None)

    threading.Thread(target=reader, daemon=True).start()

    async def to_browser() -> None:
        while (data := await q.get()) is not None:
            await ws.send_text(data)

    async def from_browser() -> None:
        try:
            while True:
                m = json.loads(await ws.receive_text())
                with lock:
                    if m.get("type") == "input":
                        resp.write_stdin(m["data"])
                    elif m.get("type") == "resize":
                        resp.write_channel(4, json.dumps({"Width": int(m["cols"]), "Height": int(m["rows"])}))
        except (WebSocketDisconnect, RuntimeError):
            pass

    tasks = [asyncio.create_task(to_browser()), asyncio.create_task(from_browser())]
    await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    stop.set()
    for t in tasks:
        t.cancel()
    await asyncio.to_thread(resp.close)
    try:
        await ws.close()
    except RuntimeError:
        pass


# --- headless run (goose only) --------------------------------------------------------

@app.post("/api/sandboxes/{name}/run")
async def run(name: str, file: UploadFile = File(...)) -> StreamingResponse:
    pod = await asyncio.to_thread(k8s.resolve, name)
    if await asyncio.to_thread(k8s.agent_of_pod, pod) != "goose":
        raise k8s.UserError("headless run is goose only")
    fname = re.sub(r"[^A-Za-z0-9._-]", "_", Path(file.filename or "instruction.md").name) or "instruction.md"
    data = await file.read()
    path = f"/workspace/{fname}"

    def gen():
        w = stream(k8s.core.connect_get_namespaced_pod_exec, pod, k8s.NS, command=["sh", "-c", f"cat > '{path}'"],
                   stdin=True, stdout=True, stderr=True, tty=False, _preload_content=False)
        w.write_stdin(data.decode("utf-8", errors="replace"))
        w.update(timeout=1)
        w.close()
        r = stream(k8s.core.connect_get_namespaced_pod_exec, pod, k8s.NS, command=["goose", "run", "-i", path, "-s"],
                   stdin=False, stdout=True, stderr=True, tty=False, _preload_content=False)
        try:
            while r.is_open():
                r.update(timeout=1)
                for chunk in (r.read_stdout() if r.peek_stdout() else "", r.read_stderr() if r.peek_stderr() else ""):
                    if chunk:
                        yield chunk
        finally:
            r.close()

    return StreamingResponse(gen(), media_type="text/plain; charset=utf-8")


# --- ttyd web terminal (reverse proxy to the pod's service on 7681) -------------------

def _ttyd(name: str) -> str:
    return f"{k8s.resolve(name)}.{k8s.NS}.svc:{k8s.TTYD_PORT}"


@app.api_route("/api/sandboxes/{name}/web/{path:path}", methods=["GET", "POST"])
async def web_http(name: str, path: str, request: Request) -> Response:
    host = await asyncio.to_thread(_ttyd, name)
    async with httpx.AsyncClient(timeout=15) as c:
        try:
            r = await c.request(request.method, f"http://{host}/{path}", params=request.query_params,
                                content=await request.body())
        except httpx.HTTPError as e:
            return PlainTextResponse(f"sandbox unreachable: {e}", status_code=502)
    return Response(r.content, r.status_code, media_type=r.headers.get("content-type"))


@app.websocket("/api/sandboxes/{name}/web/{path:path}")
async def web_ws(ws: WebSocket, name: str, path: str) -> None:
    host = await asyncio.to_thread(_ttyd, name)
    offered = [p.strip() for p in ws.headers.get("sec-websocket-protocol", "").split(",") if p.strip()]
    try:
        async with websockets.connect(f"ws://{host}/{path}", subprotocols=offered or None, max_size=None) as up:
            await ws.accept(subprotocol=up.subprotocol)

            async def c2u() -> None:
                try:
                    while True:
                        m = await ws.receive()
                        if m["type"] == "websocket.disconnect":
                            return
                        await up.send(m["bytes"] if m.get("bytes") is not None else m["text"])
                except (WebSocketDisconnect, RuntimeError):
                    pass

            async def u2c() -> None:
                async for m in up:
                    await (ws.send_bytes(m) if isinstance(m, bytes) else ws.send_text(m))

            done, pending = await asyncio.wait([asyncio.create_task(c2u()), asyncio.create_task(u2c())],
                                               return_when=asyncio.FIRST_COMPLETED)
            for t in pending:
                t.cancel()
    except Exception:  # noqa: BLE001
        try:
            await ws.close(code=1011)
        except RuntimeError:
            pass


@app.get("/", response_class=HTMLResponse)
def index() -> HTMLResponse:
    return HTMLResponse((STATIC / "index.html").read_text())


app.mount("/static", StaticFiles(directory=str(STATIC)), name="static")
