#!/usr/bin/env bash
# Put both experiments' results (no raw outputs) into results/ in the repository and push them to
# GitHub, so they arrive on the laptop with a plain `git pull`. Login node, under a minute.
#   bash scripts/15_publish_results.sh
# One-time setup on the cluster (the first push asks for username and token once):
#   git config --global user.name "Aaron"; git config --global user.email "<your GitHub email>"
#   git config --global credential.helper store
#   token: GitHub > Settings > Developer settings > Fine-grained tokens, repository 587-Final,
#   Contents: Read and write. At the password prompt paste the token.
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
source "$ROOT/scripts/env.sh"
ARGS=()
[ -f configs/frozen.yaml ] && ARGS+=(--experiment exp1_qwen3=configs/frozen.yaml)
[ -f configs/frozen_deepscaler.yaml ] && ARGS+=(--experiment exp2_deepscaler=configs/frozen_deepscaler.yaml)
[ ${#ARGS[@]} -gt 0 ] || { echo "ERROR: no frozen config found under configs/" >&2; exit 2; }
if [ -z "$(git config user.email)" ]; then
  echo "ERROR: git does not know who you are on this machine. Run once:" >&2
  echo '  git config --global user.name "Aaron"; git config --global user.email "<your GitHub email>"' >&2
  exit 2
fi
git pull --ff-only || { echo "ERROR: git pull failed; resolve that first" >&2; exit 2; }
$RUN export-results --out-dir results "${ARGS[@]}"
# the frozen configs belong with the code too (they were written here, never pushed)
TO_ADD=(results)
for f in configs/frozen.yaml configs/frozen_deepscaler.yaml; do [ -f "$f" ] && TO_ADD+=("$f"); done
git add "${TO_ADD[@]}"
if ! git diff --cached --quiet; then
  git commit -q -m "Results of the formal runs (no raw outputs)"
fi
# push whatever is ahead of GitHub (also a commit left over from an earlier failed push)
if [ -n "$(git log --oneline @{u}..HEAD 2>/dev/null)" ]; then
  git push || { echo "ERROR: push refused. A 403 means the stored GitHub token cannot write to this repository:" >&2
                echo "  sed -i '/github\.com/d' ~/.git-credentials   then run this script again and paste a token" >&2
                echo "  with Contents: Read and write on 587-Final." >&2; exit 2; }
  echo "== pushed. On the laptop: cd \"C:\\Users\\samoh\\Desktop\\CSE587 Final Project\\rlvr-audit\"; git pull"
else
  echo "== results/ already up to date on GitHub; nothing to push"
fi
