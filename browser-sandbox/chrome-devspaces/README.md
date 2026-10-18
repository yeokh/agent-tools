# Chrome in OpenShift Dev Spaces

Run Google Chrome inside an OpenShift Dev Spaces workspace, using the **Web Terminal (ttyd)** editor instead of VS Code.

Inspired by [cgruver/devspaces-chrome-sidecar](https://github.com/cgruver/devspaces-chrome-sidecar).

## How it works

```
Dev Spaces workspace pod
├── dev-tools   (Quarkus/Angular/Node/Java tools + ttyd, merged in by the Web Terminal editor)
│     └── Web Terminal on 7681  ← you work here
├── chrome      (image/Containerfile)
│     ├── Xvnc (TigerVNC) :0, VNC on localhost:5900
│     ├── Google Chrome on display :0
│     └── noVNC on 6080 (public https endpoint "tiger-vnc")
└── chrome-run  (emptyDir shared by both containers, holds the VNC password)
```

- All containers share the pod network, so Chrome reaches the dev server in `dev-tools` at `http://localhost:4200`.
- The `chrome` container starts Xvnc, Chrome and noVNC automatically when the workspace starts (`image/entrypoint.sh` calls `chrome-utils.sh --start`). There is no manual "Start Chrome" step.
- A random 10-character VNC password is generated at each start. It is written to `/run/chrome/vncsec` on the shared volume so you can read it from the terminal.
- Xvnc and the raw VNC port (5900) are bound to localhost / `exposure: none`. Only the noVNC proxy is exposed, as an OpenShift Route.

### Differences from the original project

| Original | Here |
|----------|------|
| VS Code editor, tasks to run commands | Web Terminal (ttyd) editor, run `chrome-utils.sh` from the shell |
| "Start Chrome" task | Chrome autostarts with the workspace |
| Password in the chrome container's `/tmp` | Password on a shared `chrome-run` volume, readable from the terminal |
| `chrome-utils.sh` read from `/projects` | `chrome-utils.sh` is also baked into the image |

## Files

| File | Purpose |
|------|---------|
| `devfile.yaml` | Workspace definition (pins the Web Terminal editor) |
| `chrome-utils.sh` | `--start` (in the image), `--passwd`, `--url` |
| `image/Containerfile` | Fedora + TigerVNC + noVNC + Google Chrome |
| `image/entrypoint.sh` | Arbitrary-UID passwd fix, then starts Chrome |
| `image/chrome.repo` | Google Chrome yum repository |

## 1. Build and push the sidecar image

From this folder:

```bash
podman build -t quay.io/<user>/chrome-sidecar:latest -f image/Containerfile .
podman push quay.io/<user>/chrome-sidecar:latest
```

Then set that image in the `chrome` component of `devfile.yaml` (it currently points at `quay.io/kenghua_yeo/chrome-sidecar:latest`).

## 2. Register the Web Terminal editor (once per cluster)

OpenShift Dev Spaces needs a ConfigMap in `openshift-devspaces` for custom editor definitions. The operator scans for ConfigMaps with the right labels and merges them into the dashboard.

The editor definition is in `../../devspaces/che-web-terminal-latest.yaml`.

```bash
oc create configmap custom-editor-web-terminal \
  --from-file=../../devspaces/che-web-terminal-latest.yaml \
  -n openshift-devspaces

oc label configmap custom-editor-web-terminal \
  app.kubernetes.io/part-of=che.eclipse.org \
  app.kubernetes.io/component=editor-definition \
  -n openshift-devspaces --overwrite

oc get configmap custom-editor-web-terminal -n openshift-devspaces
```

Refresh the dashboard. **Web Terminal** should appear next to VS Code. See also `../../devspaces/README-custom-devspace-editor.md`.

How the editor works: an init container copies the `ttyd` binary into a shared volume, and a `postStart` command runs it on port 7681 in the first container of the devfile (or the one marked `controller.devfile.io/merge-contribution: true`, as `dev-tools` is here). The endpoint is public HTTPS with cookie auth, so the Dev Spaces gateway authenticates you; no ttyd password is needed.

## 3. Start the workspace

```
https://<devspaces-host>/dashboard/#/load-factory?url=<repo-url>&devfilePath=<path>/devfile.yaml&che-editor=che-incubator/che-web-terminal/latest
```

## 4. Use Chrome

In the Web Terminal:

```bash
./chrome-utils.sh --passwd   # print the VNC password
./chrome-utils.sh --url      # print the noVNC URL (uses /projects/bin/oc)
```

Open the URL (or the `tiger-vnc` endpoint from the Dev Spaces dashboard, port 6080), click **Connect**, and enter the password. To test, start a dev server in the terminal (for example `ng serve` in an Angular app) and browse to `http://localhost:4200` in Chrome.

## Notes

- Not yet tested on a cluster. The sidecar was adapted from the original project, so the Chrome flags are unchanged. If Chrome fails to start under OpenShift's arbitrary UID, check `/tmp/chrome.out` in the `chrome` container; adding `--no-sandbox` to the `google-chrome` command in `chrome-utils.sh` is the usual fix.
- The shell in the Web Terminal is `/bin/sh` (set by the editor definition). Run `bash` or `zsh` for something nicer.
- The Fedora base image (`fedora:40`) is freely redistributable. The original project also has a UBI9 variant that needs a Red Hat subscription; it is not included here.
- `dev-tools` uses `quay.io/cgruver0/che/quarkus-angular-node20-java21:latest` from the original demo. Replace it with any image that suits your work.

## References

- Inspiration: https://github.com/cgruver/devspaces-chrome-sidecar
- https://eclipse.dev/che/docs/stable/administration-guide/configuring-editors-definitions/
- https://github.com/eclipse-che/che-operator/blob/main/editors-definitions/che-web-terminal-latest.yaml
