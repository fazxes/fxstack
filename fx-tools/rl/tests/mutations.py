"""Break one rl gate at a time in a copy of the tool, and fail if the tests still pass.

Run: python3 fx-tools/rl/tests/mutations.py
"""
import os
import shutil
import subprocess
import sys
import tempfile

TOOL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

MUTATIONS = [
    ("the quote must be in the session", "if not any(wanted in session_text(", "if False and not any(wanted in session_text("),
    ("the skill must exist", "if not skill_exists(skill, workspace_skill_dirs(workspaces)):", "if False:"),
    ("one session is not enough", "MIN_SESSIONS = 2", "MIN_SESSIONS = 1"),
    ("the person's correction is enough", "actionable = person or", "actionable = False or"),
    ("the new skill must pass every case", 's["new"] == s["total"] and s["new"] >= s["old"]', 's["new"] >= s["old"]'),
    ("the cases must catch the mistake", "return (bool(scores) and cases_catch_the_mistake(scores)", "return (bool(scores)"),
    ("the report waits for an eval or a skip", "    if waiting:\n", "    if False:\n"),
    ("reports are not the person's words", "if not text or text.startswith(NOT_HUMAN):", "if not text:"),
    ("records before the window are skipped", "if (record.get(\"ts\") or 0) < start_ms:\n            continue", "if False:\n            continue"),
    ("a repeated failing call is a retry", "if last_failed == (name, args):", "if False:"),
    ("evals bill the test lane only", 'key = os.environ.get("AI_GATEWAY_TEST_API_KEY")', 'key = os.environ.get("AI_GATEWAY_TEST_API_KEY") or os.environ.get("AI_GATEWAY_API_KEY")'),
    ("a rules notice is not a failure", "if data.get(\"status\") == \"failure\" and not preview.startswith(NOTICES):", "if data.get(\"status\") == \"failure\":"),
    ("a held action is its own kind", "if error.get(\"type\") == \"tool_review_held\" or error.get(\"held\"):", "if False:"),
    ("rework needs a rejection", "if user_turns > 1 and REWORK.search(text):", "if user_turns > 1 and CUES.search(text):"),
    ("two runs never share a folder", "while os.path.exists(os.path.join(rl_home(), \"runs\", run)):", "while False:"),
]


def main():
    survived = []
    env = {k: v for k, v in os.environ.items() if not k.startswith("RL_") and k != "AI_GATEWAY_TEST_API_KEY"}
    for name, old, new in MUTATIONS:
        with tempfile.TemporaryDirectory() as tmp:
            copy = os.path.join(tmp, "rl")
            shutil.copytree(TOOL, copy, ignore=shutil.ignore_patterns("__pycache__"))
            script = os.path.join(copy, "scripts", "rl.py")
            with open(script) as f:
                text = f.read()
            if text.count(old) != 1:
                print(f"broken mutation (text not found once): {name}")
                return 2
            with open(script, "w") as f:
                f.write(text.replace(old, new))
            run = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", os.path.join(copy, "tests")],
                                 capture_output=True, text=True, env=env)
            state = "killed" if run.returncode != 0 else "SURVIVED"
            print(f"{state:<9} {name}")
            if run.returncode == 0:
                survived.append(name)
    if survived:
        print(f"{len(survived)} mutation(s) survived: the tests miss those gates")
        return 1
    print(f"all {len(MUTATIONS)} mutations killed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
