# AGENTS.md

Rules for agents changing fxstack itself. To run a skill or a machine, read its `SKILL.md` instead.

## The fx skills

The fx skills are plain skills in `factory-machines/`: `factory`, which routes each task, and `architect`, `build`, `debug`, `root-cause`, `test`, `test-review`, `ship`, `ship-gate`, `ci`, `map-first`, `how-to-code`, `module`, `pure-logic`, `comments`, `drive-fx`, `break-it`, `vt-debug`, `threat`, `fuzz`, `stress`, `statechart`, `brain`, `ui-mockup`, and `ui-mockup-motion`. They take one task in vercel-labs/fx from the issue to a green pull request, and the machines below are tools they use. `delegate`, `readme-spec`, `technical-spec`, and `first-principles` are plain skills too, for any repo.

- They are written for vercel-labs/fx and name its paths and the rules in its `RULES.md`, so they need no setup of their own. Every fx path a skill names must exist on fx's `main`.
- They guide the agent: no loop, no state, and no gate. Each installs by copying its folder, and `factory` expects the others beside it. A skill may keep reference files beside its `SKILL.md` for facts too long for it, such as ci's `known-flakes.md`; the skill says when to read each.
- Keep each one's `SKILL.md` under 400 words, in short plain steps that a weak model can follow.
- Each instruction has one home. When a second skill needs it, it names the skill that holds it. Cite a rule by its `RULES.md` ID; never copy its text.
- Two skills must never disagree. When they could, fix the wording. The person's words win, then `RULES.md`, then a skill.
- `factory` names every skill and machine in `factory-machines/` and every tool in `fx-tools/`, and a test holds that. A new one gets a line in its lists.
- Their one script is `factory/bin/check`, in JavaScript for Node 18 or newer. It reads the change in a checkout and reports what breaks a rule; it never blocks work or changes the checkout. A check goes there only when a script can decide it from the change alone, with a test it must pass and one it must refuse.
- The mockup skills may ship helpers: `ui-mockup` has two POSIX shell helpers, and `ui-mockup-motion` has one Python standard-library helper to create, verify, and optionally export an animated mockup. Neither skill adds a dependency to fx.

## The fx tools

`fx-tools/` holds the other skills we use for fx development: `how-to-work`, `land`, `runtime-harness`, `behavior-map`, `adversarial-tests`, `evidence-ab`, `pr-gauntlet`, `dogfood-loop`, `explainer`, and `rl`.

- `factory` names each tool where its job fits, and an agent can also run one by name. The 400-word and one-script rules do not apply.
- Each tool keeps its scripts and tests beside its `SKILL.md`. Run them after every change, with the commands in the README's Test section.
- A rule that a tool shares with the fx skills has one home: the skill or `RULES.md` holds it, and the tool names it.
- `how-to-work`, `land`, and `dogfood-loop` are written for one person's setup: their workspace, git identity, branch prefix, and paths. Keep those lines current, and change them to your own before you use them.

## Machines

- `factory-machines/<machine>/` holds a generic machine. It never names a specific repo, path, team, or tool chain. Anything that differs between repos goes in the person's setup in the machine's home folder, `~/.<machine>/custom-to-<name>/`. The fx skills, above, are the one exception.
- This repo holds only folders that install by copying: the fx skills, the fx tools, and the machines. It keeps no setups, settings, state, or notes; each machine keeps those in its own home folder.
- `factory-machines/review/` installs on its own, by copying that one folder. It never reads this repo, and reads and writes only `~/.review/` (or `REVIEW_HOME`), custom setups included. Keep it that way: what it needs from the system is in `lib/review/base.py`. A repo's review setup lives only in `~/.review/custom-to-<name>/`, made with `review custom new`.
- `factory-machines/post/` installs on its own the same way: it reads only `~/.post/` (or `POST_HOME`). What it needs from the system is in `lib/post/base.py`. Its `bin/post` runs itself with a newer `python3` from `PATH` when the default one is older than 3.11, since macOS ships 3.9.
- `factory-machines/release/` installs on its own the same way: it reads only `~/.release/` (or `RELEASE_HOME`), and has the same `bin/` launcher. What it needs from the system is in `lib/release/base.py`. Its CI policy lives in the setup: no code path approves a gate the setup lists in `final`, and a test holds that.
- `factory-machines/profile/` installs on its own the same way: it reads only `~/.profiling/` (or `PROFILING_HOME`), and has the same `bin/` launcher. Its Python package is `profiling`, because `profile` would shadow the standard library's module of that name. What it needs from the system is in `lib/profiling/base.py`.
- `factory-machines/map/` installs on its own the same way: it reads only `~/.map/` (or `MAP_HOME`), and has the same `bin/` launcher. Its Python package is `mapping`. It is the one machine with a dependency outside the standard library: `ast-grep-py`, pinned in `lib/mapping/engine.py` and installed per Python version under `~/.map/engine/`, only by `map engine install --yes` after the person agrees. Everything else in it is standard library. Language indexers (scip-python, rust-analyzer, ...) are tools the person installs and approves per command with `map lang approve`; map never installs or bundles one, and its tests use `tests/fake_indexer.py` instead. `map build` and `map refresh` run the checkout's `zig build` only after the same kind of approval, and reads its configuration with `lib/mapping/zig_build_reader.zig`, which it compiles with that `zig` into `~/.map/cache/`; its tests skip without zig 0.17 or newer. Its tests need that engine; `MAP_ENGINE` names its folder.
- `factory-machines/decision-maker/` installs on its own the same way: it reads only `~/.decision-maker/` (or `DECISION_HOME`), and has the same `bin/` launcher, `bin/decide`. Its Python package is `deciding`. What it needs from the system is in `lib/deciding/base.py`. It runs searches with read-only tools in the person's checkout, runs any other command only in the scratch clone it makes in the run folder and removes at the end, and never changes the checkout.
- A machine built from a person's long-running chat has the same shape as review and post: a thin `SKILL.md`; a script under `bin/` whose checks hold the output to the rules; `rules.md` with the corrections the person made and why; `templates/` for the output's shape; tests and mutations. The project's own rules and accepted examples go in the person's setup, `~/.<machine>/custom-to-<name>/`, never in this repo.

## Machines: mechanical first

- A step counts only when the script can check its evidence. When you add a step, add the gate that checks it, in the same change.
- Every check has tests with a known answer: at least one case it must pass and one it must refuse. A check without them is a guess.
- When a check turns out wrong, fix the check and its tests, and withdraw anything it produced. Never keep a result from a check you know is wrong.
- Keep the skill thin. Logic and decisions belong in the script, where they can be tested; the skill tells the agent to run the script and obey it.

## Code

- Python standard library only (the fx skills' `factory/bin/check`, in JavaScript, is the exception), readable by Python 3.9 so a clear error reaches users of older versions. Reading TOML config needs 3.11.
- State is JSON, written whole with an atomic rename, and changed only while holding the machine's lock.
- Exit codes mean the same in every machine: 0 keep going, 1 a gate refused, 2 setup problem, 3 wait for the person, 4 stopped.
- Run every machine's tests and mutation script before every commit: `python3 -m unittest discover -s factory-machines/<machine>/tests` and `python3 factory-machines/<machine>/tests/mutations.py`, for review, post, release, profile, map, and decision-maker. When you add a gate, add a mutation that breaks it. For the fx skills, run `node --test factory-machines/factory/tests/check.test.mjs`.

## Commits

- Commits are signed by their human author. Never add AI attribution: no co-author trailers, tool footers, or asides.
- Never commit round data, findings, logs, or private material. fxstack is public.
