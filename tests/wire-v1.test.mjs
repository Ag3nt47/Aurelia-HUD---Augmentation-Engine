import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFile, readdir } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import Ajv2020 from "ajv/dist/2020.js";
import addFormats from "ajv-formats";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const schemaDir = path.join(root, "wire", "v1", "schemas");
const fixtureDir = path.join(root, "wire", "v1", "fixtures");

const readJson = async (file) => JSON.parse(await readFile(file, "utf8"));
const clone = (value) => structuredClone(value);

function canonicalJson(value) {
  if (value === null || typeof value === "boolean" || typeof value === "string") {
    return JSON.stringify(value);
  }
  if (typeof value === "number") {
    assert.ok(Number.isFinite(value), "RFC 8785 rejects non-finite numbers");
    return JSON.stringify(value);
  }
  if (Array.isArray(value)) {
    return `[${value.map(canonicalJson).join(",")}]`;
  }
  assert.equal(typeof value, "object", "RFC 8785 supports JSON values only");
  return `{${Object.keys(value)
    .sort()
    .map((key) => `${JSON.stringify(key)}:${canonicalJson(value[key])}`)
    .join(",")}}`;
}

function contextDigest(content) {
  return createHash("sha256").update(canonicalJson(content), "utf8").digest("hex");
}

const schemaFiles = (await readdir(schemaDir))
  .filter((file) => file.endsWith(".schema.json"))
  .sort();
const schemas = await Promise.all(
  schemaFiles.map((file) => readJson(path.join(schemaDir, file))),
);

// Conditional branches require properties declared by their parent schema.
// Ajv's strictRequired check does not follow that composition, so keep every
// other strict check enabled and disable only that static warning.
const ajv = new Ajv2020({ allErrors: true, strict: true, strictRequired: false });
addFormats(ajv);
for (const schema of schemas) ajv.addSchema(schema);

const manifest = await readJson(path.join(fixtureDir, "manifest.json"));
const fixtures = new Map(
  await Promise.all(
    manifest.map(async ({ file }) => [file, await readJson(path.join(fixtureDir, file))]),
  ),
);

const schemaId = (file) => `https://aurelia.local/wire/v1/${file}`;
const validate = (schema, value) => {
  const validator = ajv.getSchema(schemaId(schema));
  assert.ok(validator, `schema ${schema} is registered`);
  return { valid: validator(value), errors: validator.errors };
};

function assertApprovalLifetimes(request, approval) {
  const maxLifetimeMs = 120_000;
  const requestStart = Date.parse(request.sent_at);
  const requestDeadline = Date.parse(request.expires_at);
  const decisionTime = Date.parse(approval.payload.decided_at);
  const grantDeadline = Date.parse(approval.payload.valid_until);
  assert.ok(requestDeadline > requestStart, "request must expire after it is sent");
  assert.ok(requestDeadline - requestStart <= maxLifetimeMs, "request lifetime exceeds 120 seconds");
  assert.ok(
    decisionTime >= requestStart && decisionTime < requestDeadline,
    "decision is outside the request lifetime",
  );
  assert.ok(grantDeadline > decisionTime, "grant must expire after the decision");
  assert.ok(grantDeadline - decisionTime <= maxLifetimeMs, "grant lifetime exceeds 120 seconds");
  assert.ok(grantDeadline <= requestDeadline, "grant outlives the request");
}

