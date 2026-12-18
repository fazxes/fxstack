// Tests for the check script and its checks. Run: node --test tests/check.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const C = require("../lib/checks.js");
const here = path.dirname(fileURLToPath(import.meta.url));
const skillDir = path.resolve(here, "..");
const stackDir = path.resolve(skillDir, "..");
const bin = path.join(skillDir, "bin", "check");

const diffOf = (file, rows) => `diff --git a/${file} b/${file}\n--- a/${file}\n+++ b/${file}\n@@ -1,1 +1,${rows.length} @@\n${rows.join("\n")}\n`;
const run = (diff, newFiles, checks, models = []) => C.analyze(diff, newFiles, { checks, models }).map((f) => f.check);

test("the bare-catch check finds a new catch {} without a comment, and accepts one with a reason", () => {
  assert.deepEqual(run(diffOf("src/a.zig", ["+fn f() void {", "+    g() catch {};", "+}"]), [], ["bare-catch"]), ["bare-catch"]);
  assert.deepEqual(run(diffOf("src/a.zig", ["+fn f() void {", "+    // The socket may be gone; closing twice is safe.", "+    g() catch {};", "+}"]), [], ["bare-catch"]), []);
  assert.deepEqual(run(diffOf("src/a.zig", ["+    g() catch {}; // closing twice is safe"]), [], ["bare-catch"]), []);
  assert.deepEqual(run(diffOf("src/a.zig", [" fn f() void {", "     g() catch {};", " }"]), [], ["bare-catch"]), [], "an old catch is not new");
});

test("the sleep checks tell test code from product code", () => {
  assert.deepEqual(run(diffOf("tests/e2e/a.test.ts", ["+  await Bun.sleep(500);"]), [], ["test-sleep"]), ["test-sleep"]);
  assert.deepEqual(run(diffOf("src/a.zig", [" test \"waits\" {", "+    try io.sleep(.fromMilliseconds(5), .real);", " }"]), [], ["test-sleep"]), ["test-sleep"]);
  const product = diffOf("src/a.zig", [" pub fn backoff() void {", "+    io.sleep(delay, .real) catch return;", " }"]);
  assert.deepEqual(run(product, [], ["test-sleep"]), [], "product code is not test code");
  assert.deepEqual(run(product, [], ["new-sleep"]), ["new-sleep"], "but a new wait needs a reason");
  const testThenFn = [" test \"retries\" {", "     try retry();", " }", " fn backoff() void {", "+    io.sleep(delay, .real) catch return;", " }"];
  assert.deepEqual(run(diffOf("src/a.zig", testThenFn), [], ["test-sleep"]), [], "a function after a test block is not test code");
  assert.deepEqual(run("", [{ path: "tests/e2e/b.test.ts", text: "test('x', async () => {\n  setTimeout(done, 10);\n});" }], ["test-sleep"]), ["test-sleep"]);
});

test("the removed-assert check finds a dropped assertion but not a moved one", () => {
  assert.deepEqual(run(diffOf("tests/e2e/a.test.ts", ["-  expect(rows).toEqual(7);", "+  const n = rows;"]), [], ["removed-assert"]), ["removed-assert"]);
  const moved = diffOf("tests/e2e/a.test.ts", ["-  expect(rows).toEqual(7);"]) + diffOf("tests/e2e/b.test.ts", ["+  expect(rows).toEqual(7);"]);
  assert.deepEqual(run(moved, [], ["removed-assert"]), []);
});

test("the scratch-file check finds temporary files in the change", () => {
  assert.deepEqual(run("", [{ path: "tests/e2e/tmp-2089-drive.test.ts", text: "x" }], ["scratch-file"]), ["scratch-file"]);
  assert.deepEqual(run("", [{ path: "tests/e2e/drive.test.ts", text: "x" }], ["scratch-file"]), []);
});

test("the model-weakened check finds removed configs and checks of a model, but not a changed or a commented line", () => {
  assert.deepEqual(run(diffOf("tests/tla/acp/MCAcp.cfg", ["-INVARIANT NoLostApproval", " INVARIANT TypeOk"]), [], ["model-weakened"]), ["model-weakened"]);
  assert.deepEqual(run(diffOf("tests/tla/acp/check.sh", ["-AcpPermissionModes mutant-skip-review ReviewedBeforeRun", " EOF"]), [], ["model-weakened"]), ["model-weakened"]);
  assert.deepEqual(run(diffOf("tests/tla/acp/MCAcp.cfg", ["-INVARIANT NoLostApproval", "+INVARIANT NoLostApproval"]), [], ["model-weakened"]), []);
  assert.deepEqual(run(diffOf("tests/tla/acp/MCAcp.cfg", ["-\\* an old note"]), [], ["model-weakened"]), []);
  assert.deepEqual(run(diffOf("src/acp/x.cfg", ["-INVARIANT X"]), [], ["model-weakened"]), [], "outside tests/tla/");
});

