---
name: threat
description: "Check a change for security holes: untrusted input that gains authority, leaked secrets, and permission bypasses. Use when a change touches tools, permissions, MCP, ACP, sessions, config, credentials, or anything that reads outside text."
---

# Threat

1. List every input the change reads that fx did not write: repo files, `.fx.json`, skills, tool output, web pages, MCP results, model output, ACP messages, saved sessions, and terminal input.
2. For each input, ask what it could make fx do. It may propose an action, but it never grants one (`RULES.md` R4.4).
3. Attack each boundary with a test:
   - text in a file or a tool output that tells the agent to run a command or send data;
   - escape sequences in names and output (R4.6);
   - a path with `..` or a symlink that points outside the workspace;
   - a huge, broken, or slow MCP or ACP reply;
   - a failed or unavailable permission review, which must deny (R4.2);
   - a subagent or MCP tool that asks for more than its session has (R4.3).
4. Look for leaks: put a known fake token in, run the flow, then search the logs, traces, session files, and stderr for it (R4.8).
5. Check that every new action goes through `src/core/permissions/permissions.zig` (R4.1).
6. Run `scripts/check-public-surface.sh`.
7. Report each boundary, the attack, and the result. A hole is a bug: it gets a failing test and a fix before it ships. A decoder of outside bytes also gets fuzz.
