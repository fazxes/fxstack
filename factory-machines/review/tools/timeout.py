#!/usr/bin/env python3
"""Run a command with a deadline that kills its whole process group.

Usage: timeout.py <seconds> [--grace <seconds>] -- <command> [args...]

Exits with the command's exit code, or 124 when the deadline passed. Unlike
killing only the shell, this also stops the children the command started.
Standard library only.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "lib"))

from review import proc  # noqa: E402


def main(argv: list) -> int:
    if "--" not in argv or argv.index("--") < 1:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    sep = argv.index("--")
    head, cmd = argv[:sep], argv[sep + 1:]
    if not cmd:
        print("give a command after --", file=sys.stderr)
        return 2
    seconds, grace = float(head[0]), 3.0
    if "--grace" in head:
        grace = float(head[head.index("--grace") + 1])
    out = os.environ.get("TIMEOUT_OUTPUT") or "/dev/stdout"
    code, _, timed_out = proc.run(cmd, os.getcwd(), seconds, out, grace=grace)
    if timed_out:
        print(f"timeout.py: killed after {seconds} s", file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
