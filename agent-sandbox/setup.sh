#!/usr/bin/env bash
# Install Red Hat build of Agent Sandbox and deploy goose/pi templates (plain pods).
#   ./setup.sh install     operator + namespace + secret + templates + warm pools
#   ./setup.sh teardown    remove everything in the "agents" namespace (keeps operator)
# Secret: export ANTHROPIC_API_KEY (and/or OPENAI_API_KEY ...) before install.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
NS=agents
OPERATOR_NS=${OPERATOR_NS:-agent-sandbox-system}
INSTALL_TIMEOUT=${INSTALL_TIMEOUT:-300}
ROUTER_SERVICE=sandbox-router-svc
KEYS=(ANTHROPIC_API_KEY OPENAI_API_KEY GEMINI_API_KEY OPENROUTER_API_KEY)

die() { echo "Error: $*" >&2; exit 1; }

# Each poll is bounded, including API requests when the cluster is unreachable.
wait_for() {
  local description=$1 deadline=$((SECONDS + INSTALL_TIMEOUT))
  shift
  until "$@"; do
    ((SECONDS < deadline)) || die "Timed out waiting for $description"
    sleep 3
  done
}

router_endpoints_ready() {
  local addresses
  addresses=$(oc get endpointslice -n "$OPERATOR_NS" \
    -l "kubernetes.io/service-name=$ROUTER_SERVICE" \
    -o jsonpath='{range .items[*].endpoints[?(@.conditions.ready==true)]}{.addresses[0]}{end}' \
    --request-timeout=15s) || return 1
  [[ -n $addresses ]]
}

install() {
  [[ $INSTALL_TIMEOUT =~ ^[1-9][0-9]*$ ]] || die "INSTALL_TIMEOUT must be a positive number of seconds"
  [[ $OPERATOR_NS =~ ^[a-z0-9]([-a-z0-9]*[a-z0-9])?$ && ${#OPERATOR_NS} -le 63 ]] || die "Invalid OPERATOR_NS"
  oc whoami --request-timeout=15s >/dev/null || die "oc: not logged in"
  echo "==> Agent Sandbox operator"
  local installed_ns groups
  installed_ns=$(oc get subscriptions.operators.coreos.com -A \
    -o jsonpath='{range .items[?(@.spec.name=="agent-sandbox-operator")]}{.metadata.namespace}{"\n"}{end}' \
    --request-timeout=15s)
  if [[ -n $installed_ns && $installed_ns != "$OPERATOR_NS" ]]; then
    die "Existing Agent Sandbox Subscription found in: $installed_ns. Set OPERATOR_NS to that namespace; refusing a duplicate installation."
  fi
  oc create namespace "$OPERATOR_NS" --dry-run=client -o yaml | oc apply -f -
  groups=$(oc get operatorgroups.operators.coreos.com -n "$OPERATOR_NS" -o name --request-timeout=15s)
  if [[ -z $groups ]]; then
    # An empty spec selects all namespaces. Reuse an existing OperatorGroup if present.
    oc apply -f - <<YAML
apiVersion: operators.coreos.com/v1
kind: OperatorGroup
metadata: {name: agent-sandbox, namespace: $OPERATOR_NS}
spec: {}
YAML
  fi
  if [[ -z $installed_ns ]]; then
    oc apply -f - <<YAML
apiVersion: operators.coreos.com/v1alpha1
kind: Subscription
metadata: {name: agent-sandbox-operator, namespace: $OPERATOR_NS}
spec:
  channel: preview-0.9
  name: agent-sandbox-operator
  source: redhat-operators
  sourceNamespace: openshift-marketplace
  installPlanApproval: Automatic
YAML
  else
    echo "Reusing existing Agent Sandbox Subscription in $OPERATOR_NS"
  fi
  local crd deployment port
  for crd in sandboxes.agents.x-k8s.io sandboxtemplates.extensions.agents.x-k8s.io \
             sandboxwarmpools.extensions.agents.x-k8s.io sandboxclaims.extensions.agents.x-k8s.io; do
    wait_for "$crd" oc get crd "$crd" --request-timeout=15s >/dev/null
    oc wait --for=condition=Established "crd/$crd" --timeout="${INSTALL_TIMEOUT}s"
  done
  for deployment in agent-sandbox-controller sandbox-router-deployment; do
    wait_for "$deployment" oc get deployment "$deployment" -n "$OPERATOR_NS" --request-timeout=15s >/dev/null
    oc rollout status "deployment/$deployment" -n "$OPERATOR_NS" --timeout="${INSTALL_TIMEOUT}s"
  done
  wait_for "$ROUTER_SERVICE" oc get service "$ROUTER_SERVICE" -n "$OPERATOR_NS" --request-timeout=15s >/dev/null
  port=$(oc get service "$ROUTER_SERVICE" -n "$OPERATOR_NS" \
    -o jsonpath='{.spec.ports[?(@.port==8080)].port}' --request-timeout=15s)
  [[ $port == 8080 ]] || die "$ROUTER_SERVICE does not expose expected port 8080"
  wait_for "ready router endpoints" router_endpoints_ready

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
  echo "Router ready. Expose it with: OPERATOR_NS=$OPERATOR_NS ./agent-routes.sh expose"
}

teardown() {
  oc delete sandboxclaim,sandbox,sandboxwarmpool,sandboxtemplate --all -n $NS --ignore-not-found
  oc delete pvc --all -n $NS --ignore-not-found
  oc delete secret agent-keys -n $NS --ignore-not-found
  echo "Namespace '$NS' and the operator left in place (oc delete ns $NS; oc delete subscription agent-sandbox-operator -n $OPERATOR_NS)."
}

case ${1:-} in install) install ;; teardown) teardown ;; *) echo "usage: $0 install|teardown" >&2; exit 2 ;; esac
