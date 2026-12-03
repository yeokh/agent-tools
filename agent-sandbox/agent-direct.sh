#!/usr/bin/env bash
# Direct browser access: OpenShift Route -> dedicated Service -> sandbox pod.
set -euo pipefail
NS=${NS:-agents}
MANAGER=agent-direct-cli

usage() {
  cat <<'HELP'
Usage: agent-direct.sh <command> [args]
  create <sandbox-or-claim> [--name ALIAS] [--port PORT]
         [--host HOST] [--path /PREFIX] [--dry-run]
  delete <alias> [--dry-run]   delete only this CLI's Route and Service
  url <alias>                    print the browser URL
  status <alias>                 show Route, Service, and endpoints
  list                           list this CLI's Routes and Services in NS

NS defaults to agents. ALIAS defaults to the sandbox/claim input name.
Resources are named direct-<alias>; aliases must be at most 56 characters.
Port defaults to 7681 (ttyd). No custom request headers are needed.
--path requires --host. It strips the prefix before forwarding; use apps
that support a URL prefix. Multiple paths on one host use separate Routes.
--dry-run reads cluster state but does not modify it.
HELP
}
die() { echo "Error: $*" >&2; exit 1; }
ocn() { oc --request-timeout=15s -n "$NS" "$@"; }
valid_name() { [[ $1 =~ ^[a-z0-9]([-a-z0-9]*[a-z0-9])?$ && ${#1} -le 63 ]]; }
check_owned() {
  local kind=$1 object
  object=$(ocn get "$kind" "$resource" --ignore-not-found -o json)
  [[ -z $object ]] && return 0
  [[ $(jq -r '.metadata.labels["app.kubernetes.io/managed-by"] // ""' <<< "$object") == "$MANAGER" ]] ||
    die "$kind/$resource exists and is not managed by this CLI"
}
get_url() {
  ocn get route "$resource" -o json | jq -er '
    if (.spec.host // "") == "" then error("Route has no hostname")
    else "https://" + .spec.host + ((.spec.path // "") | rtrimstr("/")) + "/" end'
}
resolve() {
  local input=$1 claim
  claim=$(ocn get sandboxclaim "$input" --ignore-not-found -o json)
  target=$input
  if [[ -n $claim ]]; then
    target=$(jq -r '.status.sandbox.name // ""' <<< "$claim")
    [[ -n $target ]] || die "Claim $input is not yet bound to a sandbox"
  fi
  valid_name "$target" || die "Invalid resolved sandbox name"
  sandbox=$(ocn get sandbox "$target" -o json)
  uid=$(jq -er '.metadata.uid' <<< "$sandbox")
  # Copy the controller's selector, rather than assuming pod names or hash formats.
  source_service=$(ocn get service "$target" -o json)
  jq -e --arg uid "$uid" 'any(.metadata.ownerReferences[]?; .kind == "Sandbox" and .uid == $uid)' \
    <<< "$source_service" >/dev/null || die "Service $target is not owned by the resolved Sandbox"
  selector=$(jq -ce '.spec.selector | select(type == "object" and length > 0)' <<< "$source_service") ||
    die "Service $target has no pod selector; a Sandbox with service: true is required"
}

cmd=${1:-help}; shift || true
case $cmd in help|-h|--help) usage; exit 0 ;; esac
command -v oc >/dev/null || die "oc is required"
command -v jq >/dev/null || die "jq is required"
valid_name "$NS" || die "Invalid NS"
if [[ $cmd == list ]]; then
  [[ $# == 0 ]] || die "list takes no arguments"
  ocn get route,service -l "app.kubernetes.io/managed-by=$MANAGER"
  exit 0
fi
case $cmd in create|delete|url|status) ;; *) usage >&2; exit 2 ;; esac
[[ $# -ge 1 ]] || die "$cmd requires a name"
input=$1; shift
alias=$input; port=7681; host=; path=; dry_run=false
while (($#)); do
  case $1 in
    --name|--port|--host|--path)
      [[ $cmd == create && $# -ge 2 ]] || die "Invalid option for $cmd: $1"
      case $1 in --name) alias=$2 ;; --port) port=$2 ;; --host) host=$2 ;; --path) path=$2 ;; esac
      shift 2 ;;
    --dry-run)
      [[ $cmd == create || $cmd == delete ]] || die "--dry-run is only valid for create/delete"
      dry_run=true; shift ;;
    *) die "Unknown argument: $1" ;;
  esac
done
valid_name "$input" && valid_name "$alias" && ((${#alias} <= 56)) || die "Invalid name (alias maximum: 56 characters)"
resource=direct-$alias
case $cmd in
  url) get_url ;;
  status)
    ocn get route "$resource"
    ocn get service "$resource"
    ocn get endpointslice -l "kubernetes.io/service-name=$resource"
    ;;
  delete)
    # Check both before deleting either. Works after the claim/Sandbox has gone.
    check_owned route
    check_owned service
    args=(); if $dry_run; then args+=(--dry-run=client); fi
    ocn delete route "$resource" --ignore-not-found "${args[@]}"
    ocn delete service "$resource" --ignore-not-found "${args[@]}"
    ;;
  create)
    [[ $port =~ ^[0-9]{1,5}$ ]] || die "Invalid port"
    port=$((10#$port))
    ((port >= 1 && port <= 65535)) || die "Port must be between 1 and 65535"
    if [[ -n $host ]]; then
      [[ ${#host} -le 253 && $host == *.* && $host != *..* && $host != *. ]] || die "Invalid hostname"
      IFS=. read -r -a labels <<< "$host"
      for label in "${labels[@]}"; do valid_name "$label" || die "Invalid hostname"; done
    fi
    if [[ -n $path ]]; then
      [[ -n $host && $path =~ ^(/[a-zA-Z0-9_-]+)+$ ]] || die "--path requires --host and a path such as /myagent1 (no trailing slash)"
    fi
    check_owned service
    check_owned route
    resolve "$input"
    # Reusing a hostname preserves the browser URL across repeated create calls.
    existing=$(ocn get route "$resource" --ignore-not-found -o json)
    if [[ -n $existing ]]; then
      if [[ -z $host ]]; then host=$(jq -r '.spec.host // ""' <<< "$existing"); fi
      if [[ -z $path ]]; then path=$(jq -r '.spec.path // ""' <<< "$existing"); fi
    fi
    manifest=$(jq -n --arg name "$resource" --arg ns "$NS" --arg manager "$MANAGER" \
      --arg alias "$alias" --arg target "$target" --arg uid "$uid" --arg host "$host" \
      --arg path "$path" --argjson port "$port" --argjson selector "$selector" '
      {name:$name, namespace:$ns,
       labels:{"app.kubernetes.io/managed-by":$manager, "agent-direct/alias":$alias,
               "agent-direct/sandbox":$target},
       ownerReferences:[{apiVersion:"agents.x-k8s.io/v1beta1",kind:"Sandbox",name:$target,uid:$uid}]} as $metadata |
      {apiVersion:"v1",kind:"List",items:[
        {apiVersion:"v1",kind:"Service",metadata:$metadata,
         spec:{type:"ClusterIP",selector:$selector,ports:[{name:"http",port:$port,targetPort:$port,protocol:"TCP"}]}},
        {apiVersion:"route.openshift.io/v1",kind:"Route",
         metadata:($metadata + {annotations:({"haproxy.router.openshift.io/timeout-tunnel":"1h"} +
           if $path != "" then {"haproxy.router.openshift.io/rewrite-target":"/"} else {} end)}),
         spec:({to:{kind:"Service",name:$name},port:{targetPort:"http"},
                tls:{termination:"edge",insecureEdgeTerminationPolicy:"Redirect"}} +
               (if $host != "" then {host:$host} else {} end) +
               (if $path != "" then {path:$path} else {} end))}
      ]}')
    if $dry_run; then printf '%s\n' "$manifest"; else
      printf '%s\n' "$manifest" | ocn apply -f -
      get_url
    fi
    ;;
esac
