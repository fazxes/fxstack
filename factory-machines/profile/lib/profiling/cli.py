"""profile's commands. Exit codes: 0 keep going, 1 a gate refused, 2 setup problem, 3 wait for the person."""

from __future__ import annotations

import argparse
import os
import shlex
import sys

from . import catalog, engine, setup, stats
from .base import GATE, OK, SETUP, ProfileError, SetupProblem


def _parser():
    p = argparse.ArgumentParser(prog="profile", description="Choose what to profile from a questionnaire, then capture "
                                                            "it under a strict protocol.")
    sub = p.add_subparsers(dest="command", required=True)
    s = sub.add_parser("start", help="open a run for the person's request")
    s.add_argument("request", help="the request, in the person's words")
    s.add_argument("--with", dest="with_setup", help="use this setup instead of the one that lists the repo")
    for name, text in (("next", "show the current step"), ("plan", "build the plan and the message for the person"),
                       ("probe", "measure how noisy the machine is now"), ("analyze", "compute the results"),
                       ("report", "write report.md")):
        sub.add_parser(name, help=text).add_argument("run", nargs="?")
    st = sub.add_parser("status", help="this repo's runs, or one run")
    st.add_argument("run", nargs="?")
    a = sub.add_parser("answer", help="hand in one round of the questionnaire")
    a.add_argument("run")
    a.add_argument("file")
    c = sub.add_parser("confirm", help="lock the plan to the person's choice")
    c.add_argument("run")
    c.add_argument("--take", required=True, help="all, asked, or a comma list of extras")
    c.add_argument("--quote", required=True, help="the person's answer, in their words")
    m = sub.add_parser("machine", help="continue on a busy machine, by the person's choice")
    m.add_argument("run")
    m.add_argument("--continue", dest="go", action="store_true", required=True)
    m.add_argument("--quote", required=True)
    d = sub.add_parser("deeper", help="allow a deeper level, by the person's OK")
    d.add_argument("run")
    d.add_argument("level", type=int)
    d.add_argument("--why", required=True)
    d.add_argument("--quote", required=True)
    q = sub.add_parser("qualify", help="measure the harness with a no-op command")
    q.add_argument("run")
    q.add_argument("--env", action="append", default=[], help="KEY=VALUE for the runs, instead of an env wrapper")
    cap = sub.add_parser("capture", help="capture one planned item")
    cap.add_argument("run")
    cap.add_argument("item")
    cap.add_argument("--label", default="")
    cap.add_argument("--prep", default="", help="an untimed command before every run, such as dropping a cache")
    cap.add_argument("--base", default="")
    cap.add_argument("--head", default="")
    cap.add_argument("--url", default="")
    cap.add_argument("--rate", type=float, default=0.0)
    cap.add_argument("--seconds", type=float, default=0.0)
    cap.add_argument("--pid", type=int, default=0)
    cap.add_argument("--every", type=float, default=1.0)
    cap.add_argument("--env", action="append", default=[], help="KEY=VALUE for the runs, instead of an env wrapper")
    r = sub.add_parser("record", help="hand in an artifact or samples a tool made")
    r.add_argument("run")
    r.add_argument("item")
    r.add_argument("--how", required=True)
    r.add_argument("--file", default="")
    r.add_argument("--samples", default="")
    r.add_argument("--label", default="main")
    n = sub.add_parser("notrun", help="mark a planned item as not captured, with the reason")
    n.add_argument("run")
    n.add_argument("item")
    n.add_argument("--status", required=True)
    n.add_argument("--reason", required=True)
    sub.add_parser("catalog", help="every kind of profiling and level")
    sub.add_parser("samples", help="the fewest runs each percentile needs").add_argument("percentile", nargs="+")
    sp = sub.add_parser("setup", help="project setups")
    sp.add_argument("action", choices=["list", "new", "check"])
    sp.add_argument("name", nargs="?")
    sp.add_argument("--repo")
    return p


def split_command(argv: list):
    """profile's own arguments, and the command after the first `--`, kept word for word."""
    if "--" in argv:
        i = argv.index("--")
        return argv[:i], shlex.join(argv[i + 1:])
    return argv, ""


def _setup(args) -> int:
    if args.action == "list":
        found = setup.names()
        print("\n".join(f"{n}: {', '.join(setup.load(n)['repos']) or 'no repos'}" for n in found) if found else
              f"no setups yet; `profile setup new <name> --repo owner/name` makes one in {setup.folder('<name>')}")
        return OK
    if not args.name:
        raise ProfileError("name the setup")
    if args.action == "new":
        print(f"made {setup.new(args.name, args.repo)}; fill config.toml and notes.md, then `profile setup check "
              f"{args.name}`")
        return OK
    problems = setup.check(args.name)
    print("\n".join(f"- {p}" for p in problems) if problems else f"{args.name}: usable.")
    return GATE if problems else OK


def main(argv=None) -> int:
    own, command = split_command(list(sys.argv[1:] if argv is None else argv))
    args = _parser().parse_args(own)
    cwd = os.getcwd()
    try:
        if args.command == "setup":
            return _setup(args)
        if args.command == "catalog":
            for level, name in catalog.LEVELS.items():
                print(f"level {level}: {name}")
            for kind, info in catalog.KINDS.items():
                print(f"- {kind} (level {info['level']}, {info['capture']}): {info['answers']}")
            return OK
        if args.command == "samples":
            for raw in args.percentile:
                q = float(raw.lower().lstrip("p")) / 100
                print(f"p{q * 100:g}: at least {stats.min_samples(q)} samples")
            return OK
        if args.command == "start":
            print(engine.start(cwd, args.request, args.with_setup))
            return OK
        if args.command in ("next", "plan", "probe"):
            code, text = {"next": engine.next_step, "plan": engine.make_plan, "probe": engine.probe_now}[args.command](
                cwd, args.run)
            print(text)
            return code
        if args.command == "capture":
            code, text = engine.capture_item(cwd, args.run, args.item, command, args.label,
                                             args.prep, args.base, args.head, args.url, args.rate, args.seconds,
                                             args.pid, args.every, args.env)
            print(text)
            return code
        if args.command == "record":
            code, text = engine.record(cwd, args.run, args.item, args.how, args.file, args.samples, args.label)
            print(text)
            return code
        if args.command == "answer":
            print(engine.answer(cwd, args.run, args.file))
        elif args.command == "confirm":
            print(engine.confirm(cwd, args.run, args.take, args.quote))
        elif args.command == "machine":
            print(engine.machine(cwd, args.run, args.quote))
        elif args.command == "deeper":
            print(engine.deeper(cwd, args.run, args.level, args.why, args.quote))
        elif args.command == "qualify":
            print(engine.qualify(cwd, args.run, command, args.env))
        elif args.command == "notrun":
            print(engine.notrun(cwd, args.run, args.item, args.status, args.reason))
        elif args.command == "analyze":
            print(engine.analyze(cwd, args.run))
        elif args.command == "report":
            print(engine.report(cwd, args.run))
        else:
            print(engine.status(cwd, args.run))
        return OK
    except SetupProblem as err:
        print(f"profile: {err}", file=sys.stderr)
        return SETUP
    except ProfileError as err:
        print(f"REFUSED: {err}", file=sys.stderr)
        return GATE
