"""Sandbox lifecycle against the Agent Sandbox CRDs; one function per agentctl.sh command."""
from __future__ import annotations

import os
import re
import time
from pathlib import Path
from typing import Any, Optional

import yaml
from kubernetes import client, config as kube_config
from kubernetes.client.rest import ApiException

NS = os.environ.get("NS", "agents")
MANIFESTS = Path(os.environ.get("MANIFESTS_DIR", Path(__file__).resolve().parents[2] / "manifests"))
AGENTS = ("goose", "pi")
AGENT_CMD = {"goose": ["goose", "session"], "pi": ["pi"]}
TTYD_PORT = 7681

SB = ("agents.x-k8s.io", "v1beta1", "sandboxes")
CLAIM = ("extensions.agents.x-k8s.io", "v1beta1", "sandboxclaims")

_NAME = re.compile(r"^[a-z0-9]([-a-z0-9]{0,61}[a-z0-9])?$")

try:
    kube_config.load_incluster_config()
except kube_config.ConfigException:
    kube_config.load_kube_config()
_co = client.CustomObjectsApi()
core = client.CoreV1Api()


class UserError(Exception):
    """Bad input or missing object; surfaced as HTTP 4xx."""

    def __init__(self, msg: str, status: int = 400):
        super().__init__(msg)
        self.status = status


def valid_name(n: str) -> str:
    if not _NAME.match(n or ""):
        raise UserError(f"invalid name: {n!r}")
    return n


def valid_agent(a: str) -> str:
    if a not in AGENTS:
        raise UserError(f"agent must be one of {AGENTS}")
    return a


def _get(kind, name):
    try:
        return _co.get_namespaced_custom_object(*kind[:2], NS, kind[2], name)
    except ApiException as e:
        if e.status == 404:
            return None
        raise


def _list(kind):
    return _co.list_namespaced_custom_object(*kind[:2], NS, kind[2]).get("items", [])


def _delete(kind, name):
    try:
        _co.delete_namespaced_custom_object(*kind[:2], NS, kind[2], name)
    except ApiException as e:
        if e.status != 404:
            raise


def ready(sb: Optional[dict]) -> bool:
    return any(c.get("type") == "Ready" and c.get("status") == "True"
               for c in ((sb or {}).get("status") or {}).get("conditions", []))


def bound_sandbox(claim: Optional[dict]) -> Optional[str]:
    return (((claim or {}).get("status") or {}).get("sandbox") or {}).get("name")


def resolve(name: str) -> str:
    """Pod name == sandbox name; for a claim, the sandbox it bound to."""
    valid_name(name)
    return bound_sandbox(_get(CLAIM, name)) or name


def agent_of_pod(pod: str) -> str:
    try:
        return core.read_namespaced_pod(pod, NS).spec.containers[0].name
    except ApiException as e:
        raise UserError(f"pod {pod} not found", 404 if e.status == 404 else 502)


# --- commands -------------------------------------------------------------------------

def new(agent: str, name: Optional[str]) -> str:
    valid_agent(agent)
    name = valid_name(name or f"{agent}-dev")
    body = yaml.safe_load((MANIFESTS / f"sandbox-{agent}.yaml").read_text())
    body["metadata"]["name"] = name
    try:
        _co.create_namespaced_custom_object(*SB[:2], NS, SB[2], body)
    except ApiException as e:
        if e.status == 409:
            raise UserError(f"sandbox {name} already exists", 409)
        raise
    return name


def claim(agent: str, name: Optional[str], timeout: int = 30) -> tuple[str, str]:
    valid_agent(agent)
    name = valid_name(name or f"{agent}-{int(time.time())}")
    body = {"apiVersion": "extensions.agents.x-k8s.io/v1beta1", "kind": "SandboxClaim",
            "metadata": {"name": name}, "spec": {"warmPoolRef": {"name": f"{agent}-pool"}}}
    try:
        _co.create_namespaced_custom_object(*CLAIM[:2], NS, CLAIM[2], body)
    except ApiException as e:
        if e.status == 409:
            raise UserError(f"claim {name} already exists", 409)
        raise
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        sb = bound_sandbox(_get(CLAIM, name))
        if sb:
            return name, sb
        time.sleep(1)
    raise UserError(f"claim {name} not bound within {timeout}s (is warm pool {agent}-pool ready?)", 504)


def list_all() -> list[dict[str, Any]]:
    claims = _list(CLAIM)
    bound = {bound_sandbox(c): c["metadata"]["name"] for c in claims if bound_sandbox(c)}
    pods = {p.metadata.name: p for p in core.list_namespaced_pod(NS).items}
    out = []
    for c in claims:
        n = c["metadata"]["name"]
        sb_name = bound_sandbox(c)
        pool = (c.get("spec", {}).get("warmPoolRef") or {}).get("name", "")
        out.append({"name": n, "kind": "claim", "sandbox": sb_name,
                    "agent": pool.removesuffix("-pool") or None,
                    "ready": bool(sb_name) and _pod_ready(pods.get(sb_name)), "paused": False})
    for s in _list(SB):
        n = s["metadata"]["name"]
        if n in bound:
            continue
        cs = s.get("spec", {}).get("podTemplate", {}).get("spec", {}).get("containers") or [{}]
        out.append({"name": n, "kind": "sandbox", "sandbox": n, "agent": cs[0].get("name"),
                    "ready": ready(s), "paused": s.get("spec", {}).get("operatingMode") == "Suspended"})
    return out


def _pod_ready(pod) -> bool:
    return bool(pod and pod.status and any(c.type == "Ready" and c.status == "True"
                                          for c in pod.status.conditions or []))


def set_mode(name: str, mode: str) -> None:
    valid_name(name)
    try:
        _co.patch_namespaced_custom_object(*SB[:2], NS, SB[2], name, {"spec": {"operatingMode": mode}})
    except ApiException as e:
        if e.status == 404:
            raise UserError(f"sandbox {name} not found (pause/resume apply to persistent sandboxes)", 404)
        raise


def delete(name: str) -> None:
    valid_name(name)
    if _get(CLAIM, name):
        _delete(CLAIM, name)
        return
    _delete(SB, name)
    try:
        core.delete_namespaced_persistent_volume_claim(f"workspace-{name}", NS)
    except ApiException as e:
        if e.status != 404:
            raise

