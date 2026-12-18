---
name: land
description: "Land work on vercel-labs/fx: a signed commit, a push, and a draft PR that reads as the person's own. Use to commit, open or stack a PR, or revert and restack, in an fx checkout."
---

# Land

The person is the author: nothing pushed may show that AI helped.

1. **Check the checkout.** `git config --get remote.origin.url` must contain `vercel-labs/fx`. Never commit on `main`. Run `git fetch origin --quiet` first. In a sandbox, ask for network access for `git` and `gh`.
2. **Check the identity:** `git config user.name` and `user.email` must be your own name and email. If not, set them in this repo only, never in `~/.gitconfig`.
3. **Prove the change first,** as test and drive-fx say, and run `zig fmt --check src/`.
4. **Pick the shape.** A branch is `fazxes/<verb>-<noun>`, with no `claude`, `ai`, `gpt`, or `bot` in it.
   - New PR: branch off `origin/main`; `git push -u origin <branch>`.
   - Stacked PR: branch off the parent PR's branch; push with `-u`; the body ends `Stacked on #<n>.`
   - Commit on an open PR: its branch; `git push origin <branch>`.
   - Revert and restack: `git reset --hard HEAD~1`, push the old branch with `--force-with-lease`, cherry-pick the commit onto a new stacked branch, and push that with `-u`.

   Never `git push --force`, never push to `main`, never `--no-verify`.
5. **Stage files by name,** never `git add -A` or `git add .`. Show the list, and ask about anything unexpected or untracked.
6. **Write the text** as a teammate would. The body is `## Summary` with one short bullet for each behavior that changed, then the `## Proof` section as ship says, plus a `Linear:` line when there is a ticket. No em dashes. Run it through the humanizer skill.
7. **Commit signed,** with a quoted heredoc (`<<'EOF'`). Check that `git log -1 --show-signature` shows a good signature. If a tool added a trailer, rewrite the commit with `git commit-tree -S`.
8. **Run the hygiene scripts** from the checkout, as `~/.agents/fx-hygiene/README.md` says. A `BLOCKER:` stops the push. Show each `REVIEW:` line to the person, and record their ruling.
9. **Push, and open the draft PR** with `gh pr create --draft`.
10. **Scan the live PR:** `gh pr view <n> --json title,body`. Remove any attribution line, then scan again. Run the PR text check, `bin/check --pr-text`, as ship says, and fix the text until it passes.
11. **Then ship as ship says:** ship-gate, with its test-review runs, while CI runs, and ready only on SHIP. Then hand the PR to the deep review as the workspace `AGENTS.md` says. Each CI repair, and each fix for what the deep review sends back, goes through steps 5 to 10; at most 3 deep review rounds. Never merge: the person decides.

Report the PR URL, the commit SHA, the base branch, and each `REVIEW:` ruling.
