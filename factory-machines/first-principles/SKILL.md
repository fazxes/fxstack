---
name: first-principles
description: "Think, design, and build from first principles: forget how it works now and start from the ground up. Use when the person says 'first principles', '1st principles', or 'from scratch', or when a design only copies what exists."
---

# First principles

Forget what we have now. Start from what is true.

## Steps

1. Write the goal in one sentence: what the user needs, not what the code does.
2. List the facts that must be true: hard limits such as data size, time, cost, a platform limit, or a user need. For each one ask: "Is this true, or is it only how we do it now?"
3. Cross out each "we do it this way because we always did".
4. Design the simplest thing that meets the goal and the facts. Use no part of the current design.
5. Then look at what exists. Keep each part that matches the new design. Mark each part that does not.
6. Show the person both: the ground-up design, and the gap from today, with what each change costs.
7. Build only after the person picks. For a new feature, go on with readme-spec.

## Rules

- Ask "why" until you get to a fact, not a habit.
- "The current code does it" or "another product does it" is not a reason.
- Start simple. Add a part only when a fact needs it.
- Ground-up does not mean rewrite. The answer is often a small change.

## Output

- Goal
- Facts
- Assumptions dropped
- Ground-up design
- Gap from today
- Pick: what to keep, what to change, and why
