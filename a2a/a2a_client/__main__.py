"""CLI to query an Agent Card / goose serve and send test messages."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys

import httpx
from a2a.client import A2ACardResolver, ClientConfig, create_client
from a2a.helpers import display_agent_card, get_message_text, new_text_message
from a2a.types import Role, SendMessageRequest, StreamResponse, Task

from a2a_client.goose_serve import GooseServeClient

DEFAULT_A2A_URL = "http://127.0.0.1:9999"
DEFAULT_GOOSE_URL = "http://127.0.0.1:3284"


def _part_text(part) -> str:
    try:
        if part.HasField("text"):
            return part.text or ""
    except Exception:
        text = getattr(part, "text", None)
        if isinstance(text, str):
            return text
    return ""


def _print_chunk(chunk: object) -> None:
    if isinstance(chunk, StreamResponse):
        which = chunk.WhichOneof("payload")
        if which == "artifact_update":
            for part in chunk.artifact_update.artifact.parts:
                text = _part_text(part)
                if text:
                    print(text, end="", flush=True)
            return
        if which == "status_update":
            status = chunk.status_update.status
            msg = ""
            if status.HasField("message"):
                try:
                    msg = get_message_text(status.message)
                except Exception:
                    msg = ""
            state_name = str(status.state)
            if "FAILED" in state_name or "CANCELED" in state_name or "INPUT" in state_name:
                print(f"\n  [{state_name}] {msg}".rstrip(), flush=True)
            return
        if which == "task":
            _print_task(chunk.task)
            return
        if which == "message":
            try:
                print(get_message_text(chunk.message), end="", flush=True)
            except Exception:
                print(chunk.message, flush=True)
            return
        print(f"\n  [StreamResponse] {chunk}", flush=True)
        return

    if isinstance(chunk, Task):
        _print_task(chunk)
        return

    print(f"\n  [{type(chunk).__name__}] {chunk}", flush=True)


def _print_task(task: Task) -> None:
    state = task.status.state if task.HasField("status") else "?"
    texts: list[str] = []
    for art in task.artifacts:
        for part in art.parts:
            t = _part_text(part)
            if t:
                texts.append(t)
    if texts:
        print("".join(texts), end="", flush=True)
        return
    if state in (1, 2):  # SUBMITTED / WORKING
        return
    print(f"\n  [task] id={task.id} state={state}", flush=True)


def _card_error_hint(base_url: str, exc: BaseException) -> str:
    return (
        f"Failed to fetch Agent Card from {base_url.rstrip('/')}/.well-known/agent-card.json\n"
        f"  Cause: {type(exc).__name__}: {exc}\n"
        "\n"
        "Hints:\n"
        "  • a2a-server (OpenAI demo): uv run a2a-client --url http://127.0.0.1:9999 card\n"
        "  • a2a-proxy (Goose ACP stdio façade): uv run a2a-client --url http://127.0.0.1:9998 card\n"
        "  • goose serve (ACP WebSocket, not A2A):\n"
        "      uv run a2a-client --mode goose --url http://127.0.0.1:3284 card\n"
        "      uv run a2a-client --mode goose send \"hello\"\n"
    )


# ── A2A mode ─────────────────────────────────────────────────────────────────

async def fetch_card(base_url: str):
    try:
        async with httpx.AsyncClient(timeout=10.0) as httpx_client:
            resolver = A2ACardResolver(httpx_client=httpx_client, base_url=base_url)
            return await resolver.get_agent_card()
    except Exception as exc:
        raise SystemExit(_card_error_hint(base_url, exc)) from exc


async def cmd_a2a_card(base_url: str, *, raw: bool) -> int:
    card = await fetch_card(base_url)
    if raw:
        try:
            from google.protobuf.json_format import MessageToDict

            print(json.dumps(MessageToDict(card), indent=2))
        except Exception:
            print(card)
    else:
        display_agent_card(card)
    return 0


async def cmd_a2a_send(base_url: str, text: str, *, stream: bool) -> int:
    card = await fetch_card(base_url)
    config = ClientConfig(streaming=stream)
    client = await create_client(agent=card, client_config=config)
    try:
        message = new_text_message(text, role=Role.ROLE_USER)
        request = SendMessageRequest(message=message)
        print(f"→ {text}")
        print("← ", end="", flush=True)
        async for chunk in client.send_message(request):
            _print_chunk(chunk)
        print()
    finally:
        await client.close()
    return 0


async def cmd_a2a_chat(base_url: str, *, stream: bool) -> int:
    card = await fetch_card(base_url)
    print(f"Connected to {base_url}")
    display_agent_card(card)
    print("Type a message (or /quit). Streaming:", stream)
    print()
    config = ClientConfig(streaming=stream)
    client = await create_client(agent=card, client_config=config)
    try:
        while True:
            try:
                text = input("you> ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break
            if not text:
                continue
            if text.lower() in {"/quit", "/exit", "/q"}:
                break
            message = new_text_message(text, role=Role.ROLE_USER)
            request = SendMessageRequest(message=message)
            print("agent> ", end="", flush=True)
            async for chunk in client.send_message(request):
                _print_chunk(chunk)
            print()
    finally:
        await client.close()
    return 0


# ── Goose serve mode ─────────────────────────────────────────────────────────

def _print_goose_card(client: GooseServeClient, *, raw: bool) -> None:
    info = {
        "transport": "goose-serve-acp-websocket",
        "url": client.base_url,
        "ws": client.ws_url,
        "sessionId": client.session_id,
        "agentInfo": client.agent_info,
        "agentCapabilities": client.capabilities,
        "auth": "none (--dangerously-unauthenticated)",
    }
    if raw:
        print(json.dumps({**info, "initialize": client.init_result}, indent=2, default=str))
        return
    print("=" * 52)
    print("Goose serve (ACP WebSocket)")
    print("=" * 52)
    print(f"HTTP      : {client.base_url}")
    print(f"WebSocket: {client.ws_url}")
    print(f"Status   : ok (connected)")
    print(f"Session  : {client.session_id}")
    print(f"Agent    : {client.agent_info.get('name', '?')} {client.agent_info.get('version', '')}")
    pc = client.capabilities.get("promptCapabilities", {})
    print(f"Caps     : image={pc.get('image')} audio={pc.get('audio')} loadSession={client.capabilities.get('loadSession')}")
    print("Auth     : none (unauthenticated mode)")
    print("=" * 52)


async def cmd_goose_card(base_url: str, *, raw: bool, cwd: str) -> int:
    client = GooseServeClient(base_url)
    try:
        status = await client.status()
        if status != "ok":
            print(f"Unexpected /status: {status!r}", file=sys.stderr)
        await client.connect(cwd=cwd)
        _print_goose_card(client, raw=raw)
    except Exception as exc:
        raise SystemExit(
            f"Failed to reach goose serve at {base_url}\n"
            f"  Cause: {type(exc).__name__}: {exc}\n"
            "  Start with: goose serve --dangerously-unauthenticated\n"
            f"  Then: uv run a2a-client --mode goose --url {base_url} card\n"
        ) from exc
    finally:
        await client.close()
    return 0


async def cmd_goose_send(base_url: str, text: str, *, cwd: str) -> int:
    client = GooseServeClient(base_url)
    try:
        await client.status()
        await client.connect(cwd=cwd)
        print(f"→ {text}")
        print("← ", end="", flush=True)
        async for piece in client.prompt_stream(text):
            print(piece, end="", flush=True)
        print()
    finally:
        await client.close()
    return 0


async def cmd_goose_chat(base_url: str, *, cwd: str) -> int:
    client = GooseServeClient(base_url)
    try:
        await client.status()
        await client.connect(cwd=cwd)
        _print_goose_card(client, raw=False)
        print("Type a message (or /quit). Permissions: auto-allow")
        print()
        while True:
            try:
                text = input("you> ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break
            if not text:
                continue
            if text.lower() in {"/quit", "/exit", "/q"}:
                break
            print("goose> ", end="", flush=True)
            async for piece in client.prompt_stream(text):
                print(piece, end="", flush=True)
            print()
    finally:
        await client.close()
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(
        description="A2A / goose-serve test client.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  uv run a2a-client --url http://127.0.0.1:9999 card
  uv run a2a-client --mode goose card
  uv run a2a-client --mode goose --url http://127.0.0.1:3284 send "hello"
  uv run a2a-client --mode goose chat
        """,
    )
    parser.add_argument(
        "--mode",
        choices=("a2a", "goose"),
        default="a2a",
        help="Protocol mode: a2a (default) or goose (goose serve ACP WebSocket)",
    )
    parser.add_argument(
        "--url",
        "-u",
        default=None,
        help=f"Server base URL (default: {DEFAULT_A2A_URL} for a2a, {DEFAULT_GOOSE_URL} for goose)",
    )
    parser.add_argument(
        "--cwd",
        default=None,
        help="Working directory for goose session/new (default: current directory)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_card = sub.add_parser("card", help="Fetch and display agent/server info")
    p_card.add_argument("--raw", action="store_true", help="Print JSON")

    p_send = sub.add_parser("send", help="Send one message and print the response")
    p_send.add_argument("text", nargs="?", default="Say hello in one short sentence.")
    p_send.add_argument("--stream", action="store_true", help="A2A streaming client (ignored for goose)")

    p_chat = sub.add_parser("chat", help="Interactive chat loop")
    p_chat.add_argument("--stream", action="store_true", default=True)
    p_chat.add_argument("--no-stream", action="store_false", dest="stream")

    args = parser.parse_args()
    url = args.url or (DEFAULT_GOOSE_URL if args.mode == "goose" else DEFAULT_A2A_URL)
    cwd = args.cwd or os.getcwd()

    if args.mode == "goose":
        if args.command == "card":
            code = asyncio.run(cmd_goose_card(url, raw=args.raw, cwd=cwd))
        elif args.command == "send":
            code = asyncio.run(cmd_goose_send(url, args.text, cwd=cwd))
        elif args.command == "chat":
            code = asyncio.run(cmd_goose_chat(url, cwd=cwd))
        else:
            parser.error(f"unknown command {args.command}")
            code = 2
    else:
        if args.command == "card":
            code = asyncio.run(cmd_a2a_card(url, raw=args.raw))
        elif args.command == "send":
            code = asyncio.run(cmd_a2a_send(url, args.text, stream=args.stream))
        elif args.command == "chat":
            code = asyncio.run(cmd_a2a_chat(url, stream=args.stream))
        else:
            parser.error(f"unknown command {args.command}")
            code = 2
    sys.exit(code)


if __name__ == "__main__":
    main()
