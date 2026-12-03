#!/usr/bin/env bash
#SBATCH --job-name=rlvr_collect_audit
#SBATCH --gres=gpu:1
#SBATCH --time=24:00:00
#SBATCH --mem=48G
#SBATCH --output=logs/%x_%j.out
##SBATCH --account=YOUR_ACCOUNT
##SBATCH --partition=YOUR_GPU_PARTITION
# Audit pool: 256 questions x 32 rollouts x 2 models. Resumable: just resubmit after a timeout.
# Exit code 3 = physical budget cap reached (progress is kept).
source "${SLURM_SUBMIT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}/scripts/env.sh"
$RUN collect --config "$FROZEN_CONFIG" --pool audit --resume 2>&1 | tee -a logs/collect_audit.log
exit "${PIPESTATUS[0]}"