const readme = [
  "| Folder | What it models | Checker |",
  "|---|---|---|",
  "| `acp/` | The ACP permission modes (`src/acp/`). | `acp/check.sh` |",
  "| `terminal/` | The shell snapshot owner (`src/core/terminal/shell_snapshot.zig`). | `terminal/check.sh` |",
  "| `cli/` | The launch selection. | `cli/check.sh` |",
  "| `drivers/` | Bun drivers (`src/core/recovery/recovery.zig`). | bun test |",
].join("\n");

test("modelAreas reads each model's source paths from tests/tla/README.md and skips rows that are not models", () => {
  assert.deepEqual(C.modelAreas(readme), [{ area: "acp", paths: ["src/acp/"] }, { area: "terminal", paths: ["src/core/terminal/shell_snapshot.zig"] }]);
});

test("the model-covered check flags modeled code that changed while its model did not", () => {
  const models = C.modelAreas(readme);
  const cov = (diff) => C.analyze(diff, [], { checks: ["model-covered"], models });
  const snap = cov(diffOf("src/core/terminal/shell_snapshot.zig", ["+const x = 1;"]));
  assert.deepEqual(snap.map((f) => f.check), ["model-covered"]);
  assert.match(snap[0].text, /tests\/tla\/terminal\/ describes src\/core\/terminal\/shell_snapshot\.zig/);
  assert.deepEqual(cov(diffOf("src/acp/prompt.zig", ["+const x = 1;"])).map((f) => f.check), ["model-covered"], "a folder row covers its files");
  assert.deepEqual(cov(diffOf("src/core/terminal/shell_snapshot.zig", ["+const x = 1;"]) + diffOf("tests/tla/terminal/ShellSnapshot.tla", ["+Next == TRUE"])), [], "the model changed too");
  assert.deepEqual(cov(diffOf("src/core/terminal/shell_resolver.zig", ["+const x = 1;"])), [], "not a modeled file");
  assert.deepEqual(cov(diffOf("src/core/recovery/recovery.zig", ["+const x = 1;"])), [], "the drivers row is not a model");
});

test("analyze runs every check when none are named", () => {
  const all = run(diffOf("src/a.zig", ["+fn f() void {", "+    g() catch {};", "+}"]), [{ path: "tmp-x.txt", text: "x" }], undefined);
  assert.deepEqual(all.sort(), ["bare-catch", "scratch-file"]);
});

test("bin/check reports the change in a checkout, with the model map and the right exit codes", () => {
  const check = (repo) => {
    try { return { code: 0, out: execFileSync("node", [bin, "--repo", repo], { encoding: "utf8" }) }; }
    catch (e) { return { code: e.status, out: `${e.stdout}${e.stderr}` }; }
  };
  const repo = fs.mkdtempSync(path.join(os.tmpdir(), "check-repo-"));
  const g = (...a) => execFileSync("git", ["-C", repo, ...a], { encoding: "utf8" });
  g("init", "-q"); g("config", "user.email", "t@example.com"); g("config", "user.name", "t");
  fs.mkdirSync(path.join(repo, "src")); fs.mkdirSync(path.join(repo, "tests", "tla", "core"), { recursive: true });
  fs.writeFileSync(path.join(repo, "src", "a.zig"), "fn f() void {}\n");
  fs.writeFileSync(path.join(repo, "tests", "tla", "README.md"), "| `core/` | The f function (`src/a.zig`). | `core/check.sh` |\n");
  g("add", "."); g("commit", "-q", "-m", "base");
  const clean = check(repo);
  assert.equal(clean.code, 0, clean.out);
  assert.match(clean.out, /no findings/);
  fs.writeFileSync(path.join(repo, "src", "a.zig"), "fn f() void {\n    g() catch {};\n}\n");
  const found = check(repo);
  assert.equal(found.code, 1, found.out);
  assert.match(found.out, /bare-catch at src\/a\.zig:2/);
  assert.match(found.out, /model-covered at src\/a\.zig: tests\/tla\/core\/ describes src\/a\.zig/);
  assert.match(found.out, /name it in your report/);
  fs.writeFileSync(path.join(repo, "src", "a.zig"), "fn f() void {\n    // g fails only when the peer is gone, and then there is nothing to close.\n    g() catch {};\n}\n");
  fs.writeFileSync(path.join(repo, "tests", "tla", "core", "Core.tla"), "---- MODULE Core ----\n====\n");
  assert.equal(check(repo).code, 0, "a comment and a model change clear both");
  assert.equal(check(path.join(os.tmpdir(), "no-such-dir-check")).code, 2);
});

