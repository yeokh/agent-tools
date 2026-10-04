"""CLI entry for the ACP → A2A proxy."""

from __future__ import annotations

import argparse
import asyncio
import atexit
import shlex

import uvicorn
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes import create_agent_card_routes, create_jsonrpc_routes
from a2a.server.tasks import InMemoryTaskStore
from starlette.applications import Starlette

from a2a_proxy.agent_executor import ProxyAgentExecutor
from a2a_proxy.backends.acp_stdio import AcpStdioBackend
from a2a_proxy.backends.goose import goose_cmd
from a2a_proxy.session_manager import SessionManager
from shared.cards import build_card


def _parse_cmd(raw: str) -> list[str]:
    parts = shlex.split(raw)
    if not parts:
        raise argparse.ArgumentTypeError("--cmd must be a non-empty command")
    return parts


def build_app(
    *,
    host: str,
    port: int,
    cmd: list[str],
    cwd: str | None,
    name: str,
) -> tuple[Starlette, SessionManager]:
    url = f"http://{host}:{port}"
    card = build_card(
        name=name,
        description=(
            "A2A façade over a local ACP/stdio agent. "
            f"Backend command: {' '.join(cmd)}"
        ),
        url=url,
        skill_id="local-agent",
        skill_name="Local Agent",
        skill_description="Proxy prompts to a local ACP agent process.",
        tags=["a2a", "acp", "proxy", "local"],
        examples=["List files in the current directory", "Explain this project"],
    )

    def factory() -> AcpStdioBackend:
        return AcpStdioBackend(cmd, auto_allow=True)

    sessions = SessionManager(factory, cwd=cwd)
    handler = DefaultRequestHandler(
        agent_executor=ProxyAgentExecutor(sessions),
        task_store=InMemoryTaskStore(),
        agent_card=card,
    )
    routes = []
    routes.extend(create_agent_card_routes(card))
    routes.extend(create_jsonrpc_routes(handler, "/"))
    return Starlette(routes=routes), sessions


def main() -> None:
    parser = argparse.ArgumentParser(
        description="A2A proxy that fronts local ACP/stdio agents (Goose presets or --cmd).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  uv run a2a-proxy --backend goose
  uv run a2a-proxy --backend goose --builtin developer,memory
  uv run a2a-proxy --cmd "cursor-agent acp"
  uv run a2a-proxy --cmd "goose acp --with-builtin developer" --port 9998

Hermes already speaks A2A natively — prefer calling it directly instead of this proxy.
        """,
    )
    parser.add_argument("--host", default="127.0.0.1", help="Bind address (default: 127.0.0.1)")
    parser.add_argument("--port", "-p", type=int, default=9998, help="Listen port (default: 9998)")
    parser.add_argument(
        "--backend",
        choices=["goose", "cmd"],
        default="goose",
        help="Backend preset (default: goose). Use cmd with --cmd for Cursor/other ACP CLIs.",
    )
    parser.add_argument(
        "--cmd",
        type=_parse_cmd,
        default=None,
        metavar="COMMAND",
        help='Generic ACP argv, e.g. --cmd "cursor-agent acp"',
    )
    parser.add_argument(
        "--goose",
        default="goose",
        help="Goose executable when --backend goose (default: goose)",
    )
    parser.add_argument(
        "--builtin",
        default="developer",
        help="Goose --with-builtin value (default: developer)",
    )
    parser.add_argument(
        "--cwd",
        default=None,
        help="Working directory for spawned agent processes (default: current dir)",
    )
    parser.add_argument(
        "--name",
        default="ACP A2A Proxy",
        help="Agent Card name",
    )
    args = parser.parse_args()

    if args.cmd is not None:
        cmd = args.cmd
        backend_label = "cmd"
    elif args.backend == "goose":
        cmd = goose_cmd(goose=args.goose, builtin=args.builtin)
        backend_label = "goose"
    else:
        raise SystemExit("--backend cmd requires --cmd")

    app, sessions = build_app(
        host=args.host,
        port=args.port,
        cmd=cmd,
        cwd=args.cwd,
        name=args.name,
    )

    def _cleanup() -> None:
        try:
            asyncio.run(sessions.close_all())
        except Exception:
            pass

    atexit.register(_cleanup)

    print()
    print("  A2A Proxy (ACP/stdio façade)")
    print("  " + "─" * 46)
    print(f"  Listening : http://{args.host}:{args.port}")
    print(f"  Agent Card: http://{args.host}:{args.port}/.well-known/agent-card.json")
    print(f"  Backend   : {backend_label}")
    print(f"  Command   : {' '.join(cmd)}")
    print(f"  CWD       : {args.cwd or '(process cwd)'}")
    print("  Permissions: auto-allow")
    print("  " + "─" * 46)
    print()
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
