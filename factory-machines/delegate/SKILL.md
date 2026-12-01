---
name: delegate
description: Use when the person says "delegate", "use the delegate skill", "workhorse", "make the fast model do it", or wants a build, fix, test, or search pass done by a cheap model while the main model only plans and checks. Sends each task to one of two cheap workhorse models, Claude Haiku 5.5 or Gemini 4 Hydrogen at high effort, then checks the result.
---

# delegate

The main model plans, writes exact instructions, and checks the result. The workhorse does the work: it runs commands, explores the code, searches, reads files, and writes code. The main model uses its own tools for one thing only: to double-check and cross-check the workhorse's work. When this skill applies, the main model does not do the work itself. This keeps the cost low: the main model only plans and checks, and a cheap model does the long work.

## Use it as a tool

The workhorse is your tool. Send it every action, not only code changes:

- A command to run.
- Code to explore, such as "find every caller of this function".
- A search, such as "which file owns this flag".
- Files to read and report on.
- Code to write or edit.

Need a fact? Ask the workhorse for it, then confirm it with one of your own tools. A fact that only the workhorse has seen is not checked.

## The workhorse

Always give the work to a cheap workhorse. Pick one of these two, and no other:

| Workhorse | `model` | `effort` | Price per 1M tokens, in / out | In one line |
|---|---|---|---|---|
| Claude Haiku 5.5 | `anthropic/claude-haiku-5.5` | `high` | $0.10 / $0.50 while a call sends up to 100k tokens; $0.50 / $2.50 above | The default: 40x cheaper than Opus 5.5 under 100k tokens a call, and 8x above. SWE-Bench Pro 64.8% (Anthropic), and 1.6% of its 63,286 fx tool calls failed. |
| Gemini 4 Hydrogen | `google/gemini-4-hydrogen` | `high` | $1.50 / $7.50 | For long terminal or debug blocks: Terminal-Bench 4.1 57% (Google), 2.7x cheaper than Opus 5.5; 15x Haiku's price under 100k tokens a call, and 3x above. |

For scale, the main models cost $4 / $20 (Opus 5.5) and $2 / $10 (Sonnet 5.5). These are the AI Gateway's list prices in November 2026. Haiku's price rises 5x once a call sends more than 100k tokens, so each block gets a new workhorse (Start it).

Start with Haiku. Use Hydrogen for a long, multi-step terminal or debug block, or for a block Haiku failed twice. Either one is weaker than you: give it one small task per call, with exact file paths, exact steps, and an exact done test. It works best on short blocks; a long job loses rules and drifts.

## Start it

Start a new workhorse for each block, named for it: `workhorse-1`, `workhorse-2`, and so on.

```json
{
  "action": "message",
  "agent": "workhorse-1",
  "model": "anthropic/claude-haiku-5.5",
  "effort": "high",
  "instructions": "<standing rules for this task>",
  "message": "<the task instruction>"
}
```

- `instructions` carries the standing rules: the repository, the skills to invoke, the standards to follow, plus "do not ask questions, take the safest choice and report it".
- The workhorse must load each named skill before it starts, and say which ones it loaded.
- One block, one workhorse. A new child starts small, so its calls stay under Haiku's 100k-token price tier. `model` and `effort` are accepted only when a child is created, so give them every time. To run a block on Hydrogen, start that block's agent on Hydrogen.
- Each block's report ends with a handoff: what changed, what it learned, what is left, and the file paths. Put the last handoff in the next workhorse's message, so the context it needs carries over without the old history.
- Blocks that only read, search, or explore can go to separate workhorses at the same time. A block that needs another's result waits for it.
- Blocks that build or test share their folder's files and sandbox, and a build sees the other block's half-done edits. Run two at the same time only in separate worktrees: make one per block with `git worktree add --detach`, apply the task's current diff there, and after the block passes, apply its diff back to the task's worktree. A new worktree starts with a cold build, so do this only for long blocks; otherwise run them one after another.
- Test-review runs follow ship-gate's Test-review runs: a new agent for each run, at `xhigh`.

Some builds take these keys inside a `request` object. Use the shape the tool schema shows.

Do not poll. After you send a block, end your turn or plan the next block. The workhorse reports back on its own when the work ends, so never send a message only to ask whether it is done.

Before you stop a workhorse or a test-review agent, ask it for its partial report and give it a few minutes to send it. A wait for CI or a long command is not a stall: judge progress by the files and results it makes, not by the clock.

## Write the instruction

Every instruction has these five parts, in this order:

1. Goal in one sentence.
2. Files to touch by full path, with the exact change in each.
3. The focused test that proves this block works, such as one test or one test file, and the output to expect. Never the full suite: it runs once, after the last block (Check the work).
4. What not to do: no extra files, no refactor, no new dependency, no commit.
5. The report format: files changed, commands run with results, what is still open, and the handoff (Start it).

Send one block for each message: one file, one behavior, or one check. Send a block that needs an earlier one only after that one passes, and number the blocks in a big job.

## Give the standards

The workhorse forgets rules that nobody repeats. Put the standards in each instruction:

- The skills to invoke, by name, such as `pure-logic` or `technical-writer`, and one line on why.
- The repository or style rules that fit this block, quoted in two lines at most.
- One good example of the output you want, when the shape matters.
- The quality bar in one sentence: what "done well" means for this block.

## Check the work

Do not trust the report. A confident report is not proof; only the file and the command are.

1. Read the changed files yourself.
2. Run the proof command yourself.
3. Compare the result against the done test, not against the report.
4. Look for cheats: a deleted or weakened test, a stub, a hardcoded value that fits the test, a skipped step, or a claim with no command behind it.
5. Check the instruction point by point: every part is done, and nothing extra was added.
6. Check the output quality: no filler, no hedging, no invented or repeated facts, no vague claim without a command behind it.
7. After the last block, run the full test suite once, as the repository says.

## Send it back

- Send a defect to that block's workhorse in one message: the file, the line, the defect, and the exact fix.
- A scope change, a padded sentence, or a confident claim with no evidence is a defect too. Send it back like a broken test.
- After two rounds with the same defect on Haiku, start the block again on a Hydrogen agent, with the last handoff. After round three, stop: do it yourself or tell the person what is stuck.
- On good work, say what passed and move to the next step.

## When not to use it

- An irreversible action such as `git reset`, a force push, or deleting data, and any credentials question, stays with the main model.
- Your own tools are for checks only: read a changed file, re-run the proof command, or run one search to confirm a claim.
- Anything that needs the person's answer goes to the person.
