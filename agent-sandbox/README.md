# Agent Sandbox on OpenShift: goose and pi

References and Eco-Systems:
https://docs.cloud.google.com/kubernetes-engine/docs/how-to/agent-sandbox
https://github.com/kubernetes-sigs/agent-sandbox/
https://cloud.google.com/blog/products/containers-kubernetes/bringing-you-agent-sandbox-on-gke-and-agent-substrate
https://agent-sandbox.sigs.k8s.io/docs/use-cases/examples/
https://kagent.dev/docs/kagent/1.x/about/architecture/agent-substrate/

Microsoft Agent Governance Toolkit - Policy enforcement, identity, sandboxing, and SRE for autonomous AI agents.
https://github.com/microsoft/agent-governance-toolkit/tree/main/examples/k8s-agent-sandbox-governed

Sandboxes:
https://agent-sandbox.sigs.k8s.io/docs/use-cases/examples/chrome-sandbox/
https://agent-sandbox.sigs.k8s.io/docs/use-cases/examples/
https://omnigent.ai/docs/use/custom-agents


Runs goose and pi in sandboxes managed by the Red Hat build of Agent Sandbox
(no OpenShell). Isolation is a plain pod (runc, `restricted-v2` SCC). VM
isolation is a commented `runtimeClassName` placeholder in each manifest.

Status: manifests and scripts are drafted; the underlying pieces (operator
install, plain `Sandbox` pods with `goose-ttyd:v1` and `pi-ttyd:v1`, `oc exec`,
ttyd via port-forward) were verified earlier on OCP 4.22. `SandboxTemplate`,
`SandboxWarmPool`, `SandboxClaim`, pause/resume and `agentctl.sh` are NOT yet
tested (cluster unreachable at time of writing).

See also `../openshell-cli` for the OpenShell-based alternative (policy-controlled sandboxes, more setup).

## References
- Red Hat guide: https://docs.redhat.com/en/documentation/openshift_sandboxed_containers/1.13/html/deploying_red_hat_build_of_agent_sandbox/
- Fork: https://github.com/openshift/kubernetes-sigs-agent-sandbox
- PoC (web UI, warm pool, hibernation): https://github.com/rh-aiservices-bu/agent-sandbox (`./install.sh --isolation none` runs it on plain pods)

## Install
```bash
oc login ...                       # cluster-admin
export ANTHROPIC_API_KEY=...       # stored in Secret agent-keys (namespace "agents")
oc create ns agents
./setup.sh install
```

Installs operator `agent-sandbox-operator` (channel `preview-0.9`, `openshift-operators`), then applies `manifests/`: namespace `agents`, `SandboxTemplate` + `SandboxWarmPool` (1 replica) for goose and pi.

## Launch and interact
```bash
./agentctl.sh new goose            # persistent sandbox goose-dev (PVC at /workspace)
./agentctl.sh claim pi             # fast, ephemeral sandbox from the warm pool
./agentctl.sh list
./agentctl.sh agent goose-dev      # goose session  (pi: pi)
./agentctl.sh shell goose-dev      # bash
./agentctl.sh run goose-dev job/instruction.md    # headless: goose run -i ... -s
./agentctl.sh web goose-dev        # ttyd web terminal at http://localhost:7681
./agentctl.sh pause goose-dev      # release pod, keep PVC;  resume goose-dev
./agentctl.sh delete goose-dev
```
Underneath these are `oc exec -it <sandbox> -- goose session`, `oc port-forward pod/<sandbox> 7681:7681`, and `Sandbox`/`SandboxClaim` objects. Pod name equals sandbox name.

Other access paths:
- Sandbox Router (`sandbox-router-svc`, `openshift-operators`): HTTP with headers `X-Sandbox-ID`, `X-Sandbox-Port`, `X-Sandbox-Namespace`. Needed for Kata pods, optional for plain pods. Expose with `oc create route edge ... --service=sandbox-router-svc --port=8080`; it is unauthenticated unless router token auth is enabled.
- Python client: `pip install k8s-agent-sandbox`.

## Web UI (agentctl in the browser)
`webui/` is a FastAPI + xterm.js control plane that exposes the `agentctl.sh` commands in a browser. It reads
`manifests/sandbox-*.yaml` to create sandboxes, so the manifests remain the single source of truth.
The pattern is adapted from rh-aiservices-bu/agent-sandbox `platform/`; the code is a reimplementation (that repo states no license).

