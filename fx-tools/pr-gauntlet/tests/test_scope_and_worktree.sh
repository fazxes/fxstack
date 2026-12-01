#!/usr/bin/env bash
set -u

skill_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
scripts="$skill_root/scripts"
tmp_root="$(mktemp -d /private/tmp/fx-pr-gauntlet-tests.XXXXXX)"
passed=0
failed=0

cleanup() {
  find "$tmp_root" -type d -name .git -prune -o -type f -name isolated-worktree.txt -print |
    while IFS= read -r record; do
      run_dir="$(dirname "$record")"
      "$scripts/cleanup-isolated-worktree.sh" "$run_dir" >/dev/null 2>&1 || true
    done
  find "$tmp_root" -depth -delete
}
trap cleanup EXIT

pass() {
  passed=$((passed + 1))
  printf 'ok %d - %s\n' "$passed" "$1"
}

fail() {
  failed=$((failed + 1))
  printf 'not ok %d - %s\n' "$((passed + failed))" "$1"
}

expect_success() {
  name="$1"
  shift
  if "$@" >/dev/null 2>&1; then
    pass "$name"
  else
    fail "$name"
  fi
}

expect_failure() {
  name="$1"
  shift
  if "$@" >/dev/null 2>&1; then
    fail "$name"
  else
    pass "$name"
  fi
}

init_repo() {
  repo="$1"
  remote="${2:-https://github.com/vercel-labs/fx.git}"
  mkdir -p "$repo/src/core/nested"
  git init -q -b main "$repo"
  git -C "$repo" config user.name Test
  git -C "$repo" config user.email test@example.com
  git -C "$repo" remote add origin "$remote"
  printf 'workspace rules\n' >"$(dirname "$repo")/AGENTS.md"
  printf 'repo rules\n' >"$repo/AGENTS.md"
  printf 'contributing\n' >"$repo/CONTRIBUTING.md"
  printf 'core rules\n' >"$repo/src/core/AGENTS.md"
  printf 'base\n' >"$repo/src/core/nested/value.txt"
  git -C "$repo" add AGENTS.md CONTRIBUTING.md src
  git -C "$repo" commit -q -m base
}

add_feature_commit() {
  repo="$1"
  git -C "$repo" switch -q -c feature
  printf 'feature\n' >>"$repo/src/core/nested/value.txt"
  printf 'new\n' >"$repo/src/core/nested/new.txt"
  git -C "$repo" add src
  git -C "$repo" commit -q -m feature
}

new_run_dir() {
  "$scripts/create-run-dir.sh" "$tmp_root/runs"
}

test_create_run_dirs() {
  first="$(new_run_dir)" || return 1
  second="$(new_run_dir)" || return 1
  test "$first" != "$second" &&
    test -d "$first" &&
    test -d "$second" &&
    test -z "$(find "$first" -mindepth 1 -print -quit)" &&
    test -z "$(find "$second" -mindepth 1 -print -quit)"
}

test_non_git() {
  non_git="$tmp_root/non-git"
  mkdir -p "$non_git"
  run_dir="$(new_run_dir)" || return 1
  ! "$scripts/collect-scope.sh" "$non_git" main "$run_dir"
}

test_bad_origin() {
  repo="$tmp_root/bad-origin/fx"
  init_repo "$repo" https://github.com/example/fx.git
  add_feature_commit "$repo"
  run_dir="$(new_run_dir)" || return 1
  ! "$scripts/collect-scope.sh" "$repo" main "$run_dir"
}

test_fx_prep() {
  repo="$tmp_root/prep/fx-prep"
  init_repo "$repo"
  add_feature_commit "$repo"
  run_dir="$(new_run_dir)" || return 1
  ! "$scripts/collect-scope.sh" "$repo" main "$run_dir"
}

test_zero_commit_range() {
  repo="$tmp_root/zero/fx"
  init_repo "$repo"
  git -C "$repo" switch -q -c feature
  run_dir="$(new_run_dir)" || return 1
  ! "$scripts/collect-scope.sh" "$repo" main "$run_dir"
}

setup_collected_scope() {
  repo="$tmp_root/$1/fx repo"
  init_repo "$repo"
  add_feature_commit "$repo"
  run_dir="$(new_run_dir)" || return 1
  "$scripts/collect-scope.sh" "$repo" main "$run_dir" >/dev/null
}

