#!/usr/bin/env bash
# Human decision point. Read artifacts/pilot/pilot_review.md (>= 10 outputs) and
# artifacts/pilot/pilot_summary.json first, then:
#   MAX_NEW_TOKENS=4096 bash scripts/03_freeze.sh
# Add ACK_BUDGET=1 only if you accept that the pilot-based projection exceeds a cap.
ROOT="${SLURM_SUBMIT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
[ -f "$ROOT/scripts/env.sh" ] || { echo "ERROR: run or submit from the project root (cd 587-Final first). Got: $ROOT" >&2; exit 2; }
source "$ROOT/scripts/env.sh"
: "${MAX_NEW_TOKENS:?set MAX_NEW_TOKENS to the piloted cap you chose (2048, 4096 or 8192)}"
ARGS=(--max-new-tokens "$MAX_NEW_TOKENS" --reviewed)
if [ "${ACK_BUDGET:-0}" = "1" ]; then ARGS+=(--acknowledge-budget-risk); fi
$RUN freeze --config "$DEFAULT_CONFIG" "${ARGS[@]}" 2>&1 | tee logs/freeze.log
