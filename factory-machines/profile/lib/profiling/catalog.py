"""Every kind of profiling profile knows, how deep each goes, and how it is captured on each OS.

capture says who takes the evidence:
- timed: the script runs the command n times and keeps every sample;
- compared: the script runs base and head commands interleaved;
- load: the script sends HTTP requests at a fixed rate and times each from its intended send time;
- series: the script samples a process's memory, threads, and open files over time;
- tool: the script runs the OS profiler on a process;
- record: the agent runs the tool and hands the file to `profile record`, which hashes it.
"""

LEVELS = {
    1: "wall time",
    2: "process resources",
    3: "the app's own traces",
    4: "CPU and heap profilers",
    5: "syscalls and waiting",
    6: "kernel and hardware counters",
}

# What a level needs beyond running your own processes, per OS. Missing means nothing extra.
PERMISSION = {
    "darwin": {
        5: "sudo for fs_usage and spindump; Instruments' System Trace runs without it but records no arguments",
        6: "sudo for powermetrics; DTrace and dtruss are limited while System Integrity Protection is on",
    },
    "linux": {
        4: "perf may need kernel.perf_event_paranoid lowered, which is a system change",
        5: "root for bpftrace and perf trace; strace works on your own processes",
        6: "root, and a kernel with the counters exposed",
    },
}

KINDS = {
    "latency": {
        "name": "latency spread",
        "answers": "how long one run takes, and how bad the slow runs get",
        "level": 1, "slows": False, "capture": "timed",
    },
    "cold_warm": {
        "name": "cold vs warm start",
        "answers": "how much the first run costs compared with later runs",
        "level": 1, "slows": False, "capture": "timed",
    },
    "load": {
        "name": "latency under load",
        "answers": "how latency holds up at a given request rate",
        "level": 1, "slows": False, "capture": "load",
    },
    "before_after": {
        "name": "before vs after",
        "answers": "whether a change made it faster or slower, beyond noise",
        "level": 1, "slows": False, "capture": "compared",
    },
    "frames": {
        "name": "frame time",
        "answers": "how long input takes to reach the screen, and how often frames stutter",
        "level": 3, "slows": False, "capture": "record",
    },
    "memory": {
        "name": "memory growth",
        "answers": "peak memory, and whether memory keeps growing while it runs",
        "level": 2, "slows": False, "capture": "series",
        "tools": {"darwin": ["footprint <pid>", "leaks <pid>", "heap <pid>", "vmmap --summary <pid>"],
                  "linux": ["heaptrack <cmd>", "valgrind --tool=massif <cmd>"]},
    },
    "resources": {
        "name": "threads, open files, child processes",
        "answers": "whether threads, files, or processes are left behind or keep growing",
        "level": 2, "slows": False, "capture": "series",
    },
    "cpu": {
        "name": "CPU sampling",
        "answers": "which functions the time is spent in",
        "level": 4, "slows": True, "capture": "tool",
        "tools": {"darwin": ["sample <pid> <seconds> -file <out>",
                             "xctrace record --template 'Time Profiler' --launch -- <cmd>"],
                  "linux": ["perf record -F 99 -g -p <pid> -o <out> -- sleep <seconds>"]},
    },
    "offcpu": {
        "name": "waiting (off-CPU)",
        "answers": "where time goes while it waits on disk, network, locks, or sleep",
        "level": 5, "slows": True, "capture": "tool",
        "tools": {"darwin": ["sample <pid> <seconds> -file <out> (blocked threads show their waits)",
                             "spindump <pid> <seconds> -file <out> (sudo)"],
                  "linux": ["offcputime from bcc (root)", "perf sched record (root)"]},
    },
    "io": {
        "name": "disk and network I/O",
        "answers": "which reads, writes, and requests it makes, and how long they take",
        "level": 5, "slows": True, "capture": "record",
        "tools": {"darwin": ["sudo fs_usage -w -f filesys <pid>", "xctrace record --template 'File Activity'"],
                  "linux": ["strace -f -e trace=file,read,write,network -T <cmd>", "iostat -x 1"]},
    },
    "syscalls": {
        "name": "system calls",
        "answers": "which system calls it makes, how many, and how long they take",
        "level": 5, "slows": True, "capture": "record",
        "tools": {"darwin": ["xctrace record --template 'System Trace' (counts and times, no arguments)",
                             "dtruss is limited while System Integrity Protection is on"],
                  "linux": ["strace -c -f <cmd>", "perf trace -s <cmd> (root)"]},
    },
    "contention": {
        "name": "lock contention and scheduling",
        "answers": "whether threads wait on each other or on the scheduler",
        "level": 5, "slows": True, "capture": "record",
        "tools": {"darwin": ["xctrace record --template 'System Trace' (thread states)"],
                  "linux": ["perf lock record (root)", "perf sched latency (root)"]},
    },
}

TIMING_KINDS = {k for k, v in KINDS.items() if v["capture"] in ("timed", "compared", "load")}
# Kinds whose evidence is a distribution of times, so they carry percentiles and run counts.
PERCENTILE_KINDS = TIMING_KINDS | {"frames"}


def permission(level: int, os_name: str):
    """What the level needs on this OS beyond running your own processes, or None."""
    return PERMISSION.get(os_name, {}).get(level)
