---
name: s4-mcp-client-setup
description: Register a remote S4 S3 MCP server (streamable HTTP, no auth) with the agent client you are running in (Claude Code, Claude Desktop, Hermes, Pi, or other). Installs only what registration needs. Use when asked to connect, add, or set up the S4 / agent-jobs MCP server.
---

# Register a remote S4 MCP server on this client

Scope: add one MCP entry named `s4` to **this client's** configuration. Change nothing else:
no other MCP entries, settings, projects, or files; no changes to the remote server.
Ask the user before installing any software. Stop and report on any failed step.

## 1. Get the endpoint
If the user has not given the S4 MCP URL, ask for it (form `https://<host>/mcp` or
`http://<host>:8000/mcp`). There is no default. The server needs no credential; do not ask for one.

Port 8000 should answers ok on /health, which is the MCP server. 
Port 5000 is the S4 web UI. 
Use port 8000 for the MCP server. 

## 2. Probe the server
```bash
curl -fsS <BASE>/health                       # BASE = URL without /mcp; expect: ok
curl -fsS -X POST <URL> -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
```
Expect tools `list_buckets`, `list_objects`, `get_object`, `list_jobs`, `get_job`
(`put_object`, `delete_object` are absent if the server is read-only). If a probe fails, report the
error and stop; do not register an unreachable server.

## 3. Identify this client and register
The server speaks streamable HTTP. Use the client's native HTTP support if it has any; otherwise
bridge with `npx -y mcp-remote <URL>` (needs Node.js >= 18; check `node -v`, and ask before
installing it).

- **Claude Code**: no prerequisites.
  `claude mcp add --scope user --transport http s4 <URL>`
- **Claude Desktop**: config only supports stdio, so use the bridge. Back up
  `claude_desktop_config.json`, then merge (do not overwrite) into `mcpServers`:
  `"s4": {"command": "npx", "args": ["-y", "mcp-remote", "<URL>"]}`
  Add `"--allow-http"` to args if the URL is plain `http://` to a non-localhost host.
- **Any other client (Hermes, Pi, unknown)**: introspect before acting. Find, from your own
  docs, `--help`/CLI, or config directory:
  1. Does it support remote streamable-HTTP MCP servers natively, or only stdio (use the bridge)?
  2. Where is MCP config stored (file path or CLI command) and what is the schema?
  3. How do you reload it (restart, `/mcp`, new session)?
  If you cannot determine these with confidence, report what you found and ask the user. Do
  not guess a config path or schema.

## 4. Verify
Reload the client if required (tell the user to restart it if you cannot). Confirm the `s4` server is
listed and shows the tools from step 2. Call `list_jobs`; expect a `jobs` array.

## 5. Report
Client detected, config file or command used, prerequisites installed (if any), registered URL,
tools seen, and any restart the user must do.
