---
name: fuzz
description: "Add or run a fuzz test for code that reads bytes from outside fx: files, JSON, terminal sequences, and protocol messages. Use when a change adds or changes a parser or decoder, or to hunt a crash on bad input."
---

# Fuzz

1. Fuzz every decoder of outside bytes (`RULES.md` R3.2).
2. Write a `test` block that calls `std.testing.fuzz`, in the file it covers. Read the input through its `std.testing.Smith`.
3. Check a property, not only "no crash": the input parses or is refused with an error, and what parses writes back the same.
4. Seed it with real examples: inline seeds through `@import("fuzz_seed").slices(...)`, and saved files in `tests/fuzz/corpus/<target>/`.
5. Register it: an entry in `tests/fuzz/targets.json` with the exact test name, and, outside the session manager, an import in `src/fuzz_targets.zig`.
6. Replay the saved inputs with `zig build fuzz -Dfuzz-target=<name>`. Search for new ones by adding `--fuzz=200K`.
7. Read the output. A replay exits 1 on a failure. A search with `--fuzz` prints `error: test '...'` but still exits 0.
8. Save each input that broke the code into the corpus, fix the code, and keep the input as a regression.
9. `zig build test` runs every target once on its seeds and its corpus. The nightly Fuzz workflow searches each target for longer.

Before you ship, act on each fuzz finding from ship's `bin/check`:

10. `fuzz-reached`: run each target for 60 seconds, one at a time, from the repo root: `python3 -m scripts.fuzz_nightly run --target <name> --out /tmp/fx-fuzz/<name> --budget-seconds 60`. Exit 0 with `"status": "ok"` in `result.json` is clean; exit 1 names `failure`, `hang`, `build-error`, or `missing-test`, and `fuzz.log` says why. With more than 5 targets, run the direct ones, leave the rest to the nightly run, and say so.
11. `fuzz-setup`: run `python3 -m unittest scripts.tests.test_fuzz_nightly` and `zig build fuzz`, which replays every target once, and confirm the pull request's Fuzz workflow passes.
12. `concurrency-added` or `tsan-setup`: run `gh workflow run tsan.yml --ref <branch>`, download its `tsan-log` artifact, and count `WARNING: ThreadSanitizer`. Compare with `main`'s latest nightly run: a race whose stack names a changed file is yours; one that `main` also has is not.
13. `fuzz-unregistered`: register it as step 5 says.

For untrusted input that is not a decoder, use threat.
