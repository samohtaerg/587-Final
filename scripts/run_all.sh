#!/usr/bin/env bash
#SBATCH --job-name=rlvr_all
#SBATCH --gres=gpu:1
#SBATCH --time=48:00:00
#SBATCH --mem=48G
#SBATCH --output=logs/%x_%j.out
# account: set SBATCH_ACCOUNT in ~/.bashrc (see README) or pass sbatch --account=...
# Master script. Run it twice:
#   1st run (no configs/frozen.yaml yet): preflight + pilot, then stops for the human review/freeze step.
#   after `MAX_NEW_TOKENS=... bash scripts/03_freeze.sh`:
#   2nd run: collect audit + reference -> score -> reference analysis -> replay/control -> figures + report.
# Every stage resumes, so re-running after a timeout continues where it stopped.
ROOT="${SLURM_SUBMIT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
[ -f "$ROOT/scripts/env.sh" ] || { echo "ERROR: run or submit from the project root (cd 587-Final first). Got: $ROOT" >&2; exit 2; }
source "$ROOT/scripts/env.sh"
S="$PROJECT_ROOT/scripts"

bash "$S/01_preflight.sh"

if [ ! -f "$FROZEN_CONFIG" ]; then
  bash "$S/02_pilot.sh"
  cat <<MSG

Pilot finished. Before any formal generation:
  1. read artifacts/pilot/pilot_review.md and artifacts/pilot/pilot_summary.json
  2. if truncation > 5%:  PILOT_ROUND=2 PILOT_MAX_NEW_TOKENS=8192 bash scripts/02_pilot.sh
  3. freeze:              MAX_NEW_TOKENS=4096 bash scripts/03_freeze.sh
  4. run this script again.
MSG
  exit 0
fi

PARTIAL=0
for stage in 04_collect_audit.sh 05_collect_reference.sh; do
  set +e
  bash "$S/$stage"
  rc=$?
  set -e
  if [ "$rc" -eq 3 ]; then
    echo "Physical budget cap reached during $stage: continuing with a PARTIAL descriptive analysis."
    PARTIAL=1
    break
  elif [ "$rc" -ne 0 ]; then
    echo "$stage failed with exit code $rc"; exit "$rc"
  fi
done

bash "$S/06_score.sh"
PARTIAL=$PARTIAL bash "$S/07_analyze_reference.sh"
if [ "$PARTIAL" = "1" ]; then
  PARTIAL=1 bash "$S/08_replay.sh" || echo "replay skipped (too little complete data for a partial replay)"
else
  bash "$S/08_replay.sh"
fi
bash "$S/09_report.sh"
echo "Done: artifacts/report.md and artifacts/figures/"
