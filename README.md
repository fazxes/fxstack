# fxstack

fxstack is the public copy of the skills, tools, and machines we use to build fx. It is exported from a private repo, without its internal links and channels.

The skills and rules we use for fx development. With them, an agent takes a task in vercel-labs/fx from the issue to a green pull request, and a person steps in only for a new feature's scope or a design choice. The rules are fx's own `RULES.md`, which every skill cites by ID, and `how-to-work` says how we work.

Start with the fx skills. `factory` reads the task and says which skills to read, in order: debug and root-cause for a bug, architect for a design or a new feature, then build, test, and ship. They are plain skills, with no loop, no state, and no gate. See [The fx skills](#the-fx-skills).

The machines are tools for one job an agent repeats: review reviews a change, release cuts a release, post writes the release post, profile measures a program, map says who calls what, and decision-maker rules on a decision. A machine is a skill plus a script that owns the loop, the state, and a gate at the end of every step. The machines are generic: each installs on its own and needs nothing about the repo, and a project's own setup lives in the machine's home folder, such as `~/.review/`.

Everything here is a skill you download and use: copy its folder into your agent's skills folder. The repo holds no setups, settings, state, or notes.

```
fxstack/
├── factory-machines/     the fx skills, and the generic machines they use
│   ├── factory/          the fx skills' front door: SKILL.md, which routes each task, and bin/check, with tests
│   ├── <fx skill>/       23 more fx skills, each a SKILL.md, a few with reference files: architect, build, debug, test, ship, and the skills they use
│   ├── delegate/         a plain skill for any repo: a fast model does each step, and the main model checks it
│   ├── readme-spec/      a plain skill for any repo: the README first, what the user does and sees
│   ├── technical-spec/   a plain skill for any repo: the contract, rules, edge cases, and done test, after the README
│   ├── first-principles/ a plain skill for any repo: design from the ground up, then compare with what exists
│   ├── review/           the review machine, self-contained: SKILL.md, bin/review, areas, good practices, language packs, fault tools, tests
│   ├── post/             the post machine, self-contained: SKILL.md, bin/post, rules, X formatting, templates, tests
│   ├── release/          the release machine, self-contained: SKILL.md, bin/release, rules, templates, tests
│   ├── profile/          the profile machine, self-contained: SKILL.md, bin/profile, rules, templates, tests
│   ├── map/              the map machine, self-contained: SKILL.md, bin/map, rules, tests
│   └── decision-maker/   the decision-maker machine, self-contained: SKILL.md, bin/decide, rules, questions, templates, tests
└── fx-tools/             the fx tools an agent runs when the person names one, plus how-to-work and land
```

## The fx skills

The fx skills take one task in vercel-labs/fx from the issue to a green pull request. They are plain skills: no loop, no state, and no gate. The agent reads them and follows them, and the rules they cite are in fx's own `RULES.md`. Start with `factory`; [Run](#run) shows how.

| Skill | What it gives the agent |
| --- | --- |
| factory | which skills to read for each kind of task, in order |
| map-first | a map of the whole repo and of everything the task touches, before any change |
| debug, root-cause | a reproduction, the cause traced back and forward, and the proof |
| architect | two designs, each simulated in TLA+ and tried on the real program, and a pick by data; a new feature stops here for the person's pick |
| build | the change, on the earlier design and its model, with tests that fail first |
| test, drive-fx, break-it | tests that fail on the old code, runs of the real fx, and attacks on the change |
| how-to-code, module, pure-logic, comments | simple code, one owner behind its API, pure logic with I/O at the edges, and few comments |
| vt-debug | a UI bug traced through every layer, on fx's VT grid |
| threat, fuzz, stress, statechart | the extra checks for untrusted input, decoders, load, and states |
| ship, ship-gate, test-review, ci | the check script, the draft pull request, a readiness gate that runs test-review on the real feature while CI runs, CI green on the head commit, and the hand-off to the deep review |
| brain | fx-brain, the record of what each feature does, why, and how: updated when a feature or fix is ready |
| ui-mockup | a standalone shell preview of a terminal screen, so the person can pick between designs before anything is built |

`factory/bin/check` reads the change in a checkout and reports what breaks one of fx's rules: a bare `catch {}`, a sleep in a test, a removed assertion, a scratch file, or a TLA+ model that lost a check or did not change with the code it describes, as `tests/tla/README.md` maps it. It needs Node 18 or newer and only reads. The agent fixes each finding or names it in its report. With `--pr-text <file>`, or `-` for standard input, it checks a pull request's text instead: a `## Proof` section that says what checks ran, what they cover, and what they don't.

`delegate` is a plain skill for any repo: a fast model does each step, and the main model writes the instructions and checks the result.

`readme-spec` and `technical-spec` are plain skills for any repo, used in that order for a new feature. `readme-spec` writes the README first: what the user does and sees, with real examples. `technical-spec` turns it into what a model builds from: the interface, the rules, the edge cases, the size limit, and the done test, not the steps.

`first-principles` is a plain skill for any repo: forget the current design, list only the facts that must be true, design the simplest thing that meets them, and then compare it with what exists. The person picks before anything is built.

## The fx tools

`fx-tools/` holds the rest of the skills we use for fx development. `factory` names each one where its job fits, and an agent can also run one by name. Each keeps its own scripts and tests beside its `SKILL.md`. `factory` also routes to three skills that ship in the fx repo itself: `fx-cli-shape` for a new command, flag, or setting, `zig` for Zig code, and `technical-writer` for docs.

| Tool | What it does |
| --- | --- |
| how-to-work | how we work in the fx workspace: a fresh worktree for each task, where heavy commands run, and how a change lands |
| land | the signed commit, the push, and the draft pull request for fx |
| runtime-harness | a one-off live harness that shows what fx really does at runtime: branches, callback order, state, timing, and traffic |
| behavior-map | a map of what a change must do, taken from the issue and the person, never from the code |
| adversarial-tests | tests and hostile runtime evidence built from a behavior map |
| evidence-ab | a strict A/B test of one idea before anyone builds it |
| pr-gauntlet | a hostile review that tries to break a committed branch or pull request; it never fixes code or gives the ship verdict |
| dogfood-loop | user-like sessions of fx with a real model in tmux, recorded, one finding at a time |
| explainer | an explanation of how something works: the mental model, the flow in small diagrams, and the traps |
| ui-mockup-motion | animated terminal mockups with typing and menu transitions, with optional video export |
| vercel-writing | Vercel's house writing rules and their lint for docs, blog posts, research notes, changelogs, and posts, plus the lessons from fx posts |
| rl | only when the person asks: the mistakes models made in today's fx sessions, skill fixes each proven by an old-versus-new eval, and new skills the flow is missing |

## review

review takes one change, a pull request or a commit, and reviews it as an exam. At the start the script runs the repo's build, format, and tests on the PR and on main at the same time, and answers the hard-check sub-topics from those runs itself. It hands out the rest one area at a time, in a fixed order, and moves to the next area only when every sub-topic has an answer whose proof holds:

```
review next ─► the agent finds the answers ─► review run (any command it needs) ─► review answer
     ▲                                                                                   │
     └─────────── all accepted: the next area ◄── refused: fix those and resend ◄────────┘
```

The 11 areas (`factory-machines/review/questions.toml`) are the claim, build and tests, does it work, lean code, tests, robustness, performance and memory, security and privacy, architecture and good practices, compatibility and operations, and the description. Each has a few sub-topics, 46 in all, and sub-topic 9b measures the code against `good-practices.md`.

Every sub-topic is answered "fine" or "problem". A problem needs proof and the smallest fix, and the report lists both. A fine answer needs a plain reason and one piece of proof of the kind the sub-topic names; the key sub-topics, such as the acceptance check, the end-to-end test, hostile input, and permissions, need their full proof, and list sub-topics need a verdict for every item the script found.

| The script | So the agent cannot |
| --- | --- |
| decides which sub-topics apply from facts in the diff, and records why the rest are not asked | skip a sub-topic |
| runs every command itself, in the PR's or main's worktree, and records the exit code and a hash of the output; a run from another sub-topic counts only when the answer declares it reused, and the report shows it | claim a run, change its output, or borrow evidence silently |
| caps the runs per sub-topic and says what is enough; going past the cap needs a reason, shown in the report; cuts each run off at the sub-topic's time limit, and runs one command at a time | wander off into evidence nobody asked for |
| checks every quote against the PR's text, every file:line against the worktrees, and every list item against the list it made | invent proof |
| needs the runs a key sub-topic names: the acceptance check must pass on the PR and fail on main | pass a check that proves nothing |
| decides the verdict: a problem in a blocking sub-topic means DOES NOT DELIVER | talk a failing change into a pass |

review needs nothing about the repo it reviews. It finds the language packs, and the build, format, and test commands, from the repo's own files; a repo's own language, marked by a file at its root such as `build.zig`, picks them. A sub-topic whose command the repo does not have is marked unchecked, and the verdict names it.

A custom setup adds sub-topics for one project, repo, or domain, and leaves the core ones as they are. It is a folder, `~/.review/custom-to-<name>/`, with a `questions.toml` that adds sub-topics, makes core ones stricter, or turns one off with a reason, and a `config.toml` that lists the repos it applies to. A review uses every setup that lists its repo, plus any named with `review start ... --with <name>`; with none, it uses the core alone. `review custom new <name> --repo owner/name` makes one from the template, the agent fills it in with the person, and `review custom check <name>` refuses a broken entry.

Every review's files go to `~/.review/<owner>__<repo>/<review>/`, or under `REVIEW_HOME` when it is set: the review's state, logs, answers, and report. Its two worktrees sit in `~/.review/<owner>__<repo>/worktrees/` until the review finishes or is abandoned, and then go away. Each review has its own state and lock, and every command after `start` names its review, so several reviews, of one repo or of many, run at the same time. Full test suites still take turns across all of them, since they share the machine.

The script makes its own head and base worktrees. Outside them it never edits, commits, or pushes in the reviewed repo, never posts to a pull request, and notes in the report if the checkout it started from changed.

## post

post writes a product's X post: a release post from its changelog, or a short post such as a model launch. The agent drafts it; `post check` refuses it until it has the project's shape and every number matches the source:

- a release post's first line, tagline, bullets, closing bullet, and changelog link follow the project's setup;
- every number in the post appears in the changelog with its unit, and keeps "up to" or "about" when the changelog does;
- nothing X shows badly: Markdown, hashtags, emoji in a release post, or a phrase the project bans;
- the post fits the project's length, counted as X counts it.

A project's setup is a folder, `~/.post/custom-to-<name>/` (or under `POST_HOME`): `config.toml` for its shape, limits, and banned phrases, `rules.md` for its own rules, and `examples.md` for the posts it published and what was cut and why. `post setup new <name> --repo owner/name` makes one, and `post setup check <name>` refuses a broken one. `post credits --since <tag>` thanks outside contributors, with their X handles, when asked.

## release

release cuts a release, from the changelog to the public download. The agent writes the changelog from the PRs merged since the last release; the script does everything after the person approves it:

```
start ─► changelog check ─► the person approves ─► cut ─► merge ─► watch the release CI ─► verify ─► follow-up tasks
```

- `release changelog check` refuses an entry until it has the project's shape (a bold summary, the project's sections, plain-sentence bullets), names no PR, commit, person, or AI, and every merged PR is in it or out of it with a reason. Every number must come from a PR's description or from a command the agent ran through `release measure`, which records the command and its output.
- `release approve --quote "<their words>"` records the person's approval. `cut` refuses a changelog edited after it, or PRs merged since; `release refresh` adds them and asks for approval again.
- `release cut` bumps the version, adds the entry, makes a signed commit in a fresh worktree, pushes, and opens the release PR. `release merge` merges it at that exact head.
- `release watch` takes one pass over the release CI. It approves only the deployment gates the setup lists in `approve`, never one in `final`, and runs each standing action at most once: cancel a superseded run, cancel an older run that blocks the new one, rerun an allowed failure. Everything else goes to the person.
- `release verify` checks the tag, the release files, the download pointer, and the package registry. `release tasks` lists the follow-ups, and `release task done` takes a merged PR or written evidence for each.

