"""Thanks for outside contributors: authors of PRs merged since the last release, with their X handles."""

from __future__ import annotations

import re
import shutil

from .base import PostError, run_cmd


def _join(names: list) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " & " + names[-1]


def thanks(checkout: str, since: str, until: str, maintainers) -> str:
    """'Thanks to @a, b & c' for every outside PR author merged in since..until, or '' when there are none.

    Maintainers and bots are skipped. A contributor whose GitHub profile names an X account is shown as @handle,
    anyone else by their GitHub login.
    """
    if shutil.which("gh") is None:
        raise PostError("credits need the GitHub CLI (gh), signed in to the repo's host")
    log = run_cmd(["git", "-C", checkout, "log", "--first-parent", "--merges", "--format=%s", f"{since}..{until}"])
    skip = {m.lower() for m in maintainers}
    logins = []
    for number in re.findall(r"Merge pull request #(\d+)", log):
        login = run_cmd(["gh", "pr", "view", number, "--json", "author", "--jq", ".author.login"], cwd=checkout).strip()
        if not login or login.lower() in skip or login.endswith("[bot]") or login.startswith("app/"):
            continue
        if login not in logins:
            logins.append(login)
    names = []
    for login in logins:
        handle = run_cmd(["gh", "api", f"users/{login}", "--jq", ".twitter_username // empty"], cwd=checkout).strip()
        names.append(f"@{handle}" if handle else login)
    return "Thanks to " + _join(names) if names else ""
