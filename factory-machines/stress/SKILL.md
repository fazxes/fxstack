---
name: stress
description: "Put fx under real pressure and measure it: large inputs, long sessions, many MCP servers, and a slow or failing network. Use when a change touches a hot path, large data, or the network, or to compare two designs by their numbers."
---

# Stress

1. Write the budget before you run, for example "p99 under 16 ms for each key" or "memory under 200 MB after 1,000 turns". Take it from a documented budget, the person, or the base on the same machine, in that order. Label any other limit provisional.
2. Run the real binary, as drive-fx says. Measure the base and the change with the same command. Check the harness first: exact counts and bytes, head, middle, and tail markers found at the end, and a load generator that is not the bottleneck. To compare two designs, as evidence-ab does, build each from the same commit with one idea, and freeze the inputs, machine, budgets, and gates before you run.
3. Push one axis at a time, at 1x, 10x, 100x, and 1000x:
   - size: a large paste, a large file, a large tool output;
   - length: a long session with many turns;
   - count: many MCP servers (`tests/e2e/fixtures/mcp-many.ts`), many sessions, many tools;
   - network: a fake gateway that is slow, cuts the stream, returns 429 or 5xx, or never answers;
   - machine: two fx processes at once, a full disk, a kill midway.

   Use mixed, realistic data, not one row repeated, and go past the size where results seem to settle.
4. Measure p50 and p99 latency, peak memory, CPU, and whether the result is still right. Take the median of several runs. Warm up first; p95 needs 30 or more samples and p99 needs 100, and with fewer, say so. Record memory before, at peak, and after the load settles, with its slope; a flat peak does not prove there is no leak.
5. Use what fx already has: `benchmarks/startup.sh`, `benchmarks/first_frame.py`, `benchmarks/long_turn_memory.py`, and `FX_TUI_PERFORMANCE=1` for `tests/e2e/tui-performance.test.ts`.
6. A safety, liveness, or correctness failure loses, whatever the numbers say, and missing evidence decides nothing. Check the real effect, not a returned status.
7. Explain each number: say what limits it, and rule out a cold cache, another process, or the fake server.
8. Report one table: the axis, the size, the base, the change, the budget, and pass or fail.
