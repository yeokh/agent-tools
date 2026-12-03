# Agent Sandbox on OpenShift: goose and pi

Based on https://github.com/rh-aiservices-bu/agent-sandbox.
Demonstrates a self-service sandbox on OpenShift for AI agents with their own persistent, isolated sandbox environment, backed by Red Hat build of Agent Sandbox and OpenShift sandboxed containers (kata containers). 

References and Eco-Systems:
https://docs.cloud.google.com/kubernetes-engine/docs/how-to/agent-sandbox
https://cloud.google.com/blog/products/containers-kubernetes/bringing-you-agent-sandbox-on-gke-and-agent-substrate
https://github.com/kubernetes-sigs/agent-sandbox/
https://kagent.dev/docs/kagent/1.x/about/architecture/agent-substrate/

Microsoft Agent Governance Toolkit - Policy enforcement, identity, sandboxing, and SRE for autonomous AI agents.
https://github.com/microsoft/agent-governance-toolkit/tree/main/examples/k8s-agent-sandbox-governed

Sandboxes:
https://agent-sandbox.sigs.k8s.io/docs/use-cases/examples/
https://omnigent.ai/docs/use/custom-agents


Runs goose and pi in sandboxes managed by the Red Hat build of Agent Sandbox
(no OpenShell). Isolation is a plain pod (runc, `restricted-v2` SCC). VM
isolation is a commented `runtimeClassName` placeholder in each manifest.

Status: `setup.sh` and `agent-routes.sh` were verified against a live OpenShift
cluster with Agent Sandbox Operator `0.9.0`: fresh install, repeated setup,
controller/router readiness, goose/pi warm pools, shared HTTPS Route creation and
removal, and HTTP requests to standalone and warm-pool-claimed test sandboxes.
Claim resolution and warm-pool replenishment were verified. `agentctl.sh`
lifecycle commands, pause/resume, and Kata isolation remain unverified.
Direct browser endpoints are described below; see the shared-router ttyd limitation.

See also `../openshell-cli` for the OpenShell-based alternative (policy-controlled sandboxes, more setup).

## References
- Red Hat guide: https://docs.redhat.com/en/documentation/openshift_sandboxed_containers/1.13/html/deploying_red_hat_build_of_agent_sandbox/
- Fork: https://github.com/openshift/kubernetes-sigs-agent-sandbox
- PoC (web UI, warm pool, hibernation): https://github.com/rh-aiservices-bu/agent-sandbox (`./install.sh --isolation none` runs it on plain pods)

## Install
```bash
oc login ...                       # cluster-admin
export ANTHROPIC_API_KEY=...       # stored in Secret agent-keys (namespace "agents")
./setup.sh install
```

Installs operator `agent-sandbox-operator` (channel `preview-0.9`) in
`agent-sandbox-system`, creating the namespace and an all-namespaces OperatorGroup
if none exists. Reuses an existing Subscription in that namespace without changing
its channel or update policy. Then applies `manifests/`: namespace `agents`,
`SandboxTemplate` + `SandboxWarmPool` (1 replica) for goose and pi.

Setup waits for all four required CRDs to be established, controller and router
rollouts, router Service port `8080`, and a ready router EndpointSlice endpoint.
`INSTALL_TIMEOUT` controls each wait (default `300` seconds). The router Deployment
and Service are supplied by the operator; setup does not create duplicates.

If the operator is already installed in `openshift-operators`, use the override
for both scripts:

```bash
OPERATOR_NS=openshift-operators ./setup.sh install
OPERATOR_NS=openshift-operators ./agent-routes.sh status
```

Setup refuses to install a second operator if it finds an Agent Sandbox
Subscription in another namespace. `./setup.sh teardown` removes sandbox resources,
PVCs, and the agent key Secret in `agents`; it keeps the operator and shared Route.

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
`./agentctl.sh list` requires `jq` and shows a combined table with claim name,
agent type (container name), sandbox, pod, readiness, and status. Standalone
sandboxes show `-` for the claim; unbound claims and suspended sandboxes remain
visible even without pods.

