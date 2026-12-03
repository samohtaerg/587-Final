#!/usr/bin/env bash
#SBATCH --job-name=rlvr_report
#SBATCH --time=00:20:00
#SBATCH --mem=8G
#SBATCH --output=logs/%x_%j.out
# Figures (artifacts/figures/*.png|pdf) and artifacts/report.md.
source "${SLURM_SUBMIT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}/scripts/env.sh"
$RUN report --config "$FROZEN_CONFIG" 2>&1 | tee logs/report.log
