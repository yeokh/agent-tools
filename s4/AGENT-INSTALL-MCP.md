# Agent task: register the S4 MCP server

Paste this file as the agent's prompt. Stop and report if a step fails. The S4 container
must already be running (see README.md).

## Confirm the endpoint
Before registering, ask the user to confirm the MCP server endpoint. Propose the default
`http://localhost:8000/mcp` (streamable HTTP, no auth). If the server is remote, the user may
enter their own URL (OpenShift: `https://$(oc get route s4-mcp -o jsonpath='{.spec.host}')/mcp`).
Use the user-entered endpoint if provided; otherwise use the default once confirmed. Do not
register until the endpoint is confirmed.

## Register the MCP server with your client
Use the confirmed endpoint, shown here as `<ENDPOINT>`:

- Claude Code: `claude mcp add --transport http s4 <ENDPOINT>`
- Generic JSON config:
  ```json
  {"mcpServers": {"s4": {"type": "http", "url": "<ENDPOINT>"}}}
  ```

Then confirm the tools `list_buckets`, `list_objects`, `get_object`, `list_jobs`, `get_job`
(and `put_object`, `delete_object` unless read-only) are visible and `list_jobs` returns 15 jobs.

## Rules
- Do not expose port 8000 beyond a trusted network (no authentication).
- Report: the registered MCP URL and the tools/jobs you confirmed.
