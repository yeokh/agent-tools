#!/usr/bin/env python3
"""Minimal ACP stdio agent for a2a-proxy smoke tests."""

from __future__ import annotations

import json
import sys
import uuid


def reply(msg: dict) -> None:
    sys.stdout.write(json.dumps(msg) + "\n")
    sys.stdout.flush()


def notify(method: str, params: dict) -> None:
    reply({"jsonrpc": "2.0", "method": method, "params": params})


def main() -> None:
    session_id = None
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        msg = json.loads(line)
        method = msg.get("method")
        req_id = msg.get("id")

        if method == "initialize":
            reply(
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "protocolVersion": "v1",
                        "agentCapabilities": {"promptCapabilities": {"image": False}},
                        "agentInfo": {"name": "mock-acp", "version": "0.0.1"},
                    },
                }
            )
        elif method == "initialized":
            continue
        elif method == "session/new":
            session_id = str(uuid.uuid4())
            reply({"jsonrpc": "2.0", "id": req_id, "result": {"sessionId": session_id}})
        elif method == "session/prompt":
            text = ""
            for part in msg.get("params", {}).get("prompt", []):
                if part.get("type") == "text":
                    text += part.get("text", "")
            # stream two chunks
            for chunk in ("Echo: ", text or "(empty)"):
                notify(
                    "session/update",
                    {
                        "sessionId": session_id,
                        "update": {
                            "sessionUpdate": "agent_message_chunk",
                            "content": {"type": "text", "text": chunk},
                        },
                    },
                )
            reply(
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {"stopReason": "endTurn"},
                }
            )
        elif method == "session/cancel":
            continue
        elif req_id is not None:
            reply(
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32601, "message": f"unknown method {method}"},
                }
            )


if __name__ == "__main__":
    main()
