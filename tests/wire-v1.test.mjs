import assert from "node:assert/strict";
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

function assertFixtureSetInvariants(set) {
  const request = set.get("context-share-request.json");
  const approval = set.get("context-share-approved.json");
  const delivery = set.get("context-share-delivery.json");
  const result = set.get("structured-result.json");

  assert.equal(approval.payload.request_message_id, request.message_id);
  assert.equal(approval.correlation_id, request.correlation_id);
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
  assert.equal(delivery.payload.content.untrusted, true);

  assert.equal(result.payload.request_message_id, request.message_id);
  assert.equal(result.correlation_id, request.correlation_id);
  assert.equal(result.causation_id, delivery.message_id);
  assert.equal(result.payload.grant_id, delivery.payload.grant_id);
  assert.equal(result.payload.context_id, delivery.payload.context_id);
  assert.equal(result.payload.context_revision, delivery.payload.context_revision);
  assert.equal(result.payload.context_sha256, delivery.payload.context_sha256);
  assert.ok(Date.parse(request.expires_at) > Date.parse(request.sent_at));
  assert.ok(Date.parse(approval.payload.valid_until) > Date.parse(approval.payload.decided_at));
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
  const unsafe = clone(fixtures.get("provider-offline.json"));
  unsafe.payload.context_shared = true;
  unsafe.payload.fallback = "none";
  assert.equal(validate("error.schema.json", unsafe).valid, false);
});
