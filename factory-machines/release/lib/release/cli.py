"""release's commands. Exit codes: 0 keep going, 1 a gate refused, 2 setup problem, 3 wait for the person."""

from __future__ import annotations

import argparse
import os
import sys

from . import engine, setup
from .base import GATE, OK, SETUP, ReleaseError, SetupProblem


def _parser():
    p = argparse.ArgumentParser(prog="release", description="Cut a release from its changelog to the public download.")
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("start", help="list the PRs merged since the last release and open the release folder")
    s.add_argument("version", nargs="?")
    s.add_argument("--since", help="the previous release's tag (default: the latest tag)")
    s.add_argument("--until", default="origin/main", help="the last commit to include (default: origin/main)")
    s.add_argument("--setup", help="use this setup instead of the one that lists the repo")
    for name, text in (("status", "where the release is"), ("refresh", "add PRs merged since the changelog"),
                       ("verify", "check the release is public"), ("tasks", "list the follow-up tasks")):
        sub.add_parser(name, help=text).add_argument("--version")
    c = sub.add_parser("changelog", help="check the changelog before the person sees it")
    c.add_argument("action", choices=["check"])
    c.add_argument("--note", action="append", default=[], help="one sentence for the person, shown after the entry (at most 2)")
    c.add_argument("--version")
    a = sub.add_parser("approve", help="record the person's approval of the checked changelog")
    a.add_argument("--quote", required=True, help="the person's approval, in their words")
    a.add_argument("--version")
    for name, text in (("cut", "bump the version, add the entry, commit, push, open the release PR"),
                       ("merge", "merge the release PR at the head the cut made")):
        x = sub.add_parser(name, help=text)
        x.add_argument("--dry-run", action="store_true")
        x.add_argument("--version")
    w = sub.add_parser("watch", help="one pass over the release CI")
    w.add_argument("--observe", action="store_true", help="report what it would do, and do nothing")
    w.add_argument("--version")
    m = sub.add_parser("measure", help="run a command and record its output as evidence for the changelog's numbers")
    m.add_argument("label")
    m.add_argument("rest", nargs=argparse.REMAINDER, help="-- then the command")
    m.add_argument("--version")
    t = sub.add_parser("task", help="mark a follow-up task done")
    t.add_argument("action", choices=["done"])
    t.add_argument("id")
    t.add_argument("--pr", help="the merged pull request's link, for a pr task")
    t.add_argument("--evidence", help="what was done, with a link, for a note task")
    t.add_argument("--version")
    u = sub.add_parser("setup", help="list, make, or check project setups")
    u.add_argument("action", choices=["list", "new", "check"])
    u.add_argument("name", nargs="?")
    u.add_argument("--repo", action="append", default=[], help="owner/name the setup applies to (repeatable)")
    return p


def _setup(args):
    if args.action == "list":
        lines = setup.describe()
        print("setups:\n" + "\n".join(lines) if lines else
              f"no setups yet. Make one with `release setup new <name> --repo owner/name`; they live in "
              f"{os.path.dirname(setup.folder('x'))}.")
        return OK
    if not args.name:
        raise SetupProblem(f"`release setup {args.action}` needs a setup name")
    if args.action == "new":
        print(f"made {setup.new(args.name, args.repo)}. Fill in its files with the person, then run "
              f"`release setup check {args.name}`.")
        return OK
    problems = setup.check(args.name)
    if problems:
        print("REFUSED:\n" + "\n".join(f"  - {p}" for p in problems))
        return GATE
    print(f"{args.name}: usable.")
    return OK


def main(argv=None) -> int:
    args = _parser().parse_args(argv)
    cwd = os.getcwd()
    try:
        if args.command == "setup":
            return _setup(args)
        if args.command == "start":
            _, text = engine.start(cwd, args.version, args.since, args.until, args.setup)
            print(text)
            return OK
        if args.command == "changelog":
            code, text = engine.check_changelog(cwd, args.version, args.note)
            print(text)
            return code
        if args.command in ("watch", "verify"):
            code, text = (engine.watch(cwd, args.version, args.observe) if args.command == "watch"
                          else engine.verify(cwd, args.version))
            print(text)
            return code
        if args.command == "measure":
            command = args.rest[1:] if args.rest[:1] == ["--"] else args.rest
            print(engine.measure(cwd, args.label, command, args.version))
            return OK
        if args.command == "approve":
            print(engine.approve(cwd, args.quote, args.version))
        elif args.command == "refresh":
            print(engine.refresh(cwd, args.version))
        elif args.command == "cut":
            print(engine.cut(cwd, args.version, args.dry_run))
        elif args.command == "merge":
            print(engine.merge(cwd, args.version, args.dry_run))
        elif args.command == "task":
            print(engine.task_done(engine.open_release(cwd, args.version), args.id, args.pr, args.evidence))
        elif args.command == "tasks":
            print(engine.tasks(engine.open_release(cwd, args.version)))
        else:
            print(engine.status(engine.open_release(cwd, args.version)))
        return OK
    except SetupProblem as err:
        print(f"release: {err}", file=sys.stderr)
        return SETUP
    except ReleaseError as err:
        print(f"REFUSED: {err}", file=sys.stderr)
        return GATE
