---
name: readme-spec
description: "Write the README before the code: what the user does and what they get, shown with real examples. Use first for a new feature, tool, or project, before technical-spec."
---

# README spec

The README spec says what the user does and what they see. It says nothing about how the code works inside. The model to copy is the first commit of Next.js: `vercel/next.js@0457807`.

## When to use which

1. readme-spec first: what the user gets. The person must agree to it.
2. technical-spec next: what must be true, and how we know it is done.
3. Then build, or architect when there are two good designs.

For a small fix with no new user-facing behavior, skip both.

## Steps

1. Write one line: what it is, and for whom.
2. Write "How to use": the smallest example that works. Give the exact file, the exact command, and the result.
3. Write one short section for each feature: one sentence, then one example.
4. Show only what the user touches: commands, flags, files, functions, and options, with types and defaults.
5. Write what the user sees when it fails.
6. Mark each open choice `TODO:` and ask the person. Do not guess.
7. Save it where the repo keeps docs, or as `specs/<name>/readme.md`.

## Rules

- Write to the user: "Run `next`", not "The system shall".
- Show an example, not a paragraph.
- No internals: no modules, classes, or tables that the user never sees.
- Keep it short: one screen for each feature, about 200 lines in all.
- If a feature needs a long example, it is too big. Cut it or make it simpler.

## Template

```markdown
# <name>

<One line: what it is, and for whom.>

## How to use

<The smallest example that works: the file, the command, the result.>

You get:
- <thing>
- <thing>

### <Feature>

<One sentence.>

<Example.>

### Errors

<What the user sees when it fails.>
```

## Done

The person reads it and agrees. Then go to technical-spec.
