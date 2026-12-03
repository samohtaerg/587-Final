#!/usr/bin/env bash
#SBATCH --job-name=rlvr_replay
#SBATCH --time=02:00:00
#SBATCH --mem=16G
#SBATCH --output=logs/%x_%j.out
# 200 budgeted replays on the audit bank + same-checkpoint controls. CPU only.
source "${SLURM_SUBMIT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}/scripts/env.sh"
ARGS=(); if [ "${PARTIAL:-0}" = "1" ]; then ARGS+=(--partial); fi
$RUN replay --config "$FROZEN_CONFIG" "${ARGS[@]}" 2>&1 | tee logs/replay.log
