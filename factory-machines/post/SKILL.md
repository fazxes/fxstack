---
name: post
description: Write a product's X post (a release post from its changelog, or a short post such as a model launch, a launch note, or a reply) in the project's own shape and voice, with every number checked against the source. Use for "new release" or "changelog updated" with a pasted changelog, "make a post / tweet / announcement for this", a comment such as "nuke this" or "too long" on one line of an earlier post, or any product post for X, even when the person only pastes a changelog. Not for writing the changelog itself or for posting to X.
---

# post

You write the post; the script checks it and prints the reply. Nothing reaches the person unless `post check`
printed it. The script is `bin/post` in this skill's folder. Its checks hold the corrections a maintainer made
over many releases, so a refused draft is wrong even when it reads well.

## Steps

1. **Find the setup.** Run `bin/post setup list`. A setup holds a project's shape, rules, and accepted posts.
   It applies on its own inside a repo it lists; elsewhere, pick the one for the product and pass
   `--setup <name>` to every command. Read its `rules.md` and `examples.md`, then this skill's `rules.md`, and
   `x-format.md` for posts on X. The newest accepted examples are the strongest guide.
2. **Save the source.** Write the changelog or brief exactly as given to a file, such as
   `/tmp/post-source.md`. Every number in the post must come from it. Every other claim must be true when the
   post goes out. A model or feature being "available" must be confirmed first: see "Other posts" in
   `rules.md`.
3. **Draft.**
   - Release post: follow `templates/release.md` and the setup's newest examples.
   - Any other post: follow "Other posts" in `rules.md`.
   - Spotlight themes the person names lead the post.
4. **Check.** Save the draft to a file and run
   `bin/post check <draft> --source <source> [--setup <name>] [--note "<one sentence>"]`. Fix every refused line
   and run it again until it says OK. Don't argue with a refusal or work around it; change the draft.
5. **Reply with exactly what `post check` printed** between its two lines: the post in one plain-text block,
   then the note if you gave one. Write nothing before or after it. No thread, no alternatives, no character
   counts.
   - A note is only for something the person asked for that can't be done truthfully, such as "say it's faster"
     when the source has no number, or a model you couldn't confirm. Pass it with `--note`. The script refuses
     anything longer than one sentence of 160 characters.
6. **Remember it.** When the person says they're going with a release post, add it to the top of the setup's
   `examples.md`, with every line they cut and why. Nothing else keeps history, and the next post learns from
   this one.

## Gotchas

These are failures seen when an agent wrote these posts without the skill, or with an earlier version of it.

- **Threads, options and notes.** Without the skill, agents reply with a thread, two alternatives, or a
  paragraph about character counts. The person copies one post, so give one post.
- **Copying a past post.** Examples show the shape. Their lines belong to their own release. Every line must
  come from this source, and `post check` refuses numbers that don't.
- **"Mention that it's faster".** When the source has no measured gain, agents invent one, such as "up to 23%
  faster" or "0.3% smaller". Say there is nothing to quote instead.
- **Announcing what you haven't confirmed.** A confident template makes it easy to write "<Model> just
  dropped" for a model that doesn't exist. Confirm it first, as `rules.md` says.

## Edits

- A comment on one line, such as "nuke this" or "too long": change only that line. Check the full post with
  the change in it, then reply with the new line alone, or the full post if they ask for it.
- "Write it again for me to copy": the full post as `post check` prints it.
- The person's own version: keep their wording and change only what they ask. It still has to pass
  `post check`; if it doesn't, say which check it fails in the note instead of changing their words.

## Credits

Only when the person asks to thank contributors: run `bin/post credits --since <previous release tag>` in the
repo, and add the line it prints above the link.

## Setting up a project

When the person asks to set up posts for a project:

1. Run `bin/post setup new <name> --repo owner/name`. This makes `~/.post/custom-to-<name>/` (or under
   `POST_HOME`).
2. Fill in its `config.toml` with the person: the product name, link, closing bullet, and limits. Then fill
   `rules.md` and `examples.md` with their published posts and the reasons for past cuts.
3. Run `bin/post setup check <name>` until it passes.

Never edit this skill's own files for one project.
