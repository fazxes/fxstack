---
name: rl
description: "Only when the person asks for it by name, such as 'run rl' or 'rl on today': read today's fx sessions, find where the models made mistakes, fix the skills behind them with proof, and propose new skills where the flow has a gap. Never start it on your own."
---

# rl

Learn from today's sessions. The script finds and checks the data, you judge it, and every fix needs proof. Data, not vibes: no fix without incidents the script verified, and no claim without a count.

The script is `scripts/rl.py` in this skill's folder; run it with `python3`. It keeps its runs in `~/.rl/`.

1. **Collect.** `rl.py collect` reads every fx session since local midnight; `--hours 24` reads the last day instead. It prints the run name and the signals: the person's corrections, rework a main agent asked a subagent for, failed tool calls by class, held actions, retries, failed skill loads, skills still opened that no longer exist, and questions to the person. Each signal names the model that made it.
2. **Read the biggest groups first:** corrections, rework, held actions, then the top failure classes. List them with `rl.py show <run> --kind <kind>` or `--cls <text>`, and see one in context with `rl.py show <run> <signal>`. Decide what went wrong and which skill should have prevented it. Most tool failures are normal work, such as `grep` finding nothing; record only real mistakes.
3. **Record each real mistake:** `rl.py find <run> <signal>... --skill <name> --kind <kind> --quote "<exact words from the session>" --why "<what went wrong>"`. The kinds:
   - `wrong`: the skill told the model the wrong thing.
   - `gap`: the skill is silent where the model needed it.
   - `ignored`: the skill was clear, and the model did not follow it.
   - `new-skill`: no skill covers this step of the flow; name it `new:<name>`.
   - `not-skill`: a tool, fx, or model problem that no skill can fix; use `--skill none`.

   The script refuses a quote that is not in the session and a skill that is not installed.
4. **Plan:** `rl.py plan <run>`. A group is actionable with incidents from 2 or more sessions, or with the person's own correction. Smaller groups go on the watch list, and their sessions count again in later runs.
5. **Fix each actionable `wrong`, `gap`, or `ignored` group** with the smallest edit, in the skill's one real home:
   - Skills and tools from this stack: a fresh worktree of their repo, then a PR.
   - Skills in the fx repo, such as fx-cli-shape: a fresh fx worktree, then land.
   - Any other skill: its one real copy (find it with `pwd -P`), after a backup.

   Follow the home repo's rules: one home per instruction, its word limits, and its tests. For `ignored`, make the rule shorter or move it earlier; never repeat it.
6. **Prove each fix.** Save the old `SKILL.md` before you edit. In the run folder, write at least 2 cases from the incidents: the task as the session gave it, a regex the right answer must match (`expect`), and one it must not (`avoid`). Then run `rl.py eval <run> <group> --cases <file> --old <old> --new <new>`. It runs both versions on Haiku and Sonnet with the test-lane key only. The cases must reproduce the mistake: the old skill fails at least one. The fix counts only when the new skill passes every case on every model and scores at least the old one. When a group needs no edit, record why: `rl.py skip <run> <group> --why "<reason>"`.
7. **Propose new skills; do not build them.** For each `new-skill` group, say where in the flow the skill fits, what it would do, and which skill would name it.
8. **Report:** `rl.py report <run>` writes `report.md`, and refuses while an actionable group has no passing eval or skip. Tell the person the counts, each fix with its incidents and scores, the PRs, the proposed new skills, and the watch list. Merge only when the person says.

Rules:

- Judge the mistake, never the time a session took.
- The person's words in a session outrank any skill.
- Session text stays in `~/.rl/` and the report. Never commit it to a repo.
