# References 
https://devpi.net/docs/devpi/devpi/stable/+d/quickstart-pypimirror.html#

devpi is a self-hosted, PyPI-compatible private package server and caching proxy.

# Seeded devpi (Podman + OpenShift)

A single-index [devpi-server](https://github.com/devpi/devpi) image. Packages from `requirements/` and `vendor/` are downloaded at **image build** and stored in the server data dir. At runtime the index stays usable offline. Missing names can still be fetched from PyPI **if** the cluster can reach the internet. Extra wheels can be dropped on `/import`.

There is one client index: `root/offline` (inherits `root/pypi`).

## Pip index URL

devpi does not serve PEP 503 `/simple` at the host root. Use:

```text
http://<host>:<port>/root/offline/+simple/
```

Examples:

```bash
# Podman, published to localhost
pip install -i http://localhost:3141/root/offline/+simple/ \
  --trusted-host localhost PACKAGE

# OpenShift in-cluster Service (HTTP)
pip install -i http://devpi.<namespace>.svc:3141/root/offline/+simple/ \
  --trusted-host devpi.<namespace>.svc PACKAGE

# OpenShift Route (TLS)
pip install -i https://devpi.apps.example.com/root/offline/+simple/ PACKAGE
```

`--extra-index-url` is not required. For HTTP, `--trusted-host` is required.

## Prepare packages

Put requirement files in `requirements/` before `podman build`:

- `*.txt` / `*.in` (pip requirements, including `-r` includes)
- `pyproject.toml` (`project.dependencies`, `optional-dependencies`, `requires-python`)

Put extra build-time artifacts in `vendor/` (`*.whl`, `*.tar.gz`, `*.zip`).

Linux **x86_64** wheels are fetched for CPython versions taken from `requires-python` and `python_version` / `python_full_version` markers. If none are found, **3.11** and **3.12** are used.

Override versions at build:

```bash
podman build --build-arg PYTHON_VERSIONS="3.10 3.11 3.12" -t local-devpi .
```

The **build host** must reach PyPI (or set `PIP_INDEX_URL` / `PIP_TRUSTED_HOST` build-args). Seeded packages do not need PyPI at runtime.

## Build and run (Podman)

Use named volumes for server data (`/data`) and drop-in artifacts (`/import`). Do not bind-mount a host folder.

```bash
podman build -t local-devpi .
podman volume create devpi-data
podman volume create devpi-import
podman run -d --replace --name local-devpi -p 3141:3141 \
  -v devpi-data:/data \
  -v devpi-import:/import \
  local-devpi
```

Copy extra wheels into the import volume (picked up on start, then every 30s):

```bash
podman cp ./package.whl local-devpi:/import/
```

Docker: `docker build -f Containerfile -t local-devpi .`

### How packages get in after the first build

| Method | What to do |
| --- | --- |
| Rebuild | Add/change files in `requirements/` or `vendor/`, rebuild and redeploy the image |
| Drop-in wheels | `podman cp` `*.whl` / `*.tar.gz` / `*.zip` into the `devpi-import` volume (`/import`; imported on start, then every 30s) |
| PyPI fallback | `pip install` a name that was not seeded; cached only if the server can reach pypi.org |

Anonymous pip install is allowed. Runtime twine/devpi-client upload is not part of the client workflow; `/import` logs in as `root` using `DEVPI_PASSWORD` (must match the password used at image seed; default `changeme`).

Set a non-default password at build **and** runtime:

```bash
podman build --build-arg DEVPI_PASSWORD=secret -t local-devpi .
podman run -d --replace --name local-devpi -p 3141:3141 \
  -e DEVPI_PASSWORD=secret \
  -v devpi-data:/data \
  -v devpi-import:/import \
  local-devpi
```

## OpenShift

1. Build and push the image to a registry your cluster can pull.
2. Edit `image:` in `deploy/openshift.yaml`.
3. Apply:

```bash
oc apply -f deploy/openshift.yaml
```

Manifests: one replica (`Recreate`), Service on port **3141**, PVC for `/data` (keeps PyPI cache and imported wheels across restarts). An empty PVC is filled from the baked seed on first start.

The included Route is optional (edge TLS). Delete that document if you only want in-cluster HTTP.

Do not scale above one replica.

## Limits

- Linux x86_64 only (not Windows, macOS, or aarch64).
- Image size follows the resolved dependency graph.
- Non-linux environment markers are ignored.
- PyPI fallback is on-demand cache, not a full mirror.
