#!/usr/bin/env bash
set -euo pipefail

die() {
  printf 'collect-scope: %s\n' "$*" >&2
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

yaml_escape() {
  local value="$1"
  value="${value//\\/\\\\}"
  value="${value//\"/\\\"}"
  printf '%s' "$value"
}

if [ "$#" -ne 3 ]; then
  die 'usage: collect-scope.sh REPO_PATH BASE_REF EMPTY_RUN_DIR'
fi

repo_path="$1"
base_ref="$2"
run_dir="$3"

repo_root="$(git -C "$repo_path" rev-parse --show-toplevel 2>/dev/null)" ||
  die 'repository path is not inside a Git checkout'
repo_root="$(cd "$repo_root" && pwd -P)"
[ "$(basename "$repo_root")" != 'fx-prep' ] ||
  die 'fx-prep cannot be audited as product scope'

origin_raw="$(git -C "$repo_root" remote get-url origin 2>/dev/null)" ||
  die 'origin remote is missing'
remote_identity="$(normalize_origin "$origin_raw")" ||
  die 'origin does not identify vercel-labs/fx'

[ -d "$run_dir" ] || die 'run directory must already exist'
run_dir="$(cd "$run_dir" && pwd -P)"
[ -z "$(find "$run_dir" -mindepth 1 -print -quit)" ] ||
  die 'run directory must be empty'

base_sha="$(git -C "$repo_root" rev-parse --verify "$base_ref^{commit}" 2>/dev/null)" ||
  die 'base ref does not resolve to a commit'
head_sha="$(git -C "$repo_root" rev-parse --verify 'HEAD^{commit}' 2>/dev/null)" ||
  die 'HEAD does not resolve to a commit'
merge_base_sha="$(git -C "$repo_root" merge-base "$base_sha" "$head_sha" 2>/dev/null)" ||
  die 'base and head do not have a merge base'
commit_count="$(git -C "$repo_root" rev-list --count "$base_sha..$head_sha")"
[ "$commit_count" -gt 0 ] ||
  die 'scope must contain at least one commit beyond the base'

branch="$(git -C "$repo_root" symbolic-ref --quiet --short HEAD 2>/dev/null || printf '%s' detached)"
branch_slug="$(printf '%s' "$branch" | tr '/[:space:]' '--' | tr -cd 'A-Za-z0-9._-')"
[ -n "$branch_slug" ] || branch_slug='detached'

printf '1\n' >"$run_dir/schema-version.txt"
printf 'branch\n' >"$run_dir/mode.txt"
printf '%s\n' "$repo_root" >"$run_dir/repo-root.txt"
printf '%s\n' "$remote_identity" >"$run_dir/remote.txt"
printf '%s\n' "$branch" >"$run_dir/branch.txt"
printf '%s\n' "$branch_slug" >"$run_dir/branch-slug.txt"
printf '%s\n' "$base_ref" >"$run_dir/base-ref.txt"
printf '%s\n' "$base_sha" >"$run_dir/base-sha.txt"
printf '%s\n' "$head_sha" >"$run_dir/head-sha.txt"
printf '%s\n' "$merge_base_sha" >"$run_dir/merge-base-sha.txt"
printf '%s\n' "$run_dir" >"$run_dir/run-root.txt"

git -C "$repo_root" log --format='%H %s' "$base_sha..$head_sha" \
  >"$run_dir/commits.txt"
git -C "$repo_root" -c core.quotePath=false diff --name-only \
  "$base_sha...$head_sha" >"$run_dir/changed-files.txt"
git -C "$repo_root" -c core.quotePath=false diff --stat \
  "$base_sha...$head_sha" >"$run_dir/diff-stat.txt"
git -C "$repo_root" -c core.quotePath=false diff --no-ext-diff --binary \
  "$base_sha...$head_sha" >"$run_dir/diff-full.txt"
shasum -a 256 "$run_dir/diff-full.txt" | awk '{print $1}' \
  >"$run_dir/diff-sha256.txt"

status="$(git -C "$repo_root" status --porcelain=v1 --untracked-files=all)"
if [ -n "$status" ]; then
  printf '%s\n' "$status" >"$run_dir/worktree-status.txt"
  dirty_state='present'
else
  printf '# clean\n' >"$run_dir/worktree-status.txt"
  dirty_state='clean'
fi

instruction_candidates="$run_dir/.instruction-candidates"
: >"$instruction_candidates"
for fixed in "$(dirname "$repo_root")/AGENTS.md" \
  "$repo_root/AGENTS.md" "$repo_root/CONTRIBUTING.md"; do
  [ -f "$fixed" ] && printf '%s\n' "$fixed" >>"$instruction_candidates"
done

while IFS= read -r changed_path; do
  [ -n "$changed_path" ] || continue
  cursor="$repo_root/$(dirname "$changed_path")"
  while [ "$cursor" = "$repo_root" ] || [[ "$cursor" == "$repo_root/"* ]]; do
    [ -f "$cursor/AGENTS.md" ] &&
      printf '%s\n' "$cursor/AGENTS.md" >>"$instruction_candidates"
    [ "$cursor" = "$repo_root" ] && break
    cursor="$(dirname "$cursor")"
  done
done <"$run_dir/changed-files.txt"

sort -u "$instruction_candidates" |
  while IFS= read -r instruction; do
    [ -n "$instruction" ] || continue
    hash="$(shasum -a 256 "$instruction" | awk '{print $1}')"
    printf '%s\t%s\n' "$hash" "$instruction"
  done >"$run_dir/instruction-hashes.txt"
rm "$instruction_candidates"

diff_sha256="$(cat "$run_dir/diff-sha256.txt")"
cat >"$run_dir/scope-manifest.yaml" <<EOF
schema_version: 1
mode: branch
repo_root: "$(yaml_escape "$repo_root")"
remote_identity: "$remote_identity"
branch: "$(yaml_escape "$branch")"
base_sha: "$base_sha"
head_sha: "$head_sha"
merge_base_sha: "$merge_base_sha"
diff_sha256: "$diff_sha256"
dirty_state: "$dirty_state"
EOF

printf '%s\n' "$run_dir"
