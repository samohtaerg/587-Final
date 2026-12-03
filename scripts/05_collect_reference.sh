#!/usr/bin/env bash
#SBATCH --job-name=rlvr_collect_reference
#SBATCH --gres=gpu:1
#SBATCH --time=24:00:00
#SBATCH --mem=48G
#SBATCH --output=logs/%x_%j.out
##SBATCH --account=YOUR_ACCOUNT
##SBATCH --partition=YOUR_GPU_PARTITION
# Independent reference pool: 128 questions x 64 rollouts x 2 models. Resumable.
source "${SLURM_SUBMIT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}/scripts/env.sh"
$RUN collect --config "$FROZEN_CONFIG" --pool reference --resume 2>&1 | tee -a logs/collect_reference.log
exit "${PIPESTATUS[0]}"