test_scope_artifacts() {
  setup_collected_scope scope-artifacts || return 1
  for file in schema-version.txt mode.txt repo-root.txt remote.txt branch.txt \
    branch-slug.txt base-ref.txt base-sha.txt head-sha.txt merge-base-sha.txt \
    commits.txt changed-files.txt diff-stat.txt diff-full.txt diff-sha256.txt \
    worktree-status.txt instruction-hashes.txt run-root.txt scope-manifest.yaml; do
    test -s "$run_dir/$file" || return 1
  done
  grep -Fq 'src/core/nested/value.txt' "$run_dir/changed-files.txt" &&
    grep -Fq 'src/core/AGENTS.md' "$run_dir/instruction-hashes.txt" &&
    grep -Fq 'CONTRIBUTING.md' "$run_dir/instruction-hashes.txt"
}

test_dirty_excluded_from_diff() {
  setup_collected_scope dirty || return 1
  printf 'unstaged-marker\n' >>"$repo/src/core/nested/value.txt"
  printf 'staged-marker\n' >"$repo/staged-only.txt"
  printf 'untracked-marker\n' >"$repo/untracked-only.txt"
  git -C "$repo" add staged-only.txt
  fresh_run="$(new_run_dir)" || return 1
  "$scripts/collect-scope.sh" "$repo" main "$fresh_run" >/dev/null || return 1
  grep -Fq 'staged-only.txt' "$fresh_run/worktree-status.txt" &&
    grep -Fq 'untracked-only.txt' "$fresh_run/worktree-status.txt" &&
    ! grep -Fq 'staged-marker' "$fresh_run/diff-full.txt" &&
    ! grep -Fq 'unstaged-marker' "$fresh_run/diff-full.txt" &&
    ! grep -Fq 'untracked-marker' "$fresh_run/diff-full.txt"
}

test_spaces() {
  setup_collected_scope "path with spaces" || return 1
  test "$(cat "$run_dir/repo-root.txt")" = "$repo"
}

test_verify_unchanged() {
  setup_collected_scope verify-clean || return 1
  "$scripts/verify-scope.sh" "$run_dir"
}

test_verify_new_commit() {
  setup_collected_scope verify-head || return 1
  git -C "$repo" commit -q --allow-empty -m later
  set +e
  "$scripts/verify-scope.sh" "$run_dir" >/dev/null 2>&1
  status=$?
  set -e
  test "$status" -eq 1
}

test_verify_base_change() {
  setup_collected_scope verify-base || return 1
  git -C "$repo" update-ref refs/heads/main HEAD
  set +e
  "$scripts/verify-scope.sh" "$run_dir" >/dev/null 2>&1
  status=$?
  set -e
  test "$status" -eq 1
}

test_verify_instruction_change() {
  setup_collected_scope verify-instructions || return 1
  printf 'changed rules\n' >>"$repo/src/core/AGENTS.md"
  set +e
  "$scripts/verify-scope.sh" "$run_dir" >/dev/null 2>&1
  status=$?
  set -e
  test "$status" -eq 1
}

test_prepare_detached() {
  setup_collected_scope prepare || return 1
  "$scripts/prepare-isolated-worktree.sh" "$run_dir" >/dev/null || return 1
  isolated="$(cat "$run_dir/isolated-worktree.txt")"
  test -d "$isolated" &&
    test "$(git -C "$isolated" rev-parse HEAD)" = "$(cat "$run_dir/head-sha.txt")" &&
    test "$(git -C "$isolated" symbolic-ref -q HEAD || true)" = ""
}

test_refuse_active_checkout() {
  setup_collected_scope refuse-active || return 1
  ! "$scripts/prepare-isolated-worktree.sh" "$run_dir" "$repo"
}

test_refuse_outside_target() {
  setup_collected_scope refuse-outside || return 1
  ! "$scripts/prepare-isolated-worktree.sh" "$run_dir" "$tmp_root/outside-target"
}

