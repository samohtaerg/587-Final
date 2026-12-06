#!/usr/bin/env bash
# Recompute the analysis (reference estimates, budgeted replays, controls, figures, report) from the
# released per-rollout scores in results/. CPU only, no raw outputs needed, a few minutes per experiment.
#   bash scripts/16_reanalyze.sh                                  # both experiments
#   EXPERIMENTS="exp2_deepscaler" bash scripts/16_reanalyze.sh    # one experiment
# Each experiment is rebuilt in reanalysis/<label>/; results/ and artifacts*/ are left as they are.
# The script ends by comparing the recomputed reference_summary.json and replay_results.parquet
# with the released ones. Without a Slurm cluster, activate any environment with the package
# installed (pip install -e .) and run the same command.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
if [ -n "${VIRTUAL_ENV:-}" ] || python -c "import rlvr_audit" 2>/dev/null; then
  RUN="python -m rlvr_audit"
else
  source "$ROOT/scripts/env.sh"
fi
EXPERIMENTS="${EXPERIMENTS:-exp1_qwen3 exp2_deepscaler}"
for LABEL in $EXPERIMENTS; do
  SRC="$ROOT/results/$LABEL"
  [ -f "$SRC/frozen_config.yaml" ] || { echo "ERROR: $SRC/frozen_config.yaml not found" >&2; exit 2; }
  ART_NAME="$(sed -n 's/^  artifacts: *//p' "$SRC/frozen_config.yaml" | head -1)"
  WORK="$ROOT/reanalysis/$LABEL"
  rm -rf "$WORK"; mkdir -p "$WORK"
  cp -r "$SRC" "$WORK/$ART_NAME"
  echo "== $(date '+%F %T') [$LABEL] reference analysis, replays, report in $WORK"
  ( cd "$WORK"
    $RUN analyze-reference --config "$SRC/frozen_config.yaml"
    $RUN replay --config "$SRC/frozen_config.yaml"
    $RUN report --config "$SRC/frozen_config.yaml" )
  python - "$SRC" "$WORK/$ART_NAME" <<'PY'
import json, sys
import pandas as pd
released, rebuilt = sys.argv[1], sys.argv[2]
a = json.load(open(f"{released}/reference_summary.json")); a.pop("time", None)
b = json.load(open(f"{rebuilt}/reference_summary.json")); b.pop("time", None)
ra = pd.read_parquet(f"{released}/replay_results.parquet")
rb = pd.read_parquet(f"{rebuilt}/replay_results.parquet")
same_ref = a == b
same_replay = ra.shape == rb.shape and ra.equals(rb)
print(f"   reference_summary.json identical: {same_ref}; replay_results.parquet identical: {same_replay}")
e, ci = b["reference"]["estimates"], b["reference"]["bootstrap_count"]
print(f"   reference pool: mean gain {e['mean_gain']:.3f}, W_count {e['w_count_unclipped']:.4f} "
      f"[{ci['low']:.4f}, {ci['high']:.4f}]")
sys.exit(0 if same_ref and same_replay else 1)
PY
done
echo "== done: reanalysis/<label>/<artifacts>/report.md and figures/"
