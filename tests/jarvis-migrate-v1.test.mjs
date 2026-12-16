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
const tool = path.join(root, "tools", "jarvis_migrate.py");
const reportSchema = JSON.parse(fs.readFileSync(
  path.join(root, "migration", "jarvis-v1", "schemas", "report.schema.json"),
  "utf8",
));
const settingsSchema = JSON.parse(fs.readFileSync(
  path.join(root, "migration", "jarvis-v1", "schemas", "aurelia-core-settings.schema.json"),
  "utf8",
));

const ajv = new Ajv2020({ allErrors: true, strict: true });
addFormats(ajv);
const validateReport = ajv.compile(reportSchema);
const validateSettings = ajv.compile(settingsSchema);

function findPython() {
  const candidates = [
    process.env.PYTHON,
    process.platform === "win32" ? "python" : "python3",
    "python3",
    "python",
  ].filter(Boolean);
  for (const candidate of [...new Set(candidates)]) {
    const probe = spawnSync(candidate, ["--version"], { encoding: "utf8" });
    if (probe.status === 0) return candidate;
  }
  throw new Error("Python 3 is required for the JARVIS migration contract tests");
}

const python = findPython();
const sha256 = file => createHash("sha256").update(fs.readFileSync(file)).digest("hex");

function stageFixture(options = {}) {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), "aurelia-jarvis-v1-"));
  const settings = path.join(directory, "settings.json");
  const database = path.join(directory, "jarvis.sqlite3");
  const sourceSettings = JSON.parse(fs.readFileSync(
    path.join(fixtureDir, "settings-valid.json"),
    "utf8",
  ));
  const updatedSettings = options.settings?.(sourceSettings) ?? sourceSettings;
  fs.writeFileSync(settings, `${JSON.stringify(updatedSettings, null, 2)}\n`, "utf8");

  const create = String.raw`
import sqlite3, sys
from pathlib import Path
database, source, user_version, extra = sys.argv[1:]
connection = sqlite3.connect(database)
connection.executescript(Path(source).read_text(encoding="utf-8"))
connection.execute("PRAGMA user_version=" + user_version)
if extra:
    connection.executescript(extra)
connection.commit()
connection.close()
`;
  const result = spawnSync(python, [
    "-c", create, database, path.join(fixtureDir, "source.sql"),
    String(options.userVersion ?? 0), options.extraSql ?? "",
  ], { encoding: "utf8" });
  assert.equal(result.status, 0, result.stderr);
  return { directory, settings, database };
}

function runMigration(mode, fixture) {
  const result = spawnSync(python, [
    tool, mode, "--settings", fixture.settings, "--database", fixture.database,
  ], { encoding: "utf8" });
  assert.equal(result.signal, null, result.stderr);
  assert.ok(result.stdout.trim(), "migration tool did not emit a report");
  const report = JSON.parse(result.stdout);
  assert.equal(validateReport(report), true, JSON.stringify(validateReport.errors));
  return { ...result, report };
}

function withFixture(options, callback) {
  const fixture = stageFixture(options);
  try {
    return callback(fixture);
  } finally {
    fs.rmSync(fixture.directory, { recursive: true, force: true });
  }
}

test("core settings contract separates Aurelia identity, local approvals, and audit receipts", () => {
  const settings = {
    version: 1,
    identity: {
      instance_id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
      source_identities: [{
        application: "jarvis",
        instance_id: "11111111-1111-4111-8111-111111111111",
      }],
    },
    approvals: { require_local_confirmation: true, default_ttl_seconds: 900 },
    audit: {
      digest: "sha256",
      source_imports: [{
        report_sha256: "a".repeat(64),
        source_database_sha256: "b".repeat(64),
        mode: "dry-run",
      }],
    },
  };
  assert.equal(validateSettings(settings), true, JSON.stringify(validateSettings.errors));
  settings.approvals.require_local_confirmation = false;
  assert.equal(validateSettings(settings), false, "imported settings cannot disable local approval");
});