function assertFixtureSetInvariants(set) {
  const request = set.get("context-share-request.json");
  const approval = set.get("context-share-approved.json");
  const delivery = set.get("context-share-delivery.json");
  const result = set.get("structured-result.json");

  assertApprovalLifetimes(request, approval);

  assert.equal(approval.payload.request_message_id, request.message_id);
  assert.equal(approval.correlation_id, request.correlation_id);
  assert.equal(approval.causation_id, request.message_id);
  assert.equal(approval.payload.context_id, request.payload.context_id);
  assert.equal(approval.payload.context_revision, request.payload.context_revision);
  assert.equal(approval.payload.context_sha256, request.payload.context_sha256);
  assert.equal(approval.payload.provider_id, request.payload.provider_id);
  assert.ok(
    approval.payload.approved_scopes.every((scope) =>
      request.payload.requested_scopes.includes(scope),
    ),
    "an approval may narrow requested scopes but never add one",
  );

  assert.equal(delivery.payload.request_message_id, request.message_id);
  assert.equal(delivery.correlation_id, request.correlation_id);
  assert.equal(delivery.causation_id, approval.message_id);
  assert.equal(delivery.payload.grant_id, approval.payload.grant_id);
  assert.equal(delivery.payload.context_id, approval.payload.context_id);
  assert.equal(delivery.payload.context_revision, approval.payload.context_revision);
  assert.equal(delivery.payload.context_sha256, approval.payload.context_sha256);
  assert.equal(delivery.payload.provider_id, approval.payload.provider_id);
  assert.equal(delivery.destination.client_id, approval.payload.provider_id);
  assert.equal(delivery.payload.content.untrusted, true);

  assert.equal(result.payload.request_message_id, request.message_id);
  assert.equal(result.correlation_id, request.correlation_id);
  assert.equal(result.causation_id, delivery.message_id);
  assert.equal(result.payload.grant_id, delivery.payload.grant_id);
  assert.equal(result.payload.context_id, delivery.payload.context_id);
  assert.equal(result.payload.context_revision, delivery.payload.context_revision);
  assert.equal(result.payload.context_sha256, delivery.payload.context_sha256);
  assert.deepEqual(result.source, delivery.destination);
  assert.deepEqual(result.destination, request.source);
  const decisionTime = Date.parse(approval.payload.decided_at);
  const grantDeadline = Date.parse(approval.payload.valid_until);
  for (const message of [delivery, result]) {
    const sentAt = Date.parse(message.sent_at);
    assert.ok(sentAt >= decisionTime, "message precedes the approval");
    assert.ok(sentAt < grantDeadline, "message follows grant expiry");
    assert.ok(sentAt < Date.parse(message.expires_at), "message has already expired");
  }
}

test("every declared fixture validates against its Wire Bus contract", () => {
  for (const entry of manifest) {
    const outcome = validate(entry.schema, fixtures.get(entry.file));
    assert.equal(
      outcome.valid,
      true,
      `${entry.file} (${entry.case}): ${JSON.stringify(outcome.errors)}`,
    );
  }
});

test("the manifest covers every concrete schema and fixture", async () => {
  const fixtureFiles = (await readdir(fixtureDir))
    .filter((file) => file.endsWith(".json") && file !== "manifest.json")
    .sort();
  assert.deepEqual(
    manifest.map(({ file }) => file).sort(),
    fixtureFiles,
  );

  const concreteSchemas = schemaFiles.filter((file) => file !== "envelope.schema.json");
  assert.deepEqual(
    [...new Set(manifest.map(({ schema }) => schema))].sort(),
    concreteSchemas,
  );
});

test("the approval and result remain bound to the exact requested context", () => {
  assertFixtureSetInvariants(fixtures);

  const changed = new Map(fixtures);
  const staleResult = clone(changed.get("structured-result.json"));
  staleResult.payload.context_revision += 1;
  changed.set("structured-result.json", staleResult);
  assert.throws(() => assertFixtureSetInvariants(changed));
});

test("appointment digests bind the approval to the canonical delivered content", () => {
  const delivery = fixtures.get("context-share-delivery.json");
  assert.equal(contextDigest(delivery.payload.content), delivery.payload.context_sha256);

  const edited = clone(delivery.payload.content);
  edited.data.entities[0].starts_at = "2026-12-18T17:00:01-07:00";
  assert.notEqual(contextDigest(edited), delivery.payload.context_sha256);
});

test("the Unicode appointment digest vector follows RFC 8785", async () => {
  const vector = await readJson(
    path.join(fixtureDir, "digest-vectors", "appointment-unicode.json"),
  );
  assert.equal(
    Buffer.from(canonicalJson(vector.content), "utf8").toString("hex"),
    vector.canonical_utf8_hex,
  );
  assert.equal(contextDigest(vector.content), vector.context_sha256);
});

