#!/bin/bash

# Force local Qdrant for E2E runs by default. Override by running with USE_LOCAL_QDRANT=false.
export USE_LOCAL_QDRANT=${USE_LOCAL_QDRANT:-1}
# Ensure an explicit remote URL in the environment doesn't leak into tests unless provided on invocation
if [[ "${USE_LOCAL_QDRANT}" == "1" || "${USE_LOCAL_QDRANT}" =~ ^(true|yes|on)$ ]]; then
  unset QDRANT_URL
fi

bash test/test.sh
