---
name: module
description: "Shape code as modules that talk only through small APIs: one job for each module, one front door file, the smallest public surface, and a clean folder. Use when you add a module, split a large file, or wire two parts together."
---

# Module

These steps shape new modules and new code. In a fix, keep the existing structure, and note what does not fit in the report.

1. One module, one job. Write the job in one sentence. If it needs "and", split the module.
2. Give it its own folder and a front door file with the same name, such as `src/core/<name>/<name>.zig`. Outside code imports only that file.
3. Other modules use it only through the front door's API. Never reach into its files, its fields, or its state.
4. Each piece of state has one owner, and each rule, list, or limit is defined in one place (`RULES.md` R1.8). Other code calls the owner. Code that only looks alike may stay separate; do not merge it across a module boundary.
5. Mark `pub` only what callers use. Everything else stays private to its file.
6. Pass in what it needs: the allocator, `std.Io`, the clock, and other services as arguments, never globals. Then tests can pass fakes.
7. Keep its decisions pure and its I/O at the edge, as pure-logic says.
8. Depend in one direction: the UI uses the core, not the other way. Do not add an import of `src/ui/` or `src/main.zig` from `src/core/`. Find cycles with the map skill (`map cycles`, `map modules`).
9. Write the API first: the inputs, the outputs, the errors, and who owns returned memory. Then write the code.
10. Put each file in its owner's folder, keep it small, and name it for what it holds, in `snake_case`. Tests sit in the file they test.
11. Guard the boundary with a `scripts/check-<name>-boundary.sh` like the existing ones, so CI fails when code reaches in.
