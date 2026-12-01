# Good practices


Good practice for every repo and language. Question 8.2 measures the changed code against this
list. Existing code in the repo is not proof that a pattern is right.

## How it is checked

- **The script flags candidates** in the diff where it can (marked "script flags" below), for
  example a new number written straight into the code. The agent must give each flag a verdict:
  `fix`, or `fine` with a reason and a cite.
- **The agent checks the rest** for every changed file, citing file:line for each practice it
  finds broken.
- **Numbers are defaults.** A custom setup can add stricter rules of its own as sub-topics, or turn
  9b off with a reason.
- **Language packs** say what each idea looks like in a language: what "exported" means
  (`pub` in Zig and Rust, `export` in JavaScript, a capital letter in Go, no leading `_` in
  Python), how to spot a debug print, and so on.

Not repeated here, because the questions already check them: reuse (4.2), one-user abstractions
(4.3), one source of truth (4.4), dead code (4.6), leaks and hangs (6.4), limits on growth (6.5),
permissions (7.3), state owners (8.3), logging (9.4).

## The practices

### A. Structure and boundaries

**GP-1. Modules talk only through their exported API.**
No importing another module's internal files, no reaching into its private fields, no shared
global state between modules. Script flags: imports that bypass a module's public entry point.

**GP-2. Export only what other modules use.**
Everything else stays private. A new public name with no user outside its file is a flag.
Script flags: new public names with no use outside their file.

**GP-3. Dependencies point one way.**
No import cycles. Low-level code never imports high-level code (the UI, the command line, the
app). Script flags: new imports that create a cycle.

**GP-4. One job per function and per file.**
A function does one thing, and its name says what. Script flags: functions over 60 lines and
files over 800 lines that the change creates or grows.

**GP-26. No special cases.**
Code handles the general case. A branch for one particular vendor, file, user, model, or value is
a flag: handle it generally, or say why it must be special.

**GP-5. Side effects at the edges.**
Core logic takes inputs and returns results. Reading files, the network, the clock, randomness,
and global state happen at the edges, or are passed in, so the core can be tested without them.

### B. Values

**GP-6. No hardcoded values.**
Limits, timeouts, sizes, URLs, paths, names of outside services, and user-facing text each live in
one named constant or setting. Script flags: new number literals other than 0, 1 and -1, and new
strings that look like URLs, paths, or durations, outside tests.

**GP-7. Types say what is allowed.**
A fixed set of options is an enum, not a string or a set of loose flags. Values that must come
together live in one type. Units are in the name or the type (`timeout_ms`, not `timeout`).

**GP-8. Parse outside data once, at the edge.**
Turn outside data into a typed value where it comes in. Code further in works with that value,
not with raw strings, maps, or JSON.

**GP-9. Prefer values that do not change.**
Change only state you own. No global variables that anything can change.

### C. Errors

**GP-10. Fail loudly, never fake success.**
Never return an empty string, 0, null, or an empty list to hide a failure. Return or raise the
error with its kind.

**GP-11. Handle each error once, where something can be done about it.**
No catch, log, and throw again at every level. No catch-all that turns every error into one kind.

**GP-12. No guards for things that cannot happen.**
A check for an impossible state hides the bug that caused it. Use an assertion that fails, or
remove the check.

### D. Readability

**GP-13. Names say what a thing is or does.**
Use the words of the problem. No generic names for new things (data, info, manager, helper, util,
handle, process, do), and no abbreviations a newcomer would not know. Script flags: new names
that contain one of those generic words.

**GP-14. Flat code.**
At most 3 levels of nesting. Return early instead of nesting if and else. Script flags: new code
nested deeper than 3 levels.

**GP-15. One way to do one thing.**
Within the change, the same job is done the same way, matching the language's standard library
style rather than inventing a new one.

**GP-16. No boolean switches.**
A function that takes a true/false argument to pick between two behaviors should be two
functions. No more than 3 arguments of the same type in a row. Script flags: new functions with
boolean parameters.

**GP-17. Few comments, and good ones: why, not what.**
Comment only where the code cannot say it: a reason, a limit, a link to the spec or issue. A
public function gets one short line saying what it is for. No comment that repeats the line below
it, no commented-out code, and no TODO without an issue link or an owner. Script flags:
commented-out code, bare TODOs, and more than 1 comment line for every 5 new lines of code.

**GP-18. No copy and paste.**
No two blocks of 5 or more lines that differ only in names or values. Script flags: repeated
blocks in the diff, and blocks that repeat code already in the repo.

### E. Work and dependencies

**GP-19. No repeated work inside loops.**
No query, file read, network call, or setup (compiling a pattern, building a table) inside a loop
when it could happen once before it.

**GP-20. Standard library first.**
Use the language's standard library before adding a dependency or writing your own version.

**GP-21. No leftover debugging.**
No debug prints, sleeps added to "fix" timing, disabled tests, or skipped checks. Script flags:
debug prints, new sleeps, and newly skipped tests.

### F. Tests

**GP-22. Test behavior through the public interface.**
Tests use what users or callers use, not private internals. Fake only the outside world (network,
clock, disk, other services), never the code being tested. Prefer end-to-end and integration
tests, as 5.1 asks.

**GP-23. One case per test, named for it.**
A test's name says the case and the expected result. Each test has one reason to fail.

### G. Words

**GP-24. Text for people is short, plain, and true.**
Docs, errors, UI copy, help, and the changelog: no AI-style filler, no walls of text, and every
claim can be backed up.

**GP-25. One name per concept.**
One thing has one name, used everywhere, and things that are the same share one code path. Do not
invent a new term for something that already has a name.

**Count:** 26 practices. 11 have script flags.
