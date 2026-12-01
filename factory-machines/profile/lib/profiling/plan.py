"""From the request and the questionnaire to the plan the person confirms. Fixed rules: the same answers always
give the same plan."""

from __future__ import annotations

import re

from . import catalog, questions, stats

DEFAULT_PERCENTILES = [0.5, 0.9, 0.95]

# Explicit asks in the request. Words that only describe the target, such as "startup", ask for nothing.
ASK_WORDS = [
    ("before_after", r"\b(faster|slower) than\b|\bcompare|\bversus\b|\bvs\.?\s|\bbefore and after\b|\bregress"),
    ("load", r"\bunder load\b|\bthroughput\b|\brps\b|\brequests per second\b|\bload test"),
    ("cold_warm", r"\bcold\b|\bwarm\b"),
    ("memory", r"\bmemory\b|\bleak|\brss\b|\bheap\b"),
    ("cpu", r"\bcpu\b|\bflame ?graph|\bhot ?(path|spot)s?\b"),
    ("syscalls", r"\bsys ?calls?\b"),
    ("io", r"\bi/o\b|\bdisk (reads|writes|usage)\b"),
    ("frames", r"\bframes?\b|\bfps\b|\bjank\b|\bstutter"),
    ("offcpu", r"\boff-?cpu\b"),
    ("contention", r"\bcontention\b"),
]
PERCENTILE = re.compile(r"\bp(\d{1,2}(?:\.\d+)?)\b", re.I)


def parse_asked(request: str) -> dict:
    """The kinds and percentiles the request names."""
    text = request.lower()
    percentiles = sorted({float(m.group(1)) / 100 for m in PERCENTILE.finditer(text) if 0 < float(m.group(1)) < 100})
    if re.search(r"\bmedian\b", text) and 0.5 not in percentiles:
        percentiles = sorted(percentiles + [0.5])
    kinds = [kind for kind, pattern in ASK_WORDS if re.search(pattern, text)]
    return {"kinds": kinds, "percentiles": percentiles, "max": bool(re.search(r"\bmax(imum)?\b", text))}


def _core(question: str) -> list:
    """What the question itself needs when the request names nothing to measure."""
    return {"numbers": ["latency"], "compare": ["before_after"], "why_slow": ["latency", "cpu"],
            "capacity": ["load"], "leak": ["memory", "resources"]}.get(question, ["latency"])


def extras_for(answers: dict, taken: set) -> list:
    """(id, kind, why) for every extra the rules add beyond what is already planned."""
    target = questions.value(answers, "target")
    symptoms = set(questions.value(answers, "symptoms") or [])
    question = questions.value(answers, "question")
    start = questions.value(answers, "start_state", "unknown")
    concurrency = str(questions.value(answers, "concurrency", "unknown")).strip().lower()
    out = []

    def add(extra_id, kind, why):
        if extra_id not in taken and extra_id not in {e[0] for e in out}:
            out.append((extra_id, kind, why))

    if "spiky" in symptoms:
        add("tail", "latency", "it's spiky, and spikes hide above p95: add p99 and max, with the runs they need")
    if "load" in taken:
        add("tail", "latency", "under load, queueing and stalls show up above p95: add p99 and max, with the "
                               "requests they need")
    if symptoms & {"slower_over_time", "memory_grows"}:
        add("memory", "memory", "it gets worse over time, which one-size percentiles can't show: track memory growth")
        add("resources", "resources", "growth often comes from threads, open files, or processes left behind")
        add("scale", "latency", "time it at three sizes of data or state, to see whether it grows with them")
    if questions.value(answers, "grows_with_data") == "yes":
        add("scale", "latency", "its work depends on how much data there is: time it at three sizes, from empty to "
                                "heavy")
    if question == "compare":
        add("before_after", "before_after", "a comparison needs both sides built the same way, run interleaved, "
                                            "with an interval on the difference, or noise looks like a gain")
    if question == "why_slow" or "high_cpu" in symptoms:
        add("cpu", "cpu", "percentiles say how slow, not where the time goes: sample the CPU")
    if "hangs" in symptoms:
        add("offcpu", "offcpu", "a hang is waiting, not computing: capture where it waits")
    if "heavy_io" in symptoms:
        add("io", "io", "heavy I/O shows up as waiting: capture its reads, writes, and requests")
    if target in ("cli", "process") and start == "unknown" and question != "why_slow":  # "why" asks where, not when
        add("cold_warm", "cold_warm", "the first run after a build or cache drop usually costs more than warm runs, "
                                      "and the request didn't say which")
    if target == "server" and (question == "capacity" or concurrency not in ("none", "unknown", "1", "")):
        add("load", "load", "under load, latency must come from requests sent at a fixed rate; a client that waits "
                            "for each reply hides the slow periods")
    if target == "ui":
        add("frames", "frames", "for a screen, the latency people feel is input to updated frame")
    return out