test_isolated_mutation_preserves_active() {
  setup_collected_scope isolated-mutation || return 1
  active_head="$(git -C "$repo" rev-parse HEAD)"
  active_status="$(git -C "$repo" status --porcelain=v1 --untracked-files=all)"
  "$scripts/prepare-isolated-worktree.sh" "$run_dir" >/dev/null || return 1
  isolated="$(cat "$run_dir/isolated-worktree.txt")"
  printf 'mutation\n' >>"$isolated/src/core/nested/value.txt"
  test "$(git -C "$repo" rev-parse HEAD)" = "$active_head" &&
    test "$(git -C "$repo" status --porcelain=v1 --untracked-files=all)" = "$active_status"
}

test_cleanup_refuses_unrecorded() {
  setup_collected_scope cleanup-unrecorded || return 1
  mkdir -p "$run_dir/not-a-worktree"
  printf '%s\n' "$run_dir/not-a-worktree" >"$run_dir/isolated-worktree.txt"
  ! "$scripts/cleanup-isolated-worktree.sh" "$run_dir"
}

test_cleanup_recorded() {
  setup_collected_scope cleanup || return 1
  "$scripts/prepare-isolated-worktree.sh" "$run_dir" >/dev/null || return 1
  isolated="$(cat "$run_dir/isolated-worktree.txt")"
  printf 'evidence\n' >"$run_dir/reproducer.txt"
  "$scripts/cleanup-isolated-worktree.sh" "$run_dir" >/dev/null || return 1
  test ! -e "$isolated" &&
    test -f "$run_dir/isolated-worktree.txt" &&
    test -f "$run_dir/reproducer.txt" &&
    grep -Fq 'removed' "$run_dir/cleanup-status.txt"
}

setup_isolated() {
  setup_collected_scope "$1" || return 1
  "$scripts/prepare-isolated-worktree.sh" "$run_dir" >/dev/null || return 1
  isolated="$(cat "$run_dir/isolated-worktree.txt")"
}

isolated_is_clean_head() {
  test "$(git -C "$isolated" rev-parse HEAD)" = "$(cat "$run_dir/head-sha.txt")" &&
    test -z "$(git -C "$isolated" status --porcelain=v1 --untracked-files=all)"
}

test_differential_pins_change() {
  setup_isolated diff-pins || return 1
  active_head="$(git -C "$repo" rev-parse HEAD)"
  active_status="$(git -C "$repo" status --porcelain=v1 --untracked-files=all)"
  "$scripts/run-base-differential.sh" "$run_dir" pins -- \
    grep -q feature src/core/nested/value.txt >/dev/null || return 1
  out="$run_dir/base-differential/pins"
  grep -Fxq 'relation: pins-change' "$out/summary.txt" &&
    test "$(cat "$out/head/exit-status.txt")" = 0 &&
    test "$(cat "$out/base/exit-status.txt")" = 1 &&
    test "$(cat "$out/base/checkout-sha.txt")" = "$(cat "$run_dir/base-sha.txt")" &&
    grep -q '^restored' "$out/restore-status.txt" &&
    isolated_is_clean_head &&
    test "$(git -C "$repo" rev-parse HEAD)" = "$active_head" &&
    test "$(git -C "$repo" status --porcelain=v1 --untracked-files=all)" = "$active_status"
}

test_differential_carry() {
  setup_isolated diff-carry || return 1
  "$scripts/run-base-differential.sh" "$run_dir" carry \
    --carry src/core/nested/new.txt -- test -f src/core/nested/new.txt >/dev/null ||
    return 1
  out="$run_dir/base-differential/carry"
  grep -Fxq 'relation: passes-on-both' "$out/summary.txt" &&
    grep -Fq 'src/core/nested/new.txt' "$out/base-worktree-changes.txt" &&
    isolated_is_clean_head
}

test_differential_patch() {
  setup_isolated diff-patch || return 1
  patch_file="$tmp_root/diff-patch.diff"
  cat >"$patch_file" <<'EOF'
diff --git a/src/core/nested/value.txt b/src/core/nested/value.txt
--- a/src/core/nested/value.txt
+++ b/src/core/nested/value.txt
@@ -1 +1,2 @@
 base
+ported
EOF
  "$scripts/run-base-differential.sh" "$run_dir" patch --patch "$patch_file" -- \
    grep -qE 'feature|ported' src/core/nested/value.txt >/dev/null || return 1
  out="$run_dir/base-differential/patch"
  grep -Fxq 'relation: passes-on-both' "$out/summary.txt" &&
    test -s "$out/base-patch-sha256.txt" &&
    isolated_is_clean_head
}

