#!/usr/bin/env bash
set -euo pipefail
options=()
if [[ -n "${BUILD_CA_FILE:-}" ]]; then
  options+=(--secret "id=build_ca,src=$BUILD_CA_FILE")
fi
docker build --platform linux/amd64 "${options[@]}" -f Dockerfile.studio -t studio-runtime .
python3 cloud_studio.py rehearsal-archive |
  docker run --rm -i --platform linux/amd64 --network none --cap-drop ALL \
    -e STUDIO_MODE=local -e STUDIO_HOME=/tmp/tests -e DRY_RUN=true \
    -e GITHUB_ACTIONS=true studio-runtime \
    sh -ec 'tar -xf -; python -m unittest -q test_studio test_cloud_studio \
      test_readiness.ReadinessTests.test_lunar_diagram_needs_explicit_direction_and_cited_evidence'
