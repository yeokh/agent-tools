# Self-contained CPU llama.cpp server

The image contains llama-server and Qwen2.5-3B-Instruct Q4_K_M GGUF weights. Running it requires no external model directory, Podman volume, PVC, model download, or custom Podman network. It is suitable for transfer to a disconnected OpenShift environment.

## Build

Prerequisites: Podman, Bash, curl, sha256sum, and Python 3 for the smoke test. Allow roughly 4–6 GiB of available RAM and space for the model and image layers.

The GGUF is already downloaded under `models/Offline/`, and the base image is cached locally. Build without Internet access:

```bash
./llama.sh build
```

The build checks the model SHA-256 and uses `--pull=never --network=none`. The Containerfile copies the GGUF into `/models/` as a world-readable image layer. The default image is `localhost/llama-cpu:offline`. The base image digest is recorded in `image-digest.txt`.

On a fresh connected build machine, fetch the inputs once before building:

```bash
./llama.sh download
podman pull "$(cat image-digest.txt)"
./llama.sh build
```

For an entirely disconnected build machine, transfer the GGUF and use `podman save` / `podman load` to transfer the base image first. No package installation or source compilation occurs during the build.

## Run on WSL

```bash
./llama.sh start
./llama.sh test
```

The launcher uses the local image with `--pull=never`, no `-v` or `--mount`, and host networking for WSL. The API binds to `127.0.0.1:8080`. Host networking does not block Internet access; this image needs no Internet to serve requests. Network access restrictions are controlled by the deployment environment.

A standalone command equivalent to the default launcher is:

```bash
podman run -d --name llama-server --pull=never \
  --network=host --cap-drop=all --security-opt=no-new-privileges \
  --image-volume=ignore localhost/llama-cpu:offline \
  --model /models/qwen2.5-3b-instruct-q4_k_m.gguf \
  --alias local-qwen --host 127.0.0.1 --port 8080 \
  --n-gpu-layers 0 --threads 4 --ctx-size 4096 --parallel 1
```

podman run --rm -it --name offline-server --pull=never -p 8080:8080  --cap-drop=all --security-opt=no-new-privileges --image-volume=ignore localhost/llama-cpu:offline       --model "/models/qwen2.5-3b-instruct-q4_k_m.gguf" --alias local-qwen  --port 8080 --n-gpu-layers 0       --threads 4 --ctx-size 4096 --parallel 1


For a completely network-disabled container, use `NETWORK=none ./llama.sh start`. That mode also prevents host API access; validate it with `podman exec llama-server curl --fail http://127.0.0.1:8080/health`. On other Linux hosts, `NETWORK=bridge ./llama.sh start` publishes port 8080 on host localhost using the default Podman network. The launcher never creates networks.

## API

Base URL: `http://127.0.0.1:8080/v1`  
Model name: `local-qwen`  
Authentication: disabled; use a dummy key if your client requires one.

```bash
curl --fail http://127.0.0.1:8080/health
curl --fail http://127.0.0.1:8080/v1/models
curl --fail http://127.0.0.1:8080/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model":"local-qwen","messages":[{"role":"user","content":"Explain containers in three sentences."}],"max_tokens":128,"stream":false}'
```

Example with a system prompt, asking for an explanation of an AI agent in at most three sentences (Bash/WSL):

```bash
curl http://127.0.0.1:8080/v1/chat/completions -H "Content-Type: application/json" -d '{"model": "local-qwen", "messages": [ { "role": "system", "content": "You are a helpful assistant." }, { "role": "user", "content": "Please explain AI agent in max 3 sentences." } ], "temperature": 0.7 }'
```

For Windows PowerShell, use `curl.exe` and pipe the JSON through stdin to preserve its quoting:

```powershell
'{"model": "local-qwen", "messages": [ { "role": "system", "content": "You are a helpful assistant." }, { "role": "user", "content": "Please explain AI agent in max 3 sentences." } ], "temperature": 0.7 }' |
    curl.exe --fail-with-body --silent --show-error `
        http://127.0.0.1:8080/v1/chat/completions `
        -H "Content-Type: application/json" `
        --data-binary "@-"
```

## Lifecycle and configuration

```bash
./llama.sh logs
./llama.sh status
./llama.sh stop
THREADS=8 CTX_SIZE=2048 ./llama.sh start
```

`stop` stops and removes only the container. The image, its embedded model, and the original model download remain. The previous `llama-models` volume is no longer used. There is no automatic startup after reboot.

Overrides: `UPSTREAM_IMAGE`, `IMAGE`, `CONTAINER_NAME`, `MODEL`, `MODEL_URL`, `MODEL_SHA256`, `PORT`, `THREADS`, `CTX_SIZE`, and `NETWORK` (`host`, `bridge`, or `none`). Model downloads and build inputs live in `models/Offline/`. Changing the model requires rebuilding the image. When using another model, supply its `MODEL` filename to both `build` and `start`, or override the model path in the container arguments.

