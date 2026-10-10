#!/usr/bin/env bash
# Set up OpenShell on OpenShift via the OGO operator (no Envoy, plain pods) and
# launch goose and pi sandboxes. Requires: oc (cluster-admin, logged in), curl,
# python3. Idempotent where possible.
#
#   ./setup.sh install      operator, gateway, auth, CLI registration
#   ./setup.sh sandboxes    build pi overlay image, create goose-os and pi-os
#   ./setup.sh all          both
#   ./setup.sh teardown     remove sandboxes, gateway, operator, namespaces
set -euo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
NS=ogo
GW_NAME=ogo                                   # local CLI registration name
OGO_IMG=${OGO_IMG:-quay.io/aknochow/ogo:latest}
OS_VERSION=${OS_VERSION:-v0.0.116}            # CLI must match the gateway version
OS_BIN_DIR=${OS_BIN_DIR:-$HOME/.local/share/openshell-$OS_VERSION}
GOOSE_IMG=${GOOSE_IMG:-quay.io/kenghua_yeo/goose-ttyd:v1}
PI_IMG=image-registry.openshift-image-registry.svc:5000/$NS/pi-openshell:latest
WORK=${WORK:-$(mktemp -d)}

log() { printf '\n==> %s\n' "$*"; }
need() { command -v "$1" >/dev/null || { echo "missing: $1" >&2; exit 1; }; }
need oc; need curl; need python3
oc whoami >/dev/null || { echo "not logged in to OpenShift" >&2; exit 1; }
DOMAIN=$(oc get ingresses.config cluster -o jsonpath='{.spec.domain}')
GW_HOST=openshell.$DOMAIN
AUTH_HOST=openshell-auth.$DOMAIN
OS=$OS_BIN_DIR/openshell

install_cli() {
  [[ -x $OS ]] && return
  log "Downloading openshell CLI $OS_VERSION (must match gateway version)"
  mkdir -p "$OS_BIN_DIR"
  curl -fsSL "https://github.com/NVIDIA/OpenShell/releases/download/$OS_VERSION/openshell-x86_64-unknown-linux-musl.tar.gz" \
    | tar -xz -C "$OS_BIN_DIR"
}

install_agent_sandbox() {
  log "Agent Sandbox operator"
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
  until oc get crd sandboxes.agents.x-k8s.io >/dev/null 2>&1; do sleep 5; done
  oc rollout status deploy/agent-sandbox-controller -n openshift-operators --timeout=180s
}

install_ogo() {
  log "OGO operator"
  git clone -q --depth 1 https://github.com/aknochow/ogo "$WORK/ogo"
  sed -i "s#image: controller:latest#image: $OGO_IMG#" "$WORK/ogo/config/manager/manager.yaml"
  (cd "$WORK/ogo" && oc kustomize config/default) | oc apply --server-side -f -
  oc wait --for=condition=Available deployment/ogo-controller-manager -n $NS --timeout=180s

  log "PostgreSQL (demo credentials; change for real use)"
  oc get deploy ogo-pg -n $NS >/dev/null 2>&1 || {
    oc adm policy add-scc-to-user anyuid -z default -n $NS
    oc create deployment ogo-pg -n $NS --image=docker.io/library/postgres:16
    oc set env deployment/ogo-pg -n $NS POSTGRES_USER=openshell POSTGRES_PASSWORD=openshell POSTGRES_DB=openshell
    oc expose deployment/ogo-pg -n $NS --port=5432
    oc create secret generic ogo-pg -n $NS \
      --from-literal=uri="postgresql://openshell:openshell@ogo-pg.$NS.svc:5432/openshell"
  }
  oc rollout status deploy/ogo-pg -n $NS --timeout=180s

  log "OpenShellGateway $GW_HOST"
  sed -e "s#openshell.apps.CLUSTER.example.com#$GW_HOST#" "$HERE/manifests/ogo-gateway.yaml" | oc apply -f -
  until [[ $(oc get openshellgateway openshell -o jsonpath='{.status.phase}' 2>/dev/null) == Running ]]; do sleep 5; done
}

setup_auth() {
  # mTLS alone is rejected ("missing authorization header"); use the auth bridge
  # plus a ServiceAccount token exchange (headless).
  log "Auth bridge + ci-pipeline ServiceAccount"
  oc rollout status deploy/openshell -n $NS --timeout=180s
  oc get sa ci-pipeline -n $NS >/dev/null 2>&1 || oc create serviceaccount ci-pipeline -n $NS
  oc apply -f - <<YAML
apiVersion: gateway.ogo.aknochow.io/v1alpha1
kind: OpenShellWorkspaceMember
metadata: {name: ci-pipeline, namespace: $NS}
spec:
  workspace: default
  serviceAccountRef: {name: ci-pipeline}
  role: user
YAML
  # Group usernames containing ":" must be b64:-prefixed.
  local sa_user; sa_user="b64:$(printf %s "system:serviceaccount:$NS:ci-pipeline" | base64 -w0)"
  oc get group openshell-users -o jsonpath='{.users}' | grep -qF "$sa_user" \
    || oc adm groups add-users openshell-users "$sa_user"
}

