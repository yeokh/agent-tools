Firefox Browser in Container Sandbox

Ref:
https://github.com/jlesage/docker-firefox  

Both dirs have the same two YAML files (firefox-template.yaml, openshift.yaml). The nonroot variants switch from a root KasmVNC
  (linuxserver) setup to a rootless noVNC setup.

  Shared theme

  ┌─────────────┬────────────────────────────────────┬────────────────────────────────────────────┐
  │ Area        │ firefox/ (root)                    │ firefox/nonroot/                           │
  ├─────────────┼────────────────────────────────────┼────────────────────────────────────────────┤
  │ Runtime     │ KasmVNC, runs as root (anyuid)     │ noVNC, restricted-v2 / non-root            │
  ├─────────────┼────────────────────────────────────┼────────────────────────────────────────────┤
  │ Image       │ lscr.io/linuxserver/firefox:latest │ quay.io/kenghua_yeo/firefox-nonroot:latest │
  ├─────────────┼────────────────────────────────────┼────────────────────────────────────────────┤
  │ Ports       │ 3000/3001 (http/https)             │ 6080 (web-ui)                              │
  ├─────────────┼────────────────────────────────────┼────────────────────────────────────────────┤
  │ Auth secret │ CUSTOM_USER + PASSWORD             │ VNC_PASSWORD                               │
  ├─────────────┼────────────────────────────────────┼────────────────────────────────────────────┤
  │ Route TLS   │ passthrough → https                │ edge → web-ui                              │
  ├─────────────┼────────────────────────────────────┼────────────────────────────────────────────┤
  │ SCC / SA    │ Dedicated SA + anyuid              │ No SA; pod/container securityContext       │
  └─────────────┴────────────────────────────────────┴────────────────────────────────────────────┘

  firefox-template.yaml

  • Display name/tags/message updated for rootless; no anyuid grant instructions; UI path becomes /vnc.html
  • Drops ServiceAccount object
  • Adds pod runAsNonRoot + RuntimeDefault seccomp; container drops all caps, no privilege escalation
  • Env: removes PUID/PGID/TZ/CUSTOM_USER/PASSWORD; adds RESOLUTION, FF_OPEN_URL, FF_KIOSK, FF_CUSTOM_ARGS, VNC_PASSWORD
  • Readiness delay 20s → 10s
  • Route gets haproxy.router.openshift.io/timeout: 1h
  • Parameter set swapped to match the new env vars

  openshift.yaml

  Same functional changes as the template, as plain manifests: no ServiceAccount, nonroot securityContext, new
  image/port/env/secret/route TLS, and the 1h route timeout annotation.
