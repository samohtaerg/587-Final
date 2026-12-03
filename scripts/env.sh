#!/usr/bin/env bash
# Shared environment for every stage script. Sourced, not executed.
# Works both with `bash scripts/XX.sh` and `sbatch scripts/XX.sh` submitted from the project root.
set -euo pipefail
PROJECT_ROOT="${SLURM_SUBMIT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
cd "$PROJECT_ROOT"
if [ -f .venv/bin/activate ]; then
  # shellcheck disable=SC1091
  source .venv/bin/activate
fi
export DEFAULT_CONFIG="${DEFAULT_CONFIG:-configs/countdown_default.yaml}"
export FROZEN_CONFIG="${FROZEN_CONFIG:-configs/frozen.yaml}"
export PYTHONUNBUFFERED=1
export PYTHONPATH="$PROJECT_ROOT/src${PYTHONPATH:+:$PYTHONPATH}"
# export HF_HOME=/path/with/20GB/free     # model weights (~16 GB for both models)
mkdir -p logs
RUN="python -m rlvr_audit"
