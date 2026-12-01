"""decide: the command line for the decision-maker machine.

  decide start "<the decision and its context>" | --file <file>
  decide next <run>                     what to do now
  decide answer <run> <file.json>       hand in the stage's answers
  decide run <run> <intake|question> -- <command>   a search, or a small run in a scratch clone
  decide person <run> --quote "<their words>"       the person's answer to an ask
  decide done <run> <stage>             run the stage's gate and move on
  decide reopen <run> options           go back to the ladder
  decide redo <run> <question>          take back one answer, to answer it again
  decide status <run> | list | setup new <name> [--repo owner/name] | setup check [<name>]

Exit codes: 0 keep going, 1 a gate refused, 2 setup problem, 3 wait for the person, 4 stopped.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from . import engine, questions, setup
from .base import GATE, OK, SETUP, WAIT, DecideError, SetupProblem, Wait, locked, read_text, repo_id, top_level


def load_json(path: str):
    try:
        return json.loads(read_text(path))
    except json.JSONDecodeError as err:
        raise DecideError(f"{path} is not valid JSON: {err}") from err


def show_next(r: engine.Run):
    st = r.stage
    print(f"Run {r.id}, stage {st}. Folder: {r.folder}")
    if st != "finished":
        print(f"Keep the files you hand in, and any script you run, in {os.path.join(r.folder, 'in')}.")
    if st == "intake":
        notes = os.path.join(engine.decision_home(), f"custom-to-{r.state['setup_name']}", "notes.md") \
            if r.state.get("setup_name") else None
        print(f"Read {os.path.join(engine.MACHINE_DIR, 'rules.md')}" + (f" and the setup's notes, {notes}" if notes else "") + ".")
        print(f"First search for what already does this: `decide run {r.id} intake -- rg -n <pattern> <path>`.")
        print("Then hand in one JSON object, each answer {\"value\": ..., \"source\": ...}:")
        for q in questions.INTAKE:
            print(f"  {q['id']}: {q['ask']} {q['help']}")
        print(f"`decide answer {r.id} <intake.json>`, then `decide done {r.id} intake`.")
    elif st == "options":
        print("Lay out the ladder: the requirements the problem sets, then at least 3 options with the proposed decision "
              "among them, at least one as small as it, and one that is different or bigger.")
        print('  {"requirements": [{"id": "r1", "text": "...", "from": "<words of the problem or decision>"}], "proposed": '
              '"<name>", "options": [{"name": "...", "what": "...", "changes": ["path:line"], "covers": ["r1"], "adds": '
              '[{"what": "...", "for": "r1|none"}], "cost": "..."}], "separate": [{"what": "...", "where": "path:line"}]}')
        print("Requirements are what the user needs to hold for the problem they reported: every failure they hit, each "
              "quoting the words it comes from. A real problem you find that they didn't report goes on separate: it is "
              "reported in the ruling and doesn't count toward it. A leave-it-alone option has changes [] and adds [].")
        print(f"`decide answer {r.id} <options.json>`, then `decide done {r.id} options`.")
    elif st == "questions":
        group = engine.open_group(r)
        if not group:
            print(f"Every question is answered. `decide done {r.id} questions` computes the ruling.")
            return
        left = len([q for q in r.bank() if not q.get("script") and q["id"] not in r.state["answers"]])
        print(f"Group {group[0]['group']} ({left} questions left). Answer each with a verdict and its proof:")
        for q in group:
            print(f"\n## {q['id']}\n{q['ask']}\n  verdicts: {', '.join(q['verdicts'])}; proof: at least one of "
                  f"{', '.join(q['any_of'])}")
        print('\n  {"<id>": {"verdict": "...", "reason": "...", "quotes": [], "cites": ["path:line"], "runs": ["r3"]}}')
        print(f"A search or small run for a question: `decide run {r.id} <id> -- <command>`. "
              f"Then `decide answer {r.id} <answers.json>`.")
    elif st == "report":
        print(f"Ruling: {engine.RULINGS[r.state['ruling']]}.")
        for line in engine.why_lines(r):
            print(line)
        word = "Yes" if r.state["ruling"] == "makes_sense" else "No"
        print(f'Hand in {{"answer": "{word}, ...: the plain answer", "right": "<option name>", "model": "<the mental model>", '
              '"unproven": "none, or the claim the right call still needs architect to prove", "next": '
              '"build|architect|debug|nothing"}.')
        print(f"The answer is what the person reads first: \"{word}\", whether the decision makes sense, and the right "
              "call, in one or two sentences of everyday words.")
        print("unproven is a claim the right call rests on that no one has shown and that needs architect's model or spike before "
              "building. A regression test that lands with the fix is build's work, not an unproven claim.")
        print("The mental model, said simply: what is broken, why, what the right call does, and why it is that size.")
        print(f"`decide answer {r.id} <report.json>`, then `decide done {r.id} report`.")
    elif st == "finished":
        print(read_text(os.path.join(r.folder, "ruling.md")))


def cmd_start(args):
    checkout = top_level(os.getcwd())
    if not checkout:
        raise SetupProblem("run `decide start` from inside the repo the decision is about")
    task = read_text(args.file) if args.file else " ".join(args.task)
    if not task.strip():
        raise DecideError('give the decision: `decide start "<the decision and its context>"` or `--file <file>`')
    name, cfg, _ = setup.find(repo_id(checkout))
    r = engine.start(checkout, task.strip(), name, cfg)
    print(f"started {r.id}" + (f" with setup {name}" if name else ""))
    show_next(r)
    return OK


def with_run(fn):
    def inner(args):
        r = engine.find(args.run)
        with locked(r.folder):
            r = engine.find(args.run)
            return fn(r, args)
    return inner


@with_run
def cmd_next(r, args):
    show_next(r)
    return OK


@with_run
def cmd_answer(r, args):
    engine.answer(r, load_json(args.file))
    print("accepted.")
    show_next(r)
    return OK


@with_run
def cmd_run(r, args):
    cmd = args.cmd[1:] if args.cmd and args.cmd[0] == "--" else args.cmd
    rec = engine.record_run(r, args.what, cmd, args.timeout)
    print(f"run {rec['n']}: {rec['what']}{' (search)' if rec['search'] else ''}: exit {rec['exit']} in {rec['seconds']} s. "
          f"Log: {os.path.join(r.folder, rec['log'])}")
    return OK


@with_run
def cmd_redo(r, args):
    engine.redo(r, args.question)
    show_next(r)
    return OK


@with_run
def cmd_person(r, args):
    engine.person(r, args.quote)
    print("recorded.")
    show_next(r)
    return OK


@with_run
def cmd_done(r, args):
    engine.done(r, args.stage)
    print(f"{args.stage} done.")
    show_next(r)
    return OK


@with_run
def cmd_reopen(r, args):
    engine.reopen(r, args.stage)
    show_next(r)
    return OK


@with_run
def cmd_status(r, args):
    v = r.state["answers"]
    print(f"{r.id}: stage {r.stage}, {len(v)} answered" + (f", ruling {engine.RULINGS[r.state['ruling']]}" if r.state["ruling"] else ""))
    return OK


def cmd_list(args):
    home = engine.decision_home()
    rows = []
    for d in sorted(os.listdir(home)) if os.path.isdir(home) else []:
        for run_id in sorted(os.listdir(os.path.join(home, d))):
            if os.path.isfile(os.path.join(home, d, run_id, "state.json")):
                r = engine.Run(os.path.join(home, d, run_id))
                rows.append(f"{r.id}  {r.state['repo']}  {r.stage}")
    print("\n".join(rows) or "no runs")
    return OK


def cmd_setup(args):
    if args.action == "new":
        if not args.name:
            raise SetupProblem("give the setup's name")
        repo = args.repo or repo_id(top_level(os.getcwd()))
        print(f"made {setup.new(args.name, repo)}: fill in notes.md with the repo's decision rules")
        return OK
    names = [args.name] if args.name else [f[len("custom-to-"):] for f in sorted(os.listdir(engine.decision_home()))
                                           if f.startswith("custom-to-")] if os.path.isdir(engine.decision_home()) else []
    bad = False
    for n in names:
        problems = setup.check(n)
        print(f"setup {n}: " + ("ok" if not problems else "; ".join(problems)))
        bad = bad or bool(problems)
    if not names:
        print("no setups")
    return GATE if bad else OK


def parser():
    p = argparse.ArgumentParser(prog="decide", description="Rule on a decision: makes sense, too much, not enough, or not "
                                "the better fix, and name the right-sized one.")
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("start"); s.add_argument("task", nargs="*"); s.add_argument("--file"); s.set_defaults(fn=cmd_start)
    for name, fn in (("next", cmd_next), ("status", cmd_status)):
        s = sub.add_parser(name); s.add_argument("run"); s.set_defaults(fn=fn)
    s = sub.add_parser("answer"); s.add_argument("run"); s.add_argument("file"); s.set_defaults(fn=cmd_answer)
    s = sub.add_parser("run"); s.add_argument("run"); s.add_argument("what")
    s.add_argument("--timeout", type=int, default=engine.RUN_TIMEOUT); s.add_argument("cmd", nargs=argparse.REMAINDER)
    s.set_defaults(fn=cmd_run)
    s = sub.add_parser("person"); s.add_argument("run"); s.add_argument("--quote", required=True); s.set_defaults(fn=cmd_person)
    s = sub.add_parser("redo"); s.add_argument("run"); s.add_argument("question"); s.set_defaults(fn=cmd_redo)
    s = sub.add_parser("done"); s.add_argument("run"); s.add_argument("stage", choices=engine.STAGES); s.set_defaults(fn=cmd_done)
    s = sub.add_parser("reopen"); s.add_argument("run"); s.add_argument("stage", choices=["options"]); s.set_defaults(fn=cmd_reopen)
    s = sub.add_parser("list"); s.set_defaults(fn=cmd_list)
    s = sub.add_parser("setup"); s.add_argument("action", choices=["new", "check"]); s.add_argument("name", nargs="?")
    s.add_argument("--repo"); s.set_defaults(fn=cmd_setup)
    return p


def main(argv=None) -> int:
    args = parser().parse_args(argv)
    try:
        return args.fn(args)
    except Wait as err:
        print(f"WAIT: {err}")
        return WAIT
    except SetupProblem as err:
        print(f"SETUP: {err}", file=sys.stderr)
        return SETUP
    except DecideError as err:
        print(f"REFUSED: {err}")
        return GATE
    except ValueError as err:  # a broken questions.toml: a bug in this skill
        print(f"SETUP: {err}", file=sys.stderr)
        return SETUP
