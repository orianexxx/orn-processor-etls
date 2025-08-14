#!/usr/bin/env bash

set -euo pipefail

# This script builds each ETL Docker image from the repository root
# and then cd's into each ETL folder to invoke its existing push_image.sh
# with --skip-build so we don't duplicate build logic.
#
# Usage:
#   ./test_images.sh [options]
#
# Options:
#   -t, --tag <tag>           Tag for all images (default: latest)
#   -P, --profile <name>      AWS CLI profile to use for pushes
#       --prefer-env          Prefer AWS env credentials over local profile
#       --only <pattern>      Only ETLs matching shell pattern (repeatable), e.g. "01_*" or "*_frames*"
#       --no-cache            Build without Docker cache
#       --platform <value>    docker buildx --platform value
#       --                     Pass-through for per-ETL push_image.sh after this marker
#   -h, --help                Show help
#
# Notes:
# - We build images once up-front, then call push_image.sh with --skip-build
#   to avoid relying on per-ETL build_image.sh implementations.

SCRIPT_DIR="$(dirname "$(readlink -f "$0")")"
REPO_ROOT="$(readlink -f "${SCRIPT_DIR}/..")"

TAG="latest"
CLI_AWS_PROFILE=""
PREFER_ENV=false
ONLY_PATTERNS=()
NO_CACHE=false
PLATFORM=""
PASS_ARGS=()

usage() {
  cat <<EOF
Build and push all ETL Docker images using per-ETL push_image.sh.

Usage: $(basename "$0") [options] [-- <per-etl push_image.sh extra args>]

Options:
  -t, --tag <tag>           Image tag to use (default: ${TAG})
  -P, --profile <name>      AWS CLI profile to use
      --prefer-env          Prefer AWS env credentials over local profile
      --only <pattern>      Only ETLs whose dir matches pattern (repeatable)
      --no-cache            Build without Docker cache
      --platform <value>    Platform for docker build (e.g. linux/amd64)
  -h, --help                Show this help and exit

Anything after "--" is forwarded to each push_image.sh.
EOF
}

# Parse args (support pass-through after --)
while [[ $# -gt 0 ]]; do
  case "$1" in
    -t|--tag)
      TAG="$2"; shift 2 ;;
    -P|--profile)
      CLI_AWS_PROFILE="$2"; shift 2 ;;
    --prefer-env)
      PREFER_ENV=true; shift ;;
    --only)
      ONLY_PATTERNS+=("$2"); shift 2 ;;
    --no-cache)
      NO_CACHE=true; shift ;;
    --platform)
      PLATFORM="$2"; shift 2 ;;
    -h|--help)
      usage; exit 0 ;;
    --)
      shift
      PASS_ARGS=("$@")
      break ;;
    *)
      echo "Unknown option: $1" >&2
      usage; exit 1 ;;
  esac
done

# Discover ETL directories with push_image.sh
shopt -s nullglob
ETL_DIRS=()
for dir in "${SCRIPT_DIR}"/[0-9][0-9]_*; do
  if [[ -d "$dir" && -f "$dir/push_image.sh" ]]; then
    name="$(basename "$dir")"
    ETL_DIRS+=("$name")
  fi
done
shopt -u nullglob

# Apply --only filters, if any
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

# Map ETL dir to image name used by its push_image.sh defaults
image_name_for_etl() {
  case "$1" in
    01_video-cropper) echo "orn-etl-video-cropper-py" ;;
    02_video-to-frames) echo "orn-etl-video-to-frames-py" ;;
    03_frames-to-embeddings) echo "orn-etl-frames-to-embeddings-py" ;;
    *) echo "" ;;
  esac
}

# Build all images from repo root so shared utils are included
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

# Push each image via its own push_image.sh with --skip-build
for etl in "${ETL_DIRS[@]}"; do
  echo "Pushing ETL: $etl"
  etl_dir="${SCRIPT_DIR}/${etl}"
  if [[ -n "$CLI_AWS_PROFILE" ]]; then export AWS_PROFILE="$CLI_AWS_PROFILE"; fi
  (
    cd "$etl_dir"
    push_cmd=( bash ./push_image.sh -t "$TAG" --skip-build )
    if [[ -n "$CLI_AWS_PROFILE" ]]; then
      push_cmd+=( -P "$CLI_AWS_PROFILE" )
    fi
    if [[ "$PREFER_ENV" == true ]]; then
      push_cmd+=( --prefer-env )
    fi
    if [[ ${#PASS_ARGS[@]} -gt 0 ]]; then
      push_cmd+=( -- "${PASS_ARGS[@]}" )
    fi
    "${push_cmd[@]}"
  )
  echo "Pushed: $etl"
done

echo "All ETL images built and pushed."
