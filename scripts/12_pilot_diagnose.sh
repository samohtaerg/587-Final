#!/usr/bin/env bash
# Why pilot outputs fail: truncation (in the reasoning or in the answer, looping or not), what a
# number_mismatch box contains, answers written elsewhere, output lengths. Login node, seconds.
#   EXP=deepscaler bash scripts/12_pilot_diagnose.sh               # pilot round 1
#   EXP=deepscaler POOL=pilot_r2 bash scripts/12_pilot_diagnose.sh # round 2
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "$ROOT/scripts/env.sh"
$RUN pilot-diagnose --config "$DEFAULT_CONFIG" --pool "${POOL:-pilot}" 2>&1 | tee "logs/pilot_diagnose_${EXP}_${POOL:-pilot}.log"