A project's setup is a folder, `~/.release/custom-to-<name>/` (or under `RELEASE_HOME`): `config.toml` for the version file, changelog shape, release PR, CI policy, public checks, and tasks; `rules.md` and `examples.md` for its changelog's voice; `tasks.md` for how to do each follow-up. `release setup new <name> --repo owner/name` makes one, and `release setup check <name>` refuses a broken one, including a gate listed as both the script's and the person's.

## profile

profile works out which kinds of profiling a request really needs, asks the person once about anything beyond what they asked, and then captures it under a strict protocol:

```
start ─► questionnaire (the agent answers it) ─► plan: "you asked for X; it also needs Y because ..." ─► the person chooses ─► qualify the harness ─► capture ─► analyze ─► report
```

- The questionnaire's four rounds (target, symptom and question, conditions, limits) take every answer with its source. Fixed rules turn them into the plan, with each extra's reason: a spiky target or latency under load adds p99 and max, work that grows with its data adds a scale ladder, "slower over time" adds memory and resource growth, a comparison adds interleaved before-and-after runs, a CLI with no stated start state adds cold versus warm, and so on across 12 kinds and 6 depth levels.
- Each timing item gets the runs its highest percentile needs for a distribution-free 95% interval: 72 for p95, 368 for p99. A percentile whose interval can't exist isn't reported.
- The script runs timed commands itself, without a shell when the command needs none, and keeps every sample. It sends load at a fixed rate, timed from each request's intended send, keeps how late the client sent each one, and samples memory, threads, and open files over time.
- A noise probe runs before every timing capture. On a noisy machine the script stops and asks; continuing marks the results BUSY. A capture the machine slept through is refused. A level that needs sudo, an install, or a system change waits for the person's OK.
- `profile analyze` and `profile report` give intervals for every percentile, a verdict with an interval for a comparison, growth per minute, and flags: BUSY, HARNESS_LIMITED, CLIENT_LIMITED, NOT_RUN, PARTIAL, BLOCKED. Each capture's flags sit on its own line, so a scale ladder shows which sizes ran on a noisy machine.

