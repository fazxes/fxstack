#!/usr/bin/env bash
set -euo pipefail

unsafe() {
  printf 'verify-scope: unsafe input: %s\n' "$*" >&2
  exit 2
}

normalize_origin() {
  case "${1%/}" in
    https://github.com/vercel-labs/fx|https://github.com/vercel-labs/fx.git|\
    git@github.com:vercel-labs/fx|git@github.com:vercel-labs/fx.git|\
    ssh://git@github.com/vercel-labs/fx|ssh://git@github.com/vercel-labs/fx.git)
      printf '%s\n' 'https://github.com/vercel-labs/fx.git'
      ;;
    *)
      return 1
      ;;
  esac
}

[ "$#" -eq 1 ] || unsafe 'usage: verify-scope.sh RUN_DIR'
run_dir="$1"
[ -d "$run_dir" ] || unsafe 'run directory does not exist'
run_dir="$(cd "$run_dir" && pwd -P)"

required='schema-version.txt mode.txt repo-root.txt remote.txt base-ref.txt base-sha.txt head-sha.txt merge-base-sha.txt diff-sha256.txt worktree-status.txt instruction-hashes.txt run-root.txt'
for file in $required; do
  [ -f "$run_dir/$file" ] || unsafe "missing $file"
done

[ "$(cat "$run_dir/schema-version.txt")" = '1' ] ||
  unsafe 'unsupported schema version'
[ "$(cat "$run_dir/run-root.txt")" = "$run_dir" ] ||
  unsafe 'run directory identity mismatch'

repo_recorded="$(cat "$run_dir/repo-root.txt")"
[ -d "$repo_recorded" ] || unsafe 'recorded repository does not exist'
repo_root="$(cd "$repo_recorded" && pwd -P)"
[ "$repo_root" = "$repo_recorded" ] || unsafe 'repository path is not canonical'
[ "$(basename "$repo_root")" != 'fx-prep' ] || unsafe 'fx-prep is not product scope'

origin_raw="$(git -C "$repo_root" remote get-url origin 2>/dev/null)" ||
  unsafe 'origin remote is missing'
remote_identity="$(normalize_origin "$origin_raw")" ||
  unsafe 'origin does not identify vercel-labs/fx'
[ "$remote_identity" = "$(cat "$run_dir/remote.txt")" ] ||
  unsafe 'remote identity changed'

stale=0
mark_stale() {
  printf 'verify-scope: STALE: %s\n' "$*" >&2
  stale=1
}

base_ref="$(cat "$run_dir/base-ref.txt")"
expected_base="$(cat "$run_dir/base-sha.txt")"
expected_head="$(cat "$run_dir/head-sha.txt")"
expected_merge_base="$(cat "$run_dir/merge-base-sha.txt")"
expected_diff="$(cat "$run_dir/diff-sha256.txt")"

current_base="$(git -C "$repo_root" rev-parse --verify "$base_ref^{commit}" 2>/dev/null || true)"
current_head="$(git -C "$repo_root" rev-parse --verify 'HEAD^{commit}' 2>/dev/null || true)"
[ -n "$current_base" ] || mark_stale 'base ref no longer resolves'
[ -n "$current_head" ] || mark_stale 'HEAD no longer resolves'

if [ -n "$current_base" ] && [ "$current_base" != "$expected_base" ]; then
  mark_stale 'base SHA changed'
fi
if [ -n "$current_head" ] && [ "$current_head" != "$expected_head" ]; then
  mark_stale 'head SHA changed'
fi

if [ -n "$current_base" ] && [ -n "$current_head" ]; then
  current_merge_base="$(git -C "$repo_root" merge-base "$current_base" "$current_head" 2>/dev/null || true)"
  [ "$current_merge_base" = "$expected_merge_base" ] ||
    mark_stale 'merge base changed'
  diff_tmp="$(mktemp /private/tmp/fx-pr-gauntlet-diff.XXXXXX)"
  trap 'rm -f "$diff_tmp"' EXIT
  git -C "$repo_root" -c core.quotePath=false diff --no-ext-diff --binary \
    "$current_base...$current_head" >"$diff_tmp"
  current_diff="$(shasum -a 256 "$diff_tmp" | awk '{print $1}')"
  [ "$current_diff" = "$expected_diff" ] || mark_stale 'committed diff changed'
  rm -f "$diff_tmp"
  trap - EXIT
fi

while IFS=$'\t' read -r expected_hash instruction; do
  [ -n "$expected_hash" ] || continue
  if [ ! -f "$instruction" ]; then
    mark_stale "instruction file disappeared: $instruction"
    continue
  fi
  current_hash="$(shasum -a 256 "$instruction" | awk '{print $1}')"
  [ "$current_hash" = "$expected_hash" ] ||
    mark_stale "instruction file changed: $instruction"
done <"$run_dir/instruction-hashes.txt"

current_status="$(git -C "$repo_root" status --porcelain=v1 --untracked-files=all)"
recorded_status="$(cat "$run_dir/worktree-status.txt")"
if [ -z "$current_status" ]; then
  current_status='# clean'
fi
if [ "$current_status" != "$recorded_status" ]; then
  printf '%s\n' 'verify-scope: advisory: uncommitted worktree status changed' >&2
fi

[ "$stale" -eq 0 ] || exit 1
printf '%s\n' 'scope unchanged'
