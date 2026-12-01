#!/usr/bin/env python3
"""A stand-in for the GitHub CLI in tests.

FAKE_GH_DIR holds responses.json, a list of [substring, stdout, exit code]. The first entry whose substring is in
the joined arguments answers the call. Every call is appended to calls.log, one per line, so a test can see
exactly what the machine asked GitHub to do.
"""

import json
import os
import sys

folder = os.environ["FAKE_GH_DIR"]
args = " ".join(sys.argv[1:])
with open(os.path.join(folder, "calls.log"), "a") as handle:
    handle.write(args + "\n")
with open(os.path.join(folder, "responses.json")) as handle:
    responses = json.load(handle)
for needle, out, code in responses:
    if needle in args:
        sys.stdout.write(out)
        sys.exit(code)
sys.stderr.write(f"fake gh: no response for: {args}\n")
sys.exit(1)
