#!/usr/bin/env python3
"""Create, verify, or export an animated terminal mockup (Python 3.9+)."""

import argparse
import errno
import fcntl
import os
from pathlib import Path
import pty
import re
import select
import shutil
import signal
import struct
import subprocess
import sys
import termios
import time
import unicodedata

LIMIT_SECONDS = 120
OUTPUT_LIMIT_BYTES = 2**20
TEMPLATE = Path(__file__).with_name("assets") / "terminal-ui-recording.sh"


def capture(argv, cwd, seconds, *, terminal=False, width=88, plain=True):
    env = dict(os.environ, COLUMNS=str(width))
    if plain:
        env["NO_COLOR"] = "1"
    reader, writer = pty.openpty() if terminal else os.pipe()
    proc = None
    output = bytearray()
    deadline = time.monotonic() + seconds
    try:
        try:
            if terminal:
                fcntl.ioctl(writer, termios.TIOCSWINSZ, struct.pack("HHHH", 24, width, 0, 0))
            proc = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                    stdout=writer, stderr=writer, start_new_session=True)
        finally:
            os.close(writer)
        while True:
            remaining = max(0, deadline - time.monotonic())
            if not select.select([reader], [], [], remaining)[0]:
                raise ValueError(f"{argv[-1]} did not finish within {seconds}s")
            try:
                chunk = os.read(reader, 16384)
            except OSError as exc:
                if not terminal or exc.errno != errno.EIO:
                    raise
                break  # Linux PTYs report EIO once their slave closes.
            if not chunk:
                break
            output.extend(chunk)
            if len(output) > OUTPUT_LIMIT_BYTES:
                raise ValueError(f"{argv[-1]} exceeded the output limit")
        status = proc.wait(timeout=max(0, deadline - time.monotonic()))
        return status, bytes(output)
    except subprocess.TimeoutExpired as exc:
        raise ValueError(f"{argv[-1]} did not finish within {seconds}s") from exc
    finally:
        os.close(reader)
        if proc is not None and proc.returncode is None:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait()


def usable(status, data, label):
    if status:
        message = data.decode("utf-8", "replace").strip().splitlines()
        diagnostic = f": {message[-1][:160]!r}" if message else ""
        raise ValueError(f"{label} exited {status}{diagnostic}")
    if not data.strip():
        raise ValueError(f"{label} produced no output")


def storyboard(data, width):
    for line in data.decode("utf-8").split("\n"):
        columns = 0
        for character in line:
            if unicodedata.category(character).startswith("C"):
                raise ValueError("storyboard contains a terminal control character")
            if not unicodedata.combining(character):
                columns += 2 if unicodedata.east_asian_width(character) in ("W", "F") else 1
        if columns > width:
            raise ValueError(f"storyboard exceeds {width} columns: {line!r}")


def verify(args):
    cwd = Path.cwd()
    run = ["sh", str(args.file.resolve())]
    for width in (48, 64, 88, 120):
        for take in [*args.takes, "all"]:
            status, data = capture([*run, take], cwd, args.seconds, width=width)
            usable(status, data, take)
            storyboard(data, width)
    status, data = capture([*run, "--no-delay", "all"], cwd, args.seconds, terminal=True)
    usable(status, data, "TTY storyboard")
    storyboard(data.replace(b"\r\n", b"\n"), 88)
    status, data = capture([*run, "--help"], cwd, args.seconds)
    usable(status, data, "--help")
    status, _ = capture([*run, "__unknown_view__"], cwd, args.seconds)
    if status != 2:
        raise ValueError(f"unknown view should exit 2, got {status}")
    for take in args.takes:
        status, data = capture([*run, "--once", take], cwd, args.seconds, terminal=True)
        usable(status, data, take)
        if b"\x1b[?25l" not in data or not data.endswith(b"\x1b[0m\x1b[?25h"):
            raise ValueError(f"{take}: playback did not hide and restore the cursor")
        print(f"Played {take} on a pseudo-terminal")
    print(f"PASS: {args.file}")