## Transfer to disconnected OpenShift

Save the complete image, including the GGUF layer:

```bash
podman save --format oci-archive -o llama-cpu-offline.tar localhost/llama-cpu:offline
```

Transfer the archive through your approved offline process, load it on a machine that can reach the disconnected registry, then tag and push it:

```bash
podman load -i llama-cpu-offline.tar
podman tag localhost/llama-cpu:offline REGISTRY/PROJECT/llama-cpu:offline
podman push REGISTRY/PROJECT/llama-cpu:offline
```

Replace `REGISTRY/PROJECT` with your internal registry destination. Deploy `openshift.yaml` after replacing its image reference. No volumes or PVCs are used. The image defaults to UID 1001 and the model is readable by an arbitrary OpenShift-assigned UID. Port 8080 needs no root privileges.

After updating the image reference in `openshift.yaml`, select your existing OpenShift project and deploy:

```bash
oc project YOUR_PROJECT
oc apply -f openshift.yaml
oc rollout status deployment/llama-server --timeout=300s
oc get pods -l app=llama-server
```

To test the API locally without creating a Route, keep this running in another terminal:

```bash
oc port-forward service/llama-server 8080:8080
```

Then use the curl examples above. The Deployment uses one replica and the `Recreate` update strategy so updates do not require memory for two model instances. The Service exposes port 8080 inside the cluster. No namespace, Route, registry credentials, or network policy is created.

The manifest creates a Deployment and Service only. It uses normal cluster networking, not host networking. It does not create any network or egress policy; use the disconnected cluster's existing network controls. Bundling the model removes runtime Internet dependencies but does not itself enforce an egress firewall. The API is unauthenticated; expose it according to your environment's access controls.

## HTTPS Route on OpenShift

The optional `openshift-route.yaml` exposes the existing `llama-server` Service. Apply it in the same project as the Deployment:

```bash
oc apply -f openshift-route.yaml
oc get route llama-server
ROUTE_HOST=$(oc get route llama-server -o jsonpath='{.spec.host}')
curl --fail "https://$ROUTE_HOST/health"
curl --fail "https://$ROUTE_HOST/v1/models"
```

OpenShift assigns a hostname under its ingress domain. The Route uses edge TLS termination and the ingress controller's default certificate. HTTP requests redirect to HTTPS; router-to-pod traffic remains HTTP on Service port `http` (8080). This requires no image rebuild or application TLS configuration. The 600-second router timeout allows for slower CPU inference; it is an inactivity timeout, not a guarantee that every request completes within ten minutes. Use `curl --cacert /path/to/ingress-ca.pem` if the ingress certificate's CA is not already trusted. For a custom hostname, set `spec.host` and arrange a matching certificate and DNS record.

HTTPS provides transport encryption, not authentication. The deployment currently has no API key. To require one without embedding credentials in the image or mounting files, create an OpenShift Secret whose environment-variable key is `LLAMA_API_KEY`, then reference it from the Deployment:

```yaml
# Add to spec.template.spec.containers[0] in openshift.yaml.
env:
  - name: LLAMA_API_KEY
    valueFrom:
      secretKeyRef:
        name: llama-api-key
        key: LLAMA_API_KEY
```

Create `llama-api-key` with a generated credential through your usual Secret-management process before applying that Deployment change. API clients then send `Authorization: Bearer YOUR_API_KEY`. Never commit the credential to the image or YAML. Restrict `LLAMA_ARG_CORS_ORIGINS` to the browser application's exact origin if browser clients are used; CORS restrictions do not replace authentication. These are optional deployment changes, not enabled by the Route manifest.

## Review of the supplied startup log

- `LLAMA_ARG_HOST` / `LLAMA_ARG_PORT` overridden: the image sets defaults; explicit Deployment arguments take precedence. No correction is required.
- No usable GPU: expected for this CPU image. Keep the existing CPU configuration; a GPU build is unnecessary.
- No API key and CORS allows all origins: review access before exposing the endpoint. Use an API key or an existing authentication gateway, and configure browser origins as needed.
- Control-looking token `128247`: the loader reports that it overrides the token type. The model subsequently loads successfully, so the log alone does not justify changing the GGUF or token IDs. Investigate if replies show broken stop behavior or leaked special tokens.
- `model loaded`, four threads, one slot, and 4096 context tokens: the observed initialization matches the intended configuration.

No amendment to the working CPU/model settings is required by this log. The Route is a separate resource, and authentication can be added through the Deployment without rebuilding the image.

## Sources

- [Upstream container images](https://github.com/ggml-org/llama.cpp/blob/master/docs/docker.md)
- [Server flags and API](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md)
- [Qwen model and license](https://huggingface.co/Qwen/Qwen2.5-3B-Instruct-GGUF)
- [OpenShift Route configuration and TLS termination](https://docs.redhat.com/en/documentation/openshift_container_platform/4.12/html/networking/configuring-routes)
