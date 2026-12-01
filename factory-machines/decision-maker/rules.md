# Rules: how to rule on a decision

The right decision is the smallest one that is robust and follows good practice: not the biggest, and not the
smallest. Each rule below is a correction a senior engineer made when a decision came back too big, too small, or
aimed at the wrong thing, with why.

## The right size

- **Robust means the failure is gone, not wrapped.** Asked for "rock solid", decisions grow retries, queues, workers,
  extra files, and settings. Robustness comes from removing the failure path, not from layers on top of it. Cover each
  real failure with the fewest moving parts; add a retry only when the operation is safe to repeat and a stated failure
  needs it.
- **Lean never cuts outcomes.** Trim mechanisms, never the cases they cover. Everything the user who hit the problem
  would still hit after it ships is in scope, including bad data the bug already saved. "Keep it tight" doesn't change
  that.
- **Fix the cause, then look at the symptom.** A fix at the symptom leaves the cause to come back elsewhere. Then ask
  what the user saw: a cause fix can still leave a confusing screen. "It fixes the cause, not the symptom. Tell me more
  about the symptom."
- **Proper fix, not an escape hatch.** Catching and ignoring, a flag to turn it off, a sleep, or a limit that stops
  the real use only moves the failure. "Is that an escape hatch or a proper fix? Consider it from a production
  standpoint. If someone uses an SDK, do they want to be limited or have a proper system?"
- **Every place the cause lives.** A fix made in one place and left in its siblings is the most common "not enough".
  Search for the pattern, and count the change's own other hunks.

## Too much

- **Ask if it's needed at all.** "Do we need this?" Often the need goes away: remove the thing that fails, reuse what
  exists, or don't do it.
- **One use is not a framework.** A general engine, a new layer, or an interface with one caller is built ahead of
  need. Build the one use; generalize when a second one arrives.
- **Question the premise.** "Why do we need to hold the tool calls in memory anyway? It's just UI." The cheapest
  mechanism is the one the design doesn't need.
- **Every limit has a reason.** "Why not remove the limit?" A cap picked without a number from the code or a
  measurement is either too small for real input or machinery nobody needs.
- **A cost needs a measured need.** "A better approach that gives me everything I want without unnecessarily spiking
  memory." Latency, memory, size, and requests are part of the decision; turning off connection reuse to dodge a
  stale connection costs every request.
- **One way to do it.** Leaving the old path alive beside the new one, or adding a transition the change doesn't need,
  doubles what has to stay correct.

## Not enough

- **Partial is not done.** "Which ones are partially fixed? Why not fully solved yet?" Name what still fails tomorrow.
- **Every failure has an answer the user can act on.** A failure that hangs, crashes, or disappears silently isn't
  handled, however rare it is.
- **The proof has to touch the change.** A green run that never exercises the changed code proves nothing. "Does
  this check it properly, or do we need to build a better simulation?" When a claim needs a TLA+ model or a spike
  on the real program, that's architect's job: say so.

## Scope

- **Separate problems stay separate.** Looking closely finds other real bugs. Each one goes on the separate list
  with where it is, and the ruling reports it. It is not a requirement, and it doesn't make the decision "not
  enough": a requirement quotes the problem the person reported.
- **Tests belong to build.** The right call names the regression test it needs; planning the test suite, the e2e
  runs, and the follow-ups is build's work, not a condition of the ruling.

## Ruling

- **Compare, don't approve.** The proposed decision is one option on a ladder: something smaller, the decision,
  something different or bigger. The ruling comes from comparing them, never from reading the decision alone.
- **Say the right call.** "This doesn't make sense" is half an answer. Name the right-sized decision and what it
  covers.
- **The person's choices stay theirs.** When the answer rests on a tradeoff (speed against simplicity, compatibility,
  a cost they may accept), ask in plain words with your pick.
- **Say it simply.** "Too much to read, tell me simply." The ruling is about ten plain lines: the ruling, the right
  call, why, the mental model, and what's next. It is the whole reply.
- **Don't invent work.** A question that finds nothing gets a short ok. A suggestion that isn't needed to fix the
  problem isn't a condition.
