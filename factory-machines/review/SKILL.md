---
name: review
description: Review one pull request or commit as an exam. A script hands out the review's areas one at a time and accepts an answer only with proof it can check (quotes, file:line cites, recorded runs and searches), then writes the verdict. Only for the review workflow, when its Review chief asks for a deep review of a PR or a commit; work agents never run it.
---

# review

Only for the review workflow: the Review chief's deep review, which reads the code and tests it. Work agents never run it; their ship-gate runs test-review instead.

You review one change area by area: the script hands out an area and its sub-topics, and you
mark each sub-topic "fine" or "problem". The script runs the repo's build, format, and tests
itself, decides what each answer must prove, checks the proof, and writes the report and the
verdict. You never edit its state, its run logs, or the report.

The script is `bin/review` in this skill's folder, for example
`~/.agents/skills/review/bin/review`. Run it from inside the repo under review. Everything it
writes goes to `~/.review/`, and several reviews can run at once, so every command after
`start` names its review.

## Steps

1. Run `review status` to see this repo's reviews. To continue an open review of your change,
   use its name. Otherwise start one: `review start <pr number or commit> --model <model>`,
   naming the model you run on, and adding `--with <setup>` when the person names a custom setup.
   It refuses a new run while one of the PR is open, and, when `~/.review/run-limits.json` sets
   runs per PR for each model family, a run past that limit; stopped runs count too. When it
   refuses, do not work around it: report and stop.
   A run after a finished review of the same PR is a fix check: it asks only that review's
   blocking problems, the bug pass of the files that changed since, and the hard checks. Report
   nothing new outside them. It prints the review's name, such as
   `1455-ab12cd34`, and the custom setups it uses; the hard checks start at once, on the PR and
   on main, while you read.
2. Repeat until the script prints the verdict:
   - `review next <review>` shows the current area: each sub-topic, what a "fine" answer
     needs, and what is enough. When only the hard checks are left, it waits for them and
     shows what the script answered.
   - Find the answers. Read the code, and run commands with
     `review run <review> <sub-topic> --on head|base -- <command>`, where head is the PR and
     base is main. Only runs started this way count as proof.
     When `runner.json` in `~/.review/` names a remote runner, the script sends every run there,
     its hard checks and yours: give only the command, never the runner's own command (the script
     refuses it). The words after `--` keep their quoting; a single argument runs as shell text. A
     helper script in the scratch folder is copied into the worktree before the run, so
     `sh <scratch>/check.sh` works on the runner too. Run Linux checks on that runner, never in a
     local VM; a check that needs another CPU type goes to CI on a pushed branch. The script
     releases the runner's machines when the review ends.
   - Reuse evidence instead of running it again: a run from an answered sub-topic, or from
     the hard checks, counts when you list it in `reused`.
   - Write the area's answers as one JSON object keyed by sub-topic id, to the path
     `review next` gives, and run `review answer <review> <file>`. Answer every sub-topic of
     the area: "fine" with a plain reason and the proof it names, or "problem" with the proof
     of what is wrong and the smallest `fix`.
   - Refused (exit 1): fix what it lists and hand those in again; accepted answers stay.
     When the proof shows a problem, answer "problem" with that proof. Never bend an answer
     to get it accepted.
3. Tell the person the verdict, each problem with its fix, and the report's path.

## Setting up custom sub-topics

A custom setup adds sub-topics for one project, repo, or domain, without changing the core ones.
It lives in `~/.review/custom-to-<name>/`. A review uses every setup that lists its repo, plus any
named with `--with`. When the person asks to set up the review for a repo, project, or domain:

1. Run `review custom list`. If a setup already fits, add to it instead of making another.
2. Run `review custom new <name> [--repo owner/name]`. With `--repo`, it applies to that repo's
   reviews on its own; without, only when a review starts with `--with <name>`.
3. Ask the person for their rules, one at a time. Write each as an entry in the setup's
   `questions.toml`: `[[question]]` adds a sub-topic in the core area it belongs to, `[[tighten]]`
   makes a core sub-topic stricter, and `[[off]]` turns one off with a reason. The template at the
   top of the file lists the fields.
4. Run `review custom check <name>` and fix what it lists until it passes.

Never edit the skill's own `questions.toml`; it is the same for everyone.

## Rules

- Do the review yourself, in this session. Do not hand any part of it to a subagent.
- Only real bugs block: a wrong result, a crash, a hang or leak, a security hole, broken saved
  data or public interface, or a failing build or test. A real bug found under any sub-topic also
  goes into the bug pass (0a) as "problem". Everything else is advice for the PR text or a ticket.
- Use only your review's name. Never continue, answer, or abandon another session's review.
- Stop gathering when you have what "Enough" says. Each sub-topic has a run cap; going past it
  needs a reason, and the report shows it. Some sub-topics also cut each run off after a time
  limit, so choose runs that fit in it.
- Run one command at a time; the script refuses a run while another is going.
- Wait for long commands. Never end your turn because a command is slow, and never guess how
  long one will take.
- Never edit the PR's or main's worktree, or the repo's own checkout. Helper scripts go in the
  scratch folder `review next` names. For a long or quoted command, write it there as a script
  with your file tool, and run `review run <review> <sub-topic> --on head -- sh <script>`. Never
  pass a command or an answer as base64: the safety review holds it.
- Exit 2 means a setup problem: tell the person what it says, and stop.
- A sub-topic that must cover a long list, such as the bug pass, can be handed in in parts: add
  `"partial": true` and the items you have read. They are saved, and `review next` shows what is
  left. A part always says "fine": write a bug in its item as "problem: ...", and give the final
  answer the verdict "problem". Hand in each part as soon as it is read; never hold read items
  only in your head. A new
  review of the same PR carries the items of files that did not change (`review start --from
  <review>` names the earlier one). Write what you checked in each item: many items with the same
  text are refused.
- If you are asked to stop, first hand in what you have read as a partial answer, then report.
- If your session ends, the next one picks up with `review next <review>`.
