#!/usr/bin/env bash
set -euo pipefail

die() {
  printf 'prepare-isolated-worktree: %s\n' "$*" >&2
  exit 2
}

[ "$#" -ge 1 ] && [ "$#" -le 2 ] ||
  die 'usage: prepare-isolated-worktree.sh RUN_DIR [TARGET_PATH]'
run_dir="$1"
[ -d "$run_dir" ] || die 'run directory does not exist'
run_dir="$(cd "$run_dir" && pwd -P)"

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
"$script_dir/verify-scope.sh" "$run_dir"

[ ! -e "$run_dir/isolated-worktree.txt" ] ||
  die 'an isolated worktree is already recorded'

repo_root="$(cat "$run_dir/repo-root.txt")"
repo_root="$(cd "$repo_root" && pwd -P)"
head_sha="$(cat "$run_dir/head-sha.txt")"
target="${2:-$run_dir/isolated-worktree}"
[ ! -e "$target" ] && [ ! -L "$target" ] || die 'target already exists'
target_parent="$(dirname "$target")"
[ -d "$target_parent" ] || die 'target parent does not exist'
target_parent="$(cd "$target_parent" && pwd -P)"
target="$target_parent/$(basename "$target")"

case "$target" in
  "$run_dir"/*) ;;
  *) die 'target must be inside the run directory' ;;
esac
[ "$target" != "$repo_root" ] || die 'target cannot be the active checkout'

log="$run_dir/worktree-add.log"
if ! git -C "$repo_root" worktree add --detach "$target" "$head_sha" >"$log" 2>&1; then
  die "git worktree add failed; see $log"
fi
target="$(cd "$target" && pwd -P)"
printf '%s\n' "$target" >"$run_dir/isolated-worktree.txt"
printf '%s\n' "$target"
