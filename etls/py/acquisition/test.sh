#!/usr/bin/env bash

set -euo pipefail

# Build and test ETL images locally.
# Default mode: per-ETL tests (builds each image and runs its test_image.sh)
# Optional --pipeline: runs the single end-to-end pipeline test script

SCRIPT_DIR="$(dirname "$(readlink -f "$0")")"
REPO_ROOT="$(readlink -f "${SCRIPT_DIR}/..")"

TAG="latest"
ONLY_PATTERNS=()
NO_CACHE=false
PLATFORM=""
SKIP_BUILD=false
PIPELINE=false
LIMIT=""  # used only with --pipeline

usage() {
  cat <<EOF
Build and test ETL Docker images locally.

Usage: $(basename "$0") [options]

Options:
  -t, --tag <tag>           Image tag to use (default: ${TAG})
      --only <pattern>      Only ETLs whose dir matches pattern (repeatable), e.g. 01_* or *_frames*
      --no-cache            Build without Docker cache
      --platform <value>    Platform for docker build (e.g. linux/amd64)
      --skip-build          Skip top-level build step (per-ETL tests may build themselves)
      --pipeline            Run end-to-end pipeline test instead of per-ETL tests
  -n, --limit <N>           Limit number of messages (only with --pipeline)
  -h, --help                Show this help and exit
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    -t|--tag)
      TAG="$2"; shift 2 ;;
    --only)
      ONLY_PATTERNS+=("$2"); shift 2 ;;
    --no-cache)
      NO_CACHE=true; shift ;;
    --platform)
      PLATFORM="$2"; shift 2 ;;
    --skip-build)
      SKIP_BUILD=true; shift ;;
    --pipeline)
      PIPELINE=true; shift ;;
    -n|--limit)
      LIMIT="$2"; shift 2 ;;
    -h|--help)
      usage; exit 0 ;;
    *)
      echo "Unknown option: $1" >&2
      usage; exit 1 ;;
  esac
done

# Discover ETL directories by presence of test_image.sh
shopt -s nullglob
ETL_DIRS=()
for dir in "${SCRIPT_DIR}"/[0-9][0-9]_*; do
  if [[ -d "$dir" && -f "$dir/test_image.sh" ]]; then
    name="$(basename "$dir")"
    ETL_DIRS+=("$name")
  fi
done
shopt -u nullglob

# Apply --only filters, if any (only relevant to per-ETL mode)
if [[ ${#ONLY_PATTERNS[@]} -gt 0 ]]; then
  filtered=()
  for etl in "${ETL_DIRS[@]}"; do
    for pat in "${ONLY_PATTERNS[@]}"; do
      if [[ "$etl" == ${pat} ]]; then
        filtered+=("$etl")
        break
      fi
    done
  done
  ETL_DIRS=("${filtered[@]}")
fi

if [[ ${#ETL_DIRS[@]} -eq 0 ]]; then
  echo "No ETL directories matched." >&2
  exit 1
fi

echo "ETLs to process: ${ETL_DIRS[*]}"

# Map ETL dir to image name
image_name_for_etl() {
  case "$1" in
    01_video-cropper) echo "orn-etl-video-cropper-py" ;;
    02_video-to-frames) echo "orn-etl-video-to-frames-py" ;;
    03_frames-to-embeddings) echo "orn-etl-frames-to-embeddings-py" ;;
    *) echo "" ;;
  esac
}

echo "[test_images] Starting local RabbitMQ and Qdrant..."
docker compose -f "$REPO_ROOT/rabbit-mq/docker-compose.yml" up -d >/dev/null
docker compose -f "$REPO_ROOT/qdrant/docker-compose.yml" up -d >/dev/null

if [[ "$SKIP_BUILD" != true ]]; then
  for etl in "${ETL_DIRS[@]}"; do
    IMG_NAME="$(image_name_for_etl "$etl")"
    if [[ -z "$IMG_NAME" ]]; then
      echo "Skipping unknown ETL dir: $etl" 1>&2
      continue
    fi
    DOCKERFILE="${SCRIPT_DIR}/${etl}/Dockerfile"
    SERVICE_DIR="etls/${etl}"
    echo "Building ${IMG_NAME}:${TAG} using ${DOCKERFILE} (context=${REPO_ROOT})"
    BUILD_OPTS=( -t "${IMG_NAME}:${TAG}" -f "$DOCKERFILE" --build-arg "SERVICE_DIR=${SERVICE_DIR}" )
    if [[ "$NO_CACHE" == true ]]; then BUILD_OPTS+=( --no-cache ); fi
    if [[ -n "$PLATFORM" ]]; then BUILD_OPTS+=( --platform "$PLATFORM" ); fi
    DOCKER_BUILDKIT=1 docker build "${BUILD_OPTS[@]}" "${REPO_ROOT}"
    echo "Built ${IMG_NAME}:${TAG}"
  done
else
  echo "Skipping top-level build (--skip-build set)."
fi

if [[ "$PIPELINE" == true ]]; then
  if [[ -n "$LIMIT" ]]; then
    LIMIT="$LIMIT" bash "$SCRIPT_DIR/test/test_e2e_pipeline.sh"
  else
    bash "$SCRIPT_DIR/test/test_e2e_pipeline.sh"
  fi
else
  for etl in "${ETL_DIRS[@]}"; do
    echo "Testing ETL: $etl"
    etl_dir="${SCRIPT_DIR}/${etl}"
    IMG_NAME="$(image_name_for_etl "$etl")"
    if [[ -z "$IMG_NAME" ]]; then
      echo "Skipping unknown ETL dir: $etl" 1>&2
      continue
    fi
    (
      cd "$etl_dir"
      IMAGE_NAME="${IMG_NAME}:${TAG}" bash ./test_image.sh
    )
    echo "Tested: $etl"
  done
  echo "All ETL images built and tested."
fi
