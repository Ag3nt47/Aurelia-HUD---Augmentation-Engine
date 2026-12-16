import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import Ajv2020 from "ajv/dist/2020.js";
import addFormats from "ajv-formats";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const fixtureDir = path.join(root, "tests", "fixtures", "jarvis-v1");
const inspectTool = path.join(root, "tools", "jarvis_migrate.py");
const storeTool = path.join(root, "tools", "jarvis_store.py");
const schemas = path.join(root, "migration", "jarvis-v1", "schemas");

const ajv = new Ajv2020({ allErrors: true, strict: true });
addFormats(ajv);
const validateOperation = ajv.compile(JSON.parse(fs.readFileSync(
  path.join(schemas, "operation.schema.json"), "utf8",
)));
const validateManifest = ajv.compile(JSON.parse(fs.readFileSync(
  path.join(schemas, "backup-manifest.schema.json"), "utf8",
)));

function findPython() {
  for (const candidate of [...new Set([
    process.env.PYTHON,
    process.platform === "win32" ? "python" : "python3",
    "python3",
    "python",
  ].filter(Boolean))]) {
    const probe = spawnSync(candidate, ["--version"], { encoding: "utf8" });
    if (probe.status === 0) return candidate;
  }
  throw new Error("Python 3 is required for the JARVIS store tests");
}

const python = findPython();
const sha256 = file => createHash("sha256").update(fs.readFileSync(file)).digest("hex");

function stageFixture() {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), "aurelia-jarvis-store-v1-"));
  const settings = path.join(directory, "settings.json");
  const database = path.join(directory, "jarvis.sqlite3");
  const report = path.join(directory, "dry-run.json");
  const target = path.join(directory, "aurelia.sqlite3");
  const manifest = path.join(directory, "backup-manifest.json");
  fs.copyFileSync(path.join(fixtureDir, "settings-valid.json"), settings);
  const create = String.raw`
import sqlite3, sys
from pathlib import Path
database, source = sys.argv[1:]
connection = sqlite3.connect(database)
connection.executescript(Path(source).read_text(encoding="utf-8"))
connection.commit()
connection.close()
`;
  const created = spawnSync(python, [
    "-c", create, database, path.join(fixtureDir, "source.sql"),
  ], { encoding: "utf8" });
  assert.equal(created.status, 0, created.stderr);
  const dryRun = spawnSync(python, [
    inspectTool, "dry-run", "--settings", settings, "--database", database,
  ], { encoding: "utf8" });
  assert.equal(dryRun.status, 0, dryRun.stderr);
  fs.writeFileSync(report, dryRun.stdout, "utf8");
  return { directory, settings, database, report, target, manifest };
}

function runStore(mode, fixture) {
  const args = [
    storeTool, mode,
    "--target", fixture.target,
    "--manifest", fixture.manifest,
    "--settings", fixture.settings,
    "--database", fixture.database,
  ];
  if (mode === "apply") args.push("--report", fixture.report);
  const result = spawnSync(python, args, { encoding: "utf8" });
  assert.equal(result.signal, null, result.stderr);
  assert.ok(result.stdout.trim(), "store tool did not emit an operation result");
  const operation = JSON.parse(result.stdout);
  assert.equal(validateOperation(operation), true, JSON.stringify(validateOperation.errors));
  return { ...result, operation };
}

function withFixture(callback) {
  const fixture = stageFixture();
  try {
    return callback(fixture);
  } finally {
    fs.rmSync(fixture.directory, { recursive: true, force: true });
  }
}

function readStore(target) {
  const script = String.raw`
import json, sqlite3, sys
connection = sqlite3.connect(sys.argv[1])
result = {
    "tasks": connection.execute("SELECT COUNT(*) FROM tasks").fetchone()[0],
    "projects": connection.execute("SELECT COUNT(*) FROM projects").fetchone()[0],
    "mappings": connection.execute("SELECT COUNT(*) FROM source_mappings").fetchone()[0],
    "receipts": connection.execute("SELECT COUNT(*) FROM import_receipts").fetchone()[0],
    "activation": connection.execute("SELECT activation_state FROM imported_settings").fetchone()[0],
    "ids": connection.execute("SELECT domain, source_id, target_id FROM source_mappings ORDER BY domain").fetchall(),
}
print(json.dumps(result, sort_keys=True))
connection.close()
`;
  const result = spawnSync(python, ["-c", script, target], { encoding: "utf8" });
  assert.equal(result.status, 0, result.stderr);
  return JSON.parse(result.stdout);
}