Underneath these are `oc exec -it <sandbox> -- goose session`, `oc port-forward pod/<sandbox> 7681:7681`, and `Sandbox`/`SandboxClaim` objects. Pod name equals sandbox name.

Other access paths:
- Sandbox Router (`sandbox-router-svc`, `agent-sandbox-system` by default): shared HTTP access using the CLI below. It forwards traffic using `X-Sandbox-ID`, `X-Sandbox-Port`, and `X-Sandbox-Namespace`.
- Python client: `pip install k8s-agent-sandbox`.

## Shared Sandbox Router access

`agent-routes.sh` manages one edge-TLS OpenShift Route to the existing router
Service on port `8080`. HTTP redirects to HTTPS. It creates no per-sandbox Routes
or Services and does not change the operator-managed router Deployment.
This follows Red Hat's [router access procedure](https://docs.redhat.com/en/documentation/openshift_sandboxed_containers/1.13/html/deploying_red_hat_build_of_agent_sandbox/configure-agent-sandbox-overview_agent-sandbox).

```bash
./agent-routes.sh status
./agent-routes.sh expose --dry-run       # reads cluster state; prints Route YAML
./agent-routes.sh expose                 # cluster assigns a hostname
# Or choose a hostname covered by your ingress certificate/DNS:
./agent-routes.sh expose --host agents.apps.example.com
./agent-routes.sh list
./agent-routes.sh show goose-dev
./agent-routes.sh curl goose-dev --port 7681 -- /
./agent-routes.sh show mywork-agent      # resolves claim -> actual sandbox name
./agent-routes.sh curl mywork-agent --port 8080 -- /api
./agent-routes.sh unexpose --dry-run
./agent-routes.sh unexpose               # removes shared Route only
```

Requirements: logged-in `oc`, access to the relevant resources, and `curl` for
requests (`--fail-with-body` support required). Configure `NS` (default `agents`),
`OPERATOR_NS` (default `agent-sandbox-system`), and `ROUTE_NAME` (default
`agent-sandbox-router`) through environment variables. Target ports default to
`7681`; the example `/api` requires an application listening on `8080`.

Standalone names are used directly. Claims resolve through `.status.sandbox.name`;
unbound claims fail clearly. The shared URL is identical for all sandboxes;
requests select the sandbox through headers. `url` prints that URL to stdout and
the required headers to stderr. Additional curl options can follow the application
path, for example `-- /api --max-time 30`. If router token authentication is enabled,
supply the authentication required by that router configuration through curl options
or a protected curl configuration file.

A URL alone does not select a sandbox in a browser. Path routing and browser/WebSocket
compatibility are not assumed for this operator version. Continue using
`./agentctl.sh web <name>` for browser terminals until those capabilities are verified.
Keep `service: true` in Sandbox and SandboxTemplate manifests for the documented
DNS-based forwarding. Router authentication is optional; exposing it without
authentication makes reachable sandbox applications externally accessible. Edge TLS
provides transport encryption, not access control.

Live testing found a ttyd limitation in the operator-provided router: goose and pi
returned HTTP `200` headers through the router but no HTML body, with curl error
`18` (incomplete transfer). Router logs reported an upstream
`httpx.RemoteProtocolError`. Disabling compression did not resolve it. The same
goose ttyd endpoint returned the complete 729,693-byte HTML body through a direct
pod port-forward. Small HTTP responses from the standalone and claimed test apps
worked through the shared Route. Use `./agent-direct.sh create <name>` for direct browser access or
`./agentctl.sh web <name>` for a local port-forward. Shared-router ttyd access
needs further investigation in the operator/router.

Repeated `expose` calls preserve the existing hostname unless `--host` is supplied.
The CLI labels Routes it creates and refuses to overwrite or delete an existing
Route without its ownership label. Setup teardown leaves the shared Route in place;
use `unexpose` to remove it.