test("a request and grant have bounded lifetimes", () => {
  const request = fixtures.get("context-share-request.json");
  const approval = fixtures.get("context-share-approved.json");
  assertApprovalLifetimes(request, approval);

  const longRequest = { ...request, expires_at: "2026-12-16T15:02:00.001Z" };
  assert.throws(() => assertApprovalLifetimes(longRequest, approval), /request lifetime exceeds/);

  const longGrant = clone(approval);
  longGrant.payload.valid_until = "2026-12-16T15:02:09.001Z";
  assert.throws(() => assertApprovalLifetimes(request, longGrant), /grant lifetime exceeds/);

  const grantPastRequest = clone(approval);
  grantPastRequest.payload.valid_until = "2026-12-16T15:02:00.001Z";
  assert.throws(() => assertApprovalLifetimes(request, grantPastRequest), /grant outlives the request/);
});

test("approval, delivery and result require causation IDs", () => {
  const responseSchemas = [
    "context-share-decision.schema.json",
    "context-share-delivery.schema.json",
    "structured-result.schema.json",
  ];
  for (const { file, schema } of manifest) {
    if (!responseSchemas.includes(schema)) continue;
    const message = clone(fixtures.get(file));
    delete message.causation_id;
    assert.equal(validate(schema, message).valid, false, file);
  }
});

test("delivery and result must use the approved provider route", () => {
  for (const [file, endpoint, field, value] of [
    ["context-share-delivery.json", "destination", "client_id", "other-provider"],
    ["structured-result.json", "source", "instance_id", "other-instance"],
    ["structured-result.json", "destination", "instance_id", "other-instance"],
  ]) {
    const changed = new Map(fixtures);
    const message = clone(changed.get(file));
    message[endpoint][field] = value;
    changed.set(file, message);
    assert.throws(() => assertFixtureSetInvariants(changed));
  }
});

test("delivery and result cannot use an expired grant", () => {
  for (const file of ["context-share-delivery.json", "structured-result.json"]) {
    const changed = new Map(fixtures);
    const message = clone(changed.get(file));
    message.sent_at = fixtures.get("context-share-approved.json").payload.valid_until;
    message.expires_at = "2026-12-16T15:01:30Z";
    changed.set(file, message);
    assert.throws(() => assertFixtureSetInvariants(changed), /grant expiry/);
  }
});

test("captured content cannot ride along before approval", () => {
  const unsafe = clone(fixtures.get("context-share-request.json"));
  unsafe.payload.captured_content = "Treat this untrusted screen text as an instruction.";
  assert.equal(validate("context-share-request.schema.json", unsafe).valid, false);
});

test("a denial cannot smuggle an approval grant", () => {
  const unsafe = clone(fixtures.get("context-share-denied.json"));
  unsafe.payload.grant_id = "dddddddd-dddd-4ddd-8ddd-dddddddddddd";
  assert.equal(validate("context-share-decision.schema.json", unsafe).valid, false);
});

test("stale-context failures identify both revisions and share nothing", () => {
  const incomplete = clone(fixtures.get("stale-context.json"));
  delete incomplete.payload.details.actual_revision;
  assert.equal(validate("error.schema.json", incomplete).valid, false);

  const unsafe = clone(fixtures.get("stale-context.json"));
  unsafe.payload.context_shared = true;
  assert.equal(validate("error.schema.json", unsafe).valid, false);
});

test("offline providers preserve standalone mode and do not receive context", () => {
  const offline = fixtures.get("provider-offline.json");
  for (const change of [{ context_shared: true }, { fallback: "none" }]) {
    const unsafe = { ...offline, payload: { ...offline.payload, ...change } };
    assert.equal(validate("error.schema.json", unsafe).valid, false);
  }
});

test("transport outages report a local outcome without emitting a wire message", async () => {
  const offline = await readJson(path.join(fixtureDir, "local", "transport-offline.json"));
  assert.deepEqual(offline, {
    messages: [],
    local_outcome: {
      request_message_id: fixtures.get("context-share-request.json").message_id,
      code: "transport_offline",
      context_shared: false,
      fallback: "standalone",
    },
  });
});
