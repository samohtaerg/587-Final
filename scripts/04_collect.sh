#!/usr/bin/env bash
#SBATCH --job-name=rlvr_collect
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --gres=gpu:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=48G
#SBATCH --time=00:29:00
#SBATCH --comment="preemption=yes;requeue=true"
#SBATCH --open-mode=append
#SBATCH --output=logs/%x_%j.out
#
# One link of the formal collection chain. Submitted by scripts/run_all.sh; do not submit by hand
# unless you set RLVR_GPU (the GPU type, e.g. h200) yourself.
#
# Why 29 minutes: with preemption=yes the job may also run in Torch's preemption partitions
# (many more GPUs, short queue), and Torch never preempts or cancels a job in its first 30 minutes.
# Each link generates until COLLECT_SECONDS (default 22 min) have passed, finishes the chunk in
# progress (~2-3 min), and exits cleanly. Then:
#   more work left  -> submits the next link (same GPU type), which resumes where this one stopped
#   all done        -> submits the CPU-only analysis job (scripts/05_analysis.sh)
#   budget cap hit  -> submits the analysis job in PARTIAL (descriptive) mode
#   no progress / error -> stops the chain and says so in this log
# Only GPU work runs here: Torch cancels GPU jobs with low GPU utilization. A `timeout` hang guard
# ends the link at 28 minutes in any case; GPU utilization/memory are sampled into logs/gpu_util_<job>.csv.
ROOT="${SLURM_SUBMIT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
[ -f "$ROOT/scripts/env.sh" ] || { echo "ERROR: run or submit from the project root (cd 587-Final first). Got: $ROOT" >&2; exit 2; }
source "$ROOT/scripts/env.sh"

START=$(date +%s)
DEADLINE=$(( START + ${COLLECT_SECONDS:-1320} ))      # no new chunk after 22 min
HARD_STOP=$(( START + ${HARD_STOP_SECONDS:-1680} ))   # nothing runs past 28 min (hang guard)
LINK="${RLVR_CHAIN_LINK:-1}"
MAXLINKS="${RLVR_CHAIN_MAX:-40}"
: "${RLVR_GPU:?RLVR_GPU is not set; start the chain with: bash scripts/run_all.sh <gpu type>}"
GPU_NAME="$(nvidia-smi --query-gpu=name --format=csv,noheader 2>/dev/null | head -1 || true)"
echo "== $(date '+%F %T') [EXP=$EXP] collection link $LINK/$MAXLINKS on ${GPU_NAME:-unknown GPU} (requested: $RLVR_GPU)," \
     "host $(hostname), job ${SLURM_JOB_ID:-none}, restart ${SLURM_RESTART_COUNT:-0}"

# Sample GPU utilization and memory once a minute (Torch cancels GPU jobs with low utilization;
# this log shows how close a link came and how much memory vLLM really used).
UTIL_LOG="logs/gpu_util_${SLURM_JOB_ID:-$$}.csv"
nvidia-smi --query-gpu=timestamp,utilization.gpu,memory.used,memory.total --format=csv,noheader,nounits \
    -l "${UTIL_SAMPLE_SECONDS:-60}" > "$UTIL_LOG" 2>/dev/null &
SAMPLER=$!
trap 'kill "$SAMPLER" 2>/dev/null || true' EXIT

# LANE=<pool>-<model> (set by run_all.sh with LANES=4): this chain does one (pool, model) pair only
if [ -n "${LANE:-}" ]; then
  LANE_POOL="${LANE%-*}"; LANE_MODEL="${LANE##*-}"
  POOLS="$LANE_POOL"; LANE_ARGS=(--model "$LANE_MODEL" --lane)
  FILES=("$ARTIFACTS/generations/$LANE_POOL/$LANE_MODEL.jsonl")
  echo "== lane $LANE"
