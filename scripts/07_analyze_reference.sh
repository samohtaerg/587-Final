#!/usr/bin/env bash
#SBATCH --job-name=rlvr_reference
#SBATCH --time=00:30:00
#SBATCH --mem=16G
#SBATCH --output=logs/%x_%j.out
# PARTIAL=1 -> descriptive analysis of the completed prefix only (after a budget stop).
source "${SLURM_SUBMIT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}/scripts/env.sh"
ARGS=(); if [ "${PARTIAL:-0}" = "1" ]; then ARGS+=(--partial); fi
$RUN analyze-reference --config "$FROZEN_CONFIG" "${ARGS[@]}" 2>&1 | tee logs/analyze_reference.log
