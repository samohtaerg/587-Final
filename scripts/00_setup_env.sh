#!/usr/bin/env bash
#SBATCH --job-name=rlvr_setup
#SBATCH --gres=gpu:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=32G
#SBATCH --time=01:30:00
#SBATCH --output=logs/%x_%j.out
# One-time environment build. Run it as a job from the project root:
#     sbatch scripts/00_setup_env.sh
# - Login nodes kill this install (vLLM pulls several GB of CUDA wheels).
# - Python comes from uv (a self-contained CPython 3.12 that ships its C headers). The system
#   python3 on many clusters lacks Python.h, which breaks the pycosat build (a reasoning-gym
#   dependency with no Linux wheels) and Triton's runtime kernel compilation inside vLLM.
# - The job takes one GPU so the final check confirms the driver supports torch's CUDA build.
# - Everything large lives on $SCRATCH: venv, uv's Python, uv cache, HF cache.
ROOT="${SLURM_SUBMIT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
[ -f "$ROOT/scripts/env.sh" ] || { echo "ERROR: run or submit from the project root (cd 587-Final first). Got: $ROOT" >&2; exit 2; }
source "$ROOT/scripts/env.sh"
if [ -z "${SLURM_JOB_ID:-}" ]; then
  echo "WARNING: not inside a Slurm job; login nodes usually kill this install. Use: sbatch scripts/00_setup_env.sh" >&2
fi
STORE="$(dirname "$PIP_CACHE_DIR")"
export TMPDIR="$STORE/tmp"
export UV_CACHE_DIR="$STORE/uv_cache"
export UV_PYTHON_INSTALL_DIR="$STORE/uv_python"
mkdir -p "$TMPDIR" "$UV_CACHE_DIR" "$UV_PYTHON_INSTALL_DIR"

echo "== bootstrapping uv in $STORE/uv-bootstrap"
SYS_PY="${PYTHON:-python3}"
"$SYS_PY" -m venv "$STORE/uv-bootstrap"
"$STORE/uv-bootstrap/bin/python" -m pip install --quiet --upgrade pip uv
UV="$STORE/uv-bootstrap/bin/uv"
"$UV" --version

echo "== installing a self-contained Python 3.12 (with headers)"
"$UV" python install 3.12
echo "== creating $VENV_DIR"
deactivate 2>/dev/null || true
"$UV" venv --clear --python 3.12 --python-preference only-managed "$VENV_DIR"
# shellcheck disable=SC1091
source "$VENV_DIR/bin/activate"
python -c 'import sysconfig, os; h = os.path.join(sysconfig.get_paths()["include"], "Python.h"); print("Python.h present:", os.path.exists(h), h)'

echo "== installing rlvr-audit with vLLM"
"$UV" pip install -e ".[vllm,test]"
# Transformers fallback instead of vLLM:  "$UV" pip install -e ".[hf,test]"  and set engine.backend: transformers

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
python -c "import reasoning_gym, pycosat; print('reasoning_gym + pycosat import ok')"
python -m pytest -q
echo "== setup finished: $VENV_DIR"
