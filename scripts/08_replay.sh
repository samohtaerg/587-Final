#!/usr/bin/env bash
#SBATCH --job-name=rlvr_replay
#SBATCH --time=02:00:00
#SBATCH --mem=16G
#SBATCH --output=logs/%x_%j.out
# 200 budgeted replays on the audit bank + same-checkpoint controls. CPU only.
ROOT="${SLURM_SUBMIT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
[ -f "$ROOT/scripts/env.sh" ] || { echo "ERROR: run or submit from the project root (cd 587-Final first). Got: $ROOT" >&2; exit 2; }
source "$ROOT/scripts/env.sh"
ARGS=(); if [ "${PARTIAL:-0}" = "1" ]; then ARGS+=(--partial); fi
$RUN replay --config "$FROZEN_CONFIG" "${ARGS[@]}" 2>&1 | tee logs/replay.log