function assertManifest(pathname) {
  const manifest = JSON.parse(fs.readFileSync(pathname, "utf8"));
  assert.equal(validateManifest(manifest), true, JSON.stringify(validateManifest.errors));
  return manifest;
}

function createExistingTarget(fixture) {
  const setup = String.raw`
import sqlite3, sys
sys.path.insert(0, sys.argv[1])
import jarvis_store
connection = sqlite3.connect(sys.argv[2])
jarvis_store.configure_connection(connection)
jarvis_store.initialize_store(connection)
with connection:
    connection.execute("INSERT INTO metadata VALUES('sentinel', 'keep-me')")
connection.close()
`;
  const prepared = spawnSync(python, [
    "-c", setup, path.join(root, "tools"), fixture.target,
  ], { encoding: "utf8" });
  assert.equal(prepared.status, 0, prepared.stderr);
  return fs.readFileSync(fixture.target);
}

test("apply, verify, and rollback preserve the reviewed JARVIS source", () => {
  withFixture(fixture => {
    const sourceBefore = { settings: sha256(fixture.settings), database: sha256(fixture.database) };
    const applied = runStore("apply", fixture);
    assert.equal(applied.status, 0, applied.stderr);
    assert.equal(applied.operation.status, "succeeded");
    assert.equal(applied.operation.target.settings_activation, "staged");
    assert.deepEqual(readStore(fixture.target), {
      activation: "staged",
      ids: [
        ["projects", "33333333-3333-4333-8333-333333333333", "8e89294c-4a1e-5d8c-8844-aeae73c55990"],
        ["tasks", "22222222-2222-4222-8222-222222222222", "76596b40-d618-535e-89df-05a34c1b4597"],
      ],
      mappings: 2,
      projects: 1,
      receipts: 1,
      tasks: 1,
    });
    const appliedManifest = assertManifest(fixture.manifest);
    assert.equal(appliedManifest.status, "applied");
    assert.equal(appliedManifest.target_existed, false);

    const firstVerify = runStore("verify", fixture);
    const secondVerify = runStore("verify", fixture);
    assert.equal(firstVerify.status, 0, firstVerify.stderr);
    assert.equal(secondVerify.status, 0, secondVerify.stderr);
    assert.equal(firstVerify.stdout, secondVerify.stdout, "verification must be deterministic");

    const rolledBack = runStore("rollback", fixture);
    assert.equal(rolledBack.status, 0, rolledBack.stderr);
    assert.equal(rolledBack.operation.target.exists, false);
    assert.equal(fs.existsSync(fixture.target), false);
    assert.equal(assertManifest(fixture.manifest).status, "rolled_back");
    assert.deepEqual(
      { settings: sha256(fixture.settings), database: sha256(fixture.database) },
      sourceBefore,
      "JARVIS source files changed during the migration lifecycle",
    );
  });
});

test("apply refuses a source changed after dry run without creating a target", () => {
  withFixture(fixture => {
    fs.appendFileSync(fixture.settings, "\n", "utf8");
    const result = runStore("apply", fixture);
    assert.equal(result.status, 2);
    assert.equal(result.operation.error.code, "source_hash_mismatch");
    assert.equal(fs.existsSync(fixture.target), false);
    assert.equal(fs.existsSync(fixture.manifest), false);
  });
});

test("apply cannot use either JARVIS source file as its writable target", () => {
  withFixture(fixture => {
    const databaseBefore = sha256(fixture.database);
    fixture.target = fixture.database;
    const result = runStore("apply", fixture);
    assert.equal(result.status, 2);
    assert.equal(result.operation.error.code, "unsafe_path");
    assert.equal(sha256(fixture.database), databaseBefore);
    assert.equal(fs.existsSync(fixture.manifest), false);
  });
});

