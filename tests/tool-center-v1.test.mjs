import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import Ajv2020 from "ajv/dist/2020.js";
import addFormats from "ajv-formats";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const contract = path.join(root, "tool-center", "v1");
const read = relative => JSON.parse(fs.readFileSync(path.join(contract, relative), "utf8"));

function validator(schemaName) {
  const ajv = new Ajv2020({ allErrors: true, strict: true });
  addFormats(ajv);
  return ajv.compile(read(schemaName));
}

const validateCandidate = validator("release-candidate.schema.json");
const validateMatrix = validator("compatibility-matrix.schema.json");

function readyErrors(candidate) {
  if (candidate.status !== "ready") return [];
  const errors = [];
  if (!candidate.release_version) errors.push("ready release has no version");
  if (candidate.blockers.length) errors.push("ready release still has blockers");
  for (const platform of candidate.platforms) {
    const label = `${candidate.app_id}/${platform.os}`;
    if (!platform.artifact) errors.push(`${label} has no immutable artifact`);
    if (platform.signature.status !== "verified" || !platform.signature.schemes.length ||
        !platform.signature.identity || !platform.signature.evidence) {
      errors.push(`${label} lacks verified signing evidence`);
    }
    if (platform.installed_smoke.status !== "passed" || !platform.installed_smoke.evidence) {
      errors.push(`${label} lacks installed smoke evidence`);
    }
    if (platform.rollback.status !== "passed" || !platform.rollback.evidence ||
        !platform.rollback.prior_version_preserved) {
      errors.push(`${label} lacks rollback evidence`);
    }
  }
  return errors;
}

test("staged Tool Center records validate strictly", () => {
  const candidate = read("fixtures/palamedes-candidate.json");
  const matrix = read("fixtures/compatibility-matrix.json");
  assert.equal(validateCandidate(candidate), true, JSON.stringify(validateCandidate.errors));
  assert.equal(validateMatrix(matrix), true, JSON.stringify(validateMatrix.errors));
});

test("the current matrix does not overstate release readiness", () => {
  const matrix = read("fixtures/compatibility-matrix.json");
  assert.equal(matrix.rows.some(row => row.status === "compatible"), false);
  for (const row of matrix.rows) {
    assert.equal(row.standalone_required, true);
    assert.ok(row.blockers.length > 0);
  }
});

test("ready status requires signed artifacts, installed smoke, and rollback proof", () => {
  const candidate = read("fixtures/palamedes-candidate.json");
  candidate.status = "ready";
  assert.equal(validateCandidate(candidate), false);
  assert.ok(readyErrors(candidate).length >= candidate.platforms.length * 3);

  candidate.release_version = "1.0.0";
  candidate.blockers = [];
  for (const platform of candidate.platforms) {
    platform.artifact = { name: `palamedes-${platform.os}-1.0.0`, sha256: "a".repeat(64) };
    platform.signature = {
      status: "verified",
      schemes: platform.os === "windows" ? ["authenticode"]
        : platform.os === "macos" ? ["apple-developer-id", "apple-notarization"]
          : ["gpg"],
      identity: "Palamedes release identity",
      evidence: "https://example.test/signature",
    };
    platform.installed_smoke = { status: "passed", evidence: "https://example.test/smoke" };
    platform.rollback = {
      status: "passed",
      evidence: "https://example.test/rollback",
      prior_version_preserved: true,
    };
  }
  assert.equal(validateCandidate(candidate), true, JSON.stringify(validateCandidate.errors));
  assert.deepEqual(readyErrors(candidate), []);

  candidate.platforms[0].signature.schemes = ["gpg"];
  assert.equal(validateCandidate(candidate), false, "Windows readiness requires Authenticode");
});

test("release versions use strict SemVer", () => {
  const candidate = read("fixtures/palamedes-candidate.json");
  for (const version of ["01.0.0", "1.0.0-01", "1.0.0-alpha..1", "1.0.0+"]) {
    candidate.release_version = version;
    assert.equal(validateCandidate(candidate), false, version);
  }
  candidate.release_version = "1.0.0-rc.1+build.7";
  assert.equal(validateCandidate(candidate), true, JSON.stringify(validateCandidate.errors));
});

test("compatible rows must match a ready release and the matrix Wire Bus version", () => {
  const matrix = read("fixtures/compatibility-matrix.json");
  const candidate = read("fixtures/palamedes-candidate.json");
  const row = matrix.rows.find(item => item.app_id === "palamedes");
  row.status = "compatible";
  row.blockers = [];
  assert.equal(validateMatrix(matrix), false, "compatible rows require a released candidate");
  row.release_version = "1.0.0";
  assert.equal(validateMatrix(matrix), true, JSON.stringify(validateMatrix.errors));

  const errors = [];
  if (candidate.status !== "ready") errors.push("candidate is not ready");
  if (!row.release_version || row.release_version !== candidate.release_version) {
    errors.push("released version does not match the candidate");
  }
  if (row.source_revision !== candidate.source_revision) errors.push("source revision changed");
  if (!row.wire_versions.includes(matrix.wire_version)) errors.push("Wire Bus version is unsupported");
  assert.deepEqual(errors, [
    "candidate is not ready",
    "released version does not match the candidate"
  ]);
});

test("matrix rows are unique by application and source revision", () => {
  const matrix = read("fixtures/compatibility-matrix.json");
  const keys = matrix.rows.map(row => `${row.app_id}:${row.source_revision}`);
  assert.equal(new Set(keys).size, keys.length);
});
