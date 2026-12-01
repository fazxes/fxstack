"""Checking one answer's proof. The answer is accepted only when this finds nothing wrong.

An answer is a JSON object:
  verdict   "fine" or "problem" ("not_applicable" only where the sub-topic allows it)
  reason    what is true and how you know, in plain words
  fix       for a problem: the smallest change that would make it fine
  quotes    exact words from the PR's title, description, or commit messages
  cites     file:line on the PR, or base:file:line on main
  runs      run ids (r3) from `review run` for this question
  reused    run ids started for a question already answered, or by the script's hard checks,
            that this answer also relies on; the report shows every reuse
  links     https:// links, where a question accepts them
  steps     the steps and expected result, where a question asks for them
  items     {item: verdict} for a list question
  partial   true to save some items of a list that must be covered whole, and come back for the rest
  none      true when a question allows "nothing to quote or list" and there is nothing
"""

from __future__ import annotations

import os
import re

from . import refs, text

FIELDS = {"verdict", "reason", "fix", "quotes", "cites", "runs", "reused", "links", "steps", "items", "none", "partial"}
HARD = "hard"  # the question id the script's own hard-check runs carry
SAME_TEXT_MAX = 5  # a template repeated over more items is not a read of each one
SEARCH = re.compile(r"^\s*(rg|grep|egrep|fgrep|ag|ack|git\s+grep|git\s+log\s+-S|find|fd)\b")
LINK = re.compile(r"^https?://\S+$")


def is_search(cmd: str) -> bool:
    return bool(SEARCH.match(cmd or ""))


