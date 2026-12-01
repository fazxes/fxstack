---
name: delegate
description: Use when the person says "delegate", "workhorse", or "make the fast model do it", or wants mechanical work done by a cheap model. Gives one whole job, with a spec and a done test, to one cheap workhorse; main keeps the thinking and checks once at the end.
---

# Delegate

Each workhorse message wakes main over its whole context: send a few whole jobs, not many small ones.

1. **Main keeps the thinking:** root cause, design, spec, and the diff review, plus its own quick reads and searches. Debug, design, UI feel, short work (about ten tool calls), irreversible steps, and credentials stay with main.
2. **Delegate whole outcomes:** a planned fix with its fail-first test, one change across many files, a test or CI run, a repro script, or a log search.
3. **The workhorse:** one new subagent per job, `wh-<ticket>-<job>`, with `"effort": "high"` and `"report": "final"`: `anthropic/claude-haiku-5.5` by default, `google/gemini-4-hydrogen` for long terminal work or a job Haiku failed.
4. **Its `instructions`:** work only in the worktree; read the skills the job needs; ask nothing and take the safest choice; start no subagents; never commit, push, or open a PR; run heavy commands as `~/.fx/AGENTS.md` says; wait for long builds and tests in the same turn; send no progress messages; end with the report or `BLOCKED: <what>`.
5. **The spec:** the goal in one sentence; what main knows (the cause at `path:line`, the design, what is ruled out); the files and each change; the done test as exact commands and output, and for a fix a test that fails on the old code and passes after; no other files, refactor, new dependency, or weakened test; the report: `git diff --stat`, each command with its exit code and output tail, and each choice taken.
6. **Wait:** do not poll; answer only the final report or a blocker.
7. **Check once, at the end:** read the whole diff yourself (`git -C <worktree> diff`), not the report; rerun the done test; look for cheats (a deleted, weakened, or skipped test, a stub, a value that fits only the test) and for changes outside the spec.
8. **Send back** all defects in one message to the same workhorse, each with its file, line, and fix. At most two send-backs per job; then finish it yourself.
9. **No nested delegation**, except test-review inside ship-gate.
