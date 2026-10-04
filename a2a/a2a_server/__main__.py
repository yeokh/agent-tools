"""CLI entry for the OpenAI-compatible A2A demo server."""

from __future__ import annotations

import argparse
import os

import uvicorn
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes import create_agent_card_routes, create_jsonrpc_routes
from a2a.server.tasks import InMemoryTaskStore
from starlette.applications import Starlette

from a2a_server.agent_executor import OpenAIAgentExecutor
from a2a_server.llm import OpenAICompatAgent
from shared.cards import build_card


def build_app(*, host: str, port: int, model: str | None) -> Starlette:
    url = f"http://{host}:{port}"
    card = build_card(
        name="OpenAI Demo Agent",
        description="Local A2A demo agent backed by an OpenAI-compatible LLM.",
        url=url,
        skill_id="chat",
        skill_name="Chat",
        skill_description="Answer questions using an OpenAI-compatible chat model.",
        tags=["a2a", "openai", "demo"],
        examples=["Say hello", "Summarize A2A in one sentence"],
    )
    agent = OpenAICompatAgent(model=model)
    handler = DefaultRequestHandler(
        agent_executor=OpenAIAgentExecutor(agent),
        task_store=InMemoryTaskStore(),
        agent_card=card,
    )
    routes = []
    routes.extend(create_agent_card_routes(card))
    routes.extend(create_jsonrpc_routes(handler, "/"))
    return Starlette(routes=routes)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="A2A demo server backed by an OpenAI-compatible LLM.",
    )
    parser.add_argument("--host", default="127.0.0.1", help="Bind address (default: 127.0.0.1)")
    parser.add_argument("--port", "-p", type=int, default=9999, help="Listen port (default: 9999)")
    parser.add_argument(
        "--model",
        default=None,
        help="Model id (default: OPENAI_MODEL or gpt-4o-mini)",
    )
    args = parser.parse_args()

    if not os.environ.get("OPENAI_API_KEY"):
        raise SystemExit(
            "OPENAI_API_KEY is not set. Export it for cloud OpenAI, or set "
            "OPENAI_API_KEY + OPENAI_BASE_URL for a compatible provider."
        )

    app = build_app(host=args.host, port=args.port, model=args.model)
    model = args.model or os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
    base = os.environ.get("OPENAI_BASE_URL") or "https://api.openai.com/v1"
    print()
    print("  A2A Demo Server (OpenAI-compatible)")
    print("  " + "─" * 46)
    print(f"  Listening : http://{args.host}:{args.port}")
    print(f"  Agent Card: http://{args.host}:{args.port}/.well-known/agent-card.json")
    print(f"  Model     : {model}")
    print(f"  Base URL  : {base}")
    print("  " + "─" * 46)
    print()
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
