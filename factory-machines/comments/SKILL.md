---
name: comments
description: "Keep code clean and almost free of comments: let names, types, and small functions say what the code does, and comment only what the code cannot show. Use when you write or review code, or to clean up comments."
---

# Comments

Clean code needs few comments (`RULES.md` R6.4). The default is none: make the code say it.

1. Before you write a comment, try to make it unneeded: a better name, a named constant, a smaller function, or a type that makes the bad case impossible.
2. Write a comment only where the code cannot show it:
   - why the code keeps a rule the reader cannot see, such as an order that prevents a race;
   - who owns the memory that a function returns, as `AGENTS.md` asks;
   - why a `catch {}` or a skipped case is safe;
   - the test or TLA+ model that pins a behavior, by its repo path and property, such as `tests/tla/<area>/<Spec>.tla` `<Property>`.
3. One line is the norm. Say why, never what.
4. Keep history out: no "changed from", no ticket talk, no commented-out code, and no TODO without an issue. Git keeps the history.
5. Delete comments that repeat the code, explain a name, or narrate the steps.
6. When you change code, fix or delete the comments about it. A wrong comment is worse than none.
7. Use plain words, no emojis, and no `--` as a dash.
