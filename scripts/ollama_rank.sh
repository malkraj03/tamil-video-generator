#!/usr/bin/env bash
# Ephemeral CPU worker for GitHub-hosted Linux. Only the selected index goes to stdout.
set -euo pipefail
[[ "$(uname -sm)" == "Linux x86_64" ]]
[[ "$(df -Pk /tmp | awk 'END {print $4}')" -ge 9437184 ]]
work=$(mktemp -d)
cleanup() {
  if [[ -n "${pid:-}" ]]; then
    kill "$pid" 2>/dev/null || true
    wait "$pid" || true
  fi
  rm -r -- "$work"
}
trap cleanup EXIT
export HOME="$work" OLLAMA_HOST=127.0.0.1:11434 OLLAMA_NO_CLOUD=1
export OLLAMA_MODELS="$work/models"
if curl -s --max-time 2 "http://$OLLAMA_HOST/" >/dev/null; then exit 1; fi
curl -fsSL --max-time 150 --proto '=https' \
  https://github.com/ollama/ollama/releases/download/v0.24.0/ollama-linux-amd64.tar.zst \
  -o "$work/ollama.tar.zst"
echo "15c5f8d66ba06e0d3b4719df8868612dbd66e14e82760929bb3552e1657cdcdb  $work/ollama.tar.zst" | sha256sum -c - >&2
tar --zstd -xf "$work/ollama.tar.zst" -C "$work" --exclude='*/cuda*' --exclude='*/vulkan*'
rm "$work/ollama.tar.zst"
"$work/bin/ollama" serve </dev/null >"$work/server.log" 2>&1 &
pid=$!
for i in {1..20}; do
  kill -0 "$pid"
  if curl -fsS "http://$OLLAMA_HOST/api/version" >/dev/null 2>&1; then break; fi
  sleep 1
done
"$work/bin/ollama" pull qwen3:8b </dev/null >"$work/pull.log" 2>&1
python -I ollama_leads.py
