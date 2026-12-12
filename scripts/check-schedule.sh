#!/usr/bin/env bash
# Also runnable from an independent cron host; never dispatches a publication.
set -euo pipefail
repo=${1:?Usage: check-schedule.sh OWNER/REPO [--repair] [workflow.yml]}
mode=${2:---check}
[[ "$mode" == --check || "$mode" == --repair ]] || exit 2
workflows=(generate_video.yml schedule-health.yml)
if [[ -n "${3:-}" ]]; then workflows=("$3"); fi
failed=0
for workflow in "${workflows[@]}"; do
  route="repos/$repo/actions/workflows/$workflow"
  state=$(gh api "$route" --jq '.state')
  if [[ "$state" == disabled_inactivity && "$mode" == --repair ]]; then
    gh api --method PUT "$route/enable" >/dev/null
    state=$(gh api "$route" --jq '.state')
  fi
  printf '%s: %s\n' "$workflow" "$state"
  if [[ "$state" != active ]]; then failed=1; fi
done
exit "$failed"
