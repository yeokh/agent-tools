#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
if [[ -z ${UPSTREAM_IMAGE:-} ]]; then
  if [[ -s image-digest.txt ]]; then UPSTREAM_IMAGE=$(cat image-digest.txt)
  else UPSTREAM_IMAGE=ghcr.io/ggml-org/llama.cpp:server; fi
fi
IMAGE=${IMAGE:-localhost/llama-cpu:offline}
CONTAINER_NAME=${CONTAINER_NAME:-llama-server}
MODEL=${MODEL:-qwen2.5-3b-instruct-q4_k_m.gguf}
MODEL_URL=${MODEL_URL:-https://huggingface.co/Qwen/Qwen2.5-3B-Instruct-GGUF/resolve/main/$MODEL}
MODEL_DIR=$PWD/models/Offline
PORT=${PORT:-8080}
THREADS=${THREADS:-4}
CTX_SIZE=${CTX_SIZE:-4096}
NETWORK=${NETWORK:-host}
BASE_URL="http://127.0.0.1:$PORT"
MODEL_SHA256=${MODEL_SHA256:-}
if [[ -z "$MODEL_SHA256" && "$MODEL_URL" == https://huggingface.co/Qwen/Qwen2.5-3B-Instruct-GGUF/resolve/main/qwen2.5-3b-instruct-q4_k_m.gguf ]]; then
  MODEL_SHA256=626b4a6678b86442240e33df819e00132d3ba7dddfe1cdc4fbb18e0a9615c62d
fi
verify_model() {
  [[ $(head -c 4 "$1") == GGUF ]] || { echo 'Invalid GGUF header' >&2; return 1; }
  if [[ -n "$MODEL_SHA256" ]]; then
    printf '%s  %s\n' "$MODEL_SHA256" "$1" | sha256sum --check -
  fi
}

case "${1:-help}" in
  download)
    mkdir -p "$MODEL_DIR"
    if [[ -s "$MODEL_DIR/$MODEL" ]]; then
      verify_model "$MODEL_DIR/$MODEL"
      echo "Already downloaded: $MODEL_DIR/$MODEL"
      exit 0
    fi
    curl --fail --location --retry 3 --continue-at - \
      --output "$MODEL_DIR/$MODEL.part" "$MODEL_URL"
    verify_model "$MODEL_DIR/$MODEL.part"
    mv -- "$MODEL_DIR/$MODEL.part" "$MODEL_DIR/$MODEL"
    ;;
  build)
    [[ -s "$MODEL_DIR/$MODEL" ]] || { echo 'Run ./llama.sh download first' >&2; exit 1; }
    verify_model "$MODEL_DIR/$MODEL"
    podman image exists "$UPSTREAM_IMAGE" || { echo "Base image missing. Load it offline or pull it first: $UPSTREAM_IMAGE" >&2; exit 1; }
    base=$(podman image inspect "$UPSTREAM_IMAGE" --format '{{index .RepoDigests 0}}')
    podman build --pull=never --network=none --format docker \
      --build-arg "BASE_IMAGE=$base" --build-arg "MODEL=$MODEL" \
      -t "$IMAGE" -f Containerfile .
    printf '%s\n' "$base" > image-digest.txt
    ;;
  start)
    if podman container exists "$CONTAINER_NAME"; then
      echo "Container $CONTAINER_NAME already exists. Use podman start $CONTAINER_NAME or ./llama.sh stop before recreating." >&2
      exit 1
    fi
    case "$NETWORK" in
      bridge) network_args=(-p "127.0.0.1:$PORT:8080"); server_host=0.0.0.0; server_port=8080 ;;
      host) network_args=(--network=host); server_host=127.0.0.1; server_port=$PORT ;;
      none) network_args=(--network=none); server_host=127.0.0.1; server_port=8080 ;;
      *) echo 'NETWORK must be bridge, host, or none' >&2; exit 1 ;;
    esac
    podman run -d --name "$CONTAINER_NAME" --pull=never \
      "${network_args[@]}" --cap-drop=all --security-opt=no-new-privileges --image-volume=ignore "$IMAGE" \
      --model "/models/$MODEL" --alias local-qwen \
      --host "$server_host" --port "$server_port" --n-gpu-layers 0 \
      --threads "$THREADS" --ctx-size "$CTX_SIZE" --parallel 1
    ;;
  test)
    ready=0
    for ((i=0; i<180; i++)); do
      if curl --noproxy '*' --fail --silent --max-time 2 "$BASE_URL/health" >/dev/null; then ready=1; break; fi
      if [[ $(podman inspect --format '{{.State.Running}}' "$CONTAINER_NAME") != true ]]; then
        podman logs --tail 50 "$CONTAINER_NAME" >&2
        exit 1
      fi
      sleep 1
    done
    [[ $ready == 1 ]] || { echo 'Server readiness timed out; inspect ./llama.sh logs' >&2; exit 1; }
    curl --noproxy '*' --fail --silent --show-error --max-time 10 "$BASE_URL/v1/models"
    printf '\n'
    response=$(curl --noproxy '*' --fail --silent --show-error --max-time 180 \
      "$BASE_URL/v1/chat/completions" -H 'Content-Type: application/json' \
      -d '{"model":"local-qwen","messages":[{"role":"user","content":"Say hello in one short sentence."}],"temperature":0,"max_tokens":32,"stream":false}')
    python3 -c 'import json,sys; r=json.load(sys.stdin); assert r["choices"][0]["message"]["content"].strip(), r; print(json.dumps(r, indent=2))' <<< "$response"
    ;;
  logs) podman logs --tail 100 "$CONTAINER_NAME" ;;
  status) podman ps -a --filter "name=^${CONTAINER_NAME}$" ;;
  stop) podman stop "$CONTAINER_NAME"; podman rm "$CONTAINER_NAME" ;;
  *) echo 'Usage: ./llama.sh {download|build|start|test|logs|status|stop}' ;;
esac
