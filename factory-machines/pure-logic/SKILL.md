---
name: pure-logic
description: "Keep the logic pure: results depend only on arguments, and I/O, time, randomness, and shared state stay in a thin outer layer. Use when code mixes logic with I/O, hides a failure or a state change, or needs files, sockets, or globals to test."
---

# Pure logic

This is how to keep how-to-code's "data in, data out" and module's pure core; retry and recovery decisions must be pure (`RULES.md` R1.5). In a fix, change only the code you touch.

1. **Run the swap test** on each function you touch: would replacing a call with its result change the program? Then it has a hidden effect, such as I/O, the clock, randomness, a global, or a changed argument. Find it.
2. **Split a mixed function:** a pure part that takes data and returns a result or a plan, and a short driver that reads, calls it, and writes. Repeat until only the outer driver touches I/O.
3. **Show each effect in the signature:**
   - Failure: return an error union or an optional, never a sentinel such as `-1` or `""`.
   - The clock, a seed, a reader, or the environment: take it as an argument.
   - State: take the current state and return the new one.
4. **Describe, then run:** build the plan as a value, such as a tagged union, and carry it out in one `switch`, not in constructors or callbacks.
5. **Keep mutation local:** changing a `var` or a list inside the function is fine when nothing outside sees it. Never change the caller's argument or a global; return a new value. When speed needs an in-place change, say so in the name or doc comment.
6. **State the laws** of a small API before you build it, such as `merge(merge(a, b), c) == merge(a, merge(b, c))`, and check each one in a test with many random inputs. If you cannot state its laws, the API is not ready.
7. **Test the pure part with plain data.** A branch that only files, sockets, or globals can reach is logic that sits in the driver; move it out.

Take the smallest change that removes the effect, often one more return value or argument. Do not rewrite working code into a new style.
