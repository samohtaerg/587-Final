#!/usr/bin/env bash
#SBATCH --job-name=rlvr_analysis
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=16G
#SBATCH --time=01:00:00
#SBATCH --open-mode=append
#SBATCH --output=logs/%x_%j.out
#
# CPU-only: score -> reference analysis -> replay + controls -> failure modes -> figures and report.
# Submitted automatically by the last collection link. By hand:  sbatch scripts/05_analysis.sh
# PARTIAL=1 forces the descriptive mode; by default it is chosen from the cost ledger
# (partial if collection stopped at the physical budget cap).
ROOT="${SLURM_SUBMIT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
[ -f "$ROOT/scripts/env.sh" ] || { echo "ERROR: run or submit from the project root (cd 587-Final first). Got: $ROOT" >&2; exit 2; }
source "$ROOT/scripts/env.sh"

if [ -z "${PARTIAL:-}" ]; then
  PARTIAL=$(python - <<'PYEOF'
import glob, json, os
art = os.environ.get("ARTIFACTS", "artifacts")
stops = []
for p in glob.glob(os.path.join(art, "physical_costs*.json")):   # main ledger + parallel-lane ledgers
    stops += json.load(open(p)).get("stops", [])
print(1 if any(s.get("run", "").startswith("formal/") for s in stops) else 0)
PYEOF
)
fi
ARGS=()
if [ "$PARTIAL" = "1" ]; then ARGS+=(--partial); echo "== PARTIAL mode: descriptive analysis of the completed prefix"; fi

echo "== $(date '+%F %T') score";              $RUN score --config "$FROZEN_CONFIG"
echo "== $(date '+%F %T') reference analysis"; $RUN analyze-reference --config "$FROZEN_CONFIG" "${ARGS[@]}"
echo "== $(date '+%F %T') replay + controls"
if [ "$PARTIAL" = "1" ]; then
  $RUN replay --config "$FROZEN_CONFIG" "${ARGS[@]}" || echo "replay skipped (too little complete data)"
else
  $RUN replay --config "$FROZEN_CONFIG"
fi
echo "== $(date '+%F %T') failure modes";      $RUN failure-modes --config "$FROZEN_CONFIG" || echo "failure modes skipped"
echo "== $(date '+%F %T') report";             $RUN report --config "$FROZEN_CONFIG"
echo "== done [EXP=$EXP]: $ARTIFACTS/report.md and $ARTIFACTS/figures/"
