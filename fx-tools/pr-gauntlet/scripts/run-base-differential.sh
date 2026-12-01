#!/usr/bin/env bash
set -euo pipefail

# Runs one command at the frozen head and at the frozen base inside the
# recorded isolated worktree, then restores a clean head checkout.

die() {
  printf 'run-base-differential: %s\n' "$*" >&2
  exit 2
}

usage='usage: run-base-differential.sh RUN_DIR LABEL [--timeout SECONDS] [--carry PATH]... [--patch FILE] -- COMMAND [ARG...]'

[ "$#" -ge 2 ] || die "$usage"
run_dir="$1"
label="$2"
shift 2

timeout_seconds=600
carry=()
patch=''
while [ "$#" -gt 0 ]; do
  case "$1" in
    --timeout)
      [ "$#" -ge 2 ] || die '--timeout needs a value'
      timeout_seconds="$2"
      shift 2
      ;;
    --carry)
      [ "$#" -ge 2 ] || die '--carry needs a path'
      carry+=("$2")
      shift 2
      ;;
    --patch)
      [ "$#" -ge 2 ] || die '--patch needs a file'
      patch="$2"
      shift 2
      ;;
    --)
      shift
      break
      ;;
    *)
      die "$usage"
      ;;
  esac
done
[ "$#" -ge 1 ] || die 'missing COMMAND after --'

case "$label" in
  ''|*[!A-Za-z0-9._-]*) die 'LABEL may contain only letters, digits, dot, dash, and underscore' ;;
esac
case "$timeout_seconds" in
  ''|*[!0-9]*) die '--timeout must be a positive integer' ;;
esac
[ "$timeout_seconds" -gt 0 ] || die '--timeout must be a positive integer'

[ -d "$run_dir" ] || die 'run directory does not exist'
run_dir="$(cd "$run_dir" && pwd -P)"
script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
"$script_dir/verify-scope.sh" "$run_dir" >/dev/null ||
  die 'scope verification failed; evidence would be STALE'

[ -f "$run_dir/isolated-worktree.txt" ] ||
  die 'no isolated worktree is recorded; run prepare-isolated-worktree.sh first'
