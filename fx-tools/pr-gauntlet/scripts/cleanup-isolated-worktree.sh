#!/usr/bin/env bash
set -euo pipefail

die() {
  printf 'cleanup-isolated-worktree: %s\n' "$*" >&2
  exit 2
}

[ "$#" -eq 1 ] || die 'usage: cleanup-isolated-worktree.sh RUN_DIR'
run_dir="$1"
[ -d "$run_dir" ] || die 'run directory does not exist'
run_dir="$(cd "$run_dir" && pwd -P)"
[ -f "$run_dir/isolated-worktree.txt" ] ||
  die 'isolated-worktree.txt is missing'
[ -f "$run_dir/repo-root.txt" ] || die 'repo-root.txt is missing'

repo_root="$(cat "$run_dir/repo-root.txt")"
[ -d "$repo_root" ] || die 'recorded repository does not exist'
repo_root="$(cd "$repo_root" && pwd -P)"

target_recorded="$(cat "$run_dir/isolated-worktree.txt")"
[ -n "$target_recorded" ] || die 'recorded worktree path is empty'
if [ -d "$target_recorded" ]; then
  target="$(cd "$target_recorded" && pwd -P)"
else
  target_parent="$(dirname "$target_recorded")"
  [ -d "$target_parent" ] || die 'recorded target parent does not exist'
  target_parent="$(cd "$target_parent" && pwd -P)"
  target="$target_parent/$(basename "$target_recorded")"
fi

case "$target" in
  "$run_dir"/*) ;;
  *) die 'recorded target is outside the run directory' ;;
esac
[ "$target" != "$repo_root" ] || die 'refusing to remove the active checkout'

registered=0
while IFS= read -r line; do
  case "$line" in
    'worktree '*)
      [ "${line#worktree }" = "$target" ] && registered=1
      ;;
  esac
done < <(git -C "$repo_root" worktree list --porcelain)
[ "$registered" -eq 1 ] || die 'recorded path is not a registered worktree'

log="$run_dir/worktree-remove.log"
if ! git -C "$repo_root" worktree remove --force "$target" >"$log" 2>&1; then
  die "git worktree remove failed; see $log"
fi
printf 'removed\t%s\t%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$target" \
  >>"$run_dir/cleanup-status.txt"
printf '%s\n' "$target"
