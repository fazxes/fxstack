// Machine checks on a change, for bin/check. Pure: the caller collects the diff
// text, the new files, the TLA+ model map, and the fuzz map, and this returns what
// breaks a rule or what the change needs before it ships.
//
// The diff is `git diff -W` output, so each hunk holds the whole function or
// test block it changes. A finding is { check, path, line, text }.
"use strict";

const CHECKS = {
  "bare-catch": "A new `catch {}` with no comment that says why it is safe (RULES.md R3.1).",
  "test-sleep": "A sleep or timeout in test code. Wait on a signal instead (RULES.md R7.3).",
  "new-sleep": "A new sleep in Zig code outside a test block. In a test helper, wait on a signal instead (RULES.md R7.3); in product code, say why it must wait.",
  "removed-assert": "An assertion was removed and not added back (RULES.md R7.4).",
  "scratch-file": "A scratch or temporary file is part of the change.",
  "model-covered": "tests/tla/README.md says a TLA+ model describes this code, but the model did not change. Update it, or say why the modeled behavior stays the same (RULES.md R7.2).",
  "model-weakened": "A config or a check of a TLA+ model was removed. A fix must keep the earlier design; if it cannot, it is a design change for the person to decide.",
  "fuzz-reached": "The change reaches this fuzz target. Run a short round on it before CI, as the fuzz skill says.",
  "fuzz-setup": "The change edits the fuzz setup, so the pull request runs the Fuzz workflow. Replay every target and confirm that workflow, as the fuzz skill says.",
  "fuzz-unregistered": "A new fuzz test that no entry in tests/fuzz/targets.json uses. Register it, as the fuzz skill says (RULES.md R3.2).",
  "concurrency-added": "New threads, locks, atomics, or signals in Zig code. Run a Thread Sanitizer check on the branch, as the fuzz skill says.",
  "tsan-setup": "The change edits how sanitized builds run. Read or start a Thread Sanitizer run on the branch, as the fuzz skill says.",
  "pr-proof": "Every PR should ship with its proof: what checks ran, what they cover, and what they don't. Add it under `## Proof` as ship says.",
};

// The PR text's proof: a `## Proof` section with these parts, in the person's words.
const PROOF_PARTS = ["What checks ran", "What they cover", "What they don't"];
const PROOF_HEADING = /^ {0,3}##\s+Proof\s*#*\s*$/i;
const SECTION_END = /^ {0,3}#{1,2}\s/;
const BOLD = "(?:\\*\\*|__)?";

const FUZZ_CALL = "std.testing.fuzz(";
const CONCURRENCY = /std\.Thread|Mutex|RwLock|Condition|Semaphore|ResetEvent|WaitGroup|std\.atomic|@atomic|Io\.Future|Io\.Group|\.async\(|\.concurrent\(|sigaction|posix\.kill|SIG\./;
const SANITIZE = /sanitize/i;
const TSAN_FILES = new Set([".github/workflows/tsan.yml", "src/tsan_mremap.zig"]);
// The pull_request paths of .github/workflows/fuzz.yml, for when the file cannot be read.
const DEFAULT_FUZZ_SETUP = [".github/workflows/fuzz.yml", "scripts/fuzz_nightly.py", "src/fuzz_targets.zig", "tests/fuzz/**"];
const ZIG_TEST_NAME = /test\s+"((?:[^"\\]|\\.)*)"/g;
const ZIG_IMPORT = /@import\("([^"]+\.zig)"\)/g;

