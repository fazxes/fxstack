"""The sub-topics, from this skill's questions.toml.

Each entry is one sub-topic, and its group is its area. An entry's fields:
  id, group, ask      what is asked, and the area it sits in
  after               in a custom setup: the sub-topic it follows
  proof               proof kinds a "fine" answer needs: quote, cite, run, search, list, steps, link
  any_of              proof kinds of which a "fine" answer needs at least one
  runs                runs a "fine" answer needs, per side: head or base -> pass, fail, any,
                      finished (any result, but not cut off), or pass_unless_base_fails
  repeat              how many runs on the PR's side a "fine" answer needs (default 1)
  commands            command roles whose exact command must be among the runs (build, test...)
  list                a list the script makes; a "fine" answer gives every item a verdict
  agent_list          the agent makes the list itself, with at least one item
  item_ref            each list item's verdict must name a run (search) or any reference (any)
  cover_all           a "problem" answer must also give every list item a verdict, so one problem found
                      does not end the reading
  min_cites, none_ok, agent_na, mermaid
  applies             facts about the change; the question is asked when any of them is true
  blocking            true, false, or "bug_fix" (blocks only for a fix)
  enough              what proof is enough, so the agent stops gathering
  script              the script answers it from the hard checks it runs at the start
  max_runs            runs the agent may start for it before it must give a reason (default 4)
  max_seconds         each run is cut off after this many seconds, whatever the agent asks
  shows               a list the script shows with the question, as help, not as proof
"""

from __future__ import annotations

import os

from .base import load_toml

KINDS = {"quote", "cite", "run", "search", "list", "steps", "link"}
RUN_EXPECT = {"pass", "fail", "any", "finished", "pass_unless_base_fails"}
FACTS = {
    "always", "bug_fix", "code_changed", "tests_changed", "new_units", "outside_input", "parser",
    "net_proc_fs", "concurrency", "auth_paths", "deps_changed", "saved_formats", "public_interface",
    "user_facing", "user_interface", "platform_code", "shared_function_changed", "claim_in_description",
    "structural_change",
}
LISTS = {"new_units", "changed_files", "prod_files", "scope_files", "callers", "new_options", "new_imports",
         "practice_flags", "secret_like", "nearby_tests"}
FIELDS = {"id", "group", "ask", "proof", "any_of", "runs", "repeat", "commands", "list", "agent_list",
          "item_ref", "cover_all", "min_cites", "none_ok", "agent_na", "mermaid", "applies", "blocking", "after",
          "enough", "script", "max_runs", "max_seconds", "shows"}


def problems(q: dict, facts: set) -> list:
    """What is wrong with one question, as plain sentences. Empty when it is usable."""
    out = []
    for key in q:
        if key not in FIELDS:
            out.append(f"unknown field {key!r}")
    if not isinstance(q.get("id"), str) or not q["id"].strip():
        out.append("no id")
    if not isinstance(q.get("ask"), str) or len(q.get("ask", "").strip()) < 10:
        out.append("no question (ask) of at least 10 characters")
    for key in ("proof", "any_of"):
        bad = [k for k in q.get(key, []) if k not in KINDS]
        if not isinstance(q.get(key, []), list) or bad:
            out.append(f"{key} has unknown proof kinds {bad}; use {sorted(KINDS)}")
    runs = q.get("runs", {})
    if not isinstance(runs, dict) or any(side not in ("head", "base") or want not in RUN_EXPECT for side, want in runs.items()):
        out.append(f"runs must map head or base to one of {sorted(RUN_EXPECT)}")
    if "max_seconds" in q and not (isinstance(q["max_seconds"], int) and q["max_seconds"] > 0):
        out.append("max_seconds must be a whole number of seconds above 0")
    if q.get("shows") and q["shows"] not in LISTS:
        out.append(f"shows {q['shows']!r} is not a list the script makes")
    if q.get("list") and q["list"] not in LISTS:
        out.append(f"list {q['list']!r} is not one the script makes; use {sorted(LISTS)}")
    if "list" in q.get("proof", []) and not (q.get("list") or q.get("agent_list")):
        out.append("proof needs a list, but the question names no list")
    if q.get("item_ref") not in (None, "search", "any"):
        out.append("item_ref must be search or any")
    if q.get("cover_all") and not q.get("list"):
        out.append("cover_all needs a list the script makes")
    applies = q.get("applies")
    if not isinstance(applies, list) or not applies or any(f not in facts for f in applies):
        out.append(f"applies must list facts from {sorted(facts)}")
    if q.get("blocking", False) not in (True, False, "bug_fix"):
        out.append("blocking must be true, false, or \"bug_fix\"")
    return out


def load(machine_dir: str) -> list:
    """The sub-topics in order. A broken entry is a bug in this skill: stop rather than guess."""
    core = load_toml(os.path.join(machine_dir, "questions.toml")).get("question", [])
    for q in core:
        bad = problems(q, FACTS)
        if bad:
            raise ValueError(f"questions.toml sub-topic {q.get('id')}: {'; '.join(bad)}")
    return core