test("apply rejects hard-link aliases to either JARVIS source", () => {
  for (const sourceName of ["settings", "database"]) {
    withFixture(fixture => {
      const source = fixture[sourceName];
      const sourceBefore = sha256(source);
      fs.linkSync(source, fixture.target);
      const result = runStore("apply", fixture);
      assert.equal(result.status, 2);
      assert.equal(result.operation.error.code, "unsafe_path");
      assert.equal(sha256(source), sourceBefore, `${sourceName} changed through a hard-link alias`);
      assert.equal(fs.existsSync(fixture.manifest), false);
    });
  }
});

test("apply revalidates target records even when a report digest is recomputed", () => {
  withFixture(fixture => {
    const tamper = String.raw`
import hashlib, json, sys
path = sys.argv[1]
report = json.load(open(path, encoding="utf-8"))
records = report["domains"]["tasks"]["records"]
records[0]["unexpected_action"] = "never-stage-unvalidated-fields"
canonical = json.dumps(records, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
report["domains"]["tasks"]["records_sha256"] = hashlib.sha256(canonical.encode()).hexdigest()
with open(path, "w", encoding="utf-8") as handle:
    json.dump(report, handle, sort_keys=True)
`;
    const changed = spawnSync(python, ["-c", tamper, fixture.report], { encoding: "utf8" });
    assert.equal(changed.status, 0, changed.stderr);
    const result = runStore("apply", fixture);
    assert.equal(result.status, 2);
    assert.equal(result.operation.error.code, "invalid_report");
    assert.equal(fs.existsSync(fixture.target), false);
  });
});

test("apply hashes the same report bytes it imports", () => {
  withFixture(fixture => {
    const reviewedReportSha256 = sha256(fixture.report);
    const replaceAfterRead = String.raw`
import pathlib, sys
sys.path.insert(0, sys.argv[1])
import jarvis_store

report = pathlib.Path(sys.argv[2]).resolve()
original = jarvis_store.load_json_snapshot

def replace_after_snapshot(path, label):
    value, digest = original(path, label)
    if path == report and label == "migration report":
        path.write_text('{"replaced_after_snapshot":true}\n', encoding="utf-8")
    return value, digest

jarvis_store.load_json_snapshot = replace_after_snapshot
raise SystemExit(jarvis_store.main(sys.argv[3:]))
`;
    const result = spawnSync(python, [
      "-c", replaceAfterRead, path.join(root, "tools"), fixture.report,
      "apply", "--target", fixture.target, "--manifest", fixture.manifest,
      "--settings", fixture.settings, "--database", fixture.database,
      "--report", fixture.report,
    ], { encoding: "utf8" });
    assert.equal(result.status, 0, result.stderr);
    const operation = JSON.parse(result.stdout);
    assert.equal(validateOperation(operation), true, JSON.stringify(validateOperation.errors));
    assert.equal(operation.status, "succeeded");
    assert.notEqual(sha256(fixture.report), reviewedReportSha256);
    assert.equal(assertManifest(fixture.manifest).report_sha256, reviewedReportSha256);
    assert.equal(readStore(fixture.target).receipts, 1);
  });
});

test("a prepared manifest recovers an Apply interrupted before target replacement", () => {
  withFixture(fixture => {
    const interrupt = String.raw`
import pathlib, sys
sys.path.insert(0, sys.argv[1])
import jarvis_store

target = pathlib.Path(sys.argv[2]).resolve()
original = jarvis_store.os.replace

def interrupt_before_target(source, destination):
    if pathlib.Path(destination).resolve() == target and str(source).endswith(".apply"):
        raise SystemExit(91)
    return original(source, destination)

jarvis_store.os.replace = interrupt_before_target
raise SystemExit(jarvis_store.main(sys.argv[3:]))
`;
    const interrupted = spawnSync(python, [
      "-c", interrupt, path.join(root, "tools"), fixture.target,
      "apply", "--target", fixture.target, "--manifest", fixture.manifest,
      "--settings", fixture.settings, "--database", fixture.database,
      "--report", fixture.report,
    ], { encoding: "utf8" });
    assert.equal(interrupted.status, 91, interrupted.stderr);
    const prepared = assertManifest(fixture.manifest);
    assert.equal(prepared.status, "prepared");
    assert.equal(fs.existsSync(fixture.target), false);
    assert.equal(fs.existsSync(path.join(fixture.directory, prepared.staging_file)), true);

    const rolledBack = runStore("rollback", fixture);
    assert.equal(rolledBack.status, 0, rolledBack.stderr);
    assert.equal(fs.existsSync(fixture.target), false);
    assert.equal(fs.existsSync(path.join(fixture.directory, prepared.staging_file)), false);
    assert.equal(assertManifest(fixture.manifest).status, "rolled_back");
  });
});