const fuzzFixture = () => {
  const sources = {
    "src/parse/json.zig": 'const lex = @import("lex.zig");\nconst util = @import("../util.zig");\ntest "fuzz json decode" { try std.testing.fuzz({}, run, .{}); }\n',
    "src/parse/lex.zig": "pub fn next() void {}\n",
    "src/util.zig": "pub fn helper() void {}\n",
    "src/other.zig": "pub fn other() void {}\n",
  };
  return { targets: C.fuzzMap([{ name: "json", test: "fuzz json decode" }, { name: "gone", test: "no such test" }], sources), setupGlobs: C.fuzzSetupGlobs("") };
};
const runFuzz = (diff, newFiles, checks) => C.analyze(diff, newFiles, { checks, models: [], fuzz: fuzzFixture() });

test("fuzzMap finds each target's file and the checkout files it imports", () => {
  assert.deepEqual(fuzzFixture().targets, [{ name: "json", file: "src/parse/json.zig", imports: ["src/parse/lex.zig", "src/util.zig"] }]);
});

test("the fuzz-reached check names targets the change reaches, directly or through an import", () => {
  assert.deepEqual(runFuzz(diffOf("src/parse/json.zig", ["+// x"]), [], ["fuzz-reached"]).map((f) => f.text), ["json (direct)"]);
  assert.deepEqual(runFuzz(diffOf("src/util.zig", ["+// x"]), [], ["fuzz-reached"]).map((f) => f.text), ["json (related, through src/util.zig)"]);
  assert.deepEqual(runFuzz(diffOf("src/other.zig", ["+// x"]), [], ["fuzz-reached"]), [], "an unrelated file reaches no target");
});

test("the fuzz-setup check reads the Fuzz workflow's pull_request paths, with defaults", () => {
  const workflow = "on:\n  pull_request:\n    paths:\n      - 'scripts/fuzz_nightly.py'\n      - \"tests/fuzz/**\"\n  schedule:\n    - cron: '0 6 * * *'\n";
  assert.deepEqual(C.fuzzSetupGlobs(workflow), ["scripts/fuzz_nightly.py", "tests/fuzz/**"]);
  assert.ok(C.fuzzSetupGlobs("on: push\n").includes("src/fuzz_targets.zig"), "no pull_request paths gives the defaults");
  assert.deepEqual(runFuzz(diffOf("tests/fuzz/corpus/json/a", ["+x"]), [], ["fuzz-setup"]).map((f) => f.check), ["fuzz-setup"]);
  assert.deepEqual(runFuzz(diffOf("src/other.zig", ["+// x"]), [], ["fuzz-setup"]), []);
});

test("the tsan-setup check finds sanitizer setup changes, and build.zig only when a new line mentions sanitizing", () => {
  assert.deepEqual(runFuzz(diffOf(".github/workflows/tsan.yml", ["+x"]), [], ["tsan-setup"]).map((f) => f.check), ["tsan-setup"]);
  assert.deepEqual(runFuzz(diffOf("build.zig", ["+    exe.sanitize_thread = true;"]), [], ["tsan-setup"]).map((f) => f.check), ["tsan-setup"]);
  assert.deepEqual(runFuzz(diffOf("build.zig", ["+    exe.linkLibC();"]), [], ["tsan-setup"]), []);
});

test("the concurrency-added check counts new Zig lines that use threads or locks, and skips comments and other files", () => {
  const found = runFuzz(diffOf("src/a.zig", ["+    var m: std.Thread.Mutex = .{};", "+    // a Mutex in a comment", "+    m.lock();", "+    const t = try std.Thread.spawn(.{}, run, .{});"]), [], ["concurrency-added"]);
  assert.deepEqual(found.map((f) => [f.check, f.line]), [["concurrency-added", 1]]);
  assert.match(found[0].text, /^2 new lines, first: var m: std\.Thread\.Mutex/);
  assert.deepEqual(runFuzz(diffOf("tests/e2e/a.test.ts", ["+  const m = new Mutex();"]), [], ["concurrency-added"]), [], "only Zig counts");
});

