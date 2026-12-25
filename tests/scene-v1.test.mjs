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

// Consilium's own cards, as its checker emits them. They are what the bridge is tested with,
// not messages of this contract, so the manifest does not list the file.
const CONSILIUM_CARDS = "consilium-cards.json";
// The components that hold a card, and what Consilium calls the two that are named differently here.
const CARDS = ["chart", "table", "stats", "steps", "kanban", "tree", "matrix", "poll", "form", "diff", "approval", "schedule"];
const CARD_COMPONENT = { timeline: "schedule", map: "map_pin" };
const NOT_CARRIED = ["diagram", "model", "dashboard"];

test("every fixture file is declared in the manifest", async () => {
  const onDisk = [
    ...(await readdir(fixtureDir)).filter(
      (name) => name.endsWith(".json") && name !== "manifest.json" && name !== CONSILIUM_CARDS,
    ),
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

const sceneSchema = () => ajv.getSchema("https://aurelia.local/wire/scene/v1/scene.schema.json").schema;
const acceptedSpawns = () =>
  manifest
    .filter((entry) => entry.valid && entry.accepted !== null && fixtures.get(entry.file).type === "SCENE_SPAWN")
    .map((entry) => fixtures.get(entry.file));

test("every component has a fixture that is accepted", () => {
  const shown = new Set(acceptedSpawns().flatMap((scene) => (scene.windows ?? []).map((window) => window.component)));
  const components = sceneSchema().$defs.window.properties.component.enum;
  for (const name of CARDS) assert.ok(components.includes(name), `${name} is a component`);
  for (const name of components) assert.ok(shown.has(name), `${name} has no accepted fixture`);
});

test("everything in a card has a bound", () => {
  // A list says how long it may be, a text how long, an open object how many names it may hold.
  const defs = sceneSchema().$defs;
  const walk = (node, trail) => {
    if (Array.isArray(node)) return node.forEach((item, index) => walk(item, `${trail}[${index}]`));
    if (!node || typeof node !== "object") return;
    if (node.type === "array") assert.equal(typeof node.maxItems, "number", `${trail} has no maxItems`);
    if (node.type === "string") {
      const fixed = typeof node.pattern === "string" && !/[*+]/.test(node.pattern);
      assert.ok(typeof node.maxLength === "number" || fixed, `${trail} has no maxLength`);
    }
    if (node.type === "object" && node.additionalProperties !== false) {
      assert.equal(typeof node.maxProperties, "number", `${trail} has no maxProperties`);
    }
    for (const [key, inner] of Object.entries(node)) walk(inner, `${trail}.${key}`);
  };
  for (const name of [...CARDS, "user_action", "action_scalar"]) walk(defs[name], name);
  assert.equal(typeof defs.num.minimum, "number");
  assert.equal(typeof defs.num.maximum, "number");
});

test("an approval offers its three fixed answers and no wording of its own", () => {
  const approval = sceneSchema().$defs.approval;
  assert.deepEqual(Object.keys(approval.properties).sort(), ["action", "blast_radius", "command", "details", "risk", "rollback"]);
  assert.equal(approval.additionalProperties, false);
  assert.deepEqual(approval.properties.risk.enum, ["low", "medium", "high"]);
});

test("a form field is one of five plain kinds", () => {
  const field = sceneSchema().$defs.form.properties.fields.items;
  assert.deepEqual(field.properties.kind.enum, ["text", "textarea", "number", "select", "checkbox"]);
  assert.equal(field.additionalProperties, false);
});

test("an answer is a name, a version and a little bounded data", () => {
  const action = sceneSchema().$defs.user_action;
  assert.deepEqual(Object.keys(action.properties).sort(), ["action_id", "payload", "source_window", "storyline_id", "type", "version"]);
  assert.equal(action.additionalProperties, false);
  assert.ok(!action.required.includes("payload") && !action.required.includes("version"));
  const payload = action.properties.payload;
  assert.equal(payload.maxProperties, 8);
  const [scalar, list, named] = payload.additionalProperties.anyOf;
  assert.equal(scalar.$ref, "#/$defs/action_scalar");
  assert.deepEqual([list.type, list.maxItems, list.items.$ref], ["array", 64, "#/$defs/id"]);
  assert.deepEqual([named.type, named.maxProperties, named.additionalProperties.$ref], ["object", 32, "#/$defs/action_scalar"]);
  // The old form, a bare choice, is still an answer.
  assert.ok(validate("scene.schema.json", fixtures.get("user-action.json")).valid);
});

test("Consilium's cards are all accounted for", async () => {
  const { types, cards } = await readJson(path.join(fixtureDir, CONSILIUM_CARDS));
  assert.equal(types.length, 16);
  for (const type of types) assert.ok(cards.some(({ card }) => card.type === type), `no example of a ${type} card`);
  for (const { card } of cards) {
    for (const field of ["id", "type", "version", "title", "state"]) assert.ok(field in card, `${card.type} card has no ${field}`);
  }
  // Each kind that is carried arrives, through the bridge, as a window of its component.
  const windows = ["scene-spawn-from-consilium.json", "scene-spawn-from-consilium-more.json"].flatMap(
    (file) => fixtures.get(file).windows,
  );
  const carried = types.filter((type) => !NOT_CARRIED.includes(type));
  assert.deepEqual(windows.map((window) => window.id).sort(), carried.map((type) => `card_${type}`).sort());
  for (const window of windows) {
    const type = window.id.slice("card_".length);
    assert.equal(window.component, CARD_COMPONENT[type] ?? type);
  }
});