A project's setup is a folder, `~/.profiling/custom-to-<name>/` (or under `PROFILING_HOME`): `config.toml` for the build users get, the floor on runs, the noise limit, and the project's own benchmarks, and `notes.md` for its workloads and traps. `profile setup new <name> --repo owner/name` makes one, and `profile setup check <name>` refuses a broken one.

## map

map builds a mechanical map of a git checkout and answers structural questions from it: who calls a function, what it calls, every function or test that reaches it through any chain of calls, a file's declarations, and where a name is declared. For imports it answers which files depend on a file or folder through any chain of imports, what a file imports, the cycles among files, the imports between folders, and whether the code keeps a repo's import rules. For a change (a commit range, a branch, a merged pull request, or the working tree), it lists every function and test the change added, changed, or removed.

```
refresh (parse what changed, run a language's indexer if its files changed, link every name and import)
   ├─► calls:     callers | callees | refs | impact | tests-for | file | find
   ├─► imports:   deps | rdeps | cycles | modules | check
   ├─► changes:   diff (needs no map: both sides are parsed as they are)
   ├─► zig builds: build | build --has <file> | build approve
   └─► languages: lang list | new | check | approve
```

- Zig is built in: map links each call to the declaration it names by Zig's own rules (names in scope, imports, declarations, written types and return types). A call whose target needs inference comes back `unresolved` with a reason: `generic`, `fn-pointer`, `inferred-type`, `unknown`, or `complex`.
- Every other language comes from a language pack: settings only, no code. Python and TypeScript/JavaScript ship in `languages/`; a person or their agent adds more in `~/.map/languages/<name>/pack.toml` with `map lang new` and `map lang check`, which refuses node kinds the grammar lacks or fields the nodes don't have.
- A pack can name the language's SCIP indexer (scip-python, scip-typescript, rust-analyzer, ...). Calls the index names are `exact`; anything the index can't vouch for (a file changed since indexing, a call it couldn't link, a macro body it never saw) is `name-only`, listed and never dropped. The indexer runs only after the person approves its exact command with `map lang approve <name> --yes`, because some indexers run the checkout's build scripts; a changed command needs approving again. map never installs an indexer. It reads SCIP files with the standard library.
- `impact` and `tests-for` walk resolved calls up through any number of levels, and name what they couldn't follow, such as a function used as a value.
- Imports resolve as each language does: Zig paths, and module names as the build ties them to files (read from build.zig at refresh once the person approves `zig build`, or as a setup maps them); and for packs that name an import style, Python modules by name, or TypeScript and JavaScript through the nearest `tsconfig.json` (`paths`, `baseUrl`, relative `extends`), including `export ... from`, `import()`, and `require()`. map reads tsconfig files as data, and only inside the checkout.
- `check` holds the code to import rules in the repo's setup: `forbidden`, `layers`, and `independence`, after import-linter's contracts, with chains through other files counted.
- `diff` reads the change as git does (`A B`, `A..B`, `A...B` from the merge base, or the working tree with untracked files) and parses both sides of each changed file. A function or test is changed when a line inside it was added, removed, or modified; a removed one is given at its line before the change. A working-tree file that isn't a regular file, such as a symlink, is never read.
- `build` reads a Zig build from the build system's own configuration: it runs `zig build --print-configuration-path` (only after the person approves that command once, since it runs the checkout's build.zig), with Zig's cache under `~/.map`, and decodes the file with `lib/mapping/zig_build_reader.zig`, compiled with the same `zig` (0.17 or newer). It lists each top-level step's compilations and every module name with its file; `--has <file>` names the steps that get a module.
- `--mermaid` on `modules`, `impact`, `callers`, and `file` draws a Mermaid flowchart. Past Mermaid's limits (500 edges, 50,000 characters) it folds to files or folders and says so.
- Queries refuse a stale map. After the checkout changes, `map refresh` reparses only the changed files. Facts are cached by file content, so every worktree of a repo shares them.
- Everything lives in `~/.map/` (or `MAP_HOME`). The parsing engine, `ast-grep-py`, is pinned and installed per Python version under `~/.map/engine/` by `map engine install --yes`, only after the person agrees. It's the one dependency outside the standard library.

