#!/bin/bash

# Exit on any error
set -e
set -o pipefail

# Resolve script directory for absolute paths
SCRIPT_DIR="$(dirname "$(readlink -f "$0")")"

# Load environment variables from config/.env if present (export them)
if [ -f "${SCRIPT_DIR}/config/.env" ]; then
  # shellcheck disable=SC1091
  set -a
  source "${SCRIPT_DIR}/config/.env"
  set +a
fi

# Configuration with sensible defaults, overridable via env or config/.env
: "${IMAGE_NAME:=orn-etl-frames-to-embeddings-py}"
: "${TAG:=latest}"
# Avoid slow/hanging EC2 metadata credential lookups by default
: "${AWS_EC2_METADATA_DISABLED:=true}"
export AWS_EC2_METADATA_DISABLED
# Cap AWS CLI retries to avoid long hangs
: "${AWS_MAX_ATTEMPTS:=3}"
export AWS_MAX_ATTEMPTS

# Build control
SKIP_BUILD=false
BUILD_ARGS=()

usage() {
  cat <<EOF
Push the 03_frames-to-embeddings Docker image to AWS ECR.

Usage: $(basename "$0") [options] [-- <build_image.sh options>]

Options:
  -n, --name <image_name>   Image name (default: ${IMAGE_NAME})
  -t, --tag <tag>           Image tag (default: ${TAG})
  -P, --profile <name>      AWS CLI profile to use (overrides env credentials)
      --prefer-env          Prefer AWS env credentials instead of local profile
      --skip-build          Skip building and push existing local image
  -h, --help                Show this help and exit

Pass-through:
  Anything after "--" is forwarded to build_image.sh. Examples:
    $(basename "$0") -t dev -- --no-cache --from-root -p linux/amd64

Examples:
  $(basename "$0") -t dev                 # build via build_image.sh then push
  $(basename "$0") --skip-build -t dev    # push already-built local image
EOF
}

# Parse arguments (allow forwarding to build_image.sh via --)
CLI_AWS_PROFILE=""
PREFER_ENV=false
while [[ $# -gt 0 ]]; do
  case "$1" in
    -n|--name)
      IMAGE_NAME="$2"; shift 2 ;;
    -t|--tag)
      TAG="$2"; shift 2 ;;
    -P|--profile)
      CLI_AWS_PROFILE="$2"; shift 2 ;;
    --prefer-env)
      PREFER_ENV=true; shift ;;
    --skip-build)
      SKIP_BUILD=true; shift ;;
    -h|--help)
      usage; exit 0 ;;
    --)
      shift
      BUILD_ARGS=("$@");
      break ;;
    *)
      echo "Unknown option: $1" >&2
      usage; exit 1 ;;
  esac
done

# Prefer using AWS CLI profile over static access keys
# Order of precedence: --profile flag > AWS_CLI_PROFILE > AWS_PROFILE
AWS_PROFILE_EFFECTIVE="${CLI_AWS_PROFILE:-${AWS_CLI_PROFILE:-${AWS_PROFILE:-}}}"

# Prefer local AWS profile by default; ignore env creds unless explicitly requested
if [ "${PREFER_ENV}" != true ]; then
  unset AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_SESSION_TOKEN AWS_DEFAULT_PROFILE
fi

# Build optional AWS CLI flags
AWS_FLAGS=()
if [ -n "${AWS_PROFILE_EFFECTIVE}" ]; then
  AWS_FLAGS+=(--profile "${AWS_PROFILE_EFFECTIVE}")
  export AWS_PROFILE="${AWS_PROFILE_EFFECTIVE}"
fi

# Resolve region from env or profile; fallback to us-east-1
if [ -z "${AWS_REGION:-}" ]; then
  AWS_REGION=$(aws "${AWS_FLAGS[@]}" configure get region 2>/dev/null || true)
fi
if [ -z "${AWS_REGION:-}" ]; then
  AWS_REGION="us-east-1"
fi

# Validate credentials early to avoid long hangs
echo -e "${YELLOW}Validating AWS credentials...${NC}"
if ! aws "${AWS_FLAGS[@]}" sts get-caller-identity >/dev/null 2>&1; then
  echo "Error: AWS credentials not found or invalid." >&2
  echo "Provide -P <profile> or set AWS_ACCESS_KEY_ID/AWS_SECRET_ACCESS_KEY and pass --prefer-env." >&2
  exit 1
fi

# Resolve account id using the selected profile (required)
ACCOUNT_ID="$(aws "${AWS_FLAGS[@]}" sts get-caller-identity --query Account --output text)"

ECR_REPO="${ACCOUNT_ID}.dkr.ecr.${AWS_REGION}.amazonaws.com/${IMAGE_NAME}"

# Colors for output (only if terminal supports it)
if [ -t 1 ]; then
  GREEN='\033[0;32m'
  YELLOW='\033[1;33m'
  NC='\033[0m' # No Color
else
  GREEN=''
  YELLOW=''
  NC=''
fi

# Cleanup function
cleanup() {
  echo -e "${YELLOW}Cleaning up temporary files...${NC}"
  rm -f "${SCRIPT_DIR}/${IMAGE_NAME}.tar"
  echo -e "${GREEN}Cleanup complete${NC}"
}

echo -e "${YELLOW}Starting deployment process...${NC}"

if [ -n "${AWS_PROFILE_EFFECTIVE}" ]; then
  echo -e "${YELLOW}Using AWS CLI profile: ${AWS_PROFILE_EFFECTIVE}${NC}"
fi

