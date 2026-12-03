#!/usr/bin/env bash
#SBATCH --job-name=rlvr_preflight
#SBATCH --time=00:20:00
#SBATCH --mem=8G
#SBATCH --output=logs/%x_%j.out
# Checks GPU, packages, Hub access, lineage, tokenizers, seeds, budget and design feasibility. No inference.
source "${SLURM_SUBMIT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}/scripts/env.sh"
$RUN preflight --config "$DEFAULT_CONFIG" | tee logs/preflight.log