test("the fuzz-unregistered check finds a new fuzz test in a file no target uses", () => {
  assert.deepEqual(runFuzz(diffOf("src/other.zig", ["+test \"fuzz other\" { try std.testing.fuzz({}, run, .{}); }"]), [], ["fuzz-unregistered"]).map((f) => f.check), ["fuzz-unregistered"]);
  assert.deepEqual(runFuzz(diffOf("src/parse/json.zig", ["+test \"fuzz more\" { try std.testing.fuzz({}, run, .{}); }"]), [], ["fuzz-unregistered"]), [], "a registered file is not flagged");
  assert.deepEqual(runFuzz("", [{ path: "src/new.zig", text: "test \"fuzz new\" { try std.testing.fuzz({}, run, .{}); }" }], ["fuzz-unregistered"]).map((f) => f.path), ["src/new.zig"], "an untracked file counts");
});

test("without a fuzz map, the fuzz checks find nothing", () => {
  assert.deepEqual(run(diffOf("src/a.zig", ["+    var m: std.Thread.Mutex = .{};"]), [], ["concurrency-added", "fuzz-reached", "fuzz-setup"]), []);
});

test("bin/check reports fuzz needs in a checkout with tests/fuzz/targets.json", () => {
  const repo = fs.mkdtempSync(path.join(os.tmpdir(), "check-fuzz-"));
  const g = (...a) => execFileSync("git", ["-C", repo, ...a], { encoding: "utf8" });
  g("init", "-q"); g("config", "user.email", "t@example.com"); g("config", "user.name", "t");
  fs.mkdirSync(path.join(repo, "src")); fs.mkdirSync(path.join(repo, "tests", "fuzz"), { recursive: true });
  fs.writeFileSync(path.join(repo, "src", "json.zig"), 'const lex = @import("lex.zig");\ntest "fuzz json" { try std.testing.fuzz({}, run, .{}); }\n');
  fs.writeFileSync(path.join(repo, "src", "lex.zig"), "pub fn next() void {}\n");
  fs.writeFileSync(path.join(repo, "tests", "fuzz", "targets.json"), JSON.stringify({ targets: [{ name: "json", module: "src/json.zig", test: "fuzz json", iterations: 1 }] }));
  g("add", "."); g("commit", "-q", "-m", "base");
  fs.writeFileSync(path.join(repo, "src", "lex.zig"), "pub fn next() void {}\npub fn peek() void {}\n");
  let out = "";
  try { execFileSync("node", [bin, "--repo", repo], { encoding: "utf8" }); } catch (e) { out = `${e.stdout}`; assert.equal(e.status, 1, out); }
  assert.match(out, /fuzz-reached at src\/json\.zig: json \(related, through src\/lex\.zig\)/);
  assert.match(out, /Run a short round on it before CI, as the fuzz skill says/);
});

const proofText = (parts) => ["## Summary", "", "- Fixes a thing.", "", "## Proof", "", ...parts, "", "Linear: FXC-1"].join("\n");
const goodParts = ["What checks ran:", "", "- CI on abc1234: all pass.", "", "What they cover: the restart path.", "", "**What they don't:** an error result at the exit."];
const proofFindings = (text) => C.checkPrText(text).map((f) => f.text);
const runBin = (args, input) => {
  try {
    return { status: 0, out: execFileSync("node", [bin, ...args], { encoding: "utf8", input, stdio: "pipe" }) };
  } catch (e) {
    return { status: e.status, out: `${e.stdout}${e.stderr}` };
  }
};

test("the pr-proof check passes a PR text with its proof", () => {
  assert.deepEqual(proofFindings(proofText(goodParts)), []);
  assert.deepEqual(proofFindings(proofText(["- **What checks ran**: CI.", "- What they cover: x.", "- What they don\u2019t: y."])), [], "bold labels, bullets, and a curly apostrophe");
  assert.deepEqual(proofFindings(proofText(["What they don't: y.", "What checks ran: CI.", "What they cover: x."])), [], "any order");
});

