"""review's command line. Exit codes: 0 keep going, 1 a gate refused, 2 setup problem."""

from __future__ import annotations

import argparse
import os
import shlex
import sys

from . import custom, engine
from .base import GATE, OK, SETUP, ReviewError

USAGE = """review <command>

  start <pr number or commit> [--model MODEL] [--base REF] [--head REF] [--with NAME] [--from REVIEW]
                                                          begin a review; the hard checks start at once.
                                                          With run limits set, a PR needs --model; a run
                                                          after a finished one is a fix check
  next <review>                                           show the area of sub-topics to answer now
  run <review> <sub-topic> [--on head|base] [--timeout S] [--reason "..."] -- <cmd>
                                                          run a command for an open sub-topic and record it
  answer <review> <answers.json>                          hand in answers for the current area
  status [<review>]                                       one review, or every review of this repo
  abandon <review> --reason "..."                         stop a review and remove its worktrees
  doctor                                                  check the setup
  custom list                                             the custom setups on this machine
  custom new <name> [--repo owner/name]                   make ~/.review/custom-to-<name>/ from the template
  custom check <name>                                     refuse a setup with a broken entry

Run limits per PR, for each model family, go in ~/.review/run-limits.json:
  {"runs_per_pr": {"small": 2, "large": 1}}   a family matches a model whose name contains it

<review> is the name `start` prints, such as 1455-ab12cd34, or the PR number when that PR has one open review.
Every review's files go to ~/.review (or REVIEW_HOME), so several reviews can run at once.
A custom setup adds sub-topics for a project, repo, or domain; a review uses the setups that list its
repo, plus any named with --with. The core sub-topics never change.
"""


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    command = argv[:argv.index("--")] if "--" in argv else argv
    rest = argv[argv.index("--") + 1:] if "--" in argv else []
    parser = argparse.ArgumentParser(prog="review", usage=USAGE, add_help=True)
    sub = parser.add_subparsers(dest="cmd")
    p = sub.add_parser("start")
    p.add_argument("target")
    p.add_argument("--base")
    p.add_argument("--head")
    p.add_argument("--with", dest="with_", action="append", default=[])
    p.add_argument("--from", dest="from_")
    p.add_argument("--model")
    sub.add_parser("next").add_argument("review")
    p = sub.add_parser("run")
    p.add_argument("review")
    p.add_argument("subtopic")
    p.add_argument("--on", default="head")
    p.add_argument("--timeout", type=int, default=engine.DEFAULT_TIMEOUT)
    p.add_argument("--reason", default="")
    p = sub.add_parser("answer")
    p.add_argument("review")
    p.add_argument("file")
    sub.add_parser("status").add_argument("review", nargs="?", default="")
    p = sub.add_parser("abandon")
    p.add_argument("review")
    p.add_argument("--reason", default="")
    sub.add_parser("doctor")
    p = sub.add_parser("custom")
    csub = p.add_subparsers(dest="ccmd")
    csub.add_parser("list")
    c = csub.add_parser("new")
    c.add_argument("name")
    c.add_argument("--repo", action="append", default=[])
    csub.add_parser("check").add_argument("name")
    sub.add_parser("_hard").add_argument("review")  # started by `start` in the background; safe to run again by hand
    args = parser.parse_args(command)
    cwd = os.getcwd()
    try:
        if args.cmd == "start":
            out = engine.start(cwd, args.target, args.base, args.head, with_=args.with_, from_=args.from_, model=args.model)
        elif args.cmd == "next":
            out = engine.next_question(cwd, args.review)
        elif args.cmd == "run":
            out = engine.run_command(cwd, args.review, args.subtopic, args.on, rest[0] if len(rest) == 1 else shlex.join(rest), args.timeout, args.reason)
        elif args.cmd == "answer":
            out = engine.answer(cwd, args.review, args.file)
        elif args.cmd == "status":
            out = engine.status(cwd, args.review)
        elif args.cmd == "abandon":
            out = engine.abandon(cwd, args.review, args.reason)
        elif args.cmd == "_hard":
            out = engine.hard_checks(cwd, args.review)
        elif args.cmd == "custom" and args.ccmd == "list":
            lines = custom.describe(engine.MACHINE_DIR)
            out = "custom setups:\n" + "\n".join(lines) if lines else \
                "no custom setups yet. Make one with `review custom new <name> [--repo owner/name]`."
        elif args.cmd == "custom" and args.ccmd == "new":
            path = custom.new(args.name, args.repo)
            out = (f"made {path}. Write the setup's sub-topics in its questions.toml (the template lists the fields), "
                   f"then run `review custom check {args.name}`.")
        elif args.cmd == "custom" and args.ccmd == "check":
            problems = custom.check(args.name, engine.MACHINE_DIR)
            if problems:
                print(f"REFUSED: custom-to-{args.name} has {len(problems)} problem(s):\n" + "\n".join(f"  - {p}" for p in problems))
                return GATE
            out = f"custom-to-{args.name} is usable: " + ", ".join(custom.repos(args.name) or [f"only with --with {args.name}"])
        elif args.cmd == "doctor":
            out, ok = engine.doctor(cwd)
            print(out)
            return OK if ok else SETUP
        else:
            print(USAGE)
            return SETUP
    except engine.Refused as err:
        print(f"REFUSED: {err}")
        return GATE
    except (ReviewError, ValueError) as err:
        print(f"SETUP PROBLEM: {err}", file=sys.stderr)
        return SETUP
    print(out)
    return OK
