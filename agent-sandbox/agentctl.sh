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
  list                         sandboxes and pods with claim name, agent, readiness, status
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

# Join claim bindings to Sandboxes and their pods without one API call per row.
list_agents() {
  command -v jq >/dev/null || { echo "list requires jq" >&2; return 1; }
  local data
  data=$(oc --request-timeout=15s -n "$NS" get sandbox,sandboxclaim,pods -o json)
  jq -r '
    def agent: .spec.containers[0].name // "-";
    def ready:
      ([.status.containerStatuses[]? | select(.ready == true)] | length | tostring)
      + "/" + (.spec.containers | length | tostring);
    def state:
      if .metadata.deletionTimestamp then "Terminating"
      else ([.status.containerStatuses[]?.state.waiting.reason // empty][0]
            // .status.phase // "Unknown") end;
    def belongs($s):
      .metadata.name == $s.metadata.name or
      any(.metadata.ownerReferences[]?; .kind == "Sandbox" and .name == $s.metadata.name);
    .items as $items |
    [$items[] | select(.kind == "Sandbox")] | sort_by(.metadata.name) as $sandboxes |
    [$items[] | select(.kind == "SandboxClaim")] as $claims |
    [$items[] | select(.kind == "Pod")] as $pods |
    (["CLAIM", "AGENT", "SANDBOX", "POD", "READY", "STATUS"],
     ($sandboxes[] as $s |
       ([$claims[] | select(.status.sandbox.name == $s.metadata.name) | .metadata.name] | join(",")) as $claim |
       ([$pods[] | select(belongs($s))]) as $matched |
       (if ($matched | length) > 0 then
          $matched[] | [($claim | if . == "" then "-" else . end), agent,
                         $s.metadata.name, .metadata.name, ready, state]
        else
          [($claim | if . == "" then "-" else . end),
           ($s.spec.podTemplate.spec.containers[0].name // "-"), $s.metadata.name, "-", "-",
           (if $s.spec.operatingMode == "Suspended" then "Suspended" else "Pending" end)]
        end)),
     ($claims[] | select(.status.sandbox.name as $name |
       all($sandboxes[]; .metadata.name != $name)) |
       [.metadata.name, "-", (.status.sandbox.name // "-"), "-", "-", "Pending"]),
     ($pods[] | select(. as $p | all($sandboxes[]; . as $s | $p | belongs($s) | not)) |
       ["-", agent, "-", .metadata.name, ready, state])) | @tsv
  ' <<< "$data" | awk -F '\t' '
    { for (i = 1; i <= NF; i++) { cell[NR,i] = $i; if (length($i) > width[i]) width[i] = length($i) } }
    END { for (r = 1; r <= NR; r++) { for (i = 1; i <= 6; i++) printf "%-*s%s", width[i], cell[r,i], (i == 6 ? "\n" : "  ") } }
  '
}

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
  list) list_agents ;;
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
