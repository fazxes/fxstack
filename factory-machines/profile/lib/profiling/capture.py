"""The evidence profile takes itself: timed runs, interleaved comparisons, fixed-rate load, resource series, the
OS profiler, and the noise probe. Every sample is kept; slow runs and failures stay in the data."""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
import threading
import time
import http.client
import urllib.parse

from .base import ProfileError, have, run
from . import stats


SHELL_SYNTAX = set("|&;<>()$`*?[]{}~!\n")  # quotes and backslashes are fine: shlex splits them


def argv_for(cmd: str):
    """The command as an argument list, run directly; None when it needs a shell (pipes, globs, redirects,
    variables). A shell costs a few milliseconds per run, which can be more than a fast command itself."""
    if any(ch in SHELL_SYNTAX for ch in cmd):
        return None
    try:
        args = shlex.split(cmd)
    except ValueError:
        return None
    if not args or "=" in args[0]:
        return None
    return args


def _one(cmd: str, cwd: str, timeout: float, env=None) -> dict:
    """Runs one command and returns its wall time and its own CPU time and peak memory."""
    args = argv_for(cmd)
    start = time.perf_counter_ns()
    proc = subprocess.Popen(args if args else cmd, shell=args is None, cwd=cwd, env=env, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL)
    killed = []
    timer = threading.Timer(timeout, lambda: (killed.append(True), proc.kill()))
    timer.start()
    try:
        _, status, usage = os.wait4(proc.pid, 0)  # blocks until exit: no polling delay in the timing
    finally:
        timer.cancel()
    wall = (time.perf_counter_ns() - start) / 1e6
    proc.returncode = 0  # reaped here; keep Popen from waiting again
    if killed:
        return {"ms": wall, "exit": "timeout", "user_ms": usage.ru_utime * 1000, "sys_ms": usage.ru_stime * 1000,
                "maxrss_kb": _rss_kb(usage.ru_maxrss)}
    code = os.waitstatus_to_exitcode(status) if hasattr(os, "waitstatus_to_exitcode") else status >> 8
    return {"ms": wall, "exit": code, "user_ms": usage.ru_utime * 1000, "sys_ms": usage.ru_stime * 1000,
            "maxrss_kb": _rss_kb(usage.ru_maxrss)}


def _rss_kb(maxrss: int) -> int:
    return maxrss // 1024 if sys.platform == "darwin" else maxrss  # macOS reports bytes, Linux kilobytes


