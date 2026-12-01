---
name: how-to-work
description: "Use for any work in vercel-labs/fx or one of its worktrees on this machine: editing, reviewing, debugging, testing, committing, or opening a PR. It starts the factory skill and this machine's rules. Not for fx-prep or other repositories."
---

# How to work

1. Check the repo: `git remote get-url origin` must be `vercel-labs/fx`. Worktrees and detached heads are fine. In any other repo, this skill does not apply.
2. Read fx's `RULES.md` and `AGENTS.md`, any nearer `AGENTS.md` for the files you touch, and the workspace and global `AGENTS.md`. Claude Code does not load them by itself.
3. Then follow the `factory` skill. It picks the skills for the task.
4. fx loads the skills that ship in the fx repo, `fx-cli-shape`, `zig`, and `technical-writer`, by name only inside an fx checkout. From the workspace root, read `<worktree>/.fx/skills/<name>/SKILL.md` instead.
5. This machine's rules live in the workspace and global `AGENTS.md`: a fresh worktree for each task, nothing from `fx-prep`, `fx-cloud run` for heavy commands, and `land`, then the `ship-gate` skill and the deep review hand-off, to ship. They win over any skill.
6. Never revert or overwrite changes you did not make.
