# Rules for profiling

Each rule says what to do and why. Rules marked *checked* are enforced by `bin/profile`; the rest are yours to
hold to.

## What to measure

- **Measure what users run:** the optimized build, with the same flags on both sides of a comparison. A debug
  build's profile points at the wrong costs.
- **Measure the exact path.** Warm the path being timed, not a neighbor. Time from the boundary the person feels:
  input to visible response, request to reply, or command to exit.
- **Measure a lower boundary too, when one exists.** For example, a function alone and the whole command. The
  gap between them is the harness, the terminal, or the system, and naming it is part of the answer.

## Runs and numbers

- **Enough runs for every percentile.** *Checked:* each timing item gets the runs its highest percentile needs
  for a 95% interval, and a percentile whose interval can't exist is not reported.
- **Keep every sample.** *Checked:* slow runs, timeouts, and failures stay in the data. Never delete an outlier
  without separate proof that something outside the program caused it.
- **Report intervals, not single numbers.** *Checked:* the report gives each percentile with its interval, and a
  comparison with an interval on the difference.
- **A comparison is a verdict, not two numbers.** *Checked:* base and head run interleaved, and the verdict is
  "no clear difference" unless the interval excludes zero.

## The machine and the harness

- **A quiet machine, or a labeled result.** *Checked:* the noise probe runs before every timing capture. On a
  noisy machine the script stops, and only the person can choose to continue, which marks the results BUSY.
- **Know the harness's cost.** *Checked:* timing needs `qualify` first, and a harness that costs as much as the
  target marks the result HARNESS_LIMITED. A plain command runs without a shell, and `--env` sets variables
  without a wrapper: on macOS `sh -c` plus `env` cost 8 ms a run, more than a fast CLI's whole startup.
- **An awake machine.** *Checked:* a capture whose wall clock moved more than its run clock (the run clock stops
  while the machine sleeps) is refused, and nothing is saved. A 175-second capture once spanned 22 minutes.
- **A load client that keeps its schedule.** *Checked:* every request keeps how late the client sent it, and a
  p95 lag above 1 ms and above a tenth of the server's median marks the result CLIENT_LIMITED. Long sleeps on
  macOS wake 8–10 ms late, which once made a 0.7 ms median read 9 ms.
- **Profilers get their own runs.** Sampling, tracing, and allocation profilers slow the target. Never take the
  timing numbers from a run with a profiler attached.
- **Under load, send at a fixed rate.** *Checked:* `load` takes `--rate` and times each request from when it
  should have been sent. A client that waits for each reply hides the slow periods (coordinated omission).

## Workloads

- **Real shape, not one repeated row.** Mix sizes, kinds, and edge cases the way real use does, and record the
  fixture's size, seed, and hash.
- **Climb a scale ladder until the symptom shows:** contract cases (empty, one, at the limit), then realistic,
  then heavy, then extreme, then a soak of hundreds of cycles. A size the person names is the minimum.
- **For growth, sample over time.** Two endpoints hide a sawtooth. Track memory, threads, open files, and child
  processes across many cycles and after the work quiets down. Flat peak memory is not proof there's no leak.

## Usual suspects

Check these first when a profile shows where the time goes. They are wrong far more often than anything exotic:

- **A debug build, or debug logging left on.**
- **Caches:** a cold cache that real use never sees, or a warm one that hides real first-run cost.
- **Per-item overhead:** a process, connection, or allocation for every item where one per batch would do.
- **Work that grows with the data:** a list scan inside a loop, re-sorting, or rebuilding an index on every
  request.
- **Synchronous I/O in a loop:** one read, write, or request at a time.
- **One lock that every thread or request queues on.**
- **Output volume:** printing, logging, or redrawing more than the person sees.
- **The harness itself:** the measuring loop, a profiler attached, or capture overhead.

## Going deeper

Climb down only when the level above can't explain the time:

1. wall time;
2. process resources;
3. the app's own traces;
4. CPU and heap profilers;
5. syscalls and waiting;
6. kernel and hardware counters.

*Checked:* a level that needs sudo, an install, or a system change on this OS waits for the person's OK.

- A hot stack in a write, poll, or lock is waiting, not computing. More CPU parallelism won't remove it.
- Evidence from one OS covers only that OS. Say so.

## The report

- **Every planned item is captured or marked.** *Checked:* NOT_RUN, PARTIAL, HARNESS_LIMITED, or BLOCKED, each
  with its reason. A fallback tool is never described as equivalent to the one planned.
- **Numbers exactly as the script wrote them,** with their intervals and flags.
