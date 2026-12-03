#!/usr/bin/env bash
#SBATCH --job-name=rlvr_collect_reference
#SBATCH --gres=gpu:1
#SBATCH --time=24:00:00
#SBATCH --mem=48G
#SBATCH --output=logs/%x_%j.out
# account: set SBATCH_ACCOUNT in ~/.bashrc (see README) or pass sbatch --account=...
# Independent reference pool: 128 questions x 64 rollouts x 2 models. Resumable.
ROOT="${SLURM_SUBMIT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
[ -f "$ROOT/scripts/env.sh" ] || { echo "ERROR: run or submit from the project root (cd 587-Final first). Got: $ROOT" >&2; exit 2; }
source "$ROOT/scripts/env.sh"
$RUN collect --config "$FROZEN_CONFIG" --pool reference --resume 2>&1 | tee -a logs/collect_reference.log
exit "${PIPESTATUS[0]}"
