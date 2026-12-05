#!/usr/bin/env bash
# Formal collection progress per (pool, model) bank, queued jobs and spent budget. Login node, seconds.
#   EXP=deepscaler bash scripts/13_status.sh
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "$ROOT/scripts/env.sh"
echo "== [EXP=$EXP] generations (ok records / needed)"
$RUN collect-status --config "$FROZEN_CONFIG" || true
echo "== jobs"
squeue -u "${USER:-$(id -un)}" -o "%.10i %.28j %.8T %.10M %R" 2>/dev/null | grep -E "JOBID|rlvr_" || true
echo "== physical costs (all ledgers)"
python - <<'PYEOF'
import os
from rlvr_audit.cache import combined_costs
from rlvr_audit.common import Paths, load_config
cfg = load_config(os.environ["FROZEN_CONFIG"])
c = combined_costs(Paths(cfg).costs, caps={k: cfg["experiment"][k] for k in
                                          ("max_physical_generations", "max_physical_output_tokens")})
t, caps = c["totals"], c["caps"]
print(f"   calls {t.get('physical_calls', 0):,} of {caps.get('max_physical_generations', 0):,}; "
      f"output tokens {t.get('output_tokens', 0):,} of {caps.get('max_physical_output_tokens', 0):,}; "
      f"GPU wall time {t.get('wall_time_s', 0) / 3600:.2f} h; ledgers {c['files']}")
PYEOF
