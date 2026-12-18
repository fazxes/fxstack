---
name: vercel-writing
description: Use when you write or review anything technical for fx or Vercel - docs pages, blog posts, research notes, changelogs, release notes, README text, or X posts. It loads Vercel's house writing rules and their lint, and the lessons from fx posts.
---

# Vercel writing

fx is a Vercel product, so its writing follows Vercel's house rules. This skill points to the current rules instead of copying them, so they never go stale.

1. Pick the guide for the job.
   - A docs page for fx: read `technical-writer` in full (it ships in the fx repo, `.fx/skills/technical-writer/`). Then do step 2 as well.
   - Any other technical text (blog post, research note, changelog, release notes, README, post): go to step 2.

2. Get Vercel's house rules, the `vercel-technical-writing` skill. It lives in a private Vercel repo; copy its folder to `$d/$s`, with `s=.agents/skills/vercel-technical-writing`.

   Read its `SKILL.md`, then `style/voice.md`, `style/claims.md`, and `style/ai_patterns.md` in full. For a docs page, also read `style/docs.md` and the page type's `types/<type>/rules.md`. If `gh` cannot read the repo, say so in your report and go on with `technical-writer` alone.

3. For a chart or an interactive figure in a post or note, also read `.agents/skills/blog-interactive-component/SKILL.md` from the same repo.

4. Write. Then run the lint on each file you wrote: `sh "$d/$s/scripts/lint" path/to/file`. Fix every error. Two findings may stay when they fit: "we" for things the team did (research notes and posts), and an absolute `https://vercel.com/docs/...` link on a page that is not on vercel.com.

5. Run the final audit at the end of `style/ai_patterns.md` over the whole text. Then reread it once as the reader would.

## Lessons from fx posts

These come from corrections on fx posts and the first fx.sh research note. Vercel's rules win when they disagree.

- Every number traces to evidence: a benchmark file, a PR, or the repo. When a piece has many numbers, a small script checks each one against the evidence.
- A benchmark or research note reads like a paper, not marketing. Say what we measured and how. Show where fx loses as plainly as where it wins. Give the number of runs, the range, and the limits. No call to action.
- When fx is the subject, compare the harness and keep the model the same. Do not make claims about model quality.
- Research text uses plain Simplified Technical English: short sentences, one idea in each, active voice, common words, no idioms, and no contractions. Posts may be casual.
- No AI-speak: no bold labels at the start of paragraphs, no stack of hedges, no polished closing line on each paragraph, no em dashes, and "X, not Y" at most once.
- In a post, say what we improved. Do not advertise an old weakness that we fixed.
- Write `fx` in lowercase, also at the start of a sentence.
- Research notes live at `fx.sh/notes`, in the site's own layout, with the author's name and Vercel in the byline.
