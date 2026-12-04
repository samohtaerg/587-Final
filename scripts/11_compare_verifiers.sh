#!/usr/bin/env bash
# Re-score one pilot round with every verifier version, side by side (reads files only; seconds).
# Run on the login node from the project root, after the pilot and before the freeze:
#   EXP=deepscaler bash scripts/11_compare_verifiers.sh            # pilot round 1
#   EXP=deepscaler POOL=pilot_r2 bash scripts/11_compare_verifiers.sh
# To switch the verifier: edit verifier.version in the experiment's default config before freezing.
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "$ROOT/scripts/env.sh"
$RUN compare-verifiers --config "$DEFAULT_CONFIG" --pool "${POOL:-pilot}" 2>&1 | tee "logs/compare_verifiers_${EXP}.log"
