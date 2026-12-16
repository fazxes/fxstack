---
name: technical-spec
description: "Turn an agreed README spec into a short technical spec that a model can build from: the contract, the rules, the edge cases, the limits, and the done test, not the steps. Use after readme-spec, before architect or build."
---

# Technical spec

Read the README spec first. If there is none, write one with readme-spec, and get the person's OK.

The technical spec says what must be true and how we know it is done. It does not say how to write the code. The model that builds it picks the how.

## Steps

Write these sections in order. Leave out an empty one.

1. **Problem:** who has it, and what happens now.
2. **Size:** the limit. For example: "One module, about 200 lines, no new dependency."
3. **Behavior:** input and output pairs. Take them from the README spec.
4. **Interface:** signatures, types, flags, and file formats. No internals.
5. **Rules:** what must always be true. One line each.
6. **Edge cases:** each case and what happens: empty, too big, bad input, two at once, cancel, a failure midway.
7. **Not in scope:** what we do not build.
8. **Constraints:** files to copy (`path`), what to use, and what not to touch.
9. **Done when:** exact commands and tests that must pass.
10. **Open questions:** the builder must ask about these, not guess.

Save it beside the README spec, as `specs/<name>/technical.md`.

## Rules

- Write the how only when it is already decided. Put "Decided:" before it.
- Each line must be testable. If you cannot test a line, delete it.
- Show an example, not a paragraph.
- Point to a real file. Do not describe a pattern.
- One or two pages. If it is longer, split it into more specs.
- No phases, plans for later, or "nice to have".
- Use simple words, short sentences, and the active voice.

## Template

```markdown
# <name>: technical spec

README spec: <path>

## Problem
## Size
## Behavior
## Interface
## Rules
## Edge cases
| Case | What happens |
| --- | --- |
## Not in scope
## Constraints
## Done when
- [ ] `<command>` passes.
## Open questions
```

## Done

A person who never saw the chat can build from this file alone, and each "Done when" line is a command or test.
