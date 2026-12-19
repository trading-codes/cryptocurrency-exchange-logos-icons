#!/usr/bin/env bash
set -euo pipefail

if ! command -v docker >/dev/null 2>&1; then
  echo "Error: Docker CLI not found. Please install and start Docker." >&2
  exit 1
fi

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
IMAGE_NAME="crypto-exchange-icons-builder"

docker build -q -t "${IMAGE_NAME}" -f "${REPO_ROOT}/scripts/Dockerfile" "${REPO_ROOT}" >/dev/null

USER_ARGS=()
if [ "$(uname -s)" = "Linux" ]; then
  USER_ARGS=(--user "$(id -u):$(id -g)")
fi

MSYS_NO_PATHCONV=1 docker run --rm "${USER_ARGS[@]}" -v "${REPO_ROOT}:/workspace" "${IMAGE_NAME}" "$@"
