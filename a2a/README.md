# Local A2A tools

Localhost A2A demo stack built on the official [`a2a-sdk`](https://github.com/a2aproject/a2a-python).

| Program | Port | Role |
|---|---|---|
| `a2a-server` | 9999 | Native A2A demo agent backed by an OpenAI-compatible LLM |
| `a2a-proxy` | 9998 | A2A façade over local ACP/stdio agents (Goose presets or `--cmd`) |
| `a2a-client` | — | Fetch Agent Card and send test / chat messages |

Hermes already speaks A2A natively — call it directly (typically `http://127.0.0.1:9900`) instead of routing it through the proxy.

## Requirements

- [uv](https://docs.astral.sh/uv/)
- Python 3.11+ (uv will provision it)
- `OPENAI_API_KEY` for `a2a-server` (cloud OpenAI by default; set `OPENAI_BASE_URL` for compatible providers)

## Setup

```bash
cd /root/a2a
uv sync
```

This creates `.venv` and installs the project (including the `a2a-server`, `a2a-proxy`, and `a2a-client` scripts). Prefer `uv run …` below so you do not need to activate the venv.

## a2a-server

```bash
export OPENAI_API_KEY=sk-...
# optional:
# export OPENAI_MODEL=gpt-4o-mini
# export OPENAI_BASE_URL=https://api.openai.com/v1

uv run a2a-server
# uv run a2a-server --port 9999
```

Agent Card: `http://127.0.0.1:9999/.well-known/agent-card.json`

## Using Goose with a2a-client

Goose is **not** an A2A server. Pick one path; always start the Goose-side process **before** the client.

| Path | Start first | Then run client | Protocol |
|---|---|---|---|
| **Direct** | `goose serve --dangerously-unauthenticated` (`:3284`) | `uv run a2a-client --mode goose …` | ACP WebSocket |
| **Via proxy** | `uv run a2a-proxy --backend goose` (`:9998`; spawns `goose acp`) | `uv run a2a-client --url http://127.0.0.1:9998 …` | A2A → ACP stdio |

### Path 1 — Direct: start `goose serve`, then a2a-client

```bash
# Terminal 1 — must be running first
goose serve --dangerously-unauthenticated
# default: http://127.0.0.1:3284  (ACP over HTTP/WebSocket, not A2A)

# Terminal 2
uv run a2a-client --mode goose card
uv run a2a-client --mode goose send "List files in cwd"
uv run a2a-client --mode goose chat
# optional: --url http://127.0.0.1:3284  (this is the default in --mode goose)
```

### Path 2 — Proxy: start a2a-proxy (spawns `goose acp`), then a2a-client

`a2a-proxy` starts `goose acp` as a stdio subprocess per A2A context. You do not run `goose acp` yourself unless you pass a custom `--cmd`.

```bash
# Terminal 1 — must be running first (launches goose acp for you)
uv run a2a-proxy --backend goose
# optional: --builtin developer,memory
# optional: --port 9999
# default: http://127.0.0.1:9998  (real A2A Agent Card)

# Terminal 2 — A2A mode (default); URL must match the proxy
uv run a2a-client --url http://127.0.0.1:9998 card
uv run a2a-client --url http://127.0.0.1:9998 send "List files in cwd"
uv run a2a-client --url http://127.0.0.1:9998 chat
```

Equivalent explicit spawn command:

```bash
uv run a2a-proxy --cmd "goose acp --with-builtin developer" --port 9998
```

Other ACP CLIs (e.g. Cursor) use the same proxy pattern:

```bash
uv run a2a-proxy --cmd "cursor-agent acp"
```

Permissions are auto-allowed on both paths.

## a2a-proxy

A2A façade over local ACP/stdio agents. One ACP subprocess per A2A `contextId`.

Agent Card (when proxy is up): `http://127.0.0.1:9998/.well-known/agent-card.json`

See [Using Goose with a2a-client](#using-goose-with-a2a-client) for the Goose startup order.

## a2a-client

```bash
# Demo server (A2A) — start a2a-server first
uv run a2a-client --url http://127.0.0.1:9999 card
uv run a2a-client --url http://127.0.0.1:9999 send "Say hello"
uv run a2a-client --url http://127.0.0.1:9999 send --stream "Say hello"
uv run a2a-client --url http://127.0.0.1:9999 chat

# Proxy path (A2A) — start a2a-proxy --backend goose first
uv run a2a-client --url http://127.0.0.1:9998 card
uv run a2a-client --url http://127.0.0.1:9998 send "List files in cwd"

# Direct goose serve path (ACP) — start goose serve first
uv run a2a-client --mode goose card
uv run a2a-client --mode goose send "Say hello"
uv run a2a-client --mode goose chat

# Native Hermes A2A (if enabled)
uv run a2a-client --url http://127.0.0.1:9900 card
```

## Quick smoke test (no Goose / no API key)

```bash
cd /root/a2a
uv sync

# Terminal 1
uv run a2a-proxy --cmd "uv run python scripts/mock_acp_agent.py" --port 9998

# Terminal 2
uv run a2a-client --url http://127.0.0.1:9998 card
uv run a2a-client --url http://127.0.0.1:9998 send "hello"
```

Equivalent module form (also fine):

```bash
uv run python -m a2a_proxy --backend goose
uv run python -m a2a_client --url http://127.0.0.1:9998 card
```

## Layout

```
a2a_server/     OpenAI-compatible demo A2A agent
a2a_proxy/      ACP→A2A proxy + session manager + backends
a2a_client/     Card + send/chat test client
scripts/        mock ACP agent for local proxy smoke tests
shared/         Agent Card helpers
```
