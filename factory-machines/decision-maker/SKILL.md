---
name: decision-maker
description: >-
  Rule on a decision the way a senior engineer does, then name the right-sized one. Use for /decision-maker, $decision-maker, "does this make sense", "is this the right fix", "is this the right call", "is this too much", "is this enough", "sanity check this decision", "should we do X or Y", "is this overengineered", "check the scope", "PM questions", "questionnaire", "tighten the plan", or any fix, plan, design pick, PR, or idea that needs a yes or no before work goes on. A script takes the decision, has you lay it out as one option on a ladder (something smaller, the decision, something different or bigger), asks questions in groups (problem, enough, too much, proper fix, the decision itself) that each need proof from the code, and computes the ruling: makes sense, too much, not enough, or not the better fix. Ends in about ten plain lines with the right call and the mental model of the fix. Not for finding a cause (debug), proving a design with a model or a spike (architect), or building (build).
---

# decision-maker

You rule on one decision: a proposed fix, a plan, a design pick, a pull request, or the person's own idea. The
target is the right size: the smallest decision that is robust and follows good practice. The script asks the
questions, checks the proof behind every answer, and computes the ruling. You never write the ruling yourself.

The script is `bin/decide` in this skill's folder; use its full path. Run it from inside the repo the decision is
about. It needs Python 3.11 or newer, finding one on `PATH` when the default is older. Everything it writes goes to
`~/.decision-maker/`; it never changes the checkout, and small runs happen in a scratch clone it removes at the end.

## Steps

1. **Start** with `bin/decide start "<the decision, with its context>"`, or `--file <plan, report, or notes>`.
   Read `rules.md`, and the setup's `notes.md` when it names one.
2. **Follow `bin/decide next <run>`.** At each stage it prints exactly what to hand in:
   - **intake:** a recorded search for what already exists, then the decision quoted, the problem from the user's
     side, its cause with a `path:line`, and the places it changes.
   - **options:** the requirements the reported problem sets, each quoting the words it comes from, then at least
     three options with the decision among them: one as small as it, and one different or bigger. Each says what it
     changes, which requirements it covers, what it adds, and what it costs. Real problems you find that the person
     didn't report go on the separate list.
   - **questions:** one group at a time. Each answer has a verdict (ok, too_much, not_enough, wrong, or ask) and
     proof: a quote, a `path:line`, or a run recorded with `bin/decide run <run> <id> -- <command>`.
   - **report:** the right call (an option from the ladder), the mental model of the fix, and the next step.
   Hand each in with `bin/decide answer <run> <file.json>` and finish it with `bin/decide done <run> <stage>`.
3. **Reply with the ruling the script wrote,** as it wrote it, and nothing else: no test lists, follow-ups, or
   extra advice. The next step it names does that work.

## Rules

- Lay the decision out among options before judging it. A ruling made from reading the decision alone is a guess.
- When an answer shows the ladder is missing the right option, `bin/decide reopen <run> options` and add it.
- An answer that rests on a choice only the person can make gets the verdict `ask`. Exit 3 means ask them in plain
  words, with your pick, then record their words with `bin/decide person <run> --quote "<their words>"`.
- Proof touches the decision: a search that looks, a run that exercises the changed path, or the line that makes
  it certain. Proving a design with a TLA+ model or a spike is architect's job; say so in the next step.
- Exit 1 means a gate refused: fix exactly what it lists. Exit 2 is a setup problem: tell the person and stop.
- Never edit the run's `state.json`, `runs.jsonl`, `ledger.md`, or `ruling.md`.

## Setting up a repo

`bin/decide setup new <name> --repo owner/name` makes `~/.decision-maker/custom-to-<name>/`. Fill its `notes.md`
with what that repo's maintainers call too much, not enough, or the wrong owner; `bin/decide setup check` checks it.
