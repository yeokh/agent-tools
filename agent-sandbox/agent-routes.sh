#!/usr/bin/env bash
# Manage one shared OpenShift Route to the operator-provided Sandbox Router.
set -euo pipefail
NS=${NS:-agents}
OPERATOR_NS=${OPERATOR_NS:-agent-sandbox-system}
ROUTE_NAME=${ROUTE_NAME:-agent-sandbox-router}
SERVICE=sandbox-router-svc
MANAGER=agent-routes-cli

usage() {
  cat <<'HELP'
Usage: agent-routes.sh <command> [args]
  status                               router Deployment, Service, endpoints, Route
  expose [--host HOST] [--dry-run]      create/update the shared edge-TLS Route
  unexpose [--dry-run]                  remove only this CLI's shared Route
  list                                 sandboxes and claims in NS
  show <sandbox-or-claim> [--port PORT]  resolved target, endpoint and required headers
  url <sandbox-or-claim> [--port PORT]   shared URL (requires headers; not a browser URL)
  curl <sandbox-or-claim> [--port PORT] [-- /path [curl-options...]]
                                       request a sandbox through the shared Route
Environment:
  NS=agents  OPERATOR_NS=agent-sandbox-system  ROUTE_NAME=agent-sandbox-router
Ports default to 7681 (ttyd). No per-sandbox Routes or Services are created.
HELP
}
die() { echo "Error: $*" >&2; exit 1; }
ocn() { oc --request-timeout=15s -n "$OPERATOR_NS" "$@"; }
valid_name() { [[ $1 =~ ^[a-z0-9]([-a-z0-9]*[a-z0-9])?$ && ${#1} -le 63 ]]; }

# Do not take over or delete a Route created by another tool.
route_owned() {
  local owner
  owner=$(ocn get route "$ROUTE_NAME" --ignore-not-found \
    -o jsonpath='{.metadata.labels.app\.kubernetes\.io/managed-by}')
  [[ -z $owner && -z $(ocn get route "$ROUTE_NAME" --ignore-not-found -o name) ]] && return 0
  [[ $owner == "$MANAGER" ]] || die "Route $ROUTE_NAME already exists and is not managed by this CLI"
}
route_url() {
  local host tls
  host=$(ocn get route "$ROUTE_NAME" -o jsonpath='{.spec.host}')
  tls=$(ocn get route "$ROUTE_NAME" -o jsonpath='{.spec.tls.termination}')
  [[ -n $host ]] || die "Route has no hostname; run expose first"
  [[ $tls == edge ]] || die "Expected an edge-TLS Route"
  printf 'https://%s\n' "$host"
}
resolve() {
  local claim
  claim=$(oc --request-timeout=15s -n "$NS" get sandboxclaim "$1" --ignore-not-found -o name)
  if [[ -n $claim ]]; then
    TARGET=$(oc --request-timeout=15s -n "$NS" get sandboxclaim "$1" -o jsonpath='{.status.sandbox.name}')
    [[ -n $TARGET ]] || die "Claim $1 is not yet bound to a sandbox"
  else
    TARGET=$1
  fi
  valid_name "$TARGET" || die "Invalid resolved sandbox name"
  oc --request-timeout=15s -n "$NS" get sandbox "$TARGET" -o name >/dev/null
}

cmd=${1:-help}
shift || true
case $cmd in help|-h|--help) usage; exit 0 ;; esac
command -v oc >/dev/null || die "oc is required"
valid_name "$NS" && valid_name "$OPERATOR_NS" && valid_name "$ROUTE_NAME" || die "Invalid namespace or Route name"
case $cmd in
  status)
    [[ $# == 0 ]] || die "status takes no arguments"
    ocn get deployment sandbox-router-deployment
    ocn get service "$SERVICE"
    ocn get endpointslice -l "kubernetes.io/service-name=$SERVICE"
    ocn get route "$ROUTE_NAME" --ignore-not-found
    ;;
  expose)
    host=; dry_run=false
    while (($#)); do
      case $1 in
        --host) [[ $# -ge 2 ]] || die "--host requires a hostname"; host=$2; shift 2 ;;
        --dry-run) dry_run=true; shift ;;
        *) die "Unknown expose argument: $1" ;;
      esac
    done
    if [[ -n $host ]]; then
      [[ ${#host} -le 253 && $host == *.* && $host != *..* ]] || die "Invalid hostname"
      IFS=. read -r -a labels <<< "$host"
      for label in "${labels[@]}"; do valid_name "$label" || die "Invalid hostname"; done
      [[ $host != *. ]] || die "Invalid hostname"
    fi
    route_owned
    ocn get service "$SERVICE" -o name >/dev/null
    port=$(ocn get service "$SERVICE" -o jsonpath='{.spec.ports[?(@.port==8080)].port}')
    [[ $port == 8080 ]] || die "$SERVICE must expose port 8080"
    # Preserve an assigned/custom hostname on repeated expose calls.
    if [[ -z $host ]]; then
      host=$(ocn get route "$ROUTE_NAME" --ignore-not-found -o jsonpath='{.spec.host}')
    fi
    manifest=$(cat <<YAML
apiVersion: route.openshift.io/v1
kind: Route
metadata:
  name: $ROUTE_NAME
  namespace: $OPERATOR_NS
  labels:
    app.kubernetes.io/managed-by: $MANAGER
spec:
  to:
    kind: Service
    name: $SERVICE
  port:
    targetPort: 8080
  tls:
    termination: edge
    insecureEdgeTerminationPolicy: Redirect
YAML
)
    if [[ -n $host ]]; then manifest+=$'\n'"  host: $host"; fi
    if $dry_run; then printf '%s\n' "$manifest"; else
      printf '%s\n' "$manifest" | ocn apply -f -
      route_url
    fi
    ;;
  unexpose)
    [[ $# == 0 || ( $# == 1 && $1 == --dry-run ) ]] || die "Usage: unexpose [--dry-run]"
    route_owned
    args=()
    if (($#)); then args+=(--dry-run=client); fi
    ocn delete route "$ROUTE_NAME" --ignore-not-found "${args[@]}"
    ;;
  list)
    [[ $# == 0 ]] || die "list takes no arguments"
    oc --request-timeout=15s -n "$NS" get sandbox,sandboxclaim
    ;;
  show|url|curl)
    [[ $# -ge 1 ]] || die "$cmd requires a sandbox or claim name"
    name=$1; shift; port=7681
    valid_name "$name" || die "Invalid sandbox or claim name"
    if [[ ${1:-} == --port ]]; then
      [[ $# -ge 2 ]] || die "--port requires a number"
      port=$2; shift 2
    fi
    [[ $port =~ ^[0-9]{1,5}$ ]] || die "Invalid port"
    port=$((10#$port))
    ((port >= 1 && port <= 65535)) || die "Port must be between 1 and 65535"
    path=/
    if [[ $cmd == curl && ${1:-} == -- ]]; then
      shift
      if (($#)); then path=$1; shift; fi
    elif (($#)); then die "Unexpected argument: $1"; fi
    [[ $path == /* && $path != //* && $path != *$'\n'* && $path != *$'\r'* ]] || die "Expected an application path beginning with /"
    resolve "$name"
    url=$(route_url)
    case $cmd in
      show)
        printf 'Sandbox: %s\nNamespace: %s\nURL: %s\nX-Sandbox-ID: %s\nX-Sandbox-Namespace: %s\nX-Sandbox-Port: %s\n' \
          "$TARGET" "$NS" "$url/" "$TARGET" "$NS" "$port"
        ;;
      url)
        printf '%s/\n' "$url"
        printf 'Required headers: X-Sandbox-ID: %s; X-Sandbox-Namespace: %s; X-Sandbox-Port: %s\n' "$TARGET" "$NS" "$port" >&2
        ;;
      curl)
        command -v curl >/dev/null || die "curl is required"
        exec curl --fail-with-body --silent --show-error \
          -H "X-Sandbox-ID: $TARGET" -H "X-Sandbox-Namespace: $NS" \
          -H "X-Sandbox-Port: $port" "$@" --url "$url$path"
        ;;
    esac
    ;;
  *) usage >&2; exit 2 ;;
esac
