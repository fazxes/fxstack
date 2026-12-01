"""post's command line. See ../../SKILL.md for how an agent uses it."""

from __future__ import annotations

import argparse
import os
import sys

from . import check, credits, setup
from .base import GATE, OK, SETUP, PostError, read_text, repo_id, run_cmd

USAGE = """\
usage:
  post check <draft> [--source FILE] [--setup NAME] [--kind release|other] [--note "one sentence"]
                                       refuse a draft with a problem; when it can go out, print the exact
                                       reply: the post, and the note if there is one
  post credits --since TAG [--until REF] [--setup NAME]
                                       thank outside contributors merged since TAG (needs gh)
  post setup list                      the setups on this machine
  post setup new <name> [--repo owner/name]
                                       make ~/.post/custom-to-<name>/ from the template
  post setup check <name>              refuse a setup with a broken setting

Setups live in ~/.post (or POST_HOME). A post uses the setup that lists its repo, or the one named
with --setup; with none, only the generic checks apply.
"""


def _conf(named):
    name = setup.choose(repo_id(os.getcwd()), named)
    return (setup.load(name) if name else dict(setup.DEFAULTS)), name


def _parser():
    p = argparse.ArgumentParser(prog="post", add_help=False)
    sub = p.add_subparsers(dest="cmd")
    c = sub.add_parser("check", add_help=False)
    c.add_argument("draft")
    c.add_argument("--source")
    c.add_argument("--setup")
    c.add_argument("--kind", choices=["release", "other"])
    c.add_argument("--note")
    c = sub.add_parser("credits", add_help=False)
    c.add_argument("--since", required=True)
    c.add_argument("--until", default="HEAD")
    c.add_argument("--setup")
    s = sub.add_parser("setup", add_help=False).add_subparsers(dest="scmd")
    s.add_parser("list", add_help=False)
    c = s.add_parser("new", add_help=False)
    c.add_argument("name")
    c.add_argument("--repo", action="append", default=[])
    s.add_parser("check", add_help=False).add_argument("name")
    return p


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    try:
        args = _parser().parse_args(argv)
    except SystemExit:
        print(USAGE)
        return SETUP
    try:
        if args.cmd == "check":
            conf, name = _conf(args.setup)
            source = read_text(args.source) if args.source else None
            draft = read_text(args.draft)
            found = check.check(draft, source, conf, args.kind) + (check.check_note(args.note) if args.note else [])
            where = f"setup {name}" if name else "no setup, so only the generic checks"
            if found:
                print(f"REFUSED ({where}): {len(found)} problem(s):\n" + "\n".join(f"  - {p}" for p in found))
                return GATE
            print(f"OK ({where}): {check.x_length(draft)} characters as X counts them. "
                  "Reply with exactly the text between the lines, and nothing else:")
            print("-" * 40 + "\n" + check.reply(draft, args.note) + "\n" + "-" * 40)
            return OK
        if args.cmd == "credits":
            conf, _ = _conf(args.setup)
            checkout = run_cmd(["git", "rev-parse", "--show-toplevel"]).strip()
            line = credits.thanks(checkout, args.since, args.until, conf["maintainers"])
            print(line or f"no outside contributors merged since {args.since}")
            return OK
        if args.cmd == "setup" and args.scmd == "list":
            lines = setup.describe()
            print("setups:\n" + "\n".join(lines) if lines else
                  "no setups yet. Make one with `post setup new <name> [--repo owner/name]`.")
            return OK
        if args.cmd == "setup" and args.scmd == "new":
            path = setup.new(args.name, args.repo)
            print(f"made {path}. Fill in its config.toml, rules.md and examples.md with the person, "
                  f"then run `post setup check {args.name}`.")
            return OK
        if args.cmd == "setup" and args.scmd == "check":
            found = setup.check(args.name)
            if found:
                print(f"REFUSED: custom-to-{args.name} has {len(found)} problem(s):\n" + "\n".join(f"  - {p}" for p in found))
                return GATE
            print(f"custom-to-{args.name} is usable.")
            return OK
    except PostError as err:
        print(f"SETUP PROBLEM: {err}")
        return SETUP
    print(USAGE)
    return SETUP
