---
name: explainer
description: "Explain how something works in plain words and small ASCII diagrams: code, config, settings, data flow, architecture, pipelines, or any technical topic. Use when someone asks how something works, what a part does, how data moves, or what wins over what."
---

# Explainer

Give the person a picture they can keep, not a list of terms.

1. Find the scope. If the topic is too broad, ask one short question, or say which part you explain.
2. Check before you explain. For behavior in a repo, read the smallest set of files that proves it, found with map-first or map: where the data is written, where it is read, and what wins. Never state what you did not check, and call a simplification a simplification.
3. Start with the big picture in 2 to 4 plain sentences. Then name only the pieces the person needs: what each does, who reads it, and when it matters. Define a term in one short sentence the first time you use it.
4. Draw the flow top to bottom in plain ASCII, with a verb in each box:

   ```text
   [you run a command]
           |
           v
   [config loader reads files]
           |
           v
   [runtime uses the result]
   ```

   One diagram has one job: creation, reading at runtime, override order, or errors. Keep each to 7 boxes or fewer, and label each branch with its condition.
5. When one thing overrides another, show a stack with the highest first. Never hide the order in prose.
6. Name the traps: "Confusion: ... Better way to think: ..."
7. End with one sentence the person can remember.

Use only the steps the topic needs: one narrow question gets one flow. No glossary before the picture, no single giant diagram, no "it depends" without the branches, and no decorative Unicode.
