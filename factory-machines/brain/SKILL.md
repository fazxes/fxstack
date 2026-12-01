---
name: brain
description: "Keep fx-brain, the private record of what each fx feature does, why, and how. Use when a feature or fix pull request is ready, for 'what did we do in X' or 'why does X work this way'."
---

# Brain

fx-brain (a private repo) holds why and how each fx feature works; fx's code holds what it does now. fx is public, so never link fx-brain from it.

1. **Open the repo.** Fetch fx-brain, work in a new worktree off `origin/main`, and follow its `AGENTS.md`: the contracts in `docs/`, the templates in `templates/`, and the checks in `scripts/`.
2. **Answer a question,** such as "what did we do in subagents v3 to make them talk": find the feature in the root `README.md` index and read its folder. Check each claim against fx's code on `main`, and answer with the fx-brain file and the fx `path:line`. When they disagree, fix fx-brain as in step 4.
3. **Record a feature** when ship marks its pull request ready: create or update its folder with what it does, why (each decision, its alternatives, and the rejected approaches), how (owners, data flow, files, and models), and how it is verified, as the documentation contract's Automatic Updates section says. Add its row to the index.
4. **Correct a record** when ship marks a fix ready for a feature that fx-brain records: add the symptom, the root cause, the fix pull request, and the test that pins it, and correct every statement the fix proved wrong. When fx's code on `main` proves a record wrong in any task, correct it, with the `path:line` as proof.
5. **Publish** as the publishing contract says: the version and package checks, a signed commit on an `agent/` branch, a pull request, and the merge once its checks pass. Never skip a check to merge.
6. Report the fx-brain pull request, the knowledge version, and what changed. When nothing durable changed, say so and change nothing.
