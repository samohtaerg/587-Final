#!/usr/bin/env bash
#SBATCH --job-name=rlvr_pilot
#SBATCH --gres=gpu:1
#SBATCH --cpus-per-task=8
#SBATCH --time=00:29:00
#SBATCH --mem=48G
#SBATCH --comment="preemption=yes;requeue=true"
#SBATCH --open-mode=append
#SBATCH --output=logs/%x_%j.out
# account: set SBATCH_ACCOUNT in ~/.bashrc (see README) or pass sbatch --account=...
# Pilot: 24 questions x 8 rollouts x 2 models at the config's max_new_tokens_initial (counts toward the
# physical budget). Experiment 2:  EXP=deepscaler sbatch --constraint=h200 scripts/02_pilot.sh
# About 5-10 minutes of GPU time; 29 minutes + preemption=yes gives a short queue (see 04_collect.sh).
# Submit with a GPU type, e.g.:  sbatch --constraint=h200 scripts/02_pilot.sh
# Extra round (e.g. truncation > 5%):  PILOT_ROUND=2 PILOT_MAX_NEW_TOKENS=8192 sbatch scripts/02_pilot.sh
# After the single allowed difficulty change:  PILOT_ROUND=3 sbatch scripts/02_pilot.sh
ROOT="${SLURM_SUBMIT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
[ -f "$ROOT/scripts/env.sh" ] || { echo "ERROR: run or submit from the project root (cd 587-Final first). Got: $ROOT" >&2; exit 2; }
source "$ROOT/scripts/env.sh"
ARGS=(--round "${PILOT_ROUND:-1}")
if [ -n "${PILOT_MAX_NEW_TOKENS:-}" ]; then ARGS+=(--max-new-tokens "$PILOT_MAX_NEW_TOKENS"); fi
$RUN pilot --config "$DEFAULT_CONFIG" "${ARGS[@]}" 2>&1 | tee "logs/pilot_${EXP}_round${PILOT_ROUND:-1}.log"