def timed(cmd: str, cwd: str, runs: int, warmups: int, prep: str = "", timeout: float = 600, env=None) -> list:
    """Runs cmd `runs` times after `warmups` untimed runs; prep runs untimed before every run (for cold starts)."""
    for _ in range(warmups):
        _one(cmd, cwd, timeout, env)
    samples = []
    for i in range(runs):
        if prep:
            subprocess.run(prep, shell=True, cwd=cwd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        sample = _one(cmd, cwd, timeout, env)
        sample["i"] = i
        samples.append(sample)
    return samples


def compared(base: str, head: str, cwd: str, runs: int, warmups: int, timeout: float = 600, env=None) -> list:
    """Runs base and head interleaved, alternating which goes first, so drift hits both sides alike."""
    for _ in range(warmups):
        _one(base, cwd, timeout, env)
        _one(head, cwd, timeout, env)
    samples = []
    for i in range(runs):
        order = [("base", base), ("head", head)] if i % 2 == 0 else [("head", head), ("base", base)]
        for side, cmd in order:
            sample = _one(cmd, cwd, timeout, env)
            sample.update(i=i, side=side)
            samples.append(sample)
    return samples


def wait_until(deadline: float) -> None:
    """Sleeps until perf_counter() reaches deadline. A long time.sleep can wake about 10 ms late (macOS coalesces
    timers to save power), so it sleeps to 15 ms before, then in steps of at most a millisecond."""
    while True:
        left = deadline - time.perf_counter()
        if left <= 0:
            return
        time.sleep(left - 0.015 if left > 0.02 else min(left, 0.001))


def load(url: str, rate: float, seconds: float, timeout: float = 30, workers: int = 64) -> list:
    """Sends GET requests at a fixed rate and times each from when it should have been sent, so a slow period
    delays the requests behind it and shows in their latency (no coordinated omission). Each sample also keeps
    lag_ms, how late the client itself sent it, so a client that can't keep its schedule isn't read as a slow
    server."""
    if rate <= 0 or seconds <= 0:
        raise ProfileError("load needs a positive --rate (requests per second) and --seconds")
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ProfileError(f"load needs an http:// or https:// URL, got {url!r}")
    connection = http.client.HTTPSConnection if parts.scheme == "https" else http.client.HTTPConnection
    path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
    total = int(rate * seconds)
    interval = 1.0 / rate
    begin = time.perf_counter() + 0.2
    samples, lock, next_index = [], threading.Lock(), [0]

    def worker():
        while True:
            with lock:
                i = next_index[0]
                if i >= total:
                    return
                next_index[0] += 1
            intended = begin + i * interval
            wait_until(intended)
            status = 0
            sent = time.perf_counter()
            conn = connection(parts.hostname, parts.port, timeout=timeout)
            try:
                conn.request("GET", path)
                response = conn.getresponse()
                response.read()
                status = response.status
            except Exception as err:  # noqa: BLE001 - every failure stays in the data
                status = type(err).__name__
            finally:
                conn.close()
            done = time.perf_counter()
            with lock:
                # ms: from the intended send time (what a user waits). service_ms: from the actual send.
                samples.append({"i": i, "ms": (done - intended) * 1000, "service_ms": (done - sent) * 1000,
                                "lag_ms": (sent - intended) * 1000, "status": status})

    threads = [threading.Thread(target=worker, daemon=True) for _ in range(min(workers, max(1, total)))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return sorted(samples, key=lambda s: s["i"])


def client_lag(rows: list):
    """(p95 lag, service median) in ms when the client sent late enough to distort the result, else None:
    a p95 lag above 1 ms and above a tenth of the server's own median time."""
    lags = [r["lag_ms"] for r in rows if "lag_ms" in r]
    service = [r["service_ms"] for r in rows if "service_ms" in r]
    if not lags or not service:
        return None
    lag, median = stats.percentile(lags, 0.95), stats.percentile(service, 0.5)
    return (lag, median) if lag > max(1.0, 0.1 * median) else None


def _proc_stats(pid: int) -> dict:
    """RSS, threads, and open files of one process, from ps and lsof, which every Unix has."""
    rss = run(["ps", "-o", "rss=", "-p", str(pid)]).stdout.strip()
    if not rss:
        return {}
    if sys.platform == "darwin":
        threads = max(0, len(run(["ps", "-M", "-p", str(pid)]).stdout.strip().splitlines()) - 1)
    else:
        threads = int((run(["ps", "-o", "nlwp=", "-p", str(pid)]).stdout.strip() or "0"))
    files = max(0, len(run(["lsof", "-p", str(pid)]).stdout.strip().splitlines()) - 1) if have("lsof") else -1
    children = len(run(["pgrep", "-P", str(pid)]).stdout.split()) if have("pgrep") else -1
    return {"rss_kb": int(rss), "threads": threads, "files": files, "children": children}


def series(pid: int, seconds: float, every: float) -> list:
    """Samples a running process every `every` seconds for `seconds`; stops early if it exits."""
    out, begin = [], time.monotonic()
    while time.monotonic() - begin <= seconds:
        got = _proc_stats(pid)
        if not got:
            break
        got["t"] = round(time.monotonic() - begin, 3)
        out.append(got)
        time.sleep(every)
    if not out:
        raise ProfileError(f"process {pid} isn't running; start the workload first, then capture it")
    return out


def tool(kind: str, pid: int, seconds: int, out_path: str) -> str:
    """Runs the OS sampler on a running process and returns the command it ran."""
    if sys.platform == "darwin":
        cmd = ["sample", str(pid), str(seconds), "-file", out_path]
    elif have("perf"):
        cmd = ["perf", "record", "-F", "99", "-g", "-p", str(pid), "-o", out_path, "--", "sleep", str(seconds)]
    else:
        raise ProfileError(f"no CPU sampler here: install perf, or run your own profiler and use `profile record {kind}`")
    proc = run(cmd, timeout=seconds + 120)
    if proc.returncode != 0 or not os.path.exists(out_path):
        raise ProfileError(f"{shlex.join(cmd)} failed: {(proc.stderr or proc.stdout).strip()[:300]}")
    return shlex.join(cmd)


def probe(rounds: int = 30) -> dict:
    """Times a fixed tiny CPU workload; how much the middle of its runs varies says how noisy the machine is now.
    Ten runs swung from 4% to 12% on one busy machine; thirty, trimmed, held steady."""
    def work():
        total = 0
        for i in range(200_000):
            total += i * i
        return total

    work()
    times = []
    for _ in range(rounds):
        start = time.perf_counter()
        work()
        times.append((time.perf_counter() - start) * 1000)
    return {"ms": times, "variation": stats.trimmed_variation(times), "raw_variation": stats.variation(times),
            "load": list(os.getloadavg()) if hasattr(os, "getloadavg") else []}


def write_jsonl(path: str, rows: list) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row) + "\n")


def read_jsonl(path: str) -> list:
    with open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]