Local script checks (no cluster changes):

```bash
bash -n setup.sh agent-routes.sh agent-direct.sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
```

## Direct browser access per agent

`agent-direct.sh` creates a dedicated ClusterIP Service and edge-TLS OpenShift
Route in the sandbox namespace. Traffic goes directly from OpenShift ingress to
the sandbox pod, bypassing Sandbox Router. Open the printed HTTPS URL in a browser;
no custom headers or local port-forward are required.

```bash
./agent-direct.sh create mygoose1 --dry-run
./agent-direct.sh create mygoose1
./agent-direct.sh create mypi1
./agent-direct.sh url mygoose1
./agent-direct.sh status mygoose1
./agent-direct.sh list
./agent-direct.sh delete mygoose1 --dry-run
./agent-direct.sh delete mygoose1
```

The input can be a standalone Sandbox or a bound SandboxClaim. Claims resolve to
`.status.sandbox.name`. The input name becomes the URL/resource alias by default;
`--name` overrides it. For example:

```bash
./agent-direct.sh create mygoose1 --name goose-browser --port 7681
# https://direct-goose-browser-agents.apps.<cluster-domain>/
./agent-direct.sh delete goose-browser
```

Requirements: `oc`, `jq`, a logged-in cluster session, and permission to manage
Services and Routes. Set `NS` to override `agents`. The target Sandbox must have
`service: true`; the CLI copies its controller-created Service selector and adds
an explicit port (default `7681`). It leaves that original headless Service alone.
`--host` supports a custom hostname covered by your ingress DNS and certificate.
Aliases must be DNS labels of at most 56 characters. Resources use `direct-<alias>`.

Services and Routes carry the Sandbox UID as an owner reference, so Kubernetes
removes them when that Sandbox is deleted. Pod replacement under the same Sandbox
continues to use the controller selector. If a claim binds to a new Sandbox,
rerun `create` to resolve it again. `delete` needs only the alias, even after the
Sandbox disappears, and removes only this CLI's dedicated Service and Route.
Existing resources without this CLI's ownership label are protected. Repeated
`create` preserves the existing hostname and path unless overridden.

These Routes expose the application's own authentication. An unauthenticated ttyd
terminal becomes externally accessible to anyone with the URL. Edge TLS encrypts
traffic and redirects HTTP to HTTPS; it does not add login protection.

### Several agents on one hostname

OpenShift can select different backends by URL path. This requires one Service and
one Route **per agent**, with the same hostname and a different `spec.path` for each
Route. A single Route object targets one Service. This CLI strips the matched
prefix using OpenShift's
[`rewrite-target` annotation](https://docs.redhat.com/en/documentation/openshift_container_platform/4.16/html/networking/configuring-routes).

```bash
./agent-direct.sh create mygoose1 --name goose-path \
  --host agents.apps.example.com --path /myagent1
./agent-direct.sh create mypi1 --name pi-path \
  --host agents.apps.example.com --path /myagent2
# Open https://agents.apps.example.com/myagent1/
# Open https://agents.apps.example.com/myagent2/
./agent-direct.sh delete goose-path
./agent-direct.sh delete pi-path
```

Use the trailing slash in the printed browser URL so relative application requests
stay under the prefix. Paths require an explicit hostname, consist of letters,
numbers, underscores, hyphens, and slash-separated segments, and have no trailing
slash in `--path`. Applications using absolute asset or WebSocket paths may need
an application base-path setting; rewriting alone does not modify HTML or JavaScript.
Separate hostnames avoid that application dependency.

Live checks verified full ttyd HTML delivery and WebSocket upgrades for goose and
pi through direct hostname Routes and shared-host path Routes. The terminal
WebSocket tunnel timeout is set to one hour. See `./agent-direct.sh help` for all
commands.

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