def runs_for(percentiles: list, floor: int) -> int:
    return max([floor] + [stats.min_samples(q) for q in percentiles])


def build(request: str, answers: dict, os_name: str, floor: int = 30) -> dict:
    asked = parse_asked(request)
    kinds = asked["kinds"] or _core(questions.value(answers, "question", "numbers"))
    if asked["percentiles"] and not set(kinds) & catalog.PERCENTILE_KINDS:
        kinds = ["latency"] + kinds
    # "Why is it slow" needs where the time goes; the median says how slow, and the spread wasn't asked for.
    question = questions.value(answers, "question", "numbers")
    percentiles = asked["percentiles"] or ([0.5] if question == "why_slow" else DEFAULT_PERCENTILES)
    items = [{"id": k, "kind": k, "why": "asked" if asked["kinds"] or asked["percentiles"] else "what the question needs"}
             for k in kinds]
    extras = [{"id": i, "kind": k, "why": why} for i, k, why in extras_for(answers, set(kinds))]
    plan = {"asked": items, "extras": extras, "percentiles": percentiles, "max": asked["max"], "os": os_name,
            "floor": floor}
    plan["runs"] = runs_for(percentiles, floor)
    plan["tail_runs"] = runs_for(sorted(set(percentiles) | {0.99}), floor)
    plan["permissions"] = _permissions(items + extras, answers, os_name)
    return plan


def _permissions(items: list, answers: dict, os_name: str) -> list:
    """What the person must allow for the planned kinds on this OS, given the limits answered."""
    out = []
    may_sudo = questions.value(answers, "may_sudo", False) is True
    for item in items:
        level = catalog.KINDS[item["kind"]]["level"]
        need = catalog.permission(level, os_name)
        if need and not may_sudo:
            out.append(f"{item['id']} (level {level}, {catalog.LEVELS[level]}) needs: {need}")
    return out


def _pct(qs: list) -> str:
    return ", ".join(f"p{q * 100:g}" for q in qs)


def message(plan: dict, trigger: str) -> str:
    """The exact message for the person: what they asked, what else it needs and why, and the one question."""
    asked = plan["asked"]
    what = [f"{catalog.KINDS[i['kind']]['name']}" + (f" ({_pct(plan['percentiles'])}"
                                                      + (", max" if plan["max"] else "") + ")"
                                                      if i["kind"] in catalog.PERCENTILE_KINDS else "")
            for i in asked]
    lines = [f"You asked for: {'; '.join(what)} of `{trigger}`, {plan['runs']} runs each."]
    if plan["extras"]:
        lines.append("It also needs:")
        for n, extra in enumerate(plan["extras"], 1):
            extra_runs = f" ({plan['tail_runs']} runs)" if extra["id"] == "tail" else ""
            lines.append(f"{n}. {extra['id']}{extra_runs}: {extra['why']}.")
        lines.append("Should I do them too, or stick with what you asked?")
    else:
        lines.append("Nothing else is needed for this question. Go ahead?")
    for need in plan["permissions"]:
        lines.append(f"Needs your OK: {need}.")
    return "\n".join(lines)


def lock(plan: dict, take: str) -> list:
    """The items the run must capture: what was asked, plus the extras the person took."""
    ids = {e["id"] for e in plan["extras"]}
    if take == "all":
        chosen = ids
    elif take == "asked":
        chosen = set()
    else:
        chosen = {t.strip() for t in take.split(",") if t.strip()}
        unknown = chosen - ids
        if unknown:
            raise ValueError(f"not extras in this plan: {', '.join(sorted(unknown))}; choose from {', '.join(sorted(ids))}")
    tail = "tail" in chosen
    percentiles = sorted(set(plan["percentiles"]) | ({0.99} if tail else set()))
    items = []
    for item in plan["asked"] + [e for e in plan["extras"] if e["id"] in chosen and e["id"] != "tail"]:
        locked_item = dict(item)
        if item["kind"] in catalog.PERCENTILE_KINDS:
            locked_item["percentiles"] = percentiles
            locked_item["runs"] = runs_for(percentiles, plan["floor"])
            locked_item["max"] = plan["max"] or tail
        items.append(locked_item)
    return items
