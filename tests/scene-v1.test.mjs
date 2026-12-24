import assert from "node:assert/strict";
import { readFile, readdir } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

import Ajv2020 from "ajv/dist/2020.js";
import addFormats from "ajv-formats";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const schemaDir = path.join(root, "wire", "scene", "v1", "schemas");
const fixtureDir = path.join(root, "wire", "scene", "v1", "fixtures");
const readJson = async (file) => JSON.parse(await readFile(file, "utf8"));

// A window's payload schema is chosen by its component, so the branch requires a property the
// parent declares. Every other strict check stays on.
const ajv = new Ajv2020({ allErrors: true, strict: true, strictRequired: false });
addFormats(ajv);
for (const file of (await readdir(schemaDir)).filter((name) => name.endsWith(".schema.json")).sort()) {
  ajv.addSchema(await readJson(path.join(schemaDir, file)));
}
const validate = (schema, value) => {
  const validator = ajv.getSchema(`https://aurelia.local/wire/scene/v1/${schema}`);
  assert.ok(validator, `schema ${schema} is registered`);
  return { valid: validator(value), errors: validator.errors };
};

const manifest = await readJson(path.join(fixtureDir, "manifest.json"));
const fixtures = new Map(
  await Promise.all(manifest.map(async ({ file }) => [file, await readJson(path.join(fixtureDir, file))])),
);

test("every fixture file is declared in the manifest", async () => {
  const onDisk = [
    ...(await readdir(fixtureDir)).filter((name) => name.endsWith(".json") && name !== "manifest.json"),
    ...(await readdir(path.join(fixtureDir, "invalid"))).map((name) => `invalid/${name}`),
  ].sort();
  assert.deepEqual(manifest.map((entry) => entry.file).sort(), onDisk);
});

test("every fixture meets the schema outcome the manifest declares", () => {
  for (const entry of manifest) {
    const outcome = validate(entry.schema, fixtures.get(entry.file));
    assert.equal(outcome.valid, entry.valid, `${entry.file} (${entry.case}): ${JSON.stringify(outcome.errors)}`);
  }
});

test("a spawn fixture that the receiver must refuse says so", () => {
  // `accepted: null` marks a message the schema passes and the receiver's own rules refuse.
  const refused = manifest.filter((entry) => entry.valid && entry.accepted === null);
  assert.ok(refused.length >= 3);
  for (const entry of refused) assert.equal(fixtures.get(entry.file).type, "SCENE_SPAWN", entry.file);
});

test("payloads carry no styling vocabulary", () => {
  const styled = /^(colou?r|css|style_sheet|class(name)?|font|html|background|border|script)$/i;
  const walk = (value, trail) => {
    if (Array.isArray(value)) return value.forEach((item, index) => walk(item, `${trail}[${index}]`));
    if (!value || typeof value !== "object") return;
    for (const [key, inner] of Object.entries(value)) {
      assert.ok(!styled.test(key), `${trail}.${key} is styling, not meaning`);
      walk(inner, `${trail}.${key}`);
    }
  };
  const schema = ajv.getSchema("https://aurelia.local/wire/scene/v1/scene.schema.json").schema;
  walk(schema.$defs, "$defs");
});

test("an action can name a choice and nothing else", () => {
  const action = ajv.getSchema("https://aurelia.local/wire/scene/v1/scene.schema.json").schema.$defs.action_deck
    .properties.actions.items;
  assert.deepEqual(Object.keys(action.properties).sort(), ["id", "label", "style"]);
  assert.equal(action.additionalProperties, false);
});

test("the bus greeting is the only frame that carries the token", () => {
  const bus = ajv.getSchema("https://aurelia.local/wire/scene/v1/bus.schema.json").schema.$defs;
  for (const [name, definition] of Object.entries(bus)) {
    assert.equal("token" in definition.properties, name === "hello", name);
  }
  const scene = JSON.stringify(ajv.getSchema("https://aurelia.local/wire/scene/v1/scene.schema.json").schema);
  assert.ok(!scene.includes("\"token\""));
});