test("inspect and dry-run are deterministic, read-only, and transform tasks and projects", () => {
  withFixture({}, fixture => {
    const before = { settings: sha256(fixture.settings), database: sha256(fixture.database) };
    const firstInspect = runMigration("inspect", fixture);
    const secondInspect = runMigration("inspect", fixture);
    assert.equal(firstInspect.status, 0, firstInspect.stderr);
    assert.equal(secondInspect.status, 0, secondInspect.stderr);
    assert.equal(firstInspect.stdout, secondInspect.stdout);
    assert.equal(firstInspect.report.status, "ready");
    assert.equal(firstInspect.report.domains.tasks.accepted, 1);
    assert.equal(firstInspect.report.domains.projects.accepted, 1);
    assert.equal("records" in firstInspect.report.domains.tasks, false);

    const firstDryRun = runMigration("dry-run", fixture);
    const secondDryRun = runMigration("dry-run", fixture);
    assert.equal(firstDryRun.status, 0, firstDryRun.stderr);
    assert.equal(secondDryRun.status, 0, secondDryRun.stderr);
    assert.equal(firstDryRun.stdout, secondDryRun.stdout);
    assert.equal(firstDryRun.report.domains.tasks.records[0].schema, "aurelia.task.v1");
    assert.equal(firstDryRun.report.domains.projects.records[0].schema, "aurelia.project.v1");
    assert.deepEqual(
      { settings: sha256(fixture.settings), database: sha256(fixture.database) },
      before,
      "source files changed during read-only migration",
    );
  });
});

test("legacy desktop settings use the source default when privacy mode is absent", () => {
  withFixture({ settings: settings => { delete settings.desktop.privacy_mode_enabled; } }, fixture => {
    const result = runMigration("dry-run", fixture);
    assert.equal(result.status, 0);
    assert.equal(result.report.settings.desktop.privacy_mode_enabled, false);
  });
  withFixture({ settings: settings => { settings.desktop.privacy_mode_enabled = null; } }, fixture => {
    const result = runMigration("dry-run", fixture);
    assert.equal(result.status, 2);
    assert.ok(result.report.findings.some(finding =>
      finding.code === "invalid_setting" && finding.location === "settings.desktop.privacy_mode_enabled"));
  });
});

test("unknown and sensitive settings are excluded and missing roots require review", () => {
  withFixture({
    settings(settings) {
      settings.oauth_token = "never-copy-this-token";
      settings.future_feature = { enabled: true };
      settings.integrations.future_provider = true;
      settings.federation.shared_roots = [{
        path: path.join(os.tmpdir(), "aurelia-definitely-missing-root"),
        permissions: ["list", "read"],
      }];
      return settings;
    },
  }, fixture => {
    const result = runMigration("dry-run", fixture);
    assert.equal(result.status, 2);
    assert.equal(result.report.status, "review_required");
    assert.doesNotMatch(result.stdout, /never-copy-this-token/);
    const codes = new Set(result.report.findings.map(finding => finding.code));
    assert.ok(codes.has("unknown_setting"));
    assert.ok(codes.has("sensitive_setting_excluded"));
    assert.ok(codes.has("missing_root"));
    assert.equal("future_provider" in result.report.settings.integrations, false);
    assert.equal(result.report.settings.shared_roots[0].requires_approval, true);
    assert.equal("path" in result.report.settings.shared_roots[0], false);
  });
});

test("a newer database schema blocks migration", () => {
  withFixture({ userVersion: 1 }, fixture => {
    const result = runMigration("inspect", fixture);
    assert.equal(result.status, 2);
    assert.equal(result.report.status, "blocked");
    assert.ok(result.report.findings.some(finding => finding.code === "newer_database_schema"));
  });
});

test("an active SQLite WAL blocks an incomplete immutable read", () => {
  withFixture({}, fixture => {
    const wal = `${fixture.database}-wal`;
    fs.writeFileSync(wal, "pending-source-state", "utf8");
    const before = sha256(wal);
    const result = runMigration("inspect", fixture);
    assert.equal(result.status, 2);
    assert.equal(result.report.status, "blocked");
    assert.ok(result.report.findings.some(finding => finding.code === "active_wal"));
    assert.equal(sha256(wal), before);
    assert.equal(result.report.domains.tasks.seen, 0);
  });
});

