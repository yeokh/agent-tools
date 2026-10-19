# Rootless browser sandbox (OpenShift)

Firefox in a noVNC web desktop that runs as an arbitrary
non-root UID, so it deploys under the default `restricted-v2` SCC (no `anyuid`
grant, no cluster-admin).

Stack (Debian 13): Xvnc (TigerVNC 1.16) + openbox + the browser + websockify/noVNC 1.7 on port 6080. No sound or GPU/video support.

## Layout

| Path | Purpose |
|------|---------|
| `Containerfile` | Image build |
| `entrypoint.sh` | Starts Xvnc, openbox, browser and noVNC |
| `openshift.yaml`, `firefox-template.yaml` | Manifests / Template for Firefox |

## Build

```bash
# Firefox (latest release tarball from Mozilla)
podman build --build-arg BROWSER=firefox -t quay.io/kenghua_yeo/firefox-nonroot:latest .

podman push quay.io/kenghua_yeo/firefox-nonroot:latest
```

The manifests assume the `quay.io/kenghua_yeo/firefox-nonroot:latest` names
above; override `IMAGE_NAME` (template) or edit `image:` (plain manifests) to
use another registry.

## Run locally (rootless, mimics OpenShift)

```bash
podman run --rm -p 6080:6080 --shm-size=1g --user 1000150000:0 --cap-drop ALL \
  -e VNC_PASSWORD=changeme quay.io/kenghua_yeo/firefox-nonroot:latest
```

Open <http://localhost:6080/vnc.html>.

## Deploy on OpenShift

Plain manifests:

```bash
oc apply -f openshift.yaml
```

Or via Template:

```bash
oc process -f firefox-template.yaml -p VNC_PASSWORD=changeme | oc apply -f -
```

Get the URL (append `/vnc.html`):

```bash
oc get route firefox -o jsonpath='https://{.spec.host}/vnc.html{"\n"}'
```

Each deployment creates a PVC (`<app>-config`, 5Gi, mounted at `/config` as
`$HOME`), a Secret (`<app>-secret`), a Deployment (1 replica, `Recreate`), a
Service (6080) and an edge-TLS Route. `/dev/shm` is a memory-backed `emptyDir`
(1Gi), the equivalent of `podman --shm-size=1g`.

### Template parameters

| Parameter | Default | Notes |
|-----------|---------|-------|
| `APP_NAME` | `firefox` | Prefix for all resources |
| `IMAGE_NAME` | `quay.io/kenghua_yeo/firefox-nonroot:latest` | |
| `IMAGE_PULL_POLICY` | `IfNotPresent` | |
| `STORAGE_SIZE` | `5Gi` | `/config` PVC |
| `SHM_SIZE` | `1Gi` | `/dev/shm` size |
| `MEMORY_LIMIT` | `4Gi` | |
| `RESOLUTION` | `1920x1080` | Desktop size |
| `FF_OPEN_URL` | empty | Start page |
| `FF_KIOSK` | `0` | `1` starts Firefox in kiosk mode |
| `FF_CUSTOM_ARGS` | empty | Extra Firefox command-line arguments |
| `VNC_PASSWORD` | empty | Empty disables the password prompt |

## How it runs without root

- OpenShift assigns a random UID with GID 0. The image makes `/config`, `/opt`
  and `/etc/passwd` group-0 writable; `entrypoint.sh` appends a passwd entry
  for the runtime UID.
- Xvnc listens on localhost only; websockify is the sole exposed port.
- Pod and container security context: `runAsNonRoot`, `RuntimeDefault`
  seccomp, `allowPrivilegeEscalation: false`, all capabilities dropped.

## Security notes

- Firefox's own sandboxes cannot start without user namespaces or
  `CAP_SYS_CHROOT`. They are disabled via `MOZ_DISABLE_*_SANDBOX`. The container boundary is the only
  isolation, so treat the browser as untrusted.
- Set `VNC_PASSWORD` unless access to the Route is restricted elsewhere;
  otherwise anyone with the URL gets the browser.
- The Route has a 1h timeout (`haproxy.router.openshift.io/timeout`) to keep
  noVNC websockets alive.

## Status

Firefox image: built and verified running as UID 1000150000 / GID 0 with all
capabilities dropped (noVNC served, no sandbox crashes). The OpenShift
manifests have not been tested on a cluster.