repo_root="$(cd "$(cat "$run_dir/repo-root.txt")" && pwd -P)"
worktree_recorded="$(cat "$run_dir/isolated-worktree.txt")"
[ -d "$worktree_recorded" ] || die 'recorded isolated worktree does not exist'
worktree="$(cd "$worktree_recorded" && pwd -P)"
case "$worktree" in
  "$run_dir"/*) ;;
  *) die 'recorded worktree is outside the run directory' ;;
esac
[ "$worktree" != "$repo_root" ] || die 'refusing to operate on the active checkout'
[ "$(git -C "$worktree" rev-parse --show-toplevel)" = "$worktree" ] ||
  die 'recorded worktree is not a Git checkout root'

head_sha="$(cat "$run_dir/head-sha.txt")"
base_sha="$(cat "$run_dir/base-sha.txt")"
[ "$(git -C "$worktree" rev-parse HEAD)" = "$head_sha" ] ||
  die 'isolated worktree is not at the frozen head'
[ -z "$(git -C "$worktree" status --porcelain=v1 --untracked-files=all)" ] ||
  die 'isolated worktree has uncommitted changes; restore a clean head first'

for path in ${carry[@]+"${carry[@]}"}; do
  case "$path" in
    /*|..|../*|*/..|*/../*) die "carry path must be relative to the repo: $path" ;;
  esac
  case "$path" in
    src/*.zig)
      die "refusing to carry $path: inline Zig tests share a file with the code, so carrying it carries the change; port only the test block with --patch"
      ;;
  esac
  git -C "$worktree" cat-file -e "$head_sha:$path" 2>/dev/null ||
    die "carry path does not exist at head: $path"
done

if [ -n "$patch" ]; then
  [ -f "$patch" ] || die 'patch file does not exist'
  patch="$(cd "$(dirname "$patch")" && pwd -P)/$(basename "$patch")"
fi

out_dir="$run_dir/base-differential/$label"
[ ! -e "$out_dir" ] || die "label already used: $out_dir"
mkdir -p "$out_dir"
printf '%s\n' "$timeout_seconds" >"$out_dir/timeout-seconds.txt"
: >"$out_dir/carried-paths.txt"
for path in ${carry[@]+"${carry[@]}"}; do
  printf '%s\n' "$path" >>"$out_dir/carried-paths.txt"
done
if [ -n "$patch" ]; then
  cp "$patch" "$out_dir/base-patch.diff"
  shasum -a 256 "$patch" | awk '{print $1}' >"$out_dir/base-patch-sha256.txt"
fi

current_pid=''
stop_child() {
  if [ -n "$current_pid" ] && kill -0 "$current_pid" 2>/dev/null; then
    kill -TERM -- "-$current_pid" 2>/dev/null || true
    sleep 2
    kill -KILL -- "-$current_pid" 2>/dev/null || true
    wait "$current_pid" 2>/dev/null || true
  fi
  current_pid=''
}

record_binary() {
  if [ -f "$worktree/zig-out/bin/fx" ]; then
    shasum -a 256 "$worktree/zig-out/bin/fx" | awk '{print $1}' >"$1/binary-sha256.txt"
  fi
}

run_side() {
  local side="$1"
  shift
  local out="$out_dir/$side"
  local status=0
  local elapsed=0
  mkdir -p "$out"
  printf '%q ' "$@" >"$out/command.txt"
  printf '\n' >>"$out/command.txt"
  git -C "$worktree" rev-parse HEAD >"$out/checkout-sha.txt"
  set -m
  (cd "$worktree" && exec "$@") </dev/null >"$out/stdout" 2>"$out/stderr" &
  current_pid=$!
  set +m
  while kill -0 "$current_pid" 2>/dev/null; do
    if [ "$elapsed" -ge "$timeout_seconds" ]; then
      stop_child
      printf 'timeout\n' >"$out/exit-status.txt"
      record_binary "$out"
      return 0
    fi
    sleep 1
    elapsed=$((elapsed + 1))
  done
  wait "$current_pid" || status=$?
  current_pid=''
  printf '%s\n' "$status" >"$out/exit-status.txt"
  record_binary "$out"
}

on_base=0
restore_head() {
  [ "$on_base" -eq 1 ] || return 0
  on_base=0
  if git -C "$worktree" reset -q --hard &&
    git -C "$worktree" clean -q -fd &&
    git -C "$worktree" checkout -q --detach "$head_sha" &&
    [ "$(git -C "$worktree" rev-parse HEAD)" = "$head_sha" ] &&
    [ -z "$(git -C "$worktree" status --porcelain=v1 --untracked-files=all)" ]; then
    printf 'restored\t%s\n' "$head_sha" >"$out_dir/restore-status.txt"
  else
    printf 'failed\n' >"$out_dir/restore-status.txt"
    printf 'run-base-differential: RESTORE FAILED; isolated worktree is not a clean head: %s\n' \
      "$worktree" >&2
    exit 3
  fi
}

on_exit() {
  stop_child
  restore_head
}
trap on_exit EXIT
trap 'exit 130' INT TERM

run_side head "$@"

on_base=1
git -C "$worktree" checkout -q --detach "$base_sha" ||
  die 'could not check out the base commit'
for path in ${carry[@]+"${carry[@]}"}; do
  git -C "$worktree" checkout -q "$head_sha" -- "$path" ||
    die "could not carry $path from head"
done
if [ -n "$patch" ]; then
  git -C "$worktree" apply --whitespace=nowarn "$patch" ||
    die 'base patch does not apply to the base commit'
fi
git -C "$worktree" status --porcelain=v1 --untracked-files=all \
  >"$out_dir/base-worktree-changes.txt"
run_side base "$@"
restore_head

head_exit="$(cat "$out_dir/head/exit-status.txt")"
base_exit="$(cat "$out_dir/base/exit-status.txt")"
if [ "$head_exit" = timeout ] || [ "$base_exit" = timeout ]; then
  relation=timeout
elif [ "$head_exit" != 0 ]; then
  relation=head-fails
elif [ "$base_exit" != 0 ]; then
  relation=pins-change
else
  relation=passes-on-both
fi
if cmp -s "$out_dir/head/stdout" "$out_dir/base/stdout"; then
  stdout_same=yes
else
  stdout_same=no
fi

binary_note='none'
if [ -f "$out_dir/head/binary-sha256.txt" ] && [ -f "$out_dir/base/binary-sha256.txt" ]; then
  if cmp -s "$out_dir/head/binary-sha256.txt" "$out_dir/base/binary-sha256.txt"; then
    binary_note='head and base ran the same zig-out/bin/fx; confirm COMMAND rebuilds before trusting the base result'
  else
    binary_note='zig-out/bin/fx now holds the base build; rebuild before further head experiments'
  fi
elif [ -f "$out_dir/base/binary-sha256.txt" ]; then
  binary_note='zig-out/bin/fx may hold the base build; rebuild before further head experiments'
fi

cat >"$out_dir/summary.txt" <<EOF
label: $label
head_sha: $head_sha
base_sha: $base_sha
timeout_seconds: $timeout_seconds
head_exit: $head_exit
base_exit: $base_exit
relation: $relation
stdout_same: $stdout_same
binary_note: $binary_note
artifacts: $out_dir
EOF
cat "$out_dir/summary.txt"
