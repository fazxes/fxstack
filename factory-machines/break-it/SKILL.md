---
name: break-it
description: "Run the whole flow end to end, then try to break it, not only the happy path. Use before you call a change done, after a fix, or when the person asks to test it from all sides."
---

# Break it

1. Run the full flow end to end first, from every entry that reaches it: the CLI, the TUI, ACP, and libfx. Use drive-fx.
2. Then attack each step of the flow:
   - the wrong order, a repeat, or a skipped step;
   - cancel, Esc, and ctrl+c at every step;
   - a kill midway, then a resume;
   - empty, huge, and broken input, unicode, and escape sequences;
   - a slow, cut, or failing network, and a peer that never answers;
   - two at once: two sessions, two terminals, or typing while it works;
   - a resize, a narrow terminal, and no terminal at all.
3. Before each attack, write what should happen. Then run it and write what did happen. An attack counts only when its evidence shows it reached the code, such as a trace line or a request log; one that never fired looks like a pass.
4. After each attack, check what is left: the saved session, the files, the processes, and the terminal.
5. Attack the tests too: break each decision your change makes, one at a time, and run its tests. A test that still passes is a gap; add one as test says. Undo each break.
6. Fix a break when your change caused it or the issue names it, with a test as test says. Report every other break with its repro, and do not fix it in this change (`RULES.md` R8.2).
7. Stop when every step and every decision has been attacked, and every break has a test or a report.
8. Report one table: the step, the attack, what should happen, what happened, and pass or fail.

For a full hostile review of a committed pull request, use pr-gauntlet; to attack with a real model, dogfood-loop.
