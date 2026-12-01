---
name: profile
description: Profile a program the right way. Work out which kinds of profiling the request really needs (latency percentiles, cold vs warm, load, CPU, waiting, memory growth, resources, I/O, syscalls, contention, frames, before vs after), ask the person once about anything beyond what they asked, then capture it under a strict protocol, with enough runs for every percentile, a noisy-machine check, raw data, and a report. Use for "profile this", "p50 p90 p95", "p99", "tail latency", "benchmark", "performance", "how fast is", "slow startup", "is my branch faster", "did this regress", "why is it slow", "memory leak", "memory keeps growing", "it hangs", "latency under load", "flame graph", or "syscalls", even when the person only names a number to measure. Not for fixing the performance problem itself.
---

# profile

You answer a questionnaire about what is being profiled. The script turns your answers into a plan, gives you
one question to ask the person, and then holds every capture to the protocol. You never write the run's state,
samples, or report yourself, and you never compute a percentile by hand. The script is `bin/profile` in this
skill's folder. Its exit codes: 0 go on, 1 refused (fix what it says), 2 setup problem, 3 stop and ask the person.

## Steps

1. **Start.** From the project's folder, run `bin/profile start "<the request, in the person's words>"`. It
   records the machine and picks the project's setup. Read the setup's `notes.md` in
   `~/.profiling/custom-to-<name>/` when there is one, then this skill's `rules.md`.
2. **Questionnaire.** `bin/profile next <run>` shows a round. Answer every question yourself, from the request,
   the repo, and quick read-only checks. Don't ask the person anything yet. Each answer names its source, and
   `unknown` is an honest answer. Hand each round in with `bin/profile answer <run> <file>`, four rounds in all.
3. **Plan.** `bin/profile plan <run>` exits 3 and prints the message for the person between two lines. Ask
   exactly that, with your ask tool if you have one: do them all, stick with what was asked, or pick some. Then
   wait. Measure nothing before they answer.
4. **Confirm.** `bin/profile confirm <run> --take all|asked|<extra,extra> --quote "<their words>"`.
5. **Prepare.**
   - Build what users run: the setup's `build`, or the project's optimized build.
   - Make the workload realistic: see "Workloads" in `rules.md` and the setup's notes.
   - Measure the harness with `bin/profile qualify <run> -- <a no-op command through the same harness>`.
   - For a capture longer than a few seconds, keep the machine awake (macOS: `caffeinate -is`). The script
     refuses a capture the machine slept through.
   - Set environment variables with `--env KEY=VALUE`, not an `env` or shell wrapper. A plain command runs
     directly; a shell, a pipe, or a wrapper adds milliseconds to every run, which can be more than a fast
     command itself.
6. **Capture.** `bin/profile next <run>` lists each planned item and the exact command for it. For timing, the
   script runs the command itself, with the runs each percentile needs.
   - A profiler that slows the target (`cpu`, `offcpu`, `io`, `syscalls`, `contention`) gets its own runs, never
     mixed with timing.
   - For a tool the script can't drive, run it yourself (`bin/profile catalog` lists each OS's tools), then hand
     in its output with `bin/profile record`.
   - Exit 3, "MACHINE BUSY": ask the person the three options it prints. If they choose to continue, run
     `bin/profile machine <run> --continue --quote "<their words>"`.
   - Exit 3, "GOING DEEPER": ask the person, then run
     `bin/profile deeper <run> <level> --why "<...>" --quote "<their words>"`.
   - If you can't capture an item, mark it with `bin/profile notrun` and its reason. Never skip one quietly.
7. **Go deeper only when needed.** Move one level down the ladder in `rules.md` only when the level above can't
   explain the time.
8. **Report.** Run `bin/profile analyze <run>`, then `bin/profile report <run>`. Give the person the report's
   results exactly as written, with their intervals and flags, and its path.

## Gotchas

These are failures seen when an agent profiled without the skill.

- **Doing only what was asked, or more without asking.** Agents measured exactly the asked percentiles and
  missed the cold start, or ran extra profiles nobody agreed to. The plan message exists for this: ask once.
- **Percentiles from too few runs.** A p99 from 100 runs, a p95 from 50. The script refuses an interval that
  can't exist. Get the runs, or report fewer percentiles.
- **Warm runs called "cold start".** Warmups make every run warm. Cold needs `--label cold`, with `--prep`
  resetting what a first run pays for.
- **Hand-computed or interpolated percentiles.** Report the script's numbers.
- **Ignoring the machine.** Noise moves the tail more than the median. The probe checks it before every timing
  capture.
- **Load from a client that waits for each reply.** It hides slow periods. Use `--rate`.
- **Reading CLIENT_LIMITED as a slow server.** The client sent late, so its delay is in the numbers. Lower
  `--rate`, or use a dedicated load tool, and capture again.

## Setting up a project

When the person asks to set up profiling for a project:

1. Run `bin/profile setup new <name> --repo owner/name`. This makes `~/.profiling/custom-to-<name>/` (or under
   `PROFILING_HOME`).
2. Fill in `config.toml` with the person: the build users get, the floor on runs, the noise limit, and the
   project's own benchmarks. Fill in `notes.md` with what users run, realistic workloads, and the traps.
3. Run `bin/profile setup check <name>` until it passes.

Never edit this skill's own files for one project.