const ASSERT = /\bexpect\(|\btesting\.expect|\bexpectEqual|\bexpectError|\bexpectString/;
const SLEEP = /\bBun\.sleep\(|\bsetTimeout\(|\bsleepMs\(|(^|[^A-Za-z_])sleep\(|\.sleep\(/;
const SCRATCH = /(^|\/)(tmp|scratch)[-_.]/i;
const ZIG_TEST_START = /^\s*test\s*("|\{|[A-Za-z_])/;
const ZIG_DECL_START = /^\s*(pub\s+)?((inline|export)\s+)?fn\s|^\s*(pub\s+)?const\s+\w+\s*=\s*(struct|union|enum)\b/;

function isTestFile(path) {
  return /(^tests\/|^sdk\/tests\/|_tests?\.zig$|\.test\.(ts|mjs|js)$)/.test(path);
}

function isComment(text) {
  return /^\s*\/\//.test(text);
}

// Splits diff text into files, each with its hunks of { kind, text, line } rows.
// `line` is the row's line number in the new file, or null for a removed row.
function parseDiff(diffText) {
  const files = [];
  let file = null;
  let hunk = null;
  let newLine = 0;
  for (const raw of diffText.split("\n")) {
    if (raw.startsWith("diff --git ")) { file = { path: null, hunks: [] }; files.push(file); hunk = null; continue; }
    if (!file) continue;
    if (raw.startsWith("+++ ")) { file.path = raw.slice(4).replace(/^b\//, ""); continue; }
    if (raw.startsWith("--- ") && !hunk) continue;
    const at = raw.match(/^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@/);
    if (at) { hunk = []; file.hunks.push(hunk); newLine = Number(at[1]); continue; }
    if (!hunk) continue;
    const kind = raw[0];
    if (kind === "+") { hunk.push({ kind, text: raw.slice(1), line: newLine }); newLine += 1; }
    else if (kind === "-") hunk.push({ kind, text: raw.slice(1), line: null });
    else if (kind === " ") { hunk.push({ kind, text: raw.slice(1), line: newLine }); newLine += 1; }
  }
  return files.filter((f) => f.path && f.path !== "/dev/null");
}

// A new file counts as one hunk of added rows.
function newFileAsDiff(file) {
  return { path: file.path, hunks: [file.text.split("\n").map((text, i) => ({ kind: "+", text, line: i + 1 }))] };
}

// The model areas that tests/tla/README.md lists, each with the source paths it
// describes. A path that ends in / covers the whole folder. The drivers/ and lib/
// rows are tooling, not models.
const NOT_MODELS = new Set(["drivers", "lib"]);
function modelAreas(readmeText) {
  const areas = [];
  for (const line of readmeText.split("\n")) {
    const row = line.match(/^\|\s*`([a-z0-9_]+)\/`\s*\|/);
    if (!row || NOT_MODELS.has(row[1])) continue;
    const paths = [...new Set([...line.matchAll(/`(src\/[^`\s]+)`/g)].map((m) => m[1]))];
    if (paths.length) areas.push({ area: row[1], paths });
  }
  return areas;
}

function describes(modelPath, filePath) {
  return modelPath.endsWith("/") ? filePath.startsWith(modelPath) : filePath === modelPath;
}

// Each model area whose code changed while nothing under tests/tla/<area>/ did.
function findUncoveredModels(files, models) {
  const changed = files.map((f) => f.path);
  const found = [];
  for (const m of models) {
    const hits = changed.filter((p) => m.paths.some((mp) => describes(mp, p)));
    const modelChanged = changed.some((p) => p.startsWith(`tests/tla/${m.area}/`));
    if (hits.length && !modelChanged) {
      found.push({ check: "model-covered", path: hits[0], line: null, text: `tests/tla/${m.area}/ describes ${hits.join(", ")}` });
    }
  }
  return found;
}

// Removed lines of a model's configs, and removed checks from its check.sh.
const CHECK_LINE = /^\s*[A-Z][A-Za-z0-9_]*\s+\S+\s+\S+/;
function findWeakenedModels(file) {
  const found = [];
  if (!file.path.startsWith("tests/tla/")) return found;
  const cfg = file.path.endsWith(".cfg");
  const check = /(^|\/)check\.sh$/.test(file.path);
  if (!cfg && !check) return found;
  for (const hunk of file.hunks) for (const row of hunk) {
    if (row.kind !== "-" || !row.text.trim() || /^\s*(\\\*|#)/.test(row.text)) continue;
    if (cfg || (check && CHECK_LINE.test(row.text))) found.push({ check: "model-weakened", path: file.path, line: null, text: row.text.trim() });
  }
  return found;
}

// A changed line in a .cfg counts as removed only when its new form is gone too.
function dropReplaced(found, files) {
  const added = new Set();
  for (const f of files) for (const h of f.hunks) for (const r of h) if (r.kind === "+") added.add(`${f.path}\n${r.text.trim()}`);
  return found.filter((x) => !added.has(`${x.path}\n${x.text}`));
}

function findBareCatches(file) {
  const found = [];
  if (!file.path.endsWith(".zig")) return found;
  for (const hunk of file.hunks) {
    let prev = null;
    for (const row of hunk) {
      if (row.kind === "-") continue;
      if (row.kind === "+" && /catch\s*\{\s*\}/.test(row.text) && !row.text.includes("//") && !(prev && isComment(prev.text))) {
        found.push({ check: "bare-catch", path: file.path, line: row.line, text: row.text.trim() });
      }
      prev = row;
    }
  }
  return found;
}

function findTestSleeps(file) {
  const found = [];
  const wholeFile = isTestFile(file.path);
  const zig = file.path.endsWith(".zig");
  for (const hunk of file.hunks) {
    let inTest = false;
    for (const row of hunk) {
      if (row.kind === "-") continue;
      if (zig && ZIG_TEST_START.test(row.text)) inTest = true;
      else if (zig && ZIG_DECL_START.test(row.text)) inTest = false;
      const testCode = wholeFile || (zig && inTest);
      if (row.kind === "+" && !isComment(row.text) && SLEEP.test(row.text) && (testCode || zig)) {
        found.push({ check: testCode ? "test-sleep" : "new-sleep", path: file.path, line: row.line, text: row.text.trim() });
      }
    }
  }
  return found;
}

// Assertions removed and not added back, the same line exactly, in any file of the change.
function findRemovedAsserts(files) {
  const added = new Map();
  for (const f of files) for (const h of f.hunks) for (const r of h) {
    if (r.kind === "+" && ASSERT.test(r.text)) added.set(r.text.trim(), (added.get(r.text.trim()) || 0) + 1);
  }
  const found = [];
  for (const f of files) for (const h of f.hunks) for (const r of h) {
    if (r.kind !== "-" || !ASSERT.test(r.text)) continue;
    const key = r.text.trim();
    if (added.get(key)) { added.set(key, added.get(key) - 1); continue; }
    found.push({ check: "removed-assert", path: f.path, line: null, text: key });
  }
  return found;
}

// A shell-style pattern as a RegExp: `*` matches any text, `/` included, and `?` one character.
function globToRegExp(glob) {
  let re = "";
  for (const ch of glob) re += ch === "*" ? ".*" : ch === "?" ? "." : ch.replace(/[.+^${}()|[\]\\]/g, "\\$&");
  return new RegExp(`^${re}$`);
}

// The paths under `pull_request:` in the Fuzz workflow; the defaults when it lists none.
function fuzzSetupGlobs(workflowText) {
  const globs = [];
  let inPr = false;
  let pathsIndent = null;
  for (const line of (workflowText || "").split("\n")) {
    const stripped = line.trim();
    const indent = line.length - line.trimStart().length;
    if (stripped === "pull_request:") { inPr = true; continue; }
    if (!inPr) continue;
    if (pathsIndent === null) {
      if (stripped === "paths:") pathsIndent = indent;
      else if (stripped && indent <= 2) break;
      continue;
    }
    if (stripped.startsWith("- ") && indent > pathsIndent) globs.push(stripped.slice(2).trim().replace(/^["']|["']$/g, ""));
    else if (stripped) break;
  }
  return globs.length ? globs : DEFAULT_FUZZ_SETUP;
}

// Joins an @import path to the importing file's folder, the way Zig resolves it.
function resolveImport(file, spec) {
  const parts = file.split("/").slice(0, -1);
  for (const part of spec.split("/")) {
    if (part === "..") parts.pop();
    else if (part !== "." && part !== "") parts.push(part);
  }
  return parts.join("/");
}

// targets: tests/fuzz/targets.json's entries. sources: { path: text } for the
// checkout's Zig files. Returns [{ name, file, imports }] for each target whose
// test block was found; imports are the checkout files that file imports.
function fuzzMap(targets, sources) {
  const fileOfTest = new Map();
  for (const [file, text] of Object.entries(sources)) {
    for (const m of text.matchAll(ZIG_TEST_NAME)) if (!fileOfTest.has(m[1])) fileOfTest.set(m[1], file);
  }
  const out = [];
  for (const t of targets) {
    const file = fileOfTest.get(t.test);
    if (!file) continue;
    const imports = new Set();
    for (const m of sources[file].matchAll(ZIG_IMPORT)) {
      const resolved = resolveImport(file, m[1]);
      if (resolved in sources) imports.add(resolved);
    }
    out.push({ name: t.name, file, imports: [...imports].sort() });
  }
  return out;
}

// What fuzzing and sanitizer runs the change needs, from the fuzz map.
function findFuzzNeeds(files, fuzz, want) {
  const found = [];
  const changed = new Set(files.map((f) => f.path));
  const added = new Map(files.map((f) => [f.path, f.hunks.flat().filter((r) => r.kind === "+")]));
  if (want.has("fuzz-reached")) {
    for (const t of fuzz.targets) {
      if (changed.has(t.file)) { found.push({ check: "fuzz-reached", path: t.file, line: null, text: `${t.name} (direct)` }); continue; }
      const via = t.imports.find((p) => changed.has(p));
      if (via) found.push({ check: "fuzz-reached", path: t.file, line: null, text: `${t.name} (related, through ${via})` });
    }
  }
  if (want.has("fuzz-setup")) {
    const patterns = fuzz.setupGlobs.map(globToRegExp);
    for (const p of changed) if (patterns.some((re) => re.test(p))) found.push({ check: "fuzz-setup", path: p, line: null, text: p });
  }
  if (want.has("tsan-setup")) {
    for (const p of changed) {
      if (TSAN_FILES.has(p) || (p === "build.zig" && (added.get(p) || []).some((r) => SANITIZE.test(r.text)))) found.push({ check: "tsan-setup", path: p, line: null, text: p });
    }
  }
  if (want.has("concurrency-added")) {
    for (const [p, rows] of added) {
      if (!p.endsWith(".zig")) continue;
      const hits = rows.filter((r) => !isComment(r.text) && CONCURRENCY.test(r.text));
      if (hits.length) found.push({ check: "concurrency-added", path: p, line: hits[0].line, text: `${hits.length} new line${hits.length === 1 ? "" : "s"}, first: ${hits[0].text.trim()}` });
    }
  }
  if (want.has("fuzz-unregistered")) {
    const registered = new Set(fuzz.targets.map((t) => t.file));
    for (const [p, rows] of added) {
      if (!p.endsWith(".zig") || registered.has(p)) continue;
      const row = rows.find((r) => r.text.includes(FUZZ_CALL));
      if (row) found.push({ check: "fuzz-unregistered", path: p, line: row.line, text: row.text.trim() });
    }
  }
  return found;
}

// diffText: `git diff -W` output against the base. newFiles: [{ path, text }] for
// files git does not track yet. opts.models: modelAreas() of the checkout's
// tests/tla/README.md, or []. opts.fuzz: { targets: fuzzMap(), setupGlobs }, or
// undefined outside an fx checkout. opts.checks: the check ids to run; all by default.
function analyze(diffText, newFiles, opts) {
  const files = parseDiff(diffText).concat(newFiles.map(newFileAsDiff));
  const want = new Set(opts.checks || Object.keys(CHECKS));
  let found = [];
  for (const f of files) {
    if (want.has("bare-catch")) found = found.concat(findBareCatches(f));
    if (want.has("test-sleep") || want.has("new-sleep")) found = found.concat(findTestSleeps(f).filter((x) => want.has(x.check)));
  }
  if (want.has("removed-assert")) found = found.concat(findRemovedAsserts(files));
  if (want.has("model-weakened")) found = found.concat(dropReplaced(files.flatMap(findWeakenedModels), files));
  if (want.has("model-covered")) found = found.concat(findUncoveredModels(files, opts.models || []));
  if (opts.fuzz) found = found.concat(findFuzzNeeds(files, opts.fuzz, want));
  if (want.has("scratch-file")) {
    for (const nf of newFiles) if (SCRATCH.test(nf.path)) found.push({ check: "scratch-file", path: nf.path, line: null, text: nf.path });
  }
  return found;
}

function proofLabel(part) {
  const words = part.replace(/'/g, "['\u2019]").replace(/ /g, "\\s+");
  return new RegExp(`^\\s*(?:[-*+]\\s+)?${BOLD}\\s*${words}\\s*(?::${BOLD}|${BOLD}:)\\s*(.*)$`, "i");
}

function hasText(line) {
  return /[\p{L}\p{N}]/u.test(line);
}

// Checks a pull request's text for its proof. Each finding names what is missing.
function checkPrText(prText) {
  const lines = prText.replace(/\r\n?/g, "\n").split("\n");
  const start = lines.findIndex((l) => PROOF_HEADING.test(l));
  if (start < 0) return [{ check: "pr-proof", path: "PR text", line: null, text: "no `## Proof` section" }];
  let end = lines.length;
  for (let i = start + 1; i < lines.length; i++) {
    if (SECTION_END.test(lines[i])) { end = i; break; }
  }
  const labels = PROOF_PARTS.map(proofLabel);
  const labelAt = (line) => labels.findIndex((re) => re.test(line));
  const found = [];
  PROOF_PARTS.forEach((part, k) => {
    let at = -1;
    for (let i = start + 1; i < end; i++) if (labelAt(lines[i]) === k) { at = i; break; }
    if (at < 0) {
      found.push({ check: "pr-proof", path: "PR text", line: start + 1, text: `no \`${part}:\` part` });
      return;
    }
    const body = [lines[at].match(labels[k])[1]];
    for (let i = at + 1; i < end && labelAt(lines[i]) < 0; i++) body.push(lines[i]);
    if (!body.some(hasText)) found.push({ check: "pr-proof", path: "PR text", line: at + 1, text: `\`${part}:\` is empty` });
  });
  return found;
}

module.exports = { CHECKS, PROOF_PARTS, analyze, checkPrText, parseDiff, isTestFile, modelAreas, fuzzMap, fuzzSetupGlobs };
