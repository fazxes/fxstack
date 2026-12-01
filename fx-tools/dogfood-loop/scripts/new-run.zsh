#!/usr/bin/env zsh
set -euo pipefail

usage() {
  cat <<'USAGE'
Usage: new-run.zsh [options]

Create an isolated vercel-labs/fx dogfood run directory, worktree, lane prompts,
and recording helpers.

Options:
  --repo PATH       Source fx checkout. Default: ~/Developer/Fx/fx
  --workspace PATH  Workspace root for worktrees and dogfood-runs. Default: ~/Developer/Fx
  --head-ref REF    Ref to test. Default: origin/main
  --base-ref REF    Optional base tag/ref for PR/release delta mapping.
  --name NAME       Run slug. Default: dogfood-YYYYMMDD-HHMMSS
  --model MODEL     Codex exec model. Default: $FX_DOGFOOD_MODEL or gpt-5.4
  --reasoning LEVEL Codex model_reasoning_effort. Default: $FX_DOGFOOD_REASONING or low
  --no-fetch        Do not fetch required refs before creating the worktree.
  --dry-run         Print resolved paths and exit without writing.
  -h, --help        Show this help.
USAGE
}

repo="$HOME/Developer/Fx/fx"
workspace="$HOME/Developer/Fx"
head_ref="origin/main"
base_ref=""
name="dogfood-$(date +%Y%m%d-%H%M%S)"
model="${FX_DOGFOOD_MODEL:-gpt-5.4}"
reasoning="${FX_DOGFOOD_REASONING:-low}"
do_fetch=1
dry_run=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --repo) repo="${2:?missing --repo value}"; shift 2 ;;
    --workspace) workspace="${2:?missing --workspace value}"; shift 2 ;;
    --head-ref) head_ref="${2:?missing --head-ref value}"; shift 2 ;;
    --base-ref) base_ref="${2:?missing --base-ref value}"; shift 2 ;;
    --name) name="${2:?missing --name value}"; shift 2 ;;
    --model) model="${2:?missing --model value}"; shift 2 ;;
    --reasoning) reasoning="${2:?missing --reasoning value}"; shift 2 ;;
    --no-fetch) do_fetch=0; shift ;;
    --dry-run) dry_run=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) print -u2 -- "unknown option: $1"; usage; exit 2 ;;
  esac
done

repo="${repo:A}"
workspace="${workspace:A}"
run_root="$workspace/dogfood-runs/$name"
worktree="$workspace/worktrees/$name"

print -- "repo=$repo"
print -- "workspace=$workspace"
print -- "run_root=$run_root"
print -- "worktree=$worktree"
print -- "head_ref=$head_ref"
[[ -n "$base_ref" ]] && print -- "base_ref=$base_ref"
print -- "model=$model"
print -- "reasoning=$reasoning"

if [[ "$dry_run" -eq 1 ]]; then
  exit 0
fi

if [[ ! -d "$repo/.git" ]]; then
  print -u2 -- "repo is not a git checkout: $repo"
  exit 1
fi

origin="$(git -C "$repo" remote get-url origin)"
case "$origin" in
  *vercel-labs/fx*|*github.com:vercel-labs/fx*) ;;
  *)
    print -u2 -- "refusing non-vercel-labs/fx origin: $origin"
    exit 1
    ;;
esac

