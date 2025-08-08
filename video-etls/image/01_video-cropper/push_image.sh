#!/bin/bash

# Exit on any error
set -e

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
: "${IMAGE_NAME:=orn-etl-video-cropper-py}"
: "${AWS_REGION:=us-east-1}"
: "${ACCOUNT_ID:=$(aws sts get-caller-identity --query Account --output text 2>/dev/null || echo 509399609859)}"
: "${TAG:=latest}"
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

# Create ECR repository if it doesn't exist
if ! aws ecr describe-repositories --repository-names "${IMAGE_NAME}" --region "${AWS_REGION}" 2>/dev/null; then
  echo -e "${YELLOW}Creating ECR repository...${NC}"
  aws ecr create-repository --repository-name "${IMAGE_NAME}" --region "${AWS_REGION}"
fi

# Authenticate Docker to ECR
echo -e "${YELLOW}Authenticating with ECR...${NC}"
aws ecr get-login-password --region "${AWS_REGION}" | docker login --username AWS --password-stdin "${ACCOUNT_ID}.dkr.ecr.${AWS_REGION}.amazonaws.com"

# Force Docker to build in the right AWS ECR format
export DOCKER_BUILDKIT=0
export DOCKER_CLI_EXPERIMENTAL=enabled

# Build Docker image (defaults to latest tag)
echo -e "${YELLOW}Building Docker image...${NC}"
if ! docker build --platform linux/amd64 --tag "${IMAGE_NAME}:${TAG}" "${SCRIPT_DIR}"; then
  echo "Error: Docker build failed"
  exit 1
fi

# Save Docker image to tar file
echo -e "${YELLOW}Saving Docker image to tar file...${NC}"
if ! docker save -o "${SCRIPT_DIR}/${IMAGE_NAME}.tar" "${IMAGE_NAME}:${TAG}"; then
  echo "Error: Failed to save Docker image"
  exit 1
fi

# Remove local Docker image to ensure a clean load
echo -e "${YELLOW}Removing local Docker image...${NC}"
docker rmi "${IMAGE_NAME}:${TAG}" || true

# Load Docker image from tar file
echo -e "${YELLOW}Loading Docker image from tar file...${NC}"
if ! docker load -i "${SCRIPT_DIR}/${IMAGE_NAME}.tar"; then
  echo "Error: Failed to load Docker image"
  exit 1
fi

# Tag and push image to ECR
echo -e "${YELLOW}Tagging and pushing image to ECR...${NC}"
echo -e "${YELLOW}Source image: ${IMAGE_NAME}:${TAG}${NC}"
echo -e "${YELLOW}Target image: ${ECR_REPO}:${TAG}${NC}"

# Ensure the source image exists
if ! docker image inspect "${IMAGE_NAME}:${TAG}" >/dev/null 2>&1; then
  echo "Error: Source image ${IMAGE_NAME}:${TAG} does not exist"
  exit 1
fi

# Remove any existing tags for the target image
docker rmi "${ECR_REPO}:${TAG}" 2>/dev/null || true

# Tag the image
if ! docker tag "${IMAGE_NAME}:${TAG}" "${ECR_REPO}:${TAG}"; then
  echo "Error: Failed to tag image"
  exit 1
fi

# Push with timeout (use `timeout` if available)
echo -e "${YELLOW}Pushing image to ECR (this may take a few minutes)...${NC}"
if command -v timeout &>/dev/null; then
  timeout 3000 docker push "${ECR_REPO}:${TAG}"
  status=$?
  if [ $status -eq 124 ]; then
    echo "Error: Docker push timed out after 50 minutes"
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
