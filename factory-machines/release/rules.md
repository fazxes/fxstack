# Rules for a changelog

These come from a maintainer's corrections over many releases. Each rule says what to do and why. A project's
own `rules.md` adds to these, and its examples show them applied. Rules marked *checked* are enforced by
`release changelog check`. The rest are yours to hold to, and the maintainer will send back an entry that breaks
them.

## Who reads it

- **A developer who uses the product, reading what changed for them.** Write as one person to another. If a
  reader would ask "what does this mean for me?", rewrite the line.
- **Say what the reader gets, not the bug or the mechanism.** "Long transcripts scroll 3× faster", not "batched
  render writes". Sell a big change as what got better, such as "better Markdown rendering", rather than how it
  works.
- **Account for every merged PR.** Mark each one in or out in `coverage.json`, with the reason it's out:
  internal-only, tests, CI, refactors, or polish too small to notice. *Checked: every PR is covered, and an "out"
  has a reason of at least 12 characters.*

## The summary

- **One bold paragraph of 2 to 4 short sentences**, read like a spec line: the release's headline gains, with
  their numbers, against the previous release. *Checked: one bold paragraph within the setup's limit, carrying a
  measured % or × when the bullets have one.*
- **The theme the person names leads.** When they say "speed first" or "caching and size", the summary opens
  with it, and so does the first section.

## Sections

- **Only the setup's sections, each used once, none empty.** *Checked.*
- **The release's focus comes first.**
- **Sort honestly.** New Features is for things that didn't exist before. An existing thing that got better is
  an Improvement, and a fix is a Bug Fix. "Why is everything Improvements now?" and "How is this new?" are the
  corrections this rule comes from.

## Bullets

- **One plain sentence, ending with a period**, with no bold name in front. *Checked.*
- **One change per bullet.** Fold related numbers into one line rather than listing each.
- **Within the setup's length limit.** *Checked.*

## Numbers

- **Use the measured number, not an adjective**: × or % faster, smaller, or less memory. *Checked: every number
  comes from a merged PR's description or a `release measure` output, with its unit.*
- **Keep the qualifier that makes it true**, such as "up to" or "about". *Checked.* Never round up or widen
  what a number covers.
- **Compare with the previous release.** Never with a competitor, and never with an old version number.
- **Measure what you can, and never estimate.** Binary or package size before and after, or a benchmark a PR
  reports. When the final figure isn't in yet, use the measured one and update it before the cut.

## Public copy

- **No PR or issue numbers, commit hashes, @mentions, contributor names, or credit to AI or a tool.** *Checked.*
- **Spell the product the project's way.** *Checked when the setup names the product.*
- **None of the setup's banned phrases.** *Checked.*