test_differential_refuses_zig_carry() {
  setup_isolated diff-zig || return 1
  ! "$scripts/run-base-differential.sh" "$run_dir" zig \
    --carry src/core/thing.zig -- true >/dev/null 2>&1 &&
    test ! -e "$run_dir/base-differential/zig" &&
    isolated_is_clean_head
}

test_differential_refuses_dirty() {
  setup_isolated diff-dirty || return 1
  printf 'scratch\n' >"$isolated/scratch.txt"
  ! "$scripts/run-base-differential.sh" "$run_dir" dirty -- true >/dev/null 2>&1 &&
    test "$(git -C "$isolated" rev-parse HEAD)" = "$(cat "$run_dir/head-sha.txt")" &&
    test -f "$isolated/scratch.txt"
}

test_differential_timeout_kills_group() {
  setup_isolated diff-timeout || return 1
  pid_file="$tmp_root/diff-timeout.pid"
  start="$(date +%s)"
  "$scripts/run-base-differential.sh" "$run_dir" slow --timeout 1 -- \
    sh -c "sleep 30 & echo \$! >'$pid_file'; wait" >/dev/null || return 1
  elapsed=$(($(date +%s) - start))
  out="$run_dir/base-differential/slow"
  test "$elapsed" -lt 20 &&
    grep -Fxq 'relation: timeout' "$out/summary.txt" &&
    test "$(cat "$out/head/exit-status.txt")" = timeout &&
    ! kill -0 "$(cat "$pid_file")" 2>/dev/null &&
    isolated_is_clean_head
}

test_differential_interrupt_restores_head() {
  setup_isolated diff-interrupt || return 1
  "$scripts/run-base-differential.sh" "$run_dir" interrupted -- \
    sh -c 'grep -q feature src/core/nested/value.txt || sleep 30' >/dev/null 2>&1 &
  script_pid=$!
  for _ in 1 2 3 4 5 6 7 8 9 10; do
    test -d "$run_dir/base-differential/interrupted/base" && break
    sleep 1
  done
  sleep 1
  kill -TERM "$script_pid"
  wait "$script_pid"
  status=$?
  test "$status" -eq 130 &&
    grep -q '^restored' "$run_dir/base-differential/interrupted/restore-status.txt" &&
    isolated_is_clean_head
}

expect_success "create-run-dir returns unique empty directories" test_create_run_dirs
expect_success "collect-scope rejects a non-Git directory" test_non_git
expect_success "collect-scope rejects a non-vercel-labs/fx origin" test_bad_origin
expect_success "collect-scope rejects fx-prep product scope" test_fx_prep
expect_success "collect-scope rejects a zero-commit branch" test_zero_commit_range
expect_success "collect-scope captures the complete committed scope" test_scope_artifacts
expect_success "dirty files stay outside the committed diff" test_dirty_excluded_from_diff
expect_success "paths containing spaces are handled" test_spaces
expect_success "verify-scope passes without changes" test_verify_unchanged
expect_success "verify-scope detects a new commit" test_verify_new_commit
expect_success "verify-scope detects a changed base ref" test_verify_base_change
expect_success "verify-scope detects a changed instruction file" test_verify_instruction_change
expect_success "prepare creates a detached frozen checkout" test_prepare_detached
expect_success "prepare refuses the active checkout path" test_refuse_active_checkout
expect_success "prepare refuses targets outside the run directory" test_refuse_outside_target
expect_success "isolated mutation preserves active head and status" test_isolated_mutation_preserves_active
expect_success "cleanup refuses an unrecorded path" test_cleanup_refuses_unrecorded
expect_success "cleanup removes only the recorded worktree" test_cleanup_recorded
expect_success "base differential reports a test that pins the change" test_differential_pins_change
expect_success "base differential carries a head-only test file" test_differential_carry
expect_success "base differential applies a ported test patch on base" test_differential_patch
expect_success "base differential refuses to carry Zig source" test_differential_refuses_zig_carry
expect_success "base differential refuses a dirty isolated worktree" test_differential_refuses_dirty
expect_success "base differential timeout kills the command group" test_differential_timeout_kills_group
expect_success "base differential restores head after interruption" test_differential_interrupt_restores_head

printf '%d passed, %d failed\n' "$passed" "$failed"
test "$failed" -eq 0