if [[ "$do_fetch" -eq 1 ]]; then
  git -C "$repo" fetch --no-tags origin main
  for ref in "$head_ref" "$base_ref"; do
    [[ -n "$ref" ]] || continue
    case "$ref" in
      origin/main) ;;
      origin/*)
        branch="${ref#origin/}"
        git -C "$repo" fetch --no-tags origin "${branch}:refs/remotes/origin/${branch}"
        ;;
      refs/tags/*)
        if ! git -C "$repo" rev-parse --verify --quiet "$ref" >/dev/null; then
          git -C "$repo" fetch --no-tags origin "$ref:$ref"
        fi
        ;;
      v*)
        if ! git -C "$repo" rev-parse --verify --quiet "refs/tags/$ref" >/dev/null; then
          git -C "$repo" fetch --no-tags origin "refs/tags/$ref:refs/tags/$ref"
        fi
        ;;
    esac
  done
fi

mkdir -p "$workspace/dogfood-runs" "$workspace/worktrees"

if [[ -e "$run_root" || -e "$worktree" ]]; then
  print -u2 -- "run root or worktree already exists; choose a different --name"
  exit 1
fi

mkdir -p "$run_root"/{agents,artifacts,prompts,scope}
git -C "$repo" worktree add --detach "$worktree" "$head_ref"

head_sha="$(git -C "$worktree" rev-parse HEAD)"
git -C "$worktree" status --short --branch > "$run_root/scope/status.txt"
git -C "$worktree" remote -v > "$run_root/scope/remotes.txt"
git -C "$worktree" log --oneline --decorate --max-count=40 > "$run_root/scope/head-log.txt"
if [[ -n "$base_ref" ]]; then
  git -C "$worktree" log --first-parent --oneline "$base_ref..HEAD" > "$run_root/scope/first-parent-since-base.txt"
  git -C "$worktree" log --merges --oneline "$base_ref..HEAD" > "$run_root/scope/merge-prs-since-base.txt"
fi

cat > "$run_root/result.schema.json" <<'JSON'
{
  "type": "object",
  "additionalProperties": false,
  "required": ["status", "lane", "head", "summary", "issue", "artifacts", "trials", "known_skips_checked"],
  "properties": {
    "status": { "type": "string", "enum": ["issue", "no_issue", "incomplete"] },
    "lane": { "type": "string" },
    "head": { "type": "string" },
    "summary": { "type": "string" },
    "issue": {
      "type": ["object", "null"],
      "additionalProperties": false,
      "required": ["title", "severity", "repro", "expected", "actual", "artifact_paths"],
      "properties": {
        "title": { "type": "string" },
        "severity": { "type": "string", "enum": ["blocker", "nonblocker", "test_gap"] },
        "repro": { "type": "string" },
        "expected": { "type": "string" },
        "actual": { "type": "string" },
        "artifact_paths": { "type": "array", "items": { "type": "string" } }
      }
    },
    "artifacts": { "type": "array", "items": { "type": "string" } },
    "trials": { "type": "array", "items": { "type": "string" } },
    "known_skips_checked": { "type": "boolean" }
  }
}
JSON

cat > "$run_root/known-skips.md" <<'MD'
# Known Skips For This Run

Only add issues the user explicitly accepted as known or out of scope. Do not
skip a failure just because it looks familiar; first compare artifacts and
conditions.

- None yet.
MD

cat > "$run_root/run-lane.zsh" <<EOF
#!/usr/bin/env zsh
set -euo pipefail

if [[ "\${FX_DOGFOOD_LANE_ACTIVE:-0}" == "1" ]]; then
  print -u2 -- "refusing nested dogfood lane: this process is already inside run-lane.zsh"
  exit 64
fi

lane="\${1:?usage: run-lane.zsh <lane-name>}"
run_root=${(q)run_root}
worktree=${(q)worktree}
model=${(q)model}
reasoning=${(q)reasoning}
prompt="\$run_root/prompts/\$lane.md"

if [[ ! -f "\$prompt" ]]; then
  print -u2 -- "missing prompt: \$prompt"
  exit 1
fi

output_dir="\$run_root/agents/\$lane-\$(date +%Y%m%d-%H%M%S)"
mkdir -p "\$output_dir"

FX_DOGFOOD_LANE_ACTIVE=1 codex exec \\
  --cd "\$worktree" \\
  --add-dir "\$run_root" \\
  --add-dir /tmp \\
  --sandbox workspace-write \\
  --json \\
  --output-schema "\$run_root/result.schema.json" \\
  --output-last-message "\$output_dir/final.json" \\
  --model "\$model" \\
  --config "model_reasoning_effort=\"\$reasoning\"" \\
  - < "\$prompt" | tee "\$output_dir/codex.jsonl"

print -- "output_dir=\$output_dir"
print -- "final=\$output_dir/final.json"
EOF

cat > "$run_root/loop-lanes.zsh" <<EOF
#!/usr/bin/env zsh
set -euo pipefail

run_root=${(q)run_root}
lanes=("\$@")
if [[ "\${#lanes[@]}" -eq 0 ]]; then
  lanes=(ui-terminal agent-loop cli-core-dx)
fi

max_cycles="\${FX_DOGFOOD_MAX_CYCLES:-0}"
sleep_seconds="\${FX_DOGFOOD_SLEEP_SECONDS:-10}"
cycle=1

while true; do
  print -- "dogfood cycle \$cycle"
  for lane in "\${lanes[@]}"; do
    "\$run_root/run-lane.zsh" "\$lane" || true
    matches=("\$run_root/agents/\$lane-"*(N/om[1]))
    if [[ "\${#matches[@]}" -gt 0 ]]; then
      final="\$matches[1]/final.json"
      if [[ -f "\$final" ]] && grep -q '"status"[[:space:]]*:[[:space:]]*"issue"' "\$final"; then
        print -- "issue reported by lane=\$lane final=\$final"
        exit 10
      fi
    fi
  done

  if [[ "\$max_cycles" != "0" && "\$cycle" -ge "\$max_cycles" ]]; then
    print -- "reached FX_DOGFOOD_MAX_CYCLES=\$max_cycles"
    exit 0
  fi

  cycle=\$((cycle + 1))
  sleep "\$sleep_seconds"
done
EOF

cat > "$run_root/start-fx-recorded.zsh" <<EOF
#!/usr/bin/env zsh
set -euo pipefail

session="\${1:?usage: start-fx-recorded.zsh <tmux-session> [cols] [rows]}"
cols="\${2:-120}"
rows="\${3:-36}"
run_root=${(q)run_root}
worktree=${(q)worktree}
artifact_dir="\$run_root/artifacts/\$session-\$(date +%Y%m%d-%H%M%S)"
home_dir="\$artifact_dir/home"
mkdir -p "\$artifact_dir" "\$home_dir"

if tmux has-session -t "\$session" 2>/dev/null; then
  print -u2 -- "tmux session already exists: \$session"
  exit 1
fi

cmd="cd ${(q)worktree} && HOME=\${(q)home_dir} FX_RECORD=\${(q)artifact_dir}/session.fxtape FX_RECORD_INPUT=1 FX_TRACE_LOG=\${(q)artifact_dir}/trace.log FX_TRACE_SCOPES='agent,worker,gateway,tool,permission,history,interrupt,prompt,render,resize,frame_plan,core,background,session,native_clear,paint,credentials,skills,slash,cursor,theme' ./zig-out/bin/fx 2>\${(q)artifact_dir}/stderr.log"
tmux new-session -d -s "\$session" -x "\$cols" -y "\$rows" "\$cmd"

print -- "session=\$session"
print -- "artifact_dir=\$artifact_dir"
print -- "tape=\$artifact_dir/session.fxtape"
print -- "trace=\$artifact_dir/trace.log"
print -- "stderr=\$artifact_dir/stderr.log"
EOF

cat > "$run_root/capture-tmux.zsh" <<EOF
#!/usr/bin/env zsh
set -euo pipefail

session="\${1:?usage: capture-tmux.zsh <tmux-session> [label] [artifact-dir]}"
label="\${2:-capture-\$(date +%Y%m%d-%H%M%S)}"
artifact_dir="\${3:-${run_root}/artifacts/manual-captures}"
mkdir -p "\$artifact_dir"

tmux capture-pane -pt "\$session" -e -S 0 > "\$artifact_dir/\$label-viewport.ansi"
tmux capture-pane -pt "\$session" -S 0 > "\$artifact_dir/\$label-viewport.txt"
tmux capture-pane -pt "\$session" -e -S -100000 > "\$artifact_dir/\$label-full-scrollback.ansi"
tmux capture-pane -pt "\$session" -S -100000 > "\$artifact_dir/\$label-full-scrollback.txt"
tmux display-message -p -t "\$session" 'session=#{session_name} size=#{window_width}x#{window_height} pane=#{pane_id} pid=#{pane_pid}' > "\$artifact_dir/\$label-tmux-status.txt"

print -- "\$artifact_dir/\$label-viewport.txt"
print -- "\$artifact_dir/\$label-full-scrollback.txt"
EOF

cat > "$run_root/prompts/ui-terminal.md" <<EOF
You are an Fx dogfood lane. Work in this checkout: ${(q)worktree}
Run root: ${(q)run_root}
Head under test: $head_sha

You are already running inside run-lane.zsh. Never invoke run-lane.zsh,
loop-lanes.zsh, codex, or codex exec. Drive the built fx binary and tmux
directly. Run the first frozen product scenario before inspecting source.

Goal: try to break Fx's interactive UI/transcript/scrollback behavior like a real user. Use the generated helpers. Build first with zig build. Launch recorded Fx with:
  ${(q)run_root}/start-fx-recorded.zsh fx-ui-\$\$ 120 36

Drive the tmux session with varied prompts, slash commands, approval modals, Ctrl+C/Escape, terminal resizes, long pasted input, PageUp/PageDown, Ctrl+L, and session exit/restart. Inspect full scrollback, not only the viewport:
  ${(q)run_root}/capture-tmux.zsh <session> <label> <artifact_dir>

Stop only for a confirmed product issue with replayable artifacts, or return no_issue after at least 12 meaningful trials across multiple terminal sizes. Check ${(q)run_root}/known-skips.md before reporting.
Return JSON matching ${(q)run_root}/result.schema.json.
EOF

cat > "$run_root/prompts/agent-loop.md" <<EOF
You are an Fx dogfood lane. Work in this checkout: ${(q)worktree}
Run root: ${(q)run_root}
Head under test: $head_sha

You are already running inside run-lane.zsh. Never invoke run-lane.zsh,
loop-lanes.zsh, codex, or codex exec. Drive the built fx binary and tmux
directly. Run the first frozen product scenario before inspecting source.

Goal: try to break Fx's agent loop, gateway recovery, tool calls, approval flow, interrupts, sessions, and file changes using realistic coding requests. Build first with zig build. Use ./zig-out/bin/fx, never bare fx.

Run a mix of interactive recorded sessions and one-shot commands. Force short and long tool calls, declined/approved edits, command approvals, bad model or missing credential recovery where safe, session resume, and interrupt/retry behavior. Preserve stdout/stderr, traces, tapes, and full tmux scrollback for every suspected issue.

Stop only for a confirmed product issue with replayable artifacts, or return no_issue after at least 12 meaningful trials. Check ${(q)run_root}/known-skips.md before reporting.
Return JSON matching ${(q)run_root}/result.schema.json.
EOF

cat > "$run_root/prompts/cli-core-dx.md" <<EOF
You are an Fx dogfood lane. Work in this checkout: ${(q)worktree}
Run root: ${(q)run_root}
Head under test: $head_sha
${base_ref:+Base ref: $base_ref}

You are already running inside run-lane.zsh. Never invoke run-lane.zsh,
loop-lanes.zsh, codex, or codex exec. Drive the built fx binary directly.
Run the first frozen product scenario before inspecting source.

Goal: try to break Fx CLI/core/DX behavior from the outside. Build first with zig build and run focused commands with ./zig-out/bin/fx, never bare fx.

Exercise help/status/doctor/models/sessions/background/tasks/permissions, HOME isolation, no-key and env-key flows, invalid args, JSON output, redirected stdout/stderr, workspace boundaries, file-system tools, grep/find behavior, and any PR/release-delta surfaces in scope/. Preserve exact commands and outputs.

Stop only for a confirmed product issue with reproducible command artifacts, or return no_issue after at least 16 meaningful trials. Check ${(q)run_root}/known-skips.md before reporting.
Return JSON matching ${(q)run_root}/result.schema.json.
EOF

chmod +x "$run_root/run-lane.zsh" "$run_root/loop-lanes.zsh" "$run_root/start-fx-recorded.zsh" "$run_root/capture-tmux.zsh"

cat > "$run_root/START_HERE.md" <<EOF
# Fx Dogfood Run

- Worktree: $worktree
- Run root: $run_root
- Head: $head_sha
- Model: $model
- Reasoning: $reasoning

Build:

\`\`\`sh
cd ${(q)worktree}
zig build
\`\`\`

Run lanes, in parallel if useful:

\`\`\`sh
${(q)run_root}/run-lane.zsh ui-terminal
${(q)run_root}/run-lane.zsh agent-loop
${(q)run_root}/run-lane.zsh cli-core-dx
\`\`\`

Loop until a lane reports an issue:

\`\`\`sh
${(q)run_root}/loop-lanes.zsh ui-terminal agent-loop cli-core-dx
\`\`\`
EOF

print -- ""
print -- "Created dogfood run:"
print -- "  run_root: $run_root"
print -- "  worktree: $worktree"
print -- "  head: $head_sha"
print -- ""
print -- "Next:"
print -- "  cd ${(q)worktree} && zig build"
print -- "  ${(q)run_root}/run-lane.zsh ui-terminal"
print -- "  ${(q)run_root}/run-lane.zsh agent-loop"
print -- "  ${(q)run_root}/run-lane.zsh cli-core-dx"
print -- "  ${(q)run_root}/loop-lanes.zsh ui-terminal agent-loop cli-core-dx"