| UI action | agentctl.sh equivalent | Mechanism |
|---|---|---|
| New | `new <agent> [name]` | create `Sandbox` from `manifests/sandbox-<agent>.yaml` (PVC at `/workspace`) |
| Claim | `claim <agent> [name]` | create `SandboxClaim` on `<agent>-pool`, wait for binding |
| sandbox list | `list` | `Sandbox`, `SandboxClaim`, pod readiness |
| Shell | `shell <name>` | pod exec `bash` over WebSocket |
| Agent | `agent <name>` | pod exec `goose session` / `pi` |
| Web (ttyd) | `web <name>` | reverse proxy to `<sandbox>.<ns>.svc:7681` (no port-forward) |
| Run | `run <name> <file>` | upload file to `/workspace`, stream `goose run -i <file> -s` (goose only) |
| Pause / Resume | `pause` / `resume` | patch `spec.operatingMode` (Suspended / Running); persistent sandboxes only |
| Delete | `delete <name>` | delete claim, or sandbox + PVC `workspace-<name>` |

### Deploy Web-UI
Prerequisite: `./setup.sh install` already done (namespace `agents`, templates, warm pools, `agent-keys`).
```bash
oc login ...
oc -n agents new-build --name agentctl-web --binary --strategy=docker -l app=agentctl-web
oc -n agents patch bc/agentctl-web -p '{"spec":{"strategy":{"dockerStrategy":{"dockerfilePath":"webui/Containerfile"}}}}'
oc -n agents start-build agentctl-web --from-dir=. --follow     # run from this directory (manifests/ is baked into the image)
oc apply -f webui/deploy.yaml                                    # ServiceAccount, Role, RoleBinding, Deployment, Service
oc -n agents rollout status deploy/agentctl-web
oc -n agents port-forward svc/agentctl-web 8080:8000             # open http://localhost:8080
```
Update after code changes: re-run `start-build`, then `oc -n agents rollout restart deploy/agentctl-web`.
Remove: `oc -n agents delete -f webui/deploy.yaml` (`./setup.sh teardown` also removes it with the namespace contents).

### Using it
1. Pick `goose` or `pi`, optionally enter a name, click **New** (persistent) or **Claim** (warm pool, ephemeral).
2. Select the sandbox in the left list (green dot = ready, amber = paused).
3. **Shell** / **Agent** open a terminal; **Web (ttyd)** shows the image's own web terminal; **Run** (goose) uploads an instruction file and streams the output.
4. **Pause** releases the pod and keeps the PVC; **Resume** restores it; **Delete** removes the sandbox (and its PVC if persistent).

### Configuration
- `NS` (default `agents`): namespace to manage; set in `webui/deploy.yaml`, and change the Role/RoleBinding/image namespace to match.
- `MANIFESTS_DIR` (default `/app/manifests` in the image): where `sandbox-<agent>.yaml` is read from.
- RBAC (namespaced Role): `sandboxes` get/list/create/patch/delete; `sandboxclaims` get/list/create/delete; `pods` get/list; `pods/exec` create; `persistentvolumeclaims` delete.

### Security
There is no authentication, and there is deliberately no Route: anyone who can reach the service gets shells in the sandboxes
and can use the `agent-keys` LLM credentials. Keep it ClusterIP and use `oc port-forward`. Before exposing it, put an auth
proxy (e.g. OpenShift OAuth proxy) in front.

### Run locally (development)
Uses your current kubeconfig (`oc login` first). Shell, Agent and Run work from outside the cluster; the Web (ttyd) tab does not,
because it needs cluster-internal DNS.
```bash
python3 -m venv /tmp/agentctl-venv && /tmp/agentctl-venv/bin/pip install -r webui/requirements.txt
cd webui && /tmp/agentctl-venv/bin/uvicorn app.main:app --port 8080       # http://localhost:8080
```

### Status
Smoke-tested with a mocked cluster only (health, page, list, create, name validation). Not yet tested against a live cluster:
exec terminal, ttyd proxy, claims, headless run, pause/resume, the image build and `webui/deploy.yaml`.

## VM isolation later (placeholder)
1. Install the OpenShift sandboxed containers operator and a `KataConfig` (bare metal: `kata`; cloud: `kata-remote` with peer pods).
2. Uncomment `runtimeClassName` in `manifests/template-*.yaml` and `sandbox-*.yaml`, then `oc apply` again.
3. Reach Kata sandboxes through the Router (`oc exec` may not work for peer pods; verify).

## Notes
- Images `quay.io/kenghua_yeo/{goose,pi}-ttyd:v1` are used unchanged; the image CMD starts ttyd on 7681. Change the `image:` fields to use another image.
- `/workspace` is an emptyDir (templates) or PVC (`Sandbox`). Do not mount over pi's install dir (`/opt/app-root/src`).
- Pods run with an OpenShift-assigned UID, capabilities dropped, no service-account token.
- Teardown: `./setup.sh teardown`.
