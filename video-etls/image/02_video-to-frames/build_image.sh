#!/usr/bin/env bash

set -euo pipefail

# Resolve script directory
SCRIPT_DIR="$(dirname "$(readlink -f "$0")")"

# Load environment variables from config/.env if present
if [ -f "${SCRIPT_DIR}/config/.env" ]; then
  # shellcheck disable=SC1091
  set -a
  source "${SCRIPT_DIR}/config/.env"
  set +a
fi

# Defaults (overridable via env or flags)
: "${IMAGE_NAME:=orn-etl-video-to-frames-py}"
: "${TAG:=latest}"
: "${PLATFORM:=linux/amd64}"
NO_CACHE=false
PROGRESS=plain

# Build context mode:
# - root: build with repo root as context so shared utils can be copied by Dockerfile
# - service: build with service directory as context (faster, but no cross-service copies)
CONTEXT_MODE="root"
CUSTOM_CONTEXT=""

usage() {
  cat <<EOF
Build the 02_video-to-frames Docker image.

Usage: $(basename "$0") [options]

Options:
  -n, --name <image_name>     Image name (default: ${IMAGE_NAME})
  -t, --tag <tag>             Image tag (default: ${TAG})
  -p, --platform <platform>   Target platform, e.g. linux/amd64 (default: ${PLATFORM})
      --no-cache              Disable build cache
      --progress <mode>       Docker build progress (auto, plain, tty). Default: ${PROGRESS}
      --from-root             Use repo root as build context (default)
      --from-service          Use service dir as build context
      --context <path>        Use a custom build context path (overrides the above)
  -h, --help                  Show this help

Examples:
  $(basename "$0") --tag dev --from-root
  $(basename "$0") -n my-img -t v1 --platform linux/amd64 --no-cache
EOF
}

# Parse args
while [[ $# -gt 0 ]]; do
  case "$1" in
    -n|--name)
      IMAGE_NAME="$2"; shift 2 ;;
    -t|--tag)
      TAG="$2"; shift 2 ;;
    -p|--platform)
      PLATFORM="$2"; shift 2 ;;
    --no-cache)
      NO_CACHE=true; shift ;;
    --progress)
      PROGRESS="$2"; shift 2 ;;
    --from-root)
      CONTEXT_MODE="root"; shift ;;
    --from-service)
      CONTEXT_MODE="service"; shift ;;
    --context)
      CUSTOM_CONTEXT="$(readlink -f "$2")"; shift 2 ;;
    -h|--help)
      usage; exit 0 ;;
    *)
      echo "Unknown option: $1" >&2
      usage; exit 1 ;;
  esac
done

export DOCKER_BUILDKIT=1
export DOCKER_CLI_EXPERIMENTAL=enabled

# Determine Dockerfile path and build context
DOCKERFILE_PATH="${SCRIPT_DIR}/Dockerfile"
ROOT_DIR="$(readlink -f "${SCRIPT_DIR}/../../..")"
VIDEO_ETLS_DIR="$(readlink -f "${SCRIPT_DIR}/../..")"

if [ -n "${CUSTOM_CONTEXT}" ]; then
  BUILD_CONTEXT="${CUSTOM_CONTEXT}"
  # Infer SERVICE_DIR relative to custom context when possible
  # Fallback to service dir relative path from repo root layout
  if [[ "${BUILD_CONTEXT}" == "${ROOT_DIR}"* ]]; then
    SERVICE_DIR_ARG="video-etls/image/02_video-to-frames"
  elif [[ "${BUILD_CONTEXT}" == "${VIDEO_ETLS_DIR}"* ]]; then
    SERVICE_DIR_ARG="image/02_video-to-frames"
  elif [[ "${BUILD_CONTEXT}" == "${SCRIPT_DIR}"* ]]; then
    SERVICE_DIR_ARG="."
  else
    SERVICE_DIR_ARG="."
  fi
elif [ "${CONTEXT_MODE}" = "root" ]; then
  # Use video-etls directory as the build context to avoid sending the entire repo
  # while still allowing COPY of service files via SERVICE_DIR
  BUILD_CONTEXT="${VIDEO_ETLS_DIR}"
  SERVICE_DIR_ARG="image/02_video-to-frames"
else
  BUILD_CONTEXT="${SCRIPT_DIR}"
  SERVICE_DIR_ARG="."
fi

echo "Building image: ${IMAGE_NAME}:${TAG}"
echo "Platform: ${PLATFORM} | Progress: ${PROGRESS} | No cache: ${NO_CACHE}"
echo "Dockerfile: ${DOCKERFILE_PATH}"
echo "Build context: ${BUILD_CONTEXT}"
echo "SERVICE_DIR build-arg: ${SERVICE_DIR_ARG}"

BUILD_FLAGS=(
  --progress "${PROGRESS}"
  --platform "${PLATFORM}"
  -f "${DOCKERFILE_PATH}"
  --build-arg "SERVICE_DIR=${SERVICE_DIR_ARG}"
  --tag "${IMAGE_NAME}:${TAG}"
)

if [ "${NO_CACHE}" = true ]; then
  BUILD_FLAGS+=(--no-cache)
fi

if ! docker build "${BUILD_FLAGS[@]}" "${BUILD_CONTEXT}"; then
  echo "Error: Docker build failed" >&2
  exit 1
fi

echo "Image built successfully: ${IMAGE_NAME}:${TAG}"


