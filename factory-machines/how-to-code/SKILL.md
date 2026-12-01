---
name: how-to-code
description: "Write code so plain that a weak model or a new teammate understands it in one read: simple, straight logic, short functions, clear names, no spaghetti. Use every time you write or change code."
---

# How to code

Write code that a weak model can read once and get right. These steps are for the code you write. In a fix, do not rewrite working code to fit them; note it in the report.

1. Solve it the plain way first: the boring solution over the clever one.
2. One function does one thing. If you need "and" to say what it does, split it. Keep it short enough to read without scrolling.
3. Name things for what they are: `session_count`, not `n`; `loadSavedSession`, not `handle`. Use one name for one thing everywhere.
4. Keep the flow straight: top to bottom, return early on errors and edge cases, and nest as little as you can.
5. No hidden jumps: no global state, no action at a distance, and no callback where a plain call works.
6. Make states explicit: one enum or tagged union and one `switch`, not a set of booleans that must agree.
7. Data in, data out: keep the logic pure and side effects at the edges, as pure-logic says.
8. Define each rule, list, or limit once, and read it from there (`RULES.md` R1.8). Code that only looks alike may stay separate. Do not build a framework for one use.
9. Add no layer, option, or abstraction that today's need does not use. Reuse existing code only when its contract fits; otherwise add a focused helper (`RULES.md` R6.5).
10. Handle every error on purpose. Never drop one without a word.
11. Delete only what your change made unused, after you search every caller on your map. Leave other dead code, and list it in the report.
12. No magic numbers or strings: give each value one named constant, with its unit in the name. Keep a list of commands, tools, or providers in one table that the code reads.
13. Read it as a stranger: can someone who has never seen this file say what it does in one pass? If not, simplify the code before you add a comment.

For how files and modules fit together, use module. For comments, use comments.
