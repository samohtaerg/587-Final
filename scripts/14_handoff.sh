#!/usr/bin/env bash
# One handoff zip for writing the paper: the code at git HEAD and both experiments' results
# (reports, figures, tables, per-rollout scores, failure analysis, manifests, pilot decisions,
# frozen configs). Raw generations stay here; RAW_DATA.tsv in each results folder lists them with
# sha256. Login node, under a minute.
#   bash scripts/14_handoff.sh
#   WITH_LOGS=1 bash scripts/14_handoff.sh     # also the Slurm job logs
# Copy it back (PowerShell):
#   scp ac10374@login.torch.hpc.nyu.edu:587-Final/handoff/<file>.zip .
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "$ROOT/scripts/env.sh"
OUT="handoff/rlvr-audit-handoff-$(date +%Y%m%d).zip"
ARGS=()
[ -f configs/frozen.yaml ] && ARGS+=(--experiment exp1_qwen3=configs/frozen.yaml)
[ -f configs/frozen_deepscaler.yaml ] && ARGS+=(--experiment exp2_deepscaler=configs/frozen_deepscaler.yaml)
[ ${#ARGS[@]} -gt 0 ] || { echo "ERROR: no frozen config found under configs/" >&2; exit 2; }
[ "${WITH_LOGS:-0}" = "1" ] && ARGS+=(--with-logs)
$RUN handoff --out "$OUT" "${ARGS[@]}" 2>&1 | tee logs/handoff.log
ls -l "$OUT"
