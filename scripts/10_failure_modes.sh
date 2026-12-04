#!/usr/bin/env bash
#SBATCH --job-name=rlvr_failure_modes
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=2
#SBATCH --mem=16G
#SBATCH --time=00:30:00
#SBATCH --open-mode=append
#SBATCH --output=logs/%x_%j.out
#
# CPU-only follow-up on finished formal data: why each model fails, then the report again
# (section 4c). Reads artifacts/scores.parquet, the question pools and the raw outputs; no GPU.
#   sbatch scripts/10_failure_modes.sh
# Writes artifacts/failure_modes.{json,md}, artifacts/failure_examples.md, artifacts/report.md.
ROOT="${SLURM_SUBMIT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
[ -f "$ROOT/scripts/env.sh" ] || { echo "ERROR: run or submit from the project root (cd 587-Final first). Got: $ROOT" >&2; exit 2; }
source "$ROOT/scripts/env.sh"
set -e
echo "== $(date '+%F %T') failure modes"; $RUN failure-modes --config "$FROZEN_CONFIG"
echo "== $(date '+%F %T') report";        $RUN report --config "$FROZEN_CONFIG"
echo "== done [EXP=$EXP]: $ARTIFACTS/failure_modes.md, $ARTIFACTS/failure_examples.md, $ARTIFACTS/report.md (section 4c)"
