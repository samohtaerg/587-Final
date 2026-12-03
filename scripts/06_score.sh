#!/usr/bin/env bash
#SBATCH --job-name=rlvr_score
#SBATCH --time=01:00:00
#SBATCH --mem=16G
#SBATCH --output=logs/%x_%j.out
ROOT="${SLURM_SUBMIT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
[ -f "$ROOT/scripts/env.sh" ] || { echo "ERROR: run or submit from the project root (cd 587-Final first). Got: $ROOT" >&2; exit 2; }
source "$ROOT/scripts/env.sh"
$RUN score --config "$FROZEN_CONFIG" 2>&1 | tee logs/score.log
