# OpenShell on OpenShift: launching goose and pi

Simplest setup: the OGO operator deploys the OpenShell gateway (no Envoy
Gateway, self-signed TLS, passthrough Route), and agents run as plain pods
(no Kata). Tested on OpenShift 4.22 (single node), gateway/CLI 0.0.116.

```bash
oc login ...                 # cluster-admin
./setup.sh all               # install + launch goose-os and pi-os
./setup.sh teardown
```
`setup.sh` was assembled from the individually tested steps below; run it
end to end yourself and report any failures.

See also `../agent-sandbox` for the simpler Agent Sandbox-only setup (no OpenShell).

## References
- NVIDIA OpenShift guide: https://docs.nvidia.com/openshell/dev/kubernetes/openshift
- OGO quickstart: https://github.com/aknochow/ogo/blob/main/docs/guides/quickstart.md
- Red Hat Agent Sandbox 1.13: https://docs.redhat.com/en/documentation/openshift_sandboxed_containers/1.13/html/deploying_red_hat_build_of_agent_sandbox/configure-agent-sandbox-overview_agent-sandbox

## What was tested
1. **Agent Sandbox operator** from OperatorHub (`agent-sandbox-operator`, channel `preview-0.9`) into `openshift-operators`. Provides the `Sandbox` CRDs and the router.
2. **Plain Agent Sandbox pods** (`manifests/sandbox-{goose,pi}.yaml`): your `goose-ttyd:v1` and `pi-ttyd:v1` images run as-is under `restricted-v2`; ttyd answers on 7681 via `oc port-forward`. `oc exec -it goose1 -- goose session`.
3. **OGO operator + gateway** (`manifests/ogo-gateway.yaml`): no `go`/`make` needed, deployed with `oc kustomize config/default | oc apply --server-side -f -` after pointing `manager.yaml` at `quay.io/aknochow/ogo:latest`. Postgres is a demo Deployment.
4. **OpenShell sandboxes** with the existing images:
   - `goose-ttyd:v1`: works unchanged.
   - `pi-ttyd:v1`: does not start (supervisor needs `ip` and `nsenter`). `Containerfile-pi-openshell` adds `iproute` and `util-linux`; `setup.sh` builds it in-cluster (`image-registry...:5000/ogo/pi-openshell`). To use quay instead, build and push it yourself and set `PI_IMG`.
   - Default policy blocks reading `/opt` (Landlock), where pi lives: use `--policy manifests/sandbox-policy.yaml`.
   - ttyd reachable with `openshell forward start 7681 goose-os` after starting it inside: `openshell sandbox exec -n goose-os -- sh -c 'nohup ttyd --port 7681 --writable bash >/tmp/ttyd.log 2>&1 &'`.

## Gotchas found
- **Auth:** mTLS alone is not enough: every call fails with "missing authorization header". Enable the auth bridge (`auth.openshift.enabled: true`), then headless: create SA `ci-pipeline` in `ogo`, an `OpenShellWorkspaceMember`, add the SA to group `openshell-users` (username must be `b64:<base64 of system:serviceaccount:ogo:ci-pipeline>`), then POST its token to `https://openshell-auth.<apps>/token/exchange` and write `~/.config/openshell/gateways/<name>/{metadata.json,oidc_token.json}` (see `setup.sh`). Browser SSO needs Envoy and is not used. `allowUnauthenticated: true` also works but opens the gateway; not used.
- **Token expiry:** the exchanged token lasts 8h; re-run `./setup.sh install` (or the register step) to refresh.
- **CLI version:** use the CLI matching the gateway (0.0.116). The packaged 0.1.2 CLI gets "not a member of workspace" errors against a 0.0.116 gateway. `setup.sh` downloads 0.0.116 to `~/.local/share/openshell-v0.0.116/`.
- **Admin role:** `openshell provider create` needs workspace role `admin`; the `ci-pipeline` member is `user`. Not tested, so no LLM key was configured and agents were not exercised against a model. Egress policy (LLM endpoint) is also not yet written.
- **SCC:** OpenShell sandbox pods ran under the `privileged` SCC here (OGO/driver arranges it), unlike the NVIDIA doc's "no privileged" claim for the Helm path.
- **TLS:** `--gateway-insecure` was not needed once `ca.crt` from `openshell-client-tls` is placed in `~/.config/openshell/gateways/<name>/mtls/`.
- Sandbox user is `uid 1000 (sandbox)`, `HOME=/sandbox`, not 1001.

## Interact (once `./setup.sh all` finished)
```bash
OS=~/.local/share/openshell-v0.0.116/openshell
$OS -g ogo sandbox list
$OS -g ogo sandbox exec -n goose-os -- goose --version
$OS -g ogo sandbox connect goose-os        # interactive shell, then: goose session / pi
$OS -g ogo logs goose-os
$OS -g ogo sandbox delete goose-os
```
Plain-pod alternative (no OpenShell):
```bash
oc new-project agents
oc create secret generic agent-keys --from-literal=ANTHROPIC_API_KEY=...
oc apply -f manifests/sandbox-goose.yaml -f manifests/sandbox-pi.yaml
oc exec -it goose1 -- goose session
```

## Original local OpenShell CLI notes
    OpenShell CLI
    =============
    https://docs.nvidia.com/openshell/v0.0.116/about/installation
    
    # curl -LsSf https://raw.githubusercontent.com/NVIDIA/OpenShell/main/install.sh | sh
    # openshell --version
    
    This will install:
    openshell-0.1.2-1.fc44.x86_64
    openshell-gateway-0.1.2-1.fc44.x86_64
    openshell-prover-0.1.2-1.fc44.x86_64
    
    To install CLI only, use the release tarball from here:
    https://github.com/NVIDIA/OpenShell/releases
    For example:
    # curl -fLO https://github.com/NVIDIA/OpenShell/releases/download/v0.0.116/openshell-x86_64-unknown-linux-musl.tar.gz
    # tar -xzf openshell-x86_64-unknown-linux-musl.tar.gz
    # install -m 0755 openshell /usr/local/bin/openshell
    
    To stop and remove unwanted install:
    # rpm -qa | grep -i openshell
    # systemctl --user disable --now openshell-gateway
    # dnf remove --assumeno openshell-gateway openshell-prover   # dry run: read what it will remove
    # dnf remove openshell-gateway openshell-prover 
    
    # openshell gateway --help
    
    
    OpenShell Gateway
    =================
    Installation Methods:
    https://docs.nvidia.com/openshell/latest/kubernetes/openshift#install-openshell
    https://docs.nvidia.com/openshell/latest/kubernetes/openshift#options-for-end-to-end-tls
    https://docs.nvidia.com/openshell/latest/kubernetes/openshift#end-to-end-tls-using-pass-through-route-all-openshift-versions
    
    
    Red Hat build of Agent Sandbox
    ==============================
    https://github.com/openshift/kubernetes-sigs-agent-sandbox/
    
    OpenShell actually uses the Agent Sandbox controller and its Custom Resource Definitions (sandboxes.agents.x-k8s.io) as a foundational dependency to provision stateful pods on Kubernetes.
    
    While Agent Sandbox handles the Kubernetes lifecycle (stable identity, persistent storage, warm pools), OpenShell acts as the higher-level secure runtime, adding a supervisor, kernel-level access controls, and formal policy verification for AI agents.
    
    
    
    
