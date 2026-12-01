---
name: release
description: Cut a product release from its changelog to the public download. Write the changelog from the PRs merged since the last release and show it; after the person approves, open and merge the release PR, watch the release CI while approving only the gates the project allows, verify the release is public, and do the follow-up tasks. Use for "cut a release", "new release", "release 0.x.y", "give me the changelog", "write the changelog for the next release", "more PRs merged, update the changelog", or "watch the release". Not for the X post about a release, and never for publishing what the person hasn't approved.
---

# release

You write the changelog; the script checks it and runs every step after the person approves it. Nothing goes to
the person as the changelog unless `release changelog check` printed it, and nothing ships that they didn't
approve. The script is `bin/release` in this skill's folder. Its exit codes: 0 go on, 1 refused (fix what it
says), 2 setup problem, 3 stop and wait for the person.

## Steps

1. **Start.** From the repo's checkout, run `bin/release start [version]`; the default is the next patch after
   the latest tag. It lists every PR merged since the last release into a release folder and picks the
   project's setup. Read the setup's `rules.md` and `examples.md` (in `~/.release/custom-to-<name>/`), then this
   skill's `rules.md` and `templates/entry.md`.
2. **Gather the evidence.** Read `evidence/prs.md` in the release folder. Every number in the changelog must
   come from it or from a recorded measurement: run `bin/release measure <label> -- <command>` for anything you
   measure, such as the binary's size before and after, or a benchmark. Notes you write by hand don't count. If
   `start` says it couldn't fetch the PR descriptions, record them with
   `bin/release measure prs -- <a command that prints them>`.
3. **Draft.** In the release folder, write `changelog.md`, the entry shaped like `templates/entry.md`, and
   `coverage.json`, which marks every PR `"in"` or `"out: <why>"`. When the person names a theme, it leads the
   summary and the first section.
4. **Check.** Run `bin/release changelog check [--note "<one sentence>"]`. Fix every refused line and run it again until it exits 3. Don't
   argue with a refusal or work around it; change the entry.
5. **Show it.** Reply with exactly what the check printed between its two lines: the entry, inline, then the
   PRs left out and why. Write nothing before or after it, and stop.
   - Anything else the person must know goes in with `--note "<one sentence>"`, at most two, each up to 160
     characters. Use a note only for something they asked for that can't be done truthfully, such as "smaller"
     when the binary grew, or for a measurement's limits, such as a benchmark run on a loaded machine. Don't commit, push, open a PR, or update
   anything else yet. If the person asks why something is in or out, answer that, then show the entry again
   only if it changed.
6. **Approve.** Only when the person's own message approves the changelog, run
   `bin/release approve --quote "<their words>"`. A comment on a line is not approval: change that line, check
   again, and show the whole entry again. Never approve for them.
7. **Late PRs.** If they say more PRs have merged, or `cut` refuses because some have, run `bin/release refresh`.
   Add the new PRs, check, show the new entry, and get approval again.
8. **Cut and merge.** `bin/release cut` makes a fresh worktree from the base branch, bumps the version, adds the
   entry, commits, pushes, and opens the release PR. Then `bin/release merge` merges it at that exact head,
   without waiting for its CI. Give the person the PR link.
9. **Watch.** Ask once: "Want me to watch the release CI?" If yes, run `bin/release watch` from the shell every
   3 to 5 minutes until it says to verify, and tell the person in a line or two whenever something changes.
   - Each pass approves only the gates the setup lists in `approve`, cancels superseded runs, and reruns an
     allowed failure once. It never approves a gate in `final`; those are the person's.
   - Exit 3: tell the person which gates are theirs, and keep watching after they approve.
   - Exit 1: tell them what failed and why, as far as the logs show. Don't rerun it or push a fix unless they
     say so.
10. **Verify.** `bin/release verify` checks the tag, the release files, the download pointer, and the package
    registry. Until it passes, the release isn't out.
11. **Follow-ups.** `bin/release tasks` lists the setup's tasks and when each may be done, and the setup's
    `tasks.md` says how. Prepare pull requests while CI runs; merge them only once `verify` passes. Record each
    with `bin/release task done <id> --pr <link>` or `--evidence "<what was done, with a link>"`.
12. **Remember it.** Once the release is out, add its approved entry to the top of the setup's `examples.md`,
    with what the person changed before approving and why. Nothing else keeps that history.

`bin/release status` shows where a release is at any time.

## Gotchas

These are failures seen when an agent did this job without the skill.

- **Commentary around the entry.** Agents add a preamble, a summary of what they did, and notes on coverage.
  The person reads the entry to approve it, and the check already prints what was left out and why. Reply
  with what it printed, nothing more.
- **Numbers from nowhere.** Agents write "faster", "23% smaller", or a size they estimated. Measure it with
  `release measure`, or leave the claim out.
- **Approving for the person.** A green check is not approval. Only the person's message is, and `--quote`
  records their words.
- **Approving the gate that publishes.** Never approve a deployment through the GitHub API yourself.
  `release watch` is the only thing that approves, and only what the setup allows.
- **The wrong shape.** Bold feature names, PR numbers, thanks to authors, or everything filed under
  Improvements. The check refuses the first three; sort sections honestly yourself.
- **The mechanism instead of the gain.** "Refactored the render loop to batch writes" tells a reader nothing.
  Say what they get: "Long transcripts scroll 3× faster."
- **Silence while watching.** The person wants to know where the release is. Say what changed after each pass
  that changes something.

## Edits

- A comment on one line, such as "nuke this" or "this isn't new": change only that line, run the check, and
  show the whole entry again, since the person approves the entry as a whole.
- The person's own wording: keep it and change only what they ask. It still has to pass the check; if it
  doesn't, show what the check says instead of changing their words.

## Setting up a project

When the person asks to set up releases for a project:

1. Run `bin/release setup new <name> --repo owner/name`. This makes `~/.release/custom-to-<name>/` (or under
   `RELEASE_HOME`).
2. Fill in its `config.toml` with the person: the version file and pattern, the changelog's sections and
   limits, the commit identity, the release PR, the CI workflows, and which gates are the script's and which
   are the person's. The gate that makes the release public is always the person's. Add what "public" means,
   banned phrases, and the follow-up tasks.
3. Fill `rules.md`, `examples.md`, and `tasks.md` from their shipped changelogs and the corrections they made.
4. Run `bin/release setup check <name>` until it passes.

Never edit this skill's own files for one project.
