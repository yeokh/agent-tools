#!/usr/bin/env bash
# Launch and interact with goose / pi sandboxes (namespace "agents").
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
NS=${NS:-agents}
O="oc -n $NS"

usage() { cat <<'U'
agentctl.sh <command> [args]
  new <goose|pi> [name]        persistent sandbox (own PVC at /workspace); default name <agent>-dev
  claim <goose|pi> [name]      sandbox from the warm pool (fast, ephemeral); prints its name
  list                         sandboxes, claims, pods
  shell <name>                 bash in the sandbox
  agent <name>                 start the agent (goose session | pi)
  run <name> <file> [args]     headless: copy file in, run `goose run -i <file> -s` (goose only)
  web <name> [port]            port-forward the ttyd web terminal to http://localhost:<port> (default 7681)
  pause <name> | resume <name> release/restore the pod, keeping the PVC (persistent sandboxes)
  delete <name>                delete the sandbox/claim (and PVC if persistent)
U
}

# Pod name == sandbox name. For a claim, resolve the sandbox it bound to.
resolve() {
  local n=$1 s
  s=$($O get sandboxclaim "$n" -o jsonpath='{.status.sandbox.name}' 2>/dev/null || true)
  echo "${s:-$n}"
}
agent_of() { $O get pod "$1" -o jsonpath='{.spec.containers[0].name}'; }

cmd=${1:-help}; shift || true
case $cmd in
  new)
    a=${1:?goose|pi}; n=${2:-$a-dev}
    sed "s/^  name: $a-dev$/  name: $n/" "$HERE/manifests/sandbox-$a.yaml" | $O apply -f -
    $O wait --for=condition=Ready sandbox/"$n" --timeout=300s; echo "sandbox: $n" ;;
  claim)
    a=${1:?goose|pi}; n=${2:-$a-$(date +%s)}
    $O apply -f - <<YAML
apiVersion: extensions.agents.x-k8s.io/v1beta1
kind: SandboxClaim
metadata: {name: $n}
spec:
  warmPoolRef: {name: $a-pool}
YAML
    until [[ -n $($O get sandboxclaim "$n" -o jsonpath='{.status.sandbox.name}' 2>/dev/null) ]]; do sleep 1; done
    echo "claim: $n  sandbox: $(resolve "$n")" ;;
  list) $O get sandbox,sandboxclaim,pods ;;
  shell) p=$(resolve "${1:?name}"); exec $O exec -it "$p" -- bash ;;
  agent)
    p=$(resolve "${1:?name}")
    case $(agent_of "$p") in goose) exec $O exec -it "$p" -- goose session ;; pi) exec $O exec -it "$p" -- pi ;; esac ;;
  run)
    p=$(resolve "${1:?name}"); f=${2:?file}
    $O cp "$f" "$p:/workspace/$(basename "$f")"
    $O exec "$p" -- goose run -i "/workspace/$(basename "$f")" -s ;;
  web) p=$(resolve "${1:?name}"); port=${2:-7681}
    echo "http://localhost:$port"; exec $O port-forward "pod/$p" "$port:7681" ;;
  pause)  $O patch sandbox "${1:?name}" --type=merge -p '{"spec":{"operatingMode":"Suspended"}}' ;;
  resume) $O patch sandbox "${1:?name}" --type=merge -p '{"spec":{"operatingMode":"Running"}}' ;;
  delete)
    n=${1:?name}
    if $O get sandboxclaim "$n" >/dev/null 2>&1; then $O delete sandboxclaim "$n"
    else $O delete sandbox "$n"; $O delete pvc "workspace-$n" --ignore-not-found; fi ;;
  *) usage ;;
esac
