#!/usr/bin/env bash
#SBATCH --job-name=rlvr_preflight
#SBATCH --time=00:20:00
#SBATCH --mem=8G
#SBATCH --output=logs/%x_%j.out
# Checks GPU, packages, Hub access, lineage, tokenizers, seeds, budget and design feasibility. No inference.
# Experiment 2:  EXP=deepscaler sbatch scripts/01_preflight.sh
ROOT="${SLURM_SUBMIT_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
[ -f "$ROOT/scripts/env.sh" ] || { echo "ERROR: run or submit from the project root (cd 587-Final first). Got: $ROOT" >&2; exit 2; }
source "$ROOT/scripts/env.sh"
$RUN preflight --config "$DEFAULT_CONFIG" | tee "logs/preflight_${EXP}.log"
