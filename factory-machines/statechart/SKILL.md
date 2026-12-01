---
name: statechart
description: "Turn a checked TLA+ model into a Mermaid state diagram that a person can read, with the path to each state that breaks a rule. Use after a TLC run, or to show a bug as a path through states."
---

# Statechart

1. Check the model with TLC and keep its state graph: add `-dump dot,actionlabels <file>` to the TLC command. The fx drivers read these graphs with `tests/tla/drivers/graph.mjs`.
2. Name each state by what the person would notice, such as "Waiting for approval" or "Saving, old file still in place". Give one name to states that behave the same. Keep variable names out.
3. Name each arrow by the event, as the person would say it, such as "you press Esc" or "the server stops answering". Events that lead to the same place share one arrow.
4. Write it as a Mermaid `stateDiagram-v2`. Keep it to about 20 arrows; merge more states when it grows past that.
5. Mark every state where a rule breaks, name the rule, and show the shortest path from the start to it.
6. List the events the chart leaves out.
7. Save it next to the model as `tests/tla/<area>/chart.mmd`, so the chart changes when the model does.
8. The model comes from architect's TLA+ step; show the chart with its design.