register_cli() {
  log "Register CLI gateway '$GW_NAME' (OIDC via ServiceAccount token exchange)"
  local g=$HOME/.config/openshell/gateways/$GW_NAME sa resp
  mkdir -p "$g/mtls"
  # Server CA lets the CLI verify the passthrough Route's self-signed cert.
  oc get secret openshell-client-tls -n $NS -o jsonpath='{.data.ca\.crt}' | base64 -d > "$g/mtls/ca.crt"
  sa=$(oc create token ci-pipeline -n $NS --duration=8h)
  resp=$(curl -fsS -X POST -H "Authorization: Bearer $sa" "https://$AUTH_HOST/token/exchange")
  python3 - "$resp" "$AUTH_HOST" "$GW_HOST" "$GW_NAME" <<'PY'
import json, os, sys
r, auth, gw, name = json.loads(sys.argv[1]), sys.argv[2], sys.argv[3], sys.argv[4]
g = os.path.expanduser(f"~/.config/openshell/gateways/{name}")
json.dump({"name": name, "gateway_endpoint": f"https://{gw}", "is_remote": True,
           "gateway_port": 0, "auth_mode": "oidc",
           "oidc_issuer": f"https://{auth}", "oidc_client_id": "openshell-cli"},
          open(g + "/metadata.json", "w"), indent=2)
t = g + "/oidc_token.json"
json.dump({"access_token": r["access_token"], "expires_at": r["expires_at"],
           "issuer": f"https://{auth}", "client_id": "openshell-cli"}, open(t, "w"))
os.chmod(t, 0o600)
PY
  "$OS" -g $GW_NAME sandbox list
}

launch() {
  log "Build pi overlay image (adds iproute + util-linux for the supervisor)"
  oc get bc pi-openshell -n $NS >/dev/null 2>&1 \
    || oc new-build --name pi-openshell --dockerfile="$(cat "$HERE/Containerfile-pi-openshell")" -n $NS
  until oc get build pi-openshell-1 -n $NS >/dev/null 2>&1; do sleep 2; done
  oc wait --for=jsonpath='{.status.phase}'=Complete build/pi-openshell-1 -n $NS --timeout=300s
  # NOTE: goose-ttyd already contains the needed tools.

  local pol=$HERE/manifests/sandbox-policy.yaml
  log "Create sandboxes"
  "$OS" -g $GW_NAME sandbox create --name goose-os --from "$GOOSE_IMG" --policy "$pol" \
    --no-auto-providers --no-tty --detach
  "$OS" -g $GW_NAME sandbox create --name pi-os --from "$PI_IMG" --policy "$pol" \
    --no-auto-providers --no-tty --detach
  "$OS" -g $GW_NAME sandbox list
  cat <<MSG

Try:
  $OS -g $GW_NAME sandbox exec -n goose-os -- goose --version
  $OS -g $GW_NAME sandbox exec -n pi-os    -- pi --version
  $OS -g $GW_NAME sandbox connect goose-os          # interactive shell
  $OS -g $GW_NAME forward start 7681 goose-os       # web terminal (start ttyd first, see README)
MSG
}

teardown() {
  log "Teardown"
  for sb in goose-os pi-os; do "$OS" -g $GW_NAME sandbox delete "$sb" 2>/dev/null || true; done
  oc delete openshellworkspacemember ci-pipeline -n $NS --ignore-not-found
  oc delete openshellgateway openshell --ignore-not-found
  oc delete deployment/ogo-pg svc/ogo-pg secret/ogo-pg bc/pi-openshell is/pi-openshell -n $NS --ignore-not-found
  git clone -q --depth 1 https://github.com/aknochow/ogo "$WORK/ogo"
  (cd "$WORK/ogo" && oc kustomize config/default) | oc delete --ignore-not-found -f - || true
  oc delete oauthclient openshell --ignore-not-found
  oc delete group openshell-users openshell-admins --ignore-not-found
  oc delete ns $NS --ignore-not-found
  rm -rf "$HOME/.config/openshell/gateways/$GW_NAME"
  echo "Agent Sandbox operator left installed (oc delete subscription agent-sandbox-operator -n openshift-operators to remove)."
}

case ${1:-} in
  install)   install_cli; install_agent_sandbox; install_ogo; setup_auth; register_cli ;;
  sandboxes) install_cli; launch ;;
  all)       install_cli; install_agent_sandbox; install_ogo; setup_auth; register_cli; launch ;;
  teardown)  install_cli; teardown ;;
  *) echo "usage: $0 install|sandboxes|all|teardown" >&2; exit 2 ;;
esac
