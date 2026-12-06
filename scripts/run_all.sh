#!/usr/bin/env bash
# Master script for the formal run. Run it on a LOGIN NODE from the project root (do not sbatch it):
#
#     bash scripts/run_all.sh                       # experiment 1, H200 (default)
#     bash scripts/run_all.sh l40s                  # experiment 1, L40S
#     EXP=deepscaler bash scripts/run_all.sh h200   # experiment 2
#     EXP=deepscaler LANES=4 bash scripts/run_all.sh h200   # experiment 2 on 4 GPUs in parallel
#
# It checks the environment and the frozen config here, then submits the collection chain:
# 29-minute GPU jobs that each resume where the previous one stopped, followed automatically by
# one CPU job for scoring, analysis, figures and report. Safe to run again: it only resumes.
# Before the freeze it prints the pilot/freeze steps instead.
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "$ROOT/scripts/env.sh"
GPU="${1:-h200}"
case "$GPU" in
  h200|l40s) ;;
  *) echo "WARNING: '$GPU' is not a GPU type on Torch (h200, l40s); submitting anyway." >&2 ;;
esac
if [ -n "${SLURM_JOB_ID:-}" ]; then
  echo "ERROR: run_all.sh is meant for a login node (it submits jobs itself): bash scripts/run_all.sh $GPU" >&2
  exit 2
fi
command -v sbatch >/dev/null 2>&1 || { echo "ERROR: sbatch not found; run this on a Torch login node." >&2; exit 2; }
[ -n "${SBATCH_ACCOUNT:-}" ] || { echo "ERROR: SBATCH_ACCOUNT is not set (see 'Cluster setup' in README.md)." >&2; exit 2; }

if [ ! -f "$FROZEN_CONFIG" ]; then
  cat <<MSG
No frozen config yet ($FROZEN_CONFIG, EXP=$EXP). Steps before the formal run:
  1. pilot:   EXP=$EXP sbatch --constraint=$GPU scripts/02_pilot.sh      (PILOT_ROUND=2/3 for extra rounds)
  2. review:  $ARTIFACTS/pilot/<pool>_review.md  and  EXP=$EXP bash scripts/11_compare_verifiers.sh
  3. freeze:  EXP=$EXP MAX_NEW_TOKENS=<cap> bash scripts/03_freeze.sh
  4. then:    EXP=$EXP bash scripts/run_all.sh $GPU
MSG
  exit 0
fi

# All formal generations must come from one GPU type.
GPU_FILE="$ARTIFACTS/collection_gpu_type.txt"
if [ -f "$GPU_FILE" ] && [ "$(cat "$GPU_FILE")" != "$GPU" ] && [ "${FORCE_GPU_CHANGE:-0}" != "1" ]; then
  echo "ERROR: earlier collection jobs used '$(cat "$GPU_FILE")'. Use the same type: EXP=$EXP bash scripts/run_all.sh $(cat "$GPU_FILE")" >&2
  echo "       (FORCE_GPU_CHANGE=1 overrides; the change will be visible in the manifest)" >&2
  exit 2
fi

echo "== checking the environment and the frozen config on this login node"
python - <<'PYEOF'
import os, sys
from rlvr_audit.common import load_config, read_json, Paths
from rlvr_audit.cli import verify_frozen
cfg = load_config(os.environ["FROZEN_CONFIG"])
h = verify_frozen(cfg)
man = read_json(Paths(cfg).manifest)
if not man or man.get("freeze_hash") != h:
    sys.exit(f"ERROR: {Paths(cfg).manifest} does not belong to the frozen config")
import torch
try:
    import vllm
    v = vllm.__version__
except Exception as exc:  # noqa: BLE001
    if cfg["engine"]["backend"] == "vllm":
        sys.exit(f"ERROR: cannot import vllm in {sys.executable}: {exc}")
    v = "not used"
print(f"   frozen config ok ({h[:12]}...), torch {torch.__version__}, vllm {v}, verifier {cfg['verifier']['version']}")
PYEOF

if squeue -u "${USER:-$(id -un)}" -h -o "%j" 2>/dev/null | grep -q "^rlvr_collect"; then
  echo "A collection chain is already queued or running (squeue -u ${USER:-$(id -un)}). Nothing submitted."
  exit 0
fi

echo "$GPU" > "$GPU_FILE"
export RLVR_GPU="$GPU" RLVR_CHAIN_LINK=1
# LANES=1 (default): one chain on one GPU does audit then reference, base then RLVR.
# LANES=4: four chains in parallel, one GPU each, one (pool, model) pair each, each with its own
#          cost ledger; the caps apply to all four together. The lane that finishes last submits
#          the analysis job. Same GPU-hours, about a quarter of the wall time.
if [ "${LANES:-1}" = "4" ]; then
  rm -rf "$ARTIFACTS/.analysis_submitted"
  for LANE in audit-base audit-rlvr reference-base reference-rlvr; do
    JOB=$(LANE="$LANE" sbatch --parsable --constraint="$GPU" --job-name="rlvr_collect_${LANE}" scripts/04_collect.sh)
    echo "== [EXP=$EXP] lane $LANE: first link job $JOB"
  done
else
  JOB=$(sbatch --parsable --constraint="$GPU" scripts/04_collect.sh)
  echo "== [EXP=$EXP] submitted collection chain, first link: job $JOB"
fi
cat <<MSG
   GPU type $GPU, account $SBATCH_ACCOUNT, lanes ${LANES:-1}.
   Each link runs at most 29 minutes and submits the next one; the analysis job follows the last link.
   Watch:   squeue -u ${USER:-$(id -un)}
            tail -f logs/rlvr_collect_*.out     (newest: ls -t logs/rlvr_collect_*.out | head -1)
   Progress of the generations:  EXP=$EXP bash scripts/13_status.sh
MSG