test("a prepared manifest recovers an Apply interrupted after target replacement", () => {
  withFixture(fixture => {
    const interrupt = String.raw`
import pathlib, sys
sys.path.insert(0, sys.argv[1])
import jarvis_store

manifest = pathlib.Path(sys.argv[2]).resolve()
original = jarvis_store.write_json_atomic

def interrupt_before_applied(path, value):
    if pathlib.Path(path).resolve() == manifest and value.get("status") == "applied":
        raise SystemExit(92)
    return original(path, value)

jarvis_store.write_json_atomic = interrupt_before_applied
raise SystemExit(jarvis_store.main(sys.argv[3:]))
`;
    const interrupted = spawnSync(python, [
      "-c", interrupt, path.join(root, "tools"), fixture.manifest,
      "apply", "--target", fixture.target, "--manifest", fixture.manifest,
      "--settings", fixture.settings, "--database", fixture.database,
      "--report", fixture.report,
    ], { encoding: "utf8" });
    assert.equal(interrupted.status, 92, interrupted.stderr);
    const prepared = assertManifest(fixture.manifest);
    assert.equal(prepared.status, "prepared");
    assert.equal(sha256(fixture.target), prepared.applied_target_sha256);

    const rolledBack = runStore("rollback", fixture);
    assert.equal(rolledBack.status, 0, rolledBack.stderr);
    assert.equal(fs.existsSync(fixture.target), false);
    assert.equal(assertManifest(fixture.manifest).status, "rolled_back");
  });
});

test("a backup flush error produces a structured, path-safe result", () => {
  withFixture(fixture => {
    createExistingTarget(fixture);
    const before = sha256(fixture.target);
    const failFlush = String.raw`
import errno, sys
sys.path.insert(0, sys.argv.pop(1))
import jarvis_store

def fail(path):
    raise OSError(errno.EBADF, "flush failed", str(path))

jarvis_store.fsync_file = fail
raise SystemExit(jarvis_store.main())
`;
    const result = spawnSync(python, [
      "-B", "-c", failFlush, path.dirname(storeTool), "apply",
      "--target", fixture.target, "--manifest", fixture.manifest,
      "--settings", fixture.settings, "--database", fixture.database, "--report", fixture.report,
    ], { encoding: "utf8" });
    assert.equal(result.status, 2);
    const operation = JSON.parse(result.stdout);
    assert.equal(validateOperation(operation), true, JSON.stringify(validateOperation.errors));
    assert.equal(operation.status, "failed");
    assert.equal(operation.error.code, "store_io_failed");
    assert.doesNotMatch(result.stdout, /aurelia-jarvis-store-v1-/);
    assert.equal(result.stderr, "");
    assert.equal(fs.existsSync(fixture.manifest), false);
    assert.equal(sha256(fixture.target), before);
  });
});

test("a partial domain failure restores the exact pre-import target", () => {
  withFixture(fixture => {
    const setup = String.raw`
import json, sqlite3, sys
sys.path.insert(0, sys.argv[1])
import jarvis_store
target = sys.argv[2]
connection = sqlite3.connect(target)
jarvis_store.configure_connection(connection)
jarvis_store.initialize_store(connection)
source_id = "99999999-9999-4999-8999-999999999999"
destination_id = jarvis_store.target_id("projects", "33333333-3333-4333-8333-333333333333")
payload = json.dumps({"sentinel": True}, separators=(",", ":"), sort_keys=True)
digest = jarvis_store.sha256_bytes(payload.encode())
with connection:
    connection.execute(
        "INSERT INTO projects VALUES(?, 'jarvis', ?, ?, ?)",
        (destination_id, source_id, payload, digest),
    )
connection.close()
`;
    const prepared = spawnSync(python, [
      "-c", setup, path.join(root, "tools"), fixture.target,
    ], { encoding: "utf8" });
    assert.equal(prepared.status, 0, prepared.stderr);
    const before = sha256(fixture.target);
    const result = runStore("apply", fixture);
    assert.equal(result.status, 2);
    assert.equal(result.operation.status, "failed");
    assert.equal(result.operation.restored, true);
    assert.equal(sha256(fixture.target), before, "failed apply did not restore the exact target");
    assert.equal(fs.existsSync(fixture.manifest), false);
    assert.equal(fs.existsSync(path.join(fixture.directory, "backup-manifest.target.sqlite3")), false);
  });
});

