#!/usr/bin/env bash
#SBATCH --job-name=rlvr_collect_audit
#SBATCH --gres=gpu:1
#SBATCH --time=24:00:00
#SBATCH --mem=48G
#SBATCH --output=logs/%x_%j.out
# account: set SBATCH_ACCOUNT in ~/.bashrc (see README) or pass sbatch --account=...
# Audit pool: 256 questions x 32 rollouts x 2 models. Resumable: just resubmit after a timeout.
# Exit code 3 = physical budget cap reached (progress is kept).
ROOT="${SLURM_SUBMIT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
[ -f "$ROOT/scripts/env.sh" ] || { echo "ERROR: run or submit from the project root (cd 587-Final first). Got: $ROOT" >&2; exit 2; }
source "$ROOT/scripts/env.sh"
$RUN collect --config "$FROZEN_CONFIG" --pool audit --resume 2>&1 | tee -a logs/collect_audit.log
exit "${PIPESTATUS[0]}"