## decision-maker

decision-maker rules on one decision, a planned fix, a plan, a design pick, a pull request, or an idea, the way a senior engineer does: makes sense, too much, not enough, or not the better fix, and names the right-sized decision. The target is the smallest decision that is robust and follows good practice. The agent answers; the script checks the proof behind every answer and computes the ruling:

- `decide start "<the decision and its context>"` (or `--file <plan or report>`) makes a run folder in `~/.decision-maker/<owner>__<name>/<run>/` (or under `DECISION_HOME`). `decide next <run>` prints what to do at each stage.
- **intake:** a recorded search for what already does this, then the decision quoted, the problem from the user's side, its cause with a `path:line`, and the places it changes.
- **options:** the requirements the reported problem sets, each quoting the words it comes from, and at least three options with the decision among them: one as small as it, and one different or bigger. Each says what it changes, which requirements it covers, what it adds and for which requirement, and what it costs. Real problems found along the way go on a separate list that the ruling reports and doesn't count.
- **questions:** twenty questions in five groups (`questions.toml`): the problem, enough, too much, a proper fix, and the decision. Each answer gives a verdict and proof: a quote, a `path:line`, or a search or small run recorded with `decide run`, which runs in a scratch clone and never in the checkout. The script answers two itself from the ladder: whether the decision covers every requirement, and whether everything it adds serves one. A choice only the person can make waits for them.
- **ruling:** every answer ok means it makes sense; otherwise the comparison names the shape, and a comparison that calls the decision best while another answer says it falls short is refused.
- **report:** about ten plain lines the script writes: a yes or no answer, the ruling, the right call (an option on the ladder that covers every requirement and adds nothing extra), why, the mental model of the fix, what was found separately, and the next step: build, architect when a claim still needs a harness, or debug.

