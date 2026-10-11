---
name: agent-sandbox-launch
description: Launch, use, pause and delete goose or pi sandboxes on OpenShift with agentctl.sh (Red Hat build of Agent Sandbox). Use when asked to start a goose/pi sandbox, run a headless goose job in one, open a shell or web terminal, or clean one up.
---

# Launch and use an agent sandbox (goose / pi)

Scope: create, use and delete sandboxes in the `agents` namespace through `agentctl.sh` (in the
agent-sandbox project directory). Do not install or modify the operator, templates, warm pools or
secrets; that is `setup.sh install`, only on explicit request. Stop and report on any failed step.

## 1. Preflight
```bash
oc whoami                                              # must be logged in; else ask the user to `oc login`
oc get sandboxtemplate,sandboxwarmpool -n agents       # expect goose and pi templates / pools
oc get secret agent-keys -n agents                     # LLM key present (empty secret: agent starts, LLM calls fail)
```
If the CRDs or namespace are missing, the operator is not installed. Tell the user to run
`./setup.sh install` (needs cluster-admin and `ANTHROPIC_API_KEY`); do not run it unasked.
Use `NS=<ns> ./agentctl.sh ...` only if the user uses another namespace.

## 2. Pick the sandbox type
- **Persistent** (own PVC at `/workspace`, survives pause): `./agentctl.sh new <goose|pi> [name]`
  (default name `<agent>-dev`).
- **Ephemeral, fast** (from the warm pool): `./agentctl.sh claim <goose|pi> [name]`.
  Delete it when done.

Ask which if unclear; default to persistent when the work must survive. Note the printed sandbox name.

## 3. Interact
```bash
./agentctl.sh list                         # sandboxes, claims, pods
./agentctl.sh shell <name>                 # bash (interactive)
./agentctl.sh agent <name>                 # goose session | pi (interactive)
./agentctl.sh run <name> <file.md> [args]  # headless, goose only: copies file to /workspace, goose run -i ... -s
./agentctl.sh web <name> [port]            # ttyd at http://localhost:7681 (port-forward; blocks)
```
`shell`, `agent` and `web` need a TTY or block; for non-interactive work use `run`, or
`oc -n agents exec <name> -- <cmd>` (pod name equals sandbox name; for a claim, use the bound sandbox
name printed by `claim`). Run `web` in the background and tell the user the URL.

## 4. Pause, resume, delete
```bash
./agentctl.sh pause <name>     # release pod, keep PVC (persistent only)
./agentctl.sh resume <name>
./agentctl.sh delete <name>    # claim, or sandbox + PVC `workspace-<name>`
```
Delete removes the workspace data. Confirm with the user before deleting a persistent sandbox.

## 5. Verify
After `new`/`claim`, confirm `./agentctl.sh list` shows the sandbox Ready and
`oc -n agents exec <name> -- true` succeeds. After `run`, report the job output.

## Known limits
`SandboxTemplate`/`WarmPool`/`SandboxClaim`, pause/resume and `agentctl.sh` were not fully tested
on a cluster at the time of writing; report unexpected errors verbatim rather than working around them.
Kata/VM-isolated sandboxes may not support `oc exec`; use the Sandbox Router (see README).

## 6. Report
Sandbox name and type, how to reach it (command or URL), any job output, and anything left running
that the user should delete.
