#!/usr/bin/env bash
#SBATCH --job-name=rlvr_score
#SBATCH --time=01:00:00
#SBATCH --mem=16G
#SBATCH --output=logs/%x_%j.out
source "${SLURM_SUBMIT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}/scripts/env.sh"
$RUN score --config "$FROZEN_CONFIG" 2>&1 | tee logs/score.log
