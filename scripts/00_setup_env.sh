#!/usr/bin/env bash
#SBATCH --job-name=rlvr_setup
#SBATCH --gres=gpu:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=32G
#SBATCH --time=01:30:00
#SBATCH --output=logs/%x_%j.out
# One-time environment build. Run it as a job from the project root:
#     sbatch scripts/00_setup_env.sh
# Login nodes kill this install (vLLM pulls several GB of CUDA wheels). The job takes one GPU
# so the final check can confirm that the cluster's driver supports the CUDA build of torch.
# The venv goes to $SCRATCH/rlvr-audit-venv (override with VENV_DIR=...).
ROOT="${SLURM_SUBMIT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
[ -f "$ROOT/scripts/env.sh" ] || { echo "ERROR: run or submit from the project root (cd 587-Final first). Got: $ROOT" >&2; exit 2; }
source "$ROOT/scripts/env.sh"
if [ -z "${SLURM_JOB_ID:-}" ]; then
  echo "WARNING: not inside a Slurm job; login nodes usually kill this install. Use: sbatch scripts/00_setup_env.sh" >&2
fi
export TMPDIR="$(dirname "$PIP_CACHE_DIR")/tmp"
mkdir -p "$TMPDIR"
PY="${PYTHON:-python3}"
"$PY" -c 'import sys; assert sys.version_info >= (3, 10), "need Python >= 3.10, got " + sys.version'
echo "== creating $VENV_DIR"
"$PY" -m venv --clear "$VENV_DIR"
# shellcheck disable=SC1091
source "$VENV_DIR/bin/activate"
python -m pip install --upgrade pip
python -m pip install -e ".[vllm,test]"
# Transformers fallback instead of vLLM:  python -m pip install -e ".[hf,test]"  and set engine.backend: transformers

echo "== GPU / CUDA check"
nvidia-smi || echo "nvidia-smi not available in this job"
python - <<'PYEOF'
import torch
ok = torch.cuda.is_available()
print(f"torch {torch.__version__}, built for CUDA {torch.version.cuda}, cuda available: {ok}")
if ok:
    print("GPU:", torch.cuda.get_device_name(0))
else:
    print("CUDA NOT usable. Compare 'CUDA Version' in the nvidia-smi header with the torch CUDA build above; "
          "if the driver is older, install a vLLM/torch build for that CUDA version.")
PYEOF
python -c "import vllm; print('vllm', vllm.__version__)"
python -m pytest -q
echo "== setup finished: $VENV_DIR"