def relative_path(path, cwd):
    relative = path.absolute().relative_to(cwd).as_posix()
    if not re.fullmatch(r"[A-Za-z0-9_./-]+", relative) or ".." in Path(relative).parts:
        raise ValueError("use simple workspace-relative paths without spaces or '..'")
    return relative


def video(args):
    cwd = Path.cwd()
    source = relative_path(args.file, cwd)
    output = relative_path(args.output, cwd)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", args.take):
        raise ValueError("take names must start with a letter or digit and use only letters, digits, '_' or '-'")
    if args.output.suffix not in (".mp4", ".gif", ".webm"):
        raise ValueError("video output must end in .mp4, .gif or .webm")
    missing = [name for name in ("vhs", "ttyd", "ffmpeg", "ffprobe") if not shutil.which(name)]
    if missing:
        print(f"Missing video tools: {', '.join(missing)}. Install vhs, ttyd and ffmpeg with your package manager.", file=sys.stderr)
        return 3
    started = time.monotonic()
    status, data = capture(["sh", f"./{source}", "--once", args.take], cwd, LIMIT_SECONDS, terminal=True)
    usable(status, data, args.take)
    duration = args.seconds if args.seconds is not None else int(time.monotonic() - started) + 2
    tape = Path(output).with_suffix(".tape")
    tape_text = f'''# Run from the workspace root: vhs {tape}
Output "{output}"
Set Shell "bash"
Set FontSize 20
Set Width 1280
Set Height 440
Set Padding 28
Set TypingSpeed 0
Hide
Type "clear; COLUMNS=$(stty size | cut -d' ' -f2) sh './{source}' --once {args.take}; tput civis; sleep {duration + 2}"
Enter
Sleep 400ms
Show
Sleep {duration}s
'''
    args.output.parent.mkdir(parents=True, exist_ok=True)
    created = []
    try:
        for path, contents in ((Path(output), ""), (tape, tape_text)):
            with path.open("x", encoding="utf-8") as file:
                created.append(path)
                file.write(contents)
        status, data = capture(["vhs", str(tape)], cwd, duration + LIMIT_SECONDS, plain=False)
        if status:
            usable(status, data, "vhs")
        status, data = capture(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type",
                                "-of", "csv=p=0", f"./{output}"], cwd, 10)
        usable(status, data, "ffprobe")
        if b"video" not in data.splitlines():
            raise ValueError("export has no video stream")
    except (Exception, KeyboardInterrupt):
        for path in created:
            path.unlink(missing_ok=True)
        raise
    print(f"Recorded {output}; replay the tape with vhs {tape}")
    return 0


def seconds(value):
    if not re.fullmatch(r"[0-9]{1,3}", value) or not 1 <= int(value) <= 300:
        raise argparse.ArgumentTypeError("expected whole seconds between 1 and 300")
    return int(value)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    new = commands.add_parser("new")
    new.add_argument("output", type=Path)
    check = commands.add_parser("verify")
    check.add_argument("file", type=Path)
    check.add_argument("takes", nargs="+")
    check.add_argument("--seconds", type=seconds, default=LIMIT_SECONDS)
    export = commands.add_parser("video")
    export.add_argument("file", type=Path)
    export.add_argument("take")
    export.add_argument("output", type=Path)
    export.add_argument("--seconds", type=seconds)
    args = parser.parse_args()
    try:
        if args.command == "new":
            args.output.parent.mkdir(parents=True, exist_ok=True)
            with args.output.open("xb") as file:
                file.write(TEMPLATE.read_bytes())
            args.output.chmod(0o755)
            print(f"Created {args.output}")
        elif args.command == "verify":
            verify(args)
        else:
            return video(args)
    except (ValueError, OSError) as exc:
        print(f"{args.command}: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
