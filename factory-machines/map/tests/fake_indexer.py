"""A stand-in SCIP indexer for tests: copies a fixture index to the output path and records the run.

fake_indexer.py <fixture index> <out> <marker file>
Exits 1 without writing when a file named `fail` sits next to the marker, printing that file's text (or a line
saying it failed on purpose).
"""
import os
import shutil
import sys

index, out, marker = sys.argv[1:4]
with open(marker, "a") as f:
    f.write(os.getcwd() + "\n")
fail = os.path.join(os.path.dirname(marker), "fail")
if os.path.exists(fail):
    sys.stderr.write(open(fail).read() or "indexing failed on purpose\n")
    sys.exit(1)
shutil.copy(index, out)
