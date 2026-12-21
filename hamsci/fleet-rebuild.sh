#!/bin/bash
# Rebuild the HamSCI fleet branch: upstream plus the PR branches in fleet-branches.txt.
#
#   hamsci/fleet-rebuild.sh [--upstream REF] [--branch NAME] [--fetch] [--tag]
#
#   --upstream REF  base to build on (default ka9q/main)
#   --branch NAME   branch to create or reset (default fleet-integration)
#   --fetch         git fetch each remote the list names, and the upstream's, first
#   --tag           also tag the new head NAME+hamsci (local only), so radiod's
#                   "Git branch:" startup line shows the +hamsci marker
#
# The script builds in a temporary worktree, so no checked-out branch moves
# while it works. It merges each listed branch in order with --no-ff. When a
# merge stops on conflicts it runs resolve.py, which applies the recorded
# resolutions and refuses anything else; a refusal stops the script and leaves
# NAME untouched. Last it commits this hamsci/ directory, so the new branch
# carries its own tooling. Commit dates come from the newest input commit, so
# the same inputs always give the same commits. It never pushes.
set -euo pipefail

upstream=ka9q/main
branch=fleet-integration
fetch=false
tag=false
while [ $# -gt 0 ]; do
  case "$1" in
    --upstream) upstream="$2"; shift 2 ;;
    --branch) branch="$2"; shift 2 ;;
    --fetch) fetch=true; shift ;;
    --tag) tag=true; shift ;;
    *) echo "usage: $0 [--upstream REF] [--branch NAME] [--fetch] [--tag]" >&2; exit 2 ;;
  esac
done

here=$(cd "$(dirname "$0")" && pwd)
list="$here/fleet-branches.txt"
repo=$(git -C "$here" rev-parse --path-format=absolute --git-common-dir)
export GIT_DIR="$repo"
unset GIT_WORK_TREE

refs=()
prs=()
sums=()
while read -r ref pr state summary; do
  case "$ref" in ''|'#'*) continue ;; esac
  refs+=("$ref"); prs+=("$pr"); sums+=("$summary")
done < "$list"

if $fetch; then
  remotes=$( { printf '%s\n' "$upstream" "${refs[@]}" | grep / | cut -d/ -f1; } | sort -u)
  for r in $remotes; do
    git remote get-url "$r" >/dev/null 2>&1 && git fetch -q "$r"
  done
fi

for ref in "$upstream" "${refs[@]}"; do
  git rev-parse -q --verify "$ref^{commit}" >/dev/null || { echo "fleet-rebuild: no such ref: $ref" >&2; exit 1; }
done

# Same inputs, same commits: date everything at the newest input commit
stamp=$(for ref in "$upstream" "${refs[@]}"; do git log -1 --format=%ct "$ref"; done | sort -n | tail -1)
export GIT_AUTHOR_DATE="@$stamp +0000" GIT_COMMITTER_DATE="@$stamp +0000"
export PYTHONDONTWRITEBYTECODE=1

wt=$(mktemp -d "${TMPDIR:-/tmp}/fleet-rebuild.XXXXXX")
cleanup(){ git worktree remove --force "$wt" >/dev/null 2>&1 || true; rm -rf "$wt"; }
trap cleanup EXIT
git worktree add -q --detach "$wt" "$upstream"
unset GIT_DIR
cd "$wt"

for i in "${!refs[@]}"; do
  ref=${refs[$i]}
  name=${ref##*/}
  if [ "${prs[$i]}" = pending ]; then pr="PR pending"; else pr="ka9q/ka9q-radio#${prs[$i]}"; fi
  msg="fleet: merge $name ($pr): ${sums[$i]}

Integration branch for the HamSCI fleet while the PR waits upstream."
  if git merge -q --no-ff --no-edit -m "$msg" "$ref" >/dev/null 2>&1; then
    echo "fleet-rebuild: merged $ref"
    continue
  fi
  if ! git rev-parse -q --verify MERGE_HEAD >/dev/null; then
    echo "fleet-rebuild: merging $ref failed before any conflict" >&2
    exit 1
  fi
  if ! out=$(python3 "$here/resolve.py"); then
    echo "fleet-rebuild: stopped at $ref; $branch left as it was" >&2
    git merge --abort
    exit 1
  fi
  echo "$out"
  files=$(printf '%s\n' "$out" | sed -n 's/^resolve.py: \([^:]*\): \(.*\)$/  \1 (\2)/p')
  git commit -q -m "$msg

Conflicts resolved by hamsci/resolve.py:
$files"
  echo "fleet-rebuild: merged $ref (recorded resolutions)"
done

# The tooling rides last, as its own commit, touching no upstream file
mkdir -p hamsci
for f in "$here"/*; do
  [ -f "$f" ] && cp -p "$f" hamsci/
done
git add hamsci
git commit -q -m "hamsci: fleet rebuild tooling (fleet-rebuild.sh, resolve.py, fleet-branches.txt, FLEET.md)"
head=$(git rev-parse HEAD)
cd /
export GIT_DIR="$repo"

# Move the branch. If a worktree has it checked out, move it there with
# reset --keep, which refuses rather than lose local changes
wtpath=$(git worktree list --porcelain | awk -v b="refs/heads/$branch" '/^worktree /{p=substr($0,10)} $0=="branch "b{print p}')
if [ -n "$wtpath" ]; then
  unset GIT_DIR
  git -C "$wtpath" reset -q --keep "$head"
  export GIT_DIR="$repo"
else
  git branch -f "$branch" "$head"
fi
if $tag; then
  git tag -f "$branch+hamsci" "$head" >/dev/null
fi
echo "fleet-rebuild: $branch = $head (upstream $(git rev-parse --short "$upstream"))"
