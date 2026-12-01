"""The questionnaire the agent answers before anything is measured, from the request and the repo.

Every answer is {"value": ..., "source": ...}. A source is `user: "<their words>"`, `repo: <file or file:line>`,
`measured: <what you ran>`, or `unknown`. An unknown answer that changes the plan becomes a question for the
person, asked in the same message as the extras.
"""

from __future__ import annotations

import re

ROUNDS = [
    {"name": "target", "questions": [
        {"id": "target", "ask": "What is being profiled?", "type": "choice",
         "choices": ["cli", "process", "server", "ui", "function", "build"],
         "help": "cli: a command that runs and exits. process: a long-running program. server: answers requests. "
                 "ui: an interactive screen. function: one function or library call. build: a build or test step."},
        {"id": "trigger", "ask": "Exactly how is it run or triggered?", "type": "text",
         "help": "The command, URL, or interaction, as you would type it."},
        {"id": "platforms", "ask": "Which platforms matter?", "type": "multi", "choices": ["macos", "linux", "windows"],
         "help": "Profile only on platforms you can run; say which others the result should cover."},
    ]},
    {"name": "symptom", "questions": [
        {"id": "symptoms", "ask": "What does the person see?", "type": "multi",
         "choices": ["slow", "spiky", "slower_over_time", "memory_grows", "high_cpu", "hangs", "heavy_io", "none"],
         "help": "Take these from the request and anything in the repo, such as an issue or a benchmark."},
        {"id": "question", "ask": "Which question must the profile answer?", "type": "choice",
         "choices": ["numbers", "compare", "why_slow", "capacity", "leak"],
         "help": "numbers: how fast is it. compare: did a change help. why_slow: where does the time go. "
                 "capacity: how much load it takes. leak: does it grow."},
        {"id": "compare_base", "ask": "For a comparison, what is it compared with?", "type": "text",
         "help": "A branch, commit, or version, such as main; \"none\" when nothing is compared."},
    ]},
    {"name": "conditions", "questions": [
        {"id": "start_state", "ask": "Cold start, warm, or both?", "type": "choice",
         "choices": ["cold", "warm", "both", "unknown"],
         "help": "Cold: the first run after a build, reboot, or cache drop. Warm: repeated runs."},
        {"id": "scale", "ask": "How much data or state, and does the problem depend on it?", "type": "text",
         "help": "Such as 50 sessions, a 4 MB file, or 10,000 records; say if it gets worse as it grows."},
        {"id": "grows_with_data", "ask": "Does its time or memory depend on how much data or state there is?",
         "type": "choice", "choices": ["yes", "no", "unknown"],
         "help": "yes when the code walks, loads, or scans something that builds up with use, such as saved sessions, "
                 "a cache, or a growing file. Cite the code."},
        {"id": "concurrency", "ask": "How many users, requests, or threads at once?", "type": "text",
         "help": "\"none\" for one at a time; a number or a rate such as 200 requests per second."},
        {"id": "build_mode", "ask": "Which build is measured?", "type": "text",
         "help": "The optimized build users get, unless the person asks otherwise. Name the exact flags."},
        {"id": "target_number", "ask": "Is there a number it must meet, and where does it come from?", "type": "text",
         "help": "Such as \"under 50 ms at p95, from the README\"; \"none\" when there is no target."},
    ]},
    {"name": "limits", "questions": [
        {"id": "may_install", "ask": "May profile install tools?", "type": "bool",
         "help": "Unknown means no: ask the person in the plan message if a planned kind needs an install."},
        {"id": "may_sudo", "ask": "May profile use sudo?", "type": "bool",
         "help": "Unknown means no."},
        {"id": "may_instrument", "ask": "May profile add timing code in a throwaway worktree?", "type": "bool",
         "help": "Never in the person's checkout."},
        {"id": "time_budget_minutes", "ask": "How long may profiling take, in minutes?", "type": "number",
         "help": "Unknown means 30."},
    ]},
]

SOURCE = re.compile(r'^(user: ".+"|repo: \S.*|measured: \S.*|unknown)$', re.S)


def round_questions(index: int) -> list:
    return ROUNDS[index]["questions"]


def check(index: int, answers: dict) -> list:
    """Problems with one round's answers; empty means accepted."""
    problems = []
    if not isinstance(answers, dict):
        return ["the answers must be one JSON object keyed by question id"]
    wanted = {q["id"]: q for q in round_questions(index)}
    for qid in answers:
        if qid not in wanted:
            problems.append(f"{qid}: not a question in this round ({', '.join(wanted)})")
    for qid, q in wanted.items():
        answer = answers.get(qid)
        if not isinstance(answer, dict) or "value" not in answer or "source" not in answer:
            problems.append(f"{qid}: missing; give {{\"value\": ..., \"source\": ...}}")
            continue
        value, source = answer["value"], str(answer["source"]).strip()
        if not SOURCE.match(source):
            problems.append(f'{qid}: the source must be user: "<their words>", repo: <file>, measured: <what you ran>, '
                            "or unknown")
            continue
        if value == "unknown":
            if source != "unknown":
                problems.append(f"{qid}: an unknown value has the source unknown")
            continue
        if source == "unknown":
            problems.append(f"{qid}: a known value needs its source; if you don't know it, the value is \"unknown\"")
            continue
        if q["type"] == "choice" and value not in q["choices"]:
            problems.append(f"{qid}: {value!r} is not one of {q['choices']}")
        elif q["type"] == "multi":
            values = value if isinstance(value, list) else None
            if not values or any(v not in q["choices"] for v in values):
                problems.append(f"{qid}: give a list from {q['choices']}")
        elif q["type"] == "bool" and not isinstance(value, bool):
            problems.append(f"{qid}: give true, false, or \"unknown\"")
        elif q["type"] == "number" and (isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0):
            problems.append(f"{qid}: give a positive number or \"unknown\"")
        elif q["type"] == "text" and not str(value).strip():
            problems.append(f"{qid}: empty; write \"none\" or \"unknown\" instead")
    return problems


def value(answers: dict, qid: str, default=None):
    """The answered value, or default for a missing or unknown answer."""
    answer = answers.get(qid) or {}
    got = answer.get("value", default)
    return default if got == "unknown" else got
