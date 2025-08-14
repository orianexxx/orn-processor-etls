#!/bin/bash

# Exit on any error
set -e
set -o pipefail

# Resolve script directory for absolute paths
SCRIPT_DIR="$(dirname "$(readlink -f "$0")")"

# Defaults
: "${TAG:=latest}"
CLI_AWS_PROFILE=""
PREFER_ENV=false
SKIP_BUILD=false
CONTINUE_ON_ERROR=false
ONLY_PATTERNS=()
BUILD_ARGS=()

usage() {
  cat <<EOF
Push all video ETL Docker images (01...nn) to AWS ECR by delegating to each ETL's push_image.sh.

Usage: $(basename "$0") [options] [-- <per-etl push_image.sh options>]

Options:
  -t, --tag <tag>            Image tag to use for all ETLs (default: \
${TAG})
  -P, --profile <name>       AWS CLI profile to use (forwarded)
      --prefer-env           Prefer AWS env credentials over local profile (forwarded)
      --skip-build           Skip building images; just push existing ones (forwarded)
      --only <pattern>       Only run ETLs whose directory matches shell pattern (repeatable), e.g. "01_*" or "*_frames*"
      --continue-on-error    Continue pushing remaining ETLs even if one fails
  -h, --help                 Show this help and exit

Pass-through:
  Anything after "--" is forwarded to each ETL's push_image.sh. Examples:
    $(basename "$0") -t dev -- --no-cache --from-root -p linux/amd64
EOF
}

# Parse arguments (allow forwarding to ETL push_image.sh via --)
while [[ $# -gt 0 ]]; do
  case "$1" in
    -t|--tag)
      TAG="$2"; shift 2 ;;
    -P|--profile)
      CLI_AWS_PROFILE="$2"; shift 2 ;;
    --prefer-env)
      PREFER_ENV=true; shift ;;
    --skip-build)
      SKIP_BUILD=true; shift ;;
    --only)
      ONLY_PATTERNS+=("$2"); shift 2 ;;
    --continue-on-error)
      CONTINUE_ON_ERROR=true; shift ;;
    -h|--help)
      usage; exit 0 ;;
    --)
      shift
      BUILD_ARGS=("$@")
      break ;;
    *)
      echo "Unknown option: $1" >&2
      usage; exit 1 ;;
  esac
done

echo "Discovering ETL subdirectories under ${SCRIPT_DIR}..."

shopt -s nullglob
etl_dirs=()
for dir in "${SCRIPT_DIR}"/[0-9][0-9]_*; do
  # Include ETL if push_image.sh exists (invoke via bash later, so executable bit not required)
  if [[ -d "${dir}" && -f "${dir}/push_image.sh" ]]; then
    etl_dirs+=("$(basename \"${dir}\")")
  fi
Done
shopt -u nullglob

if [[ ${#etl_dirs[@]} -eq 0 ]]; then
  echo "No ETL directories with push_image.sh found."
  exit 1
fi

# Apply --only filters if provided
if [[ ${#ONLY_PATTERNS[@]} -gt 0 ]]; then
  filtered=()
  for etl in "${etl_dirs[@]}"; do
    for pat in "${ONLY_PATTERNS[@]}"; do
      if [[ "${etl}" == ${pat} ]]; then
        filtered+=("${etl}")
        break
      fi
    done
  done
  etl_dirs=("${filtered[@]}")
fi

if [[ ${#etl_dirs[@]} -eq 0 ]]; then
  echo "No ETLs matched the provided --only filter(s)."
  exit 1
fi

echo "ETLs to process: ${etl_dirs[*]}"

errors=()
for etl in "${etl_dirs[@]}"; do
  echo "----"
  echo "Pushing ETL: ${etl}"
  etl_script="${SCRIPT_DIR}/${etl}/push_image.sh"

  # Build argument list for the child script
  child_args=()
  [[ -n "${TAG}" ]] && child_args+=(-t "${TAG}")
  [[ -n "${CLI_AWS_PROFILE}" ]] && child_args+=(-P "${CLI_AWS_PROFILE}")
  [[ "${PREFER_ENV}" == true ]] && child_args+=(--prefer-env)
  [[ "${SKIP_BUILD}" == true ]] && child_args+=(--skip-build)

  if [[ ${#BUILD_ARGS[@]} -gt 0 ]]; then
    child_args+=(--)
    child_args+=("${BUILD_ARGS[@]}")
  fi

  # Invoke via bash so scripts need not be executable
  if ! bash "${etl_script}" "${child_args[@]}"; then
    echo "Failed to push ${etl}"
    errors+=("${etl}")
    if [[ "${CONTINUE_ON_ERROR}" != true ]]; then
      echo "Stopping due to error. Use --continue-on-error to keep going."
      exit 1
    fi
  fi
done

if [[ ${#errors[@]} -gt 0 ]]; then
  echo "One or more ETLs failed: ${errors[*]}"
  exit 1
fi

echo "All ETL images pushed successfully."