A project's setup, `~/.decision-maker/custom-to-<name>/`, holds the repo's own decision rules in `notes.md`.

## Install

review, post, release, profile, map, and decision-maker install on their own: copy `factory-machines/review`, `factory-machines/post`, `factory-machines/release`, `factory-machines/profile`, `factory-machines/map`, or `factory-machines/decision-maker` into your agent's skills folder, or let the agent's skill installer fetch that one folder. No checkout of this repo is needed. They need Python and `git`.

The fx skills and `delegate` install the same way, but copy all of them into the same skills folder, because `factory` expects the others beside it. `factory/bin/check` needs Node 18 or newer.

The fx tools install the same way, one folder each from `fx-tools/`. `how-to-work`, `land`, and `dogfood-loop` name one person's workspace, git identity, and paths, so change those lines to your own first.

| Agent | Skills folder |
| --- | --- |
| fx | `~/.fx/skills/review` |
| Codex and other agents | `~/.agents/skills/review` |
| Claude Code | `~/.claude/skills/review` |

`gh` is optional: with it, `review` can take a pull request number. A machine keeps its state and your project setups in its own home folder, such as `~/.review/` or `~/.release/`, never in this repo.

## Run

For a task in fx, start an agent in a checkout of fx and say `$factory <the task>` (fx, Codex) or `/factory <the task>` (Claude Code), for example `$factory fix #1234`. The agent follows the skills to a draft pull request with CI green, and stops only for a new feature's scope or a design choice.

