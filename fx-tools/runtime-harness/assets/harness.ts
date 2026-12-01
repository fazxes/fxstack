import { appendFileSync, existsSync, mkdirSync } from "node:fs";
import { join } from "node:path";

const runDir = process.env.FX_RUNTIME_RUN_DIR;
const worktree = process.env.FX_RUNTIME_WORKTREE;
if (!runDir) throw new Error("FX_RUNTIME_RUN_DIR is required");
if (!worktree) throw new Error("FX_RUNTIME_WORKTREE is required");

const eventsDir = join(runDir, "events");
const artifactsDir = join(runDir, "artifacts");
mkdirSync(eventsDir, { recursive: true });
mkdirSync(artifactsDir, { recursive: true });

const eventPath = join(eventsDir, "harness.ndjson");
const unixBaseNs = BigInt(Date.now()) * 1_000_000n;
const monotonicBaseNs = process.hrtime.bigint();
const sourceSequences = new Map<string, number>();

type EventFields = {
  phase?: string;
  operation_id?: string;
  parent_id?: string;
  pid?: number;
  window_start_ns?: string;
  window_end_ns?: string;
  data?: Record<string, unknown>;
};

type Cleanup = {
  label: string;
  run(): void | Promise<void>;
};

const cleanups: Cleanup[] = [];

export function nowUnixNs(): bigint {
  return unixBaseNs + (process.hrtime.bigint() - monotonicBaseNs);
}

export function record(source: string, event: string, fields: EventFields = {}) {
  const seq = (sourceSequences.get(source) ?? 0) + 1;
  sourceSequences.set(source, seq);
  const entry = {
    schema_version: 1,
    ts_unix_ns: nowUnixNs().toString(),
    source,
    seq,
    event,
    ...fields,
    data: fields.data ?? {},
  };
  appendFileSync(
    eventPath,
    `${JSON.stringify(entry, (_, value) => typeof value === "bigint" ? value.toString() : value)}\n`,
  );
  return entry;
}

export function artifactPath(name: string): string {
  return join(artifactsDir, name);
}

export function requireArtifact(path: string): string {
  if (!existsSync(path)) throw new Error(`missing required artifact: ${path}`);
  return path;
}

export function registerCleanup(label: string, run: Cleanup["run"]): void {
  cleanups.push({ label, run });
}

async function runCleanup(): Promise<Error[]> {
  const errors: Error[] = [];
  for (const cleanup of cleanups.reverse()) {
    record("harness", "cleanup_start", { phase: "cleanup", data: { label: cleanup.label } });
    try {
      await cleanup.run();
      record("harness", "cleanup_finish", { phase: "cleanup", data: { label: cleanup.label } });
    } catch (error) {
      const cleanupError = error instanceof Error ? error : new Error(String(error));
      errors.push(cleanupError);
      record("harness", "cleanup_error", {
        phase: "cleanup",
        data: { label: cleanup.label, error: cleanupError.message },
      });
    }
  }
  return errors;
}

async function runScenario(): Promise<void> {
  record("harness", "scenario_not_implemented", {
    phase: "setup",
    data: { marker: "SCENARIO_IMPLEMENTATION_REQUIRED" },
  });
  throw new Error("SCENARIO_IMPLEMENTATION_REQUIRED: replace runScenario with the task-specific driver");
}

async function main(): Promise<void> {
  record("harness", "run_start", {
    phase: "setup",
    pid: process.pid,
    data: { run_id: "{{RUN_ID}}", kind: "{{KIND}}", worktree },
  });
  let scenarioFailed = false;
  let scenarioError: unknown;
  try {
    await runScenario();
  } catch (error) {
    scenarioFailed = true;
    scenarioError = error;
    record("harness", "run_error", {
      phase: "finalize",
      data: { error: String(error) },
    });
  }
  const cleanupErrors = await runCleanup();
  if (scenarioFailed) throw scenarioError;
  if (cleanupErrors.length > 0) {
    record("harness", "run_cleanup_failed", {
      phase: "finalize",
      data: { count: cleanupErrors.length },
    });
    throw new AggregateError(cleanupErrors, "runtime harness cleanup failed");
  }
  record("harness", "run_finish", { phase: "finalize" });
}

if (import.meta.main) {
  await main();
}