else
  POOLS="audit reference"; LANE_ARGS=()
  FILES=("$ARTIFACTS"/generations/audit/*.jsonl "$ARTIFACTS"/generations/reference/*.jsonl)
fi
count_records() {  # never fails, also before the first formal file exists
  local n=0 f
  for f in "${FILES[@]}"; do
    [ -f "$f" ] && n=$(( n + $(wc -l < "$f") ))
  done
  echo "$n"
}
BEFORE=$(count_records)
rc=0
for POOL in $POOLS; do
  LEFT=$(( HARD_STOP - $(date +%s) ))
  if [ "$LEFT" -le 60 ]; then rc=4; break; fi
  set +e
  timeout --signal=TERM --kill-after=30 "$LEFT" $RUN collect --config "$FROZEN_CONFIG" --pool "$POOL" \
      --deadline-epoch "$DEADLINE" ${LANE_ARGS[@]+"${LANE_ARGS[@]}"}
  rc=$?
  set -e
  if [ "$rc" -eq 124 ] || [ "$rc" -eq 137 ]; then
    echo "== hang guard: collect stopped at the hard limit; an unfinished chunk is charged at its upper bound"
    rc=4
  fi
  [ "$rc" -eq 0 ] || break
done
AFTER=$(count_records)
kill "$SAMPLER" 2>/dev/null || true
UTIL_SUMMARY="$(awk -F', *' 'NF>=4 {n++; u+=$2; if ($3>m) m=$3; t=$4} END {if (n) printf "mean GPU util %.0f%% over %d samples, peak memory %d of %d MiB", u/n, n, m, t}' "$UTIL_LOG" 2>/dev/null || true)"
echo "== link $LINK wrote $((AFTER - BEFORE)) generation records (exit code $rc); ${UTIL_SUMMARY:-no GPU samples}"

# sbatch from inside a job: drop this job's SLURM_* variables so they do not leak into the next job
submit_clean() { ( for v in $(compgen -e | grep '^SLURM_' || true); do unset "$v"; done; sbatch --parsable "$@" ); }

case "$rc" in
  0)
    if [ -n "${LANE:-}" ]; then
      # this lane is done; the lane that finds all four banks complete submits the analysis (once)
      if $RUN collect-status --config "$FROZEN_CONFIG"; then
        if mkdir "$ARTIFACTS/.analysis_submitted" 2>/dev/null; then
          JOB=$(submit_clean --export=ALL,PARTIAL=0,LANE= scripts/05_analysis.sh)
          echo "== lane $LANE complete and all lanes complete; CPU analysis job submitted: $JOB"
        else
          echo "== lane $LANE complete; another lane already submitted the analysis job"
        fi
      else
        echo "== lane $LANE complete; waiting for the other lanes (the last one submits the analysis job)"
      fi
    else
      JOB=$(submit_clean --export=ALL,PARTIAL=0 scripts/05_analysis.sh)
      echo "== collection complete; CPU analysis job submitted: $JOB"
    fi ;;
  4)
    if [ "$AFTER" -le "$BEFORE" ]; then
      echo "== no progress in this link; chain stopped. Check the log above, then: bash scripts/run_all.sh $RLVR_GPU" >&2
      exit 5
    fi
    if [ "$LINK" -ge "$MAXLINKS" ]; then
      echo "== chain limit of $MAXLINKS links reached; continue with: bash scripts/run_all.sh $RLVR_GPU" >&2
      exit 4
    fi
    JOB=$(submit_clean --constraint="$RLVR_GPU" --job-name="${SLURM_JOB_NAME:-rlvr_collect}" \
          --export=ALL,RLVR_CHAIN_LINK=$((LINK + 1)) scripts/04_collect.sh)
    echo "== time budget of this link used; next link submitted: $JOB" ;;
  3)
    if [ -n "${LANE:-}" ]; then
      echo "== lane $LANE: physical budget cap reached; lane stopped. When no rlvr_collect job is left:" \
           "EXP=$EXP PARTIAL=1 sbatch scripts/05_analysis.sh" >&2
      exit 3
    fi
    JOB=$(submit_clean --export=ALL,PARTIAL=1 scripts/05_analysis.sh)
    echo "== physical budget cap reached; PARTIAL (descriptive) analysis job submitted: $JOB" ;;
  *)
    echo "== collection failed (exit code $rc); chain stopped. See the error above." >&2
    exit "$rc" ;;
esac
