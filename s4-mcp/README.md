# S4 — Super Simple Storage Service

A single-container S3-compatible object storage server built on [S4](https://github.com/rh-aiservices-bu/s4), designed for:

- **Disconnected / air-gapped environments** — seed `vendor/` at build (like devpi); runtime stays offline
- **Development and POC environments** — no Ceph cluster required; all data stored on a regular filesystem
- **OpenShift DevSpaces** — runs under restricted-v2 SCC with an arbitrary injected UID
- **Standalone use** — works with plain `podman run`
- **Full S3 API compatibility** — works with `aws` CLI, `boto3`, `s5cmd`, and any S3-compatible client

quay.io/kenghua_yeo/s4-mcp:latest

It combines **Ceph RADOS Gateway (RGW)** with a POSIX filesystem backend and a **React/Node.js management UI**, all in one container.

---

## Quick Start

### Build

podman image search quay.io/kenghua_yeo/s4-mcp 

The **build host** needs UBI repos. GitHub, npm, PyPI, and the Ceph Reef yum repo are only needed for files not already in `vendor/`. Runtime does not contact the network.

```bash
# Standard build — fetches s4 source, npm packages, s5cmd, supervisor, ceph-radosgw:
podman build -t quay.io/kenghua_yeo/s4-mcp:latest .

# Pin a specific s4 release:
podman build --build-arg S4_VERSION=0.3.2 -t quay.io/kenghua_yeo/s4-mcp:latest .
```

### Disconnected / Air-gapped Build

On a connected machine, populate `vendor/` (same pattern as `devpi/vendor/`):

```bash
./scripts/fetch-vendor.sh
```

That writes `s4-src.tar.gz`, `s5cmd.tar.gz`, `ceph-release.asc`, `pip/*.whl`, and `npm-cache.tar.gz` (if `npm` is on the host). Copy the tree to the disconnected build host. No Containerfile edits:

```bash
podman build -t quay.io/kenghua_yeo/s4-mcp:latest .
```

`ceph-radosgw` still comes from yum. Mirror Reef for el9 and point the build at it:

```bash
podman build \
  --build-arg CEPH_REPO_BASE=https://mirror.example.com/ceph/rpm-reef/el9 \
  --build-arg NPM_REGISTRY=https://npm.example.com \
  --build-arg PIP_INDEX_URL=https://pypi.example.com/simple \
  --build-arg PIP_TRUSTED_HOST=pypi.example.com \
  -t quay.io/kenghua_yeo/s4-mcp:latest .
```

### Run Standalone

```bash
# Default credentials (s4admin / s4secret), no UI auth:
podman run --rm -p 5000:5000 -p 7480:7480 -p 8000:8000 \
  -v s4-data:/var/lib/ceph/radosgw \
  quay.io/kenghua_yeo/s4-mcp:latest

# Default credentials
| Access Key (`AWS_ACCESS_KEY_ID`) | `s4admin` |
| Secret Key (`AWS_SECRET_ACCESS_KEY`) | `s4secret` |


# Custom credentials + UI authentication:
podman run --rm -p 5000:5000 -p 7480:7480 -p 8000:8000 \
  -e AWS_ACCESS_KEY_ID=mykey \
  -e AWS_SECRET_ACCESS_KEY=mysecret \
  -e UI_USERNAME=admin \
  -e UI_PASSWORD=changeme \
  -e COOKIE_REQUIRE_HTTPS=false \
  -v s4-data:/var/lib/ceph/radosgw \
  quay.io/kenghua_yeo/s4-mcp:latest
```

### Default credentials

| | Default |
|---|---|
| Access Key (`AWS_ACCESS_KEY_ID`) | `s4admin` |
| Secret Key (`AWS_SECRET_ACCESS_KEY`) | `s4secret` |

Defaults apply to Podman/standalone runs. The admin user is created on **first run** of a data
volume and is not updated afterwards; to change credentials, recreate the volume. The OpenShift
template generates a random secret key instead (stored in secret `s4-secret`). Change the
defaults for anything beyond local testing.

### Use the S3 API

```bash
export AWS_ACCESS_KEY_ID=s4admin
export AWS_SECRET_ACCESS_KEY=s4secret
export AWS_ENDPOINT_URL=http://localhost:7480

# AWS CLI
aws s3 mb s3://my-bucket
aws s3 cp myfile.txt s3://my-bucket/

# s5cmd (bundled in the image)
podman exec <container> s5cmd ls
```

### Open the Web UI

Navigate to [http://localhost:5000](http://localhost:5000).

---

## Environment Variables

| Variable | Default | Description |
|---|---|---|
| `AWS_ACCESS_KEY_ID` | `s4admin` | S3 admin access key ID |
| `AWS_SECRET_ACCESS_KEY` | `s4secret` | S3 admin secret access key |
| `AWS_DEFAULT_REGION` | `us-east-1` | S3 region |
| `AWS_S3_ENDPOINT` | `http://localhost:7480` | Internal RGW endpoint (keep localhost) |
| `PORT` | `5000` | Web UI listen port |
| `UI_USERNAME` | `""` | Web UI login username (empty = no auth) |
| `UI_PASSWORD` | `""` | Web UI login password (empty = no auth) |
| `JWT_SECRET` | `""` | JWT signing secret (auto-generated if empty) |
| `JWT_EXPIRATION_HOURS` | `8` | JWT token lifetime |
| `COOKIE_REQUIRE_HTTPS` | `true` | Require HTTPS for session cookies (set `false` for local dev) |
| `LOCAL_STORAGE_PATHS` | `""` | Comma-separated paths to expose in file browser |
| `MAX_FILE_SIZE_GB` | `20` | Maximum single-file upload size (GB) |
| `MAX_CONCURRENT_TRANSFERS` | `2` | Maximum parallel transfers |

---

## Seeded Buckets + MCP Server

On start the image creates buckets from `/opt/seed/<bucket>/**` (idempotent; a `.seeded` marker
prevents re-seeding, `SEED_FORCE=true` overrides) and serves an S3 MCP server on port 8000.

The sample jobs ship in this repo under `seed/` and are baked into the image — no extra step is needed. To refresh `seed/` from the source jobs (layout read by `pydantic_agent.py`):

```bash
./scripts/stage-seed.sh [SRC_JOBS_DIR] [AGENTS_MD]
# -> seed/agent-jobs/jobs/<job-id>/{agent,input}/   + seed/agent-jobs/shared/
podman build -t quay.io/kenghua_yeo/s4-mcp:latest .
```

Override the seed at run time with `-v ./my-seed:/opt/seed:ro`. Set `-e MCP_READONLY=true` if
consuming agents must not modify objects.

```bash
# Default (baked-in) seed
podman run -d --name s4 -p 5000:5000 -p 7480:7480 -p 8000:8000 \
  -v s4-data:/var/lib/ceph/radosgw \
  quay.io/kenghua_yeo/s4-mcp:latest

# Mount the repo seed/ (one dir per bucket: seed/<bucket>/...), re-seed on start, read-only MCP
podman run -d --name s4 -p 5000:5000 -p 7480:7480 -p 8000:8000 \
  -v s4-data:/var/lib/ceph/radosgw \
  -v ./seed:/opt/seed:ro \
  -e SEED_FORCE=true \
  -e MCP_READONLY=true \
  quay.io/kenghua_yeo/s4-mcp:latest
```

Verify (wait ~45 s after start). Run inside the container — host port forwarding may not work (e.g. WSL):

```bash
podman exec s4 curl -s localhost:8000/health                       # -> ok
podman logs s4 2>&1 | grep -E '\[seed\]|s4-mcp'                    # seeded 74 objects, mcp listening
podman exec s4 curl -s -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' localhost:8000/mcp \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"list_jobs","arguments":{}}}'
```

Expected: 15 jobs (e.g. `log-analysis`, `analyse-titanic-csv`) under `s3://agent-jobs/jobs/<job-id>/{agent,input}/`.

To register the server with an AI agent/client, give it the prompt in
[`skills/s4-mcp-client-setup/SKILL.md`](skills/s4-mcp-client-setup/SKILL.md) (run on the client machine).

Run an agent job against it (results go to `jobs/<job-id>/output/`; read back with
`list_objects` / `get_object`):

```bash
podman run -d --name s4 -p 7480:7480 -p 8000:8000 quay.io/kenghua_yeo/s4-mcp:latest
S3_BUCKET=agent-jobs JOB_ID=log-analysis AWS_ENDPOINT_URL=http://localhost:7480 \
AWS_ACCESS_KEY_ID=s4admin AWS_SECRET_ACCESS_KEY=s4secret python -m pydantic_agent
```

MCP endpoint `http://localhost:8000/mcp` (streamable HTTP, stateless, no auth — keep it on a
trusted network). Tools: `list_buckets`, `list_objects`, `get_object`, `list_jobs`, `get_job`,
and (unless `MCP_READONLY=true`) `put_object`, `delete_object`. `bucket` defaults to `S3_BUCKET`.

| Variable | Default | Description |
|---|---|---|
| `MCP_PORT` | `8000` | MCP listen port |
| `MCP_READONLY` | `false` | Hide write tools |
| `S3_BUCKET` / `S3_PREFIX` | `agent-jobs` / `jobs` | Default bucket and job prefix |
| `SEED_DIR` / `SEED_FORCE` | `/opt/seed` / `false` | Seed source / force re-upload |

---

## Architecture

Processes under **supervisord** (plus a one-shot `seed` job):

| Process | Port | Description |
|---|---|---|
| `radosgw` | 7480 | Ceph RGW daemon — S3-compatible API with POSIX+SQLite backend |
| `nodejs` | 5000 | Node.js/Fastify server — serves the React UI and proxies S3 operations |
| `mcp` | 8000 | S3 MCP server (`/mcp`, `/health`) |
| `seed` | — | One-shot: creates buckets from `/opt/seed` at startup, then exits (not a service) |

All processes log to stdout/stderr, visible via `podman logs`.

### Exposed services and ports

One container, three services, three ports:

| Port | Service | Authentication |
|---|---|---|
| 7480 | S3 API | Access key + secret (`AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY`) |
| 5000 | Web management UI | Optional login (`UI_USERNAME` / `UI_PASSWORD`) |
| 8000 | MCP server | None — restrict to a trusted network |

- **Podman:** publish each port with `-p` (see Run Standalone; add `-p 8000:8000`).
- **OpenShift:** one Service (`s4`) exposes all three ports; the template creates three
  edge-TLS Routes: `s4-ui`, `s4-s3`, `s4-mcp`. Drop `s4-mcp` if agents only call the MCP
  server in-cluster at `s4.<ns>.svc:8000`.

### Ceph configuration note

This image uses Ceph 18 (Reef) packages with the **POSIX filter** (`rgw filter = posix`) and the **dbstore** metadata backend. No Ceph monitors, OSDs, or cluster setup are required — all data is stored as ordinary files under `/var/lib/ceph/radosgw/`.

---

## OpenShift Deployment

Build and push the image to the internal registry first. One replica only (`Recreate`).

### Developer Catalog

Install the template cluster-wide (appears under Developer → +Add → Developer Catalog):

```bash
oc create -n openshift -f deploy/s4-template.yaml
```

Then instantiate from the catalog, or:

```bash
oc new-app --template=s4 \
  -p IMAGE_NAME=quay.io/kenghua_yeo/s4-mcp:latest
```

Process without adding to the catalog:

```bash
oc new-app -f deploy/s4-template.yaml \
  -p IMAGE_NAME=quay.io/kenghua_yeo/s4-mcp:latest
```

```bash
oc get route s4-ui -o jsonpath='{.spec.host}'
S3_HOST=$(oc get route s4-s3 -o jsonpath='{.spec.host}')
export AWS_ENDPOINT_URL="https://${S3_HOST}"

# MCP server: https://$(oc get route s4-mcp -o jsonpath='{.spec.host}')/mcp
```

The UI Route terminates TLS; `COOKIE_REQUIRE_HTTPS` defaults to `true`. Raw manifests (no parameters) are in `deploy/openshift.yaml`.

### Set credentials via Secret

```bash
oc create secret generic s4-secret \
  --from-literal=AWS_ACCESS_KEY_ID=s4admin \
  --from-literal=AWS_SECRET_ACCESS_KEY=changeme \
  --from-literal=UI_USERNAME=admin \
  --from-literal=UI_PASSWORD=changeme \
  --dry-run=client -o yaml | oc apply -f -
```

### Enable local filesystem browser (optional)

Uncomment the optional local-storage PVC and volume mount in `deploy/openshift.yaml`, then:

```bash
oc set env deployment/s4 LOCAL_STORAGE_PATHS=/opt/app-root/src/data
```

---

## OpenShift DevSpaces

To include S4 as a component in a DevSpaces workspace:

```bash
oc devspaces workspace create --devfile deploy/devfile.yaml
```

Or register `deploy/devfile.yaml` in the DevSpaces dashboard.

---

## Directory Structure

```
s4-mcp/
├── Containerfile              # Multi-stage build: ubi9/nodejs-24
├── entrypoint.sh              # Startup script (first-run user creation → supervisord)
├── ceph.conf                  # Ceph RGW configuration (POSIX filter + dbstore backend)
├── supervisord.conf           # Process supervisor config (radosgw + nodejs)
├── scripts/fetch-vendor.sh    # Download source, npm cache, s5cmd, pip wheels
├── vendor/                    # Optional disconnected-build artifacts
└── deploy/
    ├── s4-template.yaml       # OpenShift Template (Developer Catalog)
    ├── openshift.yaml         # Raw manifests (no parameters)
    └── devfile.yaml           # OpenShift DevSpaces devfile
```