test("rollback restores an existing target and its unrelated Aurelia data", () => {
  withFixture(fixture => {
    createExistingTarget(fixture);
    const before = sha256(fixture.target);

    const applied = runStore("apply", fixture);
    assert.equal(applied.status, 0, applied.stderr);
    const manifest = assertManifest(fixture.manifest);
    assert.equal(manifest.target_existed, true);
    assert.equal(manifest.pre_target_sha256, before);
    assert.equal(sha256(path.join(fixture.directory, manifest.backup_file)), before);

    const rolledBack = runStore("rollback", fixture);
    assert.equal(rolledBack.status, 0, rolledBack.stderr);
    assert.equal(sha256(fixture.target), before);
    const check = spawnSync(python, [
      "-c",
      "import sqlite3,sys; c=sqlite3.connect(sys.argv[1]); print(c.execute(\"SELECT value FROM metadata WHERE key='sentinel'\").fetchone()[0])",
      fixture.target,
    ], { encoding: "utf8" });
    assert.equal(check.status, 0, check.stderr);
    assert.equal(check.stdout.trim(), "keep-me");
  });
});

test("an interrupted rollback resumes without overwriting newer target data", () => {
  for (const targetExisted of [false, true]) {
    withFixture(fixture => {
      const before = targetExisted ? createExistingTarget(fixture) : null;
      const applied = runStore("apply", fixture);
      assert.equal(applied.status, 0, applied.stderr);

      const interrupt = String.raw`
import pathlib, sys
sys.path.insert(0, sys.argv[1])
import jarvis_store

manifest = pathlib.Path(sys.argv[2]).resolve()
original = jarvis_store.write_json_atomic

def interrupt_after_restore(path, value):
    if pathlib.Path(path).resolve() == manifest and value.get("status") == "rolled_back":
        raise SystemExit(93)
    return original(path, value)

jarvis_store.write_json_atomic = interrupt_after_restore
raise SystemExit(jarvis_store.main(sys.argv[3:]))
`;
      const interrupted = spawnSync(python, [
        "-c", interrupt, path.join(root, "tools"), fixture.manifest,
        "rollback", "--target", fixture.target, "--manifest", fixture.manifest,
        "--settings", fixture.settings, "--database", fixture.database,
      ], { encoding: "utf8" });
      assert.equal(interrupted.status, 93, interrupted.stderr);
      assert.equal(assertManifest(fixture.manifest).status, "rolling_back");
      if (targetExisted) assert.deepEqual(fs.readFileSync(fixture.target), before);
      else assert.equal(fs.existsSync(fixture.target), false);

      fs.writeFileSync(fixture.target, "newer-unrelated-state", "utf8");
      const refused = runStore("rollback", fixture);
      assert.equal(refused.status, 2);
      assert.equal(refused.operation.error.code, "target_hash_mismatch");
      assert.equal(fs.readFileSync(fixture.target, "utf8"), "newer-unrelated-state");

      if (targetExisted) fs.writeFileSync(fixture.target, before);
      else fs.rmSync(fixture.target);
      const resumed = runStore("rollback", fixture);
      assert.equal(resumed.status, 0, resumed.stderr);
      assert.equal(assertManifest(fixture.manifest).status, "rolled_back");
      if (targetExisted) assert.deepEqual(fs.readFileSync(fixture.target), before);
      else assert.equal(fs.existsSync(fixture.target), false);
    });
  }
});

test("verify and rollback refuse a target changed after apply", () => {
  withFixture(fixture => {
    assert.equal(runStore("apply", fixture).status, 0);
    fs.appendFileSync(fixture.target, "changed-after-apply", "utf8");
    for (const mode of ["verify", "rollback"]) {
      const result = runStore(mode, fixture);
      assert.equal(result.status, 2);
      assert.equal(result.operation.error.code, "target_hash_mismatch");
    }
  });
});
