# Rules for a product post

These come from a maintainer's corrections over many releases. Each rule says what to do and why. A
project's own `rules.md` adds to these, and its examples show them applied. Rules marked *checked* are
enforced by `post check`. The rest are yours to hold to, and the maintainer will cut a line that breaks them.

## Who reads it

- **Write for someone who has never used the product.** The post reaches many people who don't know it. Say
  only what they would notice or gain: faster, smaller, a new thing they can do.
- **No internals.** Leave out how it works: subprocesses, hosts, protocols, flags, settings, or file formats.
  That belongs in the changelog. *Checked in release bullets: code formatting, `--flags`, `ENV_VARS`, and
  `function()` calls.*
- **Every line must make sense on its own.** If a reader would ask "what does this mean?", rewrite the line or
  cut it. Don't write a bullet that is too specific, such as a request limit someone hit.

## Numbers

- **Use the measured number, not an adjective.** "Search up to 12× faster", not "much faster search". Give a
  size change as a percentage, not as raw bytes. *Checked: a bullet that says faster, smaller, fewer, less,
  larger or cheaper carries its number. A tagline that claims a gain needs a bullet with a % or ×. A release
  post whose source measures gains quotes at least one.*
- **Use only numbers from the source**, with their unit. *Checked.*
- **Keep the qualifier that makes a number true**, such as "up to", "about" or "in caching benchmarks". *Checked
  for "up to", "about" and similar words.* Never round a number up or widen what it covers. If the source measured one interface, don't claim the whole
  program.
- **Don't let a number imply the wrong thing.** "Requests finish 2× faster" can sound like a faster server
  when the client got faster. Name what got faster.
- **Leave out a raw change with no total**, such as "84 KB smaller". It reads as noise.
- **Fold related numbers into one line.** For example, one "up to 40× faster" line can cover three
  speed-ups. Don't list each one the way the changelog does.
- **No measured gain means no claim.** If the source has no number for "faster" or "smaller", don't say it,
  even when asked. Say in one line that the source has no number to quote.

## What to highlight

- **Lead with what the person names.** When they give spotlight themes, the tagline and the first lines follow
  them.
- **Otherwise lead with the release's biggest user-facing change.** When a feature changed a lot, say it got
  better, such as "Upgraded sync: safer, faster & cheaper", rather than describing its mechanics.
- **Leave out:**
  - default-model or vendor changes;
  - setup conveniences, such as one-command setup;
  - usage or billing reports;
  - small polish, such as "prompts appear immediately";
  - anything the person says not to headline.
- **When a line is cut, add one worth posting, or leave the gap.** Never add filler.

## Words

- **Use short, plain phrases**: "&" for "and", "×" for multipliers, and a space before units such as "16 MiB".
- **Name the part that changed** when it matters, such as "...in the library", and use the product's own words
  for its parts.
- **Avoid vague words**: "granular", "seamless", "robust", "powerful", "revolutionary", and "Improved X" with no
  X.

## Other posts

- **Model launch:** the news is that the model dropped and can be used in the product today. **Confirm both
  before you write it.** Check that the model is listed in the product's own model list or picker, or in the
  provider's announcement. If you can't confirm it, don't write "just dropped" or "now available". Say what
  you checked, and offer the draft with the model's name left for the person to fill in. If the person says the
  launch is under embargo, write the draft for launch time. Write it as
  "<Model> just dropped." and then one line on using it, such as "It's now available in <product>." Never say
  "already", which suggests the product is the only one. Never say "running in <product>", which is vague.
  Keep it to one or two short lines, and let the attached clip show the rest.
- **Launch note in the person's own voice:**
  - one mention of how long it took;
  - what they cared about, with numbers;
  - who they worked with;
  - one way to give feedback.
  Proud but measured: no "I'm the lead".
- **Reply or quote:** short and warm, matched to the original post's tone. A few words beats a paragraph.
- **No hashtags.** No emoji in release posts. Elsewhere, at most one, and only when it carries the tone.
