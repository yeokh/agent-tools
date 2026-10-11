#!/usr/bin/env bash
# Install Red Hat build of Agent Sandbox and deploy goose/pi templates (plain pods).
#   ./setup.sh install     operator + namespace + secret + templates + warm pools
#   ./setup.sh teardown    remove everything in the "agents" namespace (keeps operator)
# Secret: export ANTHROPIC_API_KEY (and/or OPENAI_API_KEY ...) before install.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
NS=agents
KEYS=(ANTHROPIC_API_KEY OPENAI_API_KEY GEMINI_API_KEY OPENROUTER_API_KEY)

install() {
  oc whoami >/dev/null || { echo "oc: not logged in" >&2; exit 1; }
  echo "==> Agent Sandbox operator"
  oc apply -f - <<'YAML'
apiVersion: operators.coreos.com/v1alpha1
kind: Subscription
metadata: {name: agent-sandbox-operator, namespace: openshift-operators}
spec:
  channel: preview-0.9
  name: agent-sandbox-operator
  source: redhat-operators
  sourceNamespace: openshift-marketplace
  installPlanApproval: Automatic
YAML
  until oc get crd sandboxes.agents.x-k8s.io sandboxwarmpools.extensions.agents.x-k8s.io >/dev/null 2>&1; do sleep 5; done
  oc rollout status deploy/agent-sandbox-controller -n openshift-operators --timeout=180s

  echo "==> Namespace, secret, templates"
  oc apply -f "$HERE/manifests/00-namespace.yaml"
  args=()
  for k in "${KEYS[@]}"; do [[ -n ${!k:-} ]] && args+=("--from-literal=$k=${!k}"); done
  if ((${#args[@]})); then
    oc create secret generic agent-keys -n $NS "${args[@]}" --dry-run=client -o yaml | oc apply -f -
  elif ! oc get secret agent-keys -n $NS >/dev/null 2>&1; then
    echo "!  no API key in env: creating empty agent-keys secret (agents start, LLM calls fail)"
    oc create secret generic agent-keys -n $NS
  fi
  oc apply -n $NS -f "$HERE/manifests/template-goose.yaml" -f "$HERE/manifests/template-pi.yaml" \
                  -f "$HERE/manifests/warmpool-goose.yaml" -f "$HERE/manifests/warmpool-pi.yaml"
  echo "==> Done. Next: ./agentctl.sh help"
}

teardown() {
  oc delete sandboxclaim,sandbox,sandboxwarmpool,sandboxtemplate --all -n $NS --ignore-not-found
  oc delete pvc --all -n $NS --ignore-not-found
  oc delete secret agent-keys -n $NS --ignore-not-found
  echo "Namespace '$NS' and the operator left in place (oc delete ns $NS; oc delete subscription agent-sandbox-operator -n openshift-operators)."
}

case ${1:-} in install) install ;; teardown) teardown ;; *) echo "usage: $0 install|teardown" >&2; exit 2 ;; esac