For a review, say `$review 1234` or `/review 1234`, or `$review` with a commit, from a checkout of the repo. The agent runs `review start`, then `review next`, `review run`, and `review answer`, each naming its review, until the script writes the verdict. `review status` lists the repo's reviews from another terminal, and `review status <review>` shows one.

## Set up a project

Each machine makes a project's setup in its own home folder, and its `SKILL.md` says how: for example `review custom new <name> --repo owner/name`, `release setup new <name> --repo owner/name`, or `bin/decide setup new <name> --repo owner/name`. The setup stays on your machine.

## Add a skill

Make `factory-machines/<skill>/SKILL.md`: a name that matches the folder, a description that says when to use it, and short plain steps under 400 words. Give it a line in `factory`'s lists, and follow the rules under The fx skills in `AGENTS.md`. Then run `node --test factory-machines/factory/tests/check.test.mjs`.

## Add a machine

Make `factory-machines/<machine>/` with a thin `SKILL.md`, a script that owns the loop and its gates, and tests for every gate, with a mutation script that breaks each gate. It installs by copying that one folder: it imports nothing from outside it, and keeps its state and project setups in its own home folder, `~/.<machine>/`, with a `<MACHINE>_HOME` override, as review and post do.

## Test

```bash
python3 -m unittest discover -s factory-machines/review/tests
python3 factory-machines/review/tests/mutations.py
python3 -m unittest discover -s factory-machines/post/tests
python3 factory-machines/post/tests/mutations.py
python3 -m unittest discover -s factory-machines/release/tests
python3 factory-machines/release/tests/mutations.py
python3 -m unittest discover -s factory-machines/profile/tests
python3 factory-machines/profile/tests/mutations.py
python3 -m unittest discover -s factory-machines/decision-maker/tests
python3 factory-machines/decision-maker/tests/mutations.py
MAP_ENGINE=<engine folder> python3 -m unittest discover -s factory-machines/map/tests
MAP_ENGINE=<engine folder> python3 factory-machines/map/tests/mutations.py
node --test factory-machines/factory/tests/check.test.mjs
python3 -m unittest discover -s fx-tools/runtime-harness/tests
python3 -B -m unittest discover -s fx-tools/ui-mockup-motion
python3 fx-tools/behavior-map/scripts/validate_behavior_map.py --self-test
python3 fx-tools/evidence-ab/scripts/self_test.py
python3 -m unittest discover -s fx-tools/rl/tests
python3 fx-tools/rl/tests/mutations.py
python3 fx-tools/pr-gauntlet/tests/test_skill_contract.py
bash fx-tools/pr-gauntlet/tests/test_scope_and_worktree.sh
```

map's tests need its engine. Without `MAP_ENGINE` they use `~/.map/engine/py<version>`, and they fail with the install command when it's missing.

Each mutation script breaks one gate at a time in a copy of the machine, and fails if the tests still pass.