# Create ECR repository if it doesn't exist
if ! aws ecr describe-repositories --repository-names "${IMAGE_NAME}" --region "${AWS_REGION}" "${AWS_FLAGS[@]}" >/dev/null 2>&1; then
  echo -e "${YELLOW}Creating ECR repository...${NC}"
  if ! output=$(aws ecr create-repository --repository-name "${IMAGE_NAME}" --region "${AWS_REGION}" "${AWS_FLAGS[@]}" 2>&1); then
    # If creation failed, re-check existence (handle races or permissions)
    if aws ecr describe-repositories --repository-names "${IMAGE_NAME}" --region "${AWS_REGION}" "${AWS_FLAGS[@]}" >/dev/null 2>&1; then
      echo -e "${YELLOW}Repository already exists. Continuing...${NC}"
    else
      echo "Error creating repository: ${output}"
      exit 1
    fi
  fi
fi

# Authenticate Docker to ECR
echo -e "${YELLOW}Authenticating with ECR...${NC}"
aws ecr get-login-password --region "${AWS_REGION}" "${AWS_FLAGS[@]}" | docker login --username AWS --password-stdin "${ACCOUNT_ID}.dkr.ecr.${AWS_REGION}.amazonaws.com"

# Use BuildKit for faster, leaner builds
export DOCKER_BUILDKIT=1
export DOCKER_CLI_EXPERIMENTAL=enabled

# Optionally build Docker image using reusable script
if [ "${SKIP_BUILD}" != true ]; then
  echo -e "${YELLOW}Building Docker image via build_image.sh...${NC}"
  if [ -x "${SCRIPT_DIR}/build_image.sh" ]; then
    if ! "${SCRIPT_DIR}/build_image.sh" -n "${IMAGE_NAME}" -t "${TAG}" ${BUILD_ARGS:+"${BUILD_ARGS[@]}"}; then
      echo "Error: build_image.sh failed"
      exit 1
    fi
  else
    if ! bash "${SCRIPT_DIR}/build_image.sh" -n "${IMAGE_NAME}" -t "${TAG}" ${BUILD_ARGS:+"${BUILD_ARGS[@]}"}; then
      echo "Error: build_image.sh failed (via bash)"
      exit 1
    fi
  fi
else
  echo -e "${YELLOW}Skipping build. Will push existing local image: ${IMAGE_NAME}:${TAG}${NC}"
fi

# Tag and push image to ECR
echo -e "${YELLOW}Tagging and pushing image to ECR...${NC}"
echo -e "${YELLOW}Source image: ${IMAGE_NAME}:${TAG}${NC}"
echo -e "${YELLOW}Target image: ${ECR_REPO}:${TAG}${NC}"

# Ensure the source image exists (build if missing)
if ! docker image inspect "${IMAGE_NAME}:${TAG}" >/dev/null 2>&1; then
  echo -e "${YELLOW}Local image ${IMAGE_NAME}:${TAG} not found. Building via build_image.sh...${NC}"
  if [ -x "${SCRIPT_DIR}/build_image.sh" ]; then
    if ! "${SCRIPT_DIR}/build_image.sh" -n "${IMAGE_NAME}" -t "${TAG}" ${BUILD_ARGS:+"${BUILD_ARGS[@]}"}; then
      echo "Error: build_image.sh failed"
      exit 1
    fi
  else
    if ! bash "${SCRIPT_DIR}/build_image.sh" -n "${IMAGE_NAME}" -t "${TAG}" ${BUILD_ARGS:+"${BUILD_ARGS[@]}"}; then
      echo "Error: build_image.sh failed (via bash)"
      exit 1
    fi
  fi
  if ! docker image inspect "${IMAGE_NAME}:${TAG}" >/dev/null 2>&1; then
    echo "Error: Source image ${IMAGE_NAME}:${TAG} does not exist after build"
    exit 1
  fi
fi

# Remove any existing tags for the target image
docker rmi "${ECR_REPO}:${TAG}" 2>/dev/null || true

# Tag the image
if ! docker tag "${IMAGE_NAME}:${TAG}" "${ECR_REPO}:${TAG}"; then
  echo "Error: Failed to tag image"
  exit 1
fi

# Push with timeout (use `timeout` if available)
PUSH_TIMEOUT="${PUSH_TIMEOUT:-3000}"
echo -e "${YELLOW}Pushing image to ECR (this may take a few minutes)...${NC}"
if command -v timeout &>/dev/null; then
  timeout "${PUSH_TIMEOUT}" docker push "${ECR_REPO}:${TAG}"
  status=$?
  if [ $status -eq 124 ]; then
    echo "Error: Docker push timed out after ${PUSH_TIMEOUT}s"
    exit 1
  elif [ $status -ne 0 ]; then
    echo "Error: Failed to push image to ECR"
    exit $status
  fi
else
  echo -e "${YELLOW}Warning: 'timeout' command not found. Proceeding without timeout...${NC}"
  if ! docker push "${ECR_REPO}:${TAG}"; then
    echo "Error: Failed to push image to ECR"
    exit 1
  fi
fi

# Ensure a 'latest' tag exists when TAG is not 'latest'
if [ "${TAG}" != "latest" ]; then
  echo -e "${YELLOW}Ensuring 'latest' tag is pushed as default...${NC}"
  docker tag "${IMAGE_NAME}:${TAG}" "${ECR_REPO}:latest"
  if command -v timeout &>/dev/null; then
    timeout 3000 docker push "${ECR_REPO}:latest" || true
  else
    docker push "${ECR_REPO}:latest" || true
  fi
fi

# Clean up temporary files
cleanup

echo -e "${GREEN}Image deployment completed successfully!${NC}"



