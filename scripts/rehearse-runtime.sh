#!/usr/bin/env bash
set -euo pipefail
options=()
if [[ -n "${BUILD_CA_FILE:-}" ]]; then
  options+=(--secret "id=build_ca,src=$BUILD_CA_FILE")
fi
docker build --platform linux/amd64 "${options[@]}" -f Dockerfile.studio -t studio-runtime .
git archive HEAD -- '*.py' assets/fonts animation config.json |
  docker run --rm -i --platform linux/amd64 --network none --cap-drop ALL \
    -e STUDIO_MODE=local -e STUDIO_HOME=/tmp/tests -e DRY_RUN=true \
    -e GITHUB_ACTIONS=true studio-runtime \
    sh -ec 'tar -xf -; python -m unittest test_studio test_cloud_studio -q'
