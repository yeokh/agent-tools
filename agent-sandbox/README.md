# Agent Sandbox on OpenShift: goose and pi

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

## VM isolation later (placeholder)
1. Install the OpenShift sandboxed containers operator and a `KataConfig` (bare metal: `kata`; cloud: `kata-remote` with peer pods).
2. Uncomment `runtimeClassName` in `manifests/template-*.yaml` and `sandbox-*.yaml`, then `oc apply` again.
3. Reach Kata sandboxes through the Router (`oc exec` may not work for peer pods; verify).

## Notes
- Images `quay.io/kenghua_yeo/{goose,pi}-ttyd:v1` are used unchanged; the image CMD starts ttyd on 7681. Change the `image:` fields to use another image.
- `/workspace` is an emptyDir (templates) or PVC (`Sandbox`). Do not mount over pi's install dir (`/opt/app-root/src`).
- Pods run with an OpenShift-assigned UID, capabilities dropped, no service-account token.
- Teardown: `./setup.sh teardown`.