def _norm(value: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[`*]", "", value or "")).strip().lower()


def passed(rec: dict) -> bool:
    return rec.get("exit") == 0 and not rec.get("timed_out")


class Context:
    """What the checks look at: the run records, the PR's text, the worktrees, and the script's lists."""

    def __init__(self, records, pr_text, head_wt, base_wt, lists, facts, commands, log_ok, answered=()):
        self.records = {r["id"]: r for r in records}
        self.answered = set(answered)  # questions already answered: their runs can be reused
        self.pr_text = _norm(pr_text)
        self.head_wt, self.base_wt = head_wt, base_wt
        self.lists, self.facts, self.commands = lists, facts, commands
        self.log_ok = log_ok


def _strings(ans: dict, key: str, problems: list) -> list:
    value = ans.get(key, [])
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        problems.append(f"{key} must be a list of strings")
        return []
    return value


def _record(ref: str, qid: str, ctx: Context, problems: list, reused=()):
    n = refs.record_number(ref)
    rec = ctx.records.get(n) if n else None
    if rec is None:
        problems.append(f"{ref}: there is no such run; start runs with `review run <review> {qid} -- <command>`")
    elif rec["q"] != qid and ref not in reused:
        problems.append(f"{ref} was started for sub-topic {rec['q']}; to rely on it here, list it in reused")
    elif rec["q"] != qid and rec["q"] not in ctx.answered and rec["q"] != HARD:
        problems.append(f"{ref} belongs to sub-topic {rec['q']}, which is not answered yet; only runs from answered "
                        "sub-topics or the script's hard checks can be reused")
    elif rec["state"] != "done":
        problems.append(f"{ref} has not finished yet" + ("; it is one of the script's hard checks, so answer the other "
                                                         "questions first and hand this one in when it is done" if rec["q"] == HARD else ""))
    elif not ctx.log_ok(rec):
        problems.append(f"{ref}: its output file changed after the run; run it again")
    else:
        return rec
    return None


def check(q: dict, ans, ctx: Context) -> list:
    """Everything wrong with the answer to question q, as sentences the agent can act on."""
    qid = q["id"]
    if not isinstance(ans, dict):
        return ["the answer must be a JSON object"]
    problems = [f"unknown field {k!r}; use {sorted(FIELDS)}" for k in ans if k not in FIELDS]
    text.check_text("reason", ans.get("reason"), 40, problems)
    verdict = ans.get("verdict")
    allowed = ["fine", "problem"] + (["not_applicable"] if q.get("agent_na") else [])
    if verdict not in allowed:
        problems.append(f"verdict must be one of {allowed}")
    if ans.get("partial"):
        if not q.get("cover_all"):
            problems.append("\"partial\" is only for a list that must be covered whole")
        if verdict != "fine":
            problems.append("a partial answer must say \"fine\"; write a bug in its item as \"problem: ...\", "
                            "and give the final answer the verdict \"problem\"")

    # Every reference given must be real, whatever the verdict.
    quotes = []
    for quote in _strings(ans, "quotes", problems):
        if len(_norm(quote)) < 8:
            problems.append(f"quote {quote!r} is too short to check; quote at least 8 characters")
        elif _norm(quote) not in ctx.pr_text:
            problems.append(f"quote {quote[:60]!r} is not in the PR's title, description, or commit messages")
        else:
            quotes.append(quote)
    cites = []
    for cite in _strings(ans, "cites", problems):
        err = refs.check_cite(cite, ctx.head_wt, ctx.base_wt)
        problems.append(err) if err else cites.append(cite)
    reused = _strings(ans, "reused", problems)
    refs_given = _strings(ans, "runs", problems) + reused
    records = [r for r in (_record(ref, qid, ctx, problems, reused) for ref in refs_given) if r]
    links = []
    for link in _strings(ans, "links", problems):
        problems.append(f"{link!r} is not an https:// link") if not LINK.match(link) else links.append(link)
    items = ans.get("items", {})
    if not isinstance(items, dict) or not all(isinstance(v, str) for v in items.values()):
        problems.append("items must be an object of {item: verdict}")
        items = {}
    for key, value in items.items():
        text.check_text(f"item {key[:60]!r}", value, 12, problems)
        file_lines, run_ids = refs.inline(value)
        for cite in file_lines:
            err = refs.check_cite(cite, ctx.head_wt, ctx.base_wt)
            if err:
                problems.append(f"item {key[:60]!r}: {err}")
        for ref in run_ids:
            _record(ref, qid, ctx, problems, reused)
    if q.get("cover_all"):
        problems += _same_text_problems(items)
    if problems:
        return problems  # broken references first: the rest of the check would only guess
    if ans.get("partial"):
        if not items:
            problems.append("a partial answer needs at least one item")
        return problems + _not_on_list(q, items, ctx) + _item_ref_problems(q, items, ctx)

    runs = [r for r in records if not is_search(r["cmd"])]
    searches = [r for r in records if is_search(r["cmd"])]
    if verdict == "not_applicable":
        if not cites:
            problems.append("\"not_applicable\" needs at least one cite that shows why the question does not fit")
        return problems
    if verdict == "problem":
        if not (quotes or cites or records or links or any(any(refs.inline(v)) for v in items.values())):
            problems.append("a \"problem\" needs proof too: at least one quote, cite, run, or link that shows what is wrong")
        text.check_text("fix", ans.get("fix"), 20, problems)
        if q.get("cover_all"):
            problems += _list_problems(q, items, ctx, False)
        return problems

    # verdict == "fine": every proof kind the sub-topic names.
    none = ans.get("none") is True and q.get("none_ok")
    have = {
        "quote": bool(quotes) or none,
        "cite": len(cites) >= q.get("min_cites", 1),
        "run": bool(runs),
        "search": bool(searches),
        "link": bool(links),
        "steps": isinstance(ans.get("steps"), str) and len(ans["steps"].strip()) >= 60 and not text.vague_phrases(ans["steps"]),
        "list": not _list_problems(q, items, ctx, none),
    }
    say = {
        "quote": "a quote from the PR's title, description, or commits",
        "cite": f"at least {q.get('min_cites', 1)} file:line cite(s)",
        "run": f"a run started with `review run <review> {qid} -- <command>`",
        "search": f"a search started with `review run <review> {qid} -- rg ...` (rg, grep, git grep, find)",
        "link": "an https:// link",
        "steps": "steps: the exact steps and the expected result, at least 60 characters",
        "list": "a verdict for every list item",
    }
    for kind in q.get("proof", []):
        if not have[kind]:
            problems += _list_problems(q, items, ctx, none) if kind == "list" else [f"a \"fine\" answer needs {say[kind]}"]
    if q.get("any_of") and not any(have[k] for k in q["any_of"]):
        problems.append("a \"fine\" answer needs at least one of: " + "; ".join(say[k] for k in q["any_of"]))
    problems += _run_problems(q, runs, ctx)
    if q.get("mermaid") and ctx.facts.get("structural_change") and ctx.facts.get("mermaid_blocks", 0) < 2:
        problems.append("the change moves code between places, so the description must show the architecture before and "
                        "after as two ```mermaid diagrams; it does not, so the answer is \"problem\"")
    return problems


def _bare_text(key: str, value: str) -> str:
    """An item's text without its cites, run ids, or its own name, so a template repeated over items reads the same."""
    file_lines, run_ids = refs.inline(value)
    bare = value
    for part in file_lines + run_ids + [key, os.path.basename(key)]:
        bare = bare.replace(part, "")
    return _norm(bare)


def _same_text_problems(items: dict) -> list:
    groups = {}
    for key, value in items.items():
        groups.setdefault(_bare_text(key, value), []).append(key)
    return [f"{len(keys)} items have the same text, such as {', '.join(keys[:3])}; say what you checked in each one"
            for keys in groups.values() if len(keys) > SAME_TEXT_MAX]


def _not_on_list(q: dict, items: dict, ctx: Context) -> list:
    if not q.get("list"):
        return []
    expected = ctx.lists.get(q["list"], [])
    extra = [k for k in items if k not in expected]
    return ["items that are not on the list: " + "; ".join(repr(e[:60]) for e in extra[:5])] if extra else []


def _item_ref_problems(q: dict, items: dict, ctx: Context) -> list:
    out = []
    for key, value in items.items():
        file_lines, run_ids = refs.inline(value)
        if q.get("item_ref") == "search" and not any(
                ctx.records.get(refs.record_number(r)) and is_search(ctx.records[refs.record_number(r)]["cmd"]) for r in run_ids):
            out.append(f"item {key[:60]!r}: name the search run (rN) that looked for existing code like it")
        elif q.get("item_ref") == "any" and not (file_lines or run_ids):
            out.append(f"item {key[:60]!r}: name what covers it, as a file:line or a run id")
    return out


def _list_problems(q: dict, items: dict, ctx: Context, none: bool) -> list:
    out = []
    if q.get("list"):
        expected = ctx.lists.get(q["list"], [])
        missing = [i for i in expected if i not in items]
        if missing:
            out.append(f"{len(missing)} list item(s) have no verdict, such as: " + "; ".join(repr(m) for m in missing[:5]))
    elif q.get("agent_list") and not items and not none:
        out.append("list the items yourself, as items: {item: what covers it}")
    return out + _not_on_list(q, items, ctx) + _item_ref_problems(q, items, ctx)


def _run_problems(q: dict, runs: list, ctx: Context) -> list:
    out = []
    want = q.get("runs", {})
    name = {"head": "the PR", "base": "main"}
    commands = [ctx.commands[r] for r in q.get("commands", []) if ctx.commands.get(r)]
    groups = [[r for r in runs if r["cmd"] == c] for c in commands] if commands else [runs]
    for cmd, group in zip(commands or [None], groups):
        label = f" of `{cmd}`" if cmd else ""
        for side, expect in want.items():
            side_runs = [r for r in group if r["on"] == side]
            if not side_runs:
                if not (expect == "any" and side == "base" and cmd and all(passed(r) for r in group if r["on"] == "head")):
                    exact = f": `review run <review> {q['id']} --on {side} -- {cmd}`" if cmd else f" (`--on {side}`)"
                    out.append(f"a \"fine\" answer needs a run{label} on {name[side]}, exactly as written{exact}")
                continue
            if expect == "pass" and not any(passed(r) for r in side_runs):
                out.append(f"no run{label} on {name[side]} passed, so this is a problem")
            elif expect == "fail" and all(passed(r) for r in side_runs):
                out.append(f"every run{label} on {name[side]} passed; the check must fail on {name[side]} to show the change matters")
            elif expect == "finished" and all(r.get("timed_out") for r in side_runs):
                out.append(f"every run{label} on {name[side]} was cut off before it finished, so it shows nothing; "
                           "run fewer or faster tests")
            elif expect == "pass_unless_base_fails" and not any(passed(r) for r in side_runs):
                base = [r for r in group if r["on"] == "base"]
                if not base:
                    out.append(f"the run{label} failed on the PR; run it on main too (`--on base`) to see if it already failed there")
                elif all(passed(r) for r in base):
                    out.append(f"the run{label} fails on the PR and passes on main, so the PR broke it; this is a problem")
    if q.get("repeat", 1) > 1 and len([r for r in runs if r["on"] == "head"]) < q["repeat"]:
        out.append(f"run it at least {q['repeat']} times on the PR")
    return out
