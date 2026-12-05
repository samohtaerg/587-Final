#!/usr/bin/env bash
# Shared environment for every stage script. Sourced, not executed.
# Works with `bash scripts/XX.sh` and with `sbatch scripts/XX.sh` submitted FROM THE PROJECT ROOT.
set -euo pipefail
PROJECT_ROOT="${SLURM_SUBMIT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
if [ ! -f "$PROJECT_ROOT/scripts/env.sh" ]; then
  echo "ERROR: submit jobs from the project root (cd 587-Final; sbatch scripts/...). Got: $PROJECT_ROOT" >&2
  exit 2
fi
cd "$PROJECT_ROOT"
# Big, many-file things go to $SCRATCH (home quotas are small, e.g. 50 GB / 30k files on NYU Torch).
STORE="${SCRATCH:-$PROJECT_ROOT}"
export VENV_DIR="${VENV_DIR:-$STORE/rlvr-audit-venv}"
export HF_HOME="${HF_HOME:-$STORE/hf_cache}"
export PIP_CACHE_DIR="${PIP_CACHE_DIR:-$STORE/pip_cache}"
# Compilers and engines write thousands of small files under ~/.cache by default (vLLM compile cache,
# Triton kernels, TorchInductor); the home inode quota is small, so everything goes to scratch.
export XDG_CACHE_HOME="${XDG_CACHE_HOME:-$STORE/xdg_cache}"
export VLLM_CACHE_ROOT="${VLLM_CACHE_ROOT:-$STORE/vllm_cache}"
export TRITON_CACHE_DIR="${TRITON_CACHE_DIR:-$STORE/triton_cache}"
export TORCHINDUCTOR_CACHE_DIR="${TORCHINDUCTOR_CACHE_DIR:-$STORE/inductor_cache}"
mkdir -p "$HF_HOME" "$PIP_CACHE_DIR" "$XDG_CACHE_HOME" "$VLLM_CACHE_ROOT" "$TRITON_CACHE_DIR" "$TORCHINDUCTOR_CACHE_DIR" logs
if [ -f "$VENV_DIR/bin/activate" ]; then
  # shellcheck disable=SC1091
  source "$VENV_DIR/bin/activate"
fi
# Which experiment (put EXP=... in front of any script; sbatch passes it on to the jobs):
#   EXP=qwen3       experiment 1 (default): Qwen3-4B-Base vs Thinking-Space/Qwen3-4B-Base-GRPO
#   EXP=deepscaler  experiment 2: DeepSeek-R1-Distill-Qwen-1.5B vs agentica-org/DeepScaleR-1.5B-Preview
export EXP="${EXP:-qwen3}"
case "$EXP" in
  qwen3)      DEFAULT_CONFIG=configs/countdown_default.yaml;  FROZEN_CONFIG=configs/frozen.yaml ;;
  deepscaler) DEFAULT_CONFIG=configs/deepscaler_countdown.yaml; FROZEN_CONFIG=configs/frozen_deepscaler.yaml
              # long reasoning outputs (pilot: up to 16-32k tokens): one chunk can take 5-7 minutes,
              # so a link starts no new chunk after 18 minutes (hard stop stays at 28)
              export COLLECT_SECONDS="${COLLECT_SECONDS:-1080}" ;;
  *) echo "ERROR: unknown EXP=$EXP (use qwen3 or deepscaler)" >&2; exit 2 ;;
esac
export DEFAULT_CONFIG FROZEN_CONFIG
# the experiment's artifact folder, read from the config (paths: artifacts: ...)
ARTIFACTS="$(sed -n 's/^  artifacts: *//p' "$DEFAULT_CONFIG" | head -1)"
export ARTIFACTS="${ARTIFACTS:-artifacts}"
export PYTHONUNBUFFERED=1
export PYTHONPATH="$PROJECT_ROOT/src${PYTHONPATH:+:$PYTHONPATH}"
RUN="python -m rlvr_audit"