test("missing input reports are structured and never disclose their paths", () => {
  withFixture({}, fixture => {
    const privatePath = path.join(fixture.directory, "private-customer-settings.json");
    const result = runMigration("inspect", { ...fixture, settings: privatePath });
    assert.equal(result.status, 2);
    assert.equal(result.report.status, "blocked");
    assert.equal(result.report.findings[0].code, "source_unreadable");
    assert.equal(result.report.findings[0].message, "Required JARVIS settings file is unavailable");
    assert.doesNotMatch(result.stdout, /private-customer-settings|aurelia-jarvis-v1/);
    assert.equal(result.stderr, "");
  });
});

test("a WAL removed during inspection cannot escape as a traceback", () => {
  withFixture({}, fixture => {
    const probe = String.raw`
import importlib.util, pathlib, sys
spec = importlib.util.spec_from_file_location("jarvis_migrate", sys.argv[1])
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
original_stat = pathlib.Path.stat
def racing_stat(self, *args, **kwargs):
    if str(self).endswith("-wal"):
        raise FileNotFoundError(str(self))
    return original_stat(self, *args, **kwargs)
pathlib.Path.stat = racing_stat
raise SystemExit(module.main(["inspect", "--settings", sys.argv[2], "--database", sys.argv[3]]))
`;
    const result = spawnSync(python, ["-c", probe, tool, fixture.settings, fixture.database], {
      encoding: "utf8",
    });
    assert.equal(result.signal, null, result.stderr);
    assert.equal(result.status, 0, result.stderr);
    assert.equal(result.stderr, "");
    const report = JSON.parse(result.stdout);
    assert.equal(validateReport(report), true, JSON.stringify(validateReport.errors));
    assert.equal(report.status, "ready");
  });
});

test("the first slice blocks unbounded domain exports", () => {
  const extraSql = `
WITH RECURSIVE sequence(number) AS (
  SELECT 1 UNION ALL SELECT number + 1 FROM sequence WHERE number < 25000
)
INSERT INTO tasks SELECT
  printf('55555555-5555-4555-8555-%012d', number), 'Bounded task', '', 'open', 2,
  '2026-12-16T10:00:00+00:00', '2026-12-16T10:00:00+00:00', NULL, NULL,
  '2026-12-16T10:00:00+00:00', NULL
FROM sequence;
`;
  withFixture({ extraSql }, fixture => {
    const result = runMigration("inspect", fixture);
    assert.equal(result.status, 2);
    assert.equal(result.report.status, "blocked");
    assert.equal(result.report.domains.tasks.seen, 25001);
    assert.ok(result.report.findings.some(finding => finding.code === "domain_record_limit"));
  });
});

test("malformed rows and duplicate source IDs are rejected without leaking their IDs", () => {
  const extraSql = `
INSERT INTO tasks SELECT * FROM tasks;
INSERT INTO projects VALUES (
  '44444444-4444-4444-8444-444444444444', '', '', 'completed', 9, 12, '', 'not-json',
  'ultraviolet', 4, 'not-a-date', 'not-a-date', 'not-a-date'
);
`;
  withFixture({ extraSql }, fixture => {
    const result = runMigration("dry-run", fixture);
    assert.equal(result.status, 2);
    assert.equal(result.report.status, "blocked");
    assert.equal(result.report.domains.tasks.seen, 2);
    assert.equal(result.report.domains.tasks.accepted, 1);
    assert.equal(result.report.domains.tasks.rejected, 1);
    assert.equal(result.report.domains.projects.rejected, 1);
    const errors = result.report.domains.tasks.rejections.flatMap(item => item.errors);
    assert.ok(errors.some(error => error.code === "duplicate_source_id"));
    assert.doesNotMatch(result.stdout, /44444444-4444-4444-8444-444444444444/);
  });
});