test("the pr-proof check refuses a PR text with no proof, a missing part, or an empty part", () => {
  assert.deepEqual(proofFindings("## Summary\n\n- Fixes a thing.\n"), ["no `## Proof` section"]);
  assert.deepEqual(proofFindings(""), ["no `## Proof` section"]);
  assert.deepEqual(proofFindings(proofText(goodParts.slice(0, 5))), ["no `What they don't:` part"]);
  assert.deepEqual(proofFindings(proofText(["What checks ran:", "What they cover: x.", "What they don't: y."])), ["`What checks ran:` is empty"]);
  assert.deepEqual(proofFindings(proofText(["What checks ran: CI.", "What they cover:", "-", "What they don't: y."])), ["`What they cover:` is empty"], "a bare bullet is empty");
  const elsewhere = ["## Proof", "", "What checks ran: CI.", "", "## Notes", "", "What they cover: x.", "What they don't: y."].join("\n");
  assert.deepEqual(proofFindings(elsewhere), ["no `What they cover:` part", "no `What they don't:` part"], "parts under another heading do not count");
  assert.deepEqual(proofFindings(proofText(["We checked what they cover: x.", "What checks ran: CI.", "What they don't: y."])), ["no `What they cover:` part"], "a label must start its line");
  assert.ok(C.checkPrText("").every((f) => f.check === "pr-proof" && C.CHECKS[f.check]));
});

test("bin/check --pr-text reads the PR text from a file or standard input, and exits 1 without its proof", () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "check-pr-text-"));
  const good = path.join(dir, "good.md");
  const bad = path.join(dir, "bad.md");
  fs.writeFileSync(good, proofText(goodParts));
  fs.writeFileSync(bad, "## Summary\n\n- Fixes a thing.\n");
  assert.deepEqual(runBin(["--pr-text", good]).status, 0);
  assert.match(runBin(["--pr-text", good]).out, /the PR text has its proof/);
  assert.equal(runBin(["--pr-text", "-"], proofText(goodParts)).status, 0);
  const refused = runBin(["--pr-text", bad]);
  assert.equal(refused.status, 1, refused.out);
  assert.match(refused.out, /pr-proof at PR text: no `## Proof` section/);
  assert.match(refused.out, /Every PR should ship with its proof: what checks ran, what they cover, and what they don't\./);
  assert.equal(runBin(["--pr-text", "-"], "## Summary\n").status, 1);
  assert.equal(runBin(["--pr-text", path.join(dir, "missing.md")]).status, 2);
  assert.equal(runBin(["--pr-text"]).status, 2);
});

test("ship holds the proof rule with the check's labels, and ship-gate and land run the check", () => {
  const ship = fs.readFileSync(path.join(stackDir, "ship", "SKILL.md"), "utf8");
  assert.match(ship, /Every PR should ship with its proof: what checks ran, what they cover, and what they don't\./);
  for (const part of C.PROOF_PARTS) assert.ok(ship.includes(`\`${part}:\``), `ship does not name the \`${part}:\` part`);
  assert.match(ship, /bin\/check --pr-text/);
  assert.match(fs.readFileSync(path.join(stackDir, "ship-gate", "SKILL.md"), "utf8"), /bin\/check --pr-text/);
  const land = path.resolve(stackDir, "..", "fx-tools", "land", "SKILL.md");
  if (fs.existsSync(land)) {
    const text = fs.readFileSync(land, "utf8");
    assert.match(text, /## Proof/, "land writes the proof section");
    assert.match(text, /bin\/check --pr-text/, "land runs the check");
    assert.doesNotMatch(text, /no testing section/i, "land must not forbid the proof");
  }
});

test("factory names every skill in the stack and every fx tool, so none is left without a route", () => {
  const table = fs.readFileSync(path.join(skillDir, "SKILL.md"), "utf8");
  const toolsDir = path.resolve(stackDir, "..", "fx-tools");
  const dirs = fs.existsSync(toolsDir) ? [stackDir, toolsDir] : [stackDir];
  const skills = dirs.flatMap((dir) => fs.readdirSync(dir).filter((d) => d !== "factory" && fs.existsSync(path.join(dir, d, "SKILL.md"))));
  for (const s of skills) assert.match(table, new RegExp(`(?<![\\w-])${s}(?![\\w-])`), `${s} is not named in factory's SKILL.md`);
});

test("the factory files name no home folder", () => {
  for (const f of ["SKILL.md", "lib/checks.js", "bin/check"]) {
    const s = fs.readFileSync(path.join(skillDir, f), "utf8");
    assert.doesNotMatch(s, /\/Users\/|\/home\/|~\/\.local\//, f);
  }
});
