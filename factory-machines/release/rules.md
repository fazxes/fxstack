# Rules for a changelog

These come from a maintainer's corrections over many releases. Each rule says what to do and why. A project's
own `rules.md` adds to these, and its examples show them applied. Rules marked *checked* are enforced by
`release changelog check`. The rest are yours to hold to, and the maintainer will send back an entry that breaks
them.

## Who reads it

- **A developer who uses the product, reading what changed for them.** Write as one person to another. If a
  reader would ask "what does this mean for me?", rewrite the line.
- **Write in the present tense.** Say what the product does now. Avoid sales pitches and accounts of how
  a test ran. For a fix, name what works again. For a diagnostic, say what failed and what the reader
  can do about it. Include a command or shortcut when it helps them use the change.
- **Check what ships.** Merged PRs and working development builds don't prove a feature is available.
  Check the target release's build flags and settings. Leave out features excluded from that build and
  fixes that only affect them.
- **Account for every merged PR.** Mark each one in or out in `coverage.json`. Give a reason for each
  omission, such as a disabled feature, tests, CI, refactors, or polish too small to notice.
  *Checked: every PR is covered, and an "out" has a reason of at least 12 characters.*

## The summary

- **One bold paragraph of 2 to 4 short sentences.** Give each headline gain its own sentence. *Checked: one
  bold paragraph within the setup's limit, carrying a measured % or × when the bullets have one.*
- **The theme the person names leads** the summary and the first section. Otherwise, start with the most
  useful measured gain when you have one. Put the result before the test conditions. Keep the platform
  and workload close to the number, in parentheses when short.

## Sections

- **Only the setup's sections, each used once, none empty.** *Checked.*
- **The release's focus comes first.**
- **Group changes by what readers can do.** Use New Features for a new capability, Improvements for a
  change to an existing feature, and Bug Fixes for something that now works as intended.

## Bullets

- **One plain sentence, ending with a period**, with no bold name in front. *Checked.*
- **One change per bullet.** Fold related numbers into one line rather than listing each.
- **Within the setup's length limit.** *Checked.*

## Numbers

- **Lead with the gain.** Use × for speedups and % for savings. Record derived figures with `release measure`
  using the measured values as inputs. *Checked: every number comes from a merged PR's description or a
  `release measure` output, with its unit.*
- **Name what you timed.** Lower peak typing delay doesn't imply a lower average. Timing how long it takes
  to display text after it arrives tells you nothing about server response time. Distinguish the first
  open from later opens. Leave run counts and test procedure in the evidence.
- **Keep the qualifier that makes it true**, such as "up to" or "about". *Checked.* Never round up or widen
  what a number covers.
- **Compare with the previous release.** Never with a competitor, and never with an old version number.
- **Measure what you can, and never estimate.** Binary or package size before and after, or a benchmark a PR
  reports. When the final figure isn't in yet, use the measured one and update it before the cut.

### Before and after

These examples show wording only. Never reuse their numbers as evidence. Without a measurement, replace
"faster" or "smoother" with the specific change a reader can observe.

- "In a test with 10,000 saved chats on Linux, the list reopened in a third of the time" →
  "The chat list reopens 3× faster on Linux (10,000 saved chats)."
- "Replies stream more smoothly" → "Text appears as it arrives, without waiting for a complete word."
- "Added a startup check for server commands" → "At startup, the app names servers it can't start
  because their launch command is missing."

## Public copy

- **No PR or issue numbers, commit hashes, @mentions, contributor names, or credit to AI or a tool.** *Checked.*
- **Spell the product the project's way.** *Checked when the setup names the product.*
- **None of the setup's banned phrases.** *Checked.*

## Before sharing

Read each changed line on its own. Can a developer tell what improves, when, and for whom? After feedback,
look for the same issue elsewhere in the draft, but stay within the requested edit scope. Compare each
claim with its source: `release changelog check` can match a number without knowing whether it describes
the right operation, baseline, or platform.
