// Keeps Aurelia's card components in step with Consilium's cards.
//
// Consilium checks every card an AI writes with `parseWidget` (src/genui.mjs in its repository)
// and draws only what comes out. This script runs that real checker over one good example of
// every card type and writes what it emits to wire/scene/v1/fixtures/consilium-cards.json.
// The Python test tests/python/test_cards.py then feeds each one through
// `aurelia.spatial.cards.scene_from_card` and the scene contract, so a change to either app's
// shapes shows up as a failing test and not as a card that quietly stops opening.
//
// Run it from this repository, naming a Consilium checkout:
//
//     node tools/consilium-cards.mjs ../consilium-ai            write the fixture again
//     node tools/consilium-cards.mjs ../consilium-ai --check    exit 1 if the fixture is out of date
//
// It only reads the checkout. The examples below are taken from Consilium's own
// docs/GENERATIVE_WIDGETS.md, tests/genui.test.mjs, src/demo.ts and src/demo-trex-script.ts,
// written the way an AI writes them (the `widget` fence's JSON). Only the names of who owns a
// task are changed; every shape, field and value otherwise is theirs.

import { readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const fixture = path.resolve(here, "..", "wire", "scene", "v1", "fixtures", "consilium-cards.json");
const [checkout, flag] = process.argv.slice(2);
if (!checkout || (flag && flag !== "--check")) {
  console.error("usage: node tools/consilium-cards.mjs <path to a Consilium checkout> [--check]");
  process.exit(2);
}
const consilium = path.resolve(checkout);
const { parseWidget, WIDGET_TYPES } = await import(pathToFileURL(path.join(consilium, "src", "genui.mjs")).href);

const envelope = (widget_id, type, title, data, more = {}) => ({
  widget_id, type, version: 1, title, lifecycle_state: "ready", source_run_id: "task-1", data, ...more,
});

// src/demo.ts builds these two series with arithmetic; the same arithmetic is repeated here.
const round1 = (value) => Math.round(value * 10) / 10;
const climbProfile = Array.from({ length: 43 }, (_, i) => {
  const km = i * 0.3;
  const rise = Math.sin((Math.PI * km) / 12.6);
  return [round1(km), Math.round(1180 + 742 * rise ** 1.4 + 16 * rise * Math.sin(km * 2.3))];
});
const paceAgainstSlope = (shift) => Array.from({ length: 28 }, (_, i) => {
  const slope = -13 + i + shift;
  return [round1(slope), round1(10.5 + 0.035 * slope * slope + 0.22 * slope + 1.3 * Math.sin(i * 1.7 + shift * 4))];
});
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

const EXAMPLES = [
  // tests/genui.test.mjs: `GOOD`, one payload for every registered type.
  ["tests/genui.test.mjs", envelope("good-chart", "chart", "A widget", { kind: "line", unit: "ms", series: [{ name: "p50", points: [[1, 20], [2, 24], [3, 19]] }] })],
  ["tests/genui.test.mjs", envelope("good-diff", "diff", "A widget", { subject: "README.md", changes: [{ id: "c1", heading: "Intro", before: "old line", after: "new line" }] })],
  ["tests/genui.test.mjs", envelope("good-approval", "approval", "A widget", { action: "Delete the build folder", risk: "high", command: "Remove-Item build -Recurse", rollback: "Rebuild takes 8 minutes" })],
  ["tests/genui.test.mjs", envelope("good-tree", "tree", "A widget", { nodes: [{ id: "root", label: "Release" }, { id: "a", parent: "root", label: "Build", owner: "Ada", status: "running" }] })],
  ["tests/genui.test.mjs", envelope("good-diagram", "diagram", "A widget", { code: "graph TD; A-->B" })],
  ["tests/genui.test.mjs", envelope("good-model", "model", "A widget", { units: "mm", parts: [{ name: "Tire", shape: "lathe", profile: [[2, 0], [3, 0.5], [3, 1.5], [2, 2]], color: "#222222" }, { shape: "box", size: [1, 2, 3], position: [0, 1, 0], rotation: [0, 45, 0] }] })],
  ["tests/genui.test.mjs", envelope("good-dashboard", "dashboard", "A widget", { columns: 2, note: "The last hour.", items: [{ widget: "latency", span: 2 }, { widget: "errors" }, { widget: "todo", height: "tall" }] })],
  ["tests/genui.test.mjs", envelope("good-map", "map", "A widget", { latitude: 27.8, longitude: -81.7, zoom: 6, label: "Florida" })],
  ["tests/genui.test.mjs", envelope("good-table", "table", "A widget", { columns: ["Endpoint", "p95 ms"], rows: [["/thumb", 61], ["/render", 480]] })],
  ["tests/genui.test.mjs", envelope("good-kanban", "kanban", "A widget", { columns: [{ id: "todo", title: "To do", cards: [{ id: "c1", title: "Fix the cache key", owner: "Ada" }] }, { id: "done", title: "Done", cards: [] }] })],
  ["tests/genui.test.mjs", envelope("good-timeline", "timeline", "A widget", { items: [{ id: "a", label: "Build", start: "2026-12-01", end: "2026-12-05", status: "running" }, { id: "b", label: "Ship", start: "2026-12-08", milestone: true }] })],
  ["tests/genui.test.mjs", envelope("good-matrix", "matrix", "A widget", { columns: ["Windows", "Mac"], rows: [{ label: "Rust core", cells: ["pass", { state: "fail", text: "2" }] }] })],
  ["tests/genui.test.mjs", envelope("good-stats", "stats", "A widget", { items: [{ label: "CPU", value: 42, unit: "%", percent: 42, state: "ok" }, { label: "Failures", value: 3 }] })],
  ["tests/genui.test.mjs", envelope("good-poll", "poll", "A widget", { question: "Which store?", options: [{ id: "mem", label: "In memory" }, { id: "redis", label: "Redis" }] })],
  ["tests/genui.test.mjs", envelope("good-form", "form", "A widget", { fields: [{ id: "width", label: "Width (mm)", kind: "number", value: 205, required: true }, { id: "rim", label: "Rim", kind: "select", options: ["15", "16"] }] })],
  ["tests/genui.test.mjs", envelope("good-steps", "steps", "A widget", { steps: [{ id: "a", title: "Install", state: "done", command: "npm ci" }, { id: "b", title: "Build", state: "failed", output: "error TS2339" }] })],

  // docs/GENERATIVE_WIDGETS.md: the envelope example and the model example.
  ["docs/GENERATIVE_WIDGETS.md", { widget_id: "deploy-gate", type: "approval", version: 1, title: "Deploy to staging", lifecycle_state: "ready", source_run_id: "task-5034",
    data: { action: "Push build 0.3.91 to the staging server", risk: "medium" } }],
  ["docs/GENERATIVE_WIDGETS.md", { widget_id: "leg", type: "model", version: 1, title: "A leg that walks", lifecycle_state: "ready", source_run_id: "task-7",
    data: { units: "m", ground: true,
      parts: [
        { id: "thigh", name: "Thigh", shape: "capsule", radius: 0.12, height: 0.5, position: [0, 1, 0], offset: [0, -0.25, 0], color: "#4a7a3a", pattern: "scales", color2: "#2c4a22" },
        { id: "shin", parent: "thigh", name: "Shin", shape: "loft", path: [[0, 0, 0, 0.1], [0, -0.25, 0.02, 0.08], [0, -0.5, 0, 0.05, 0.07]], position: [0, -0.5, 0], color: "#4a7a3a" }],
      animations: [{ id: "walk", name: "Walk", duration: 1,
        tracks: [{ part: "thigh", rotation: [[0, -25, 0, 0], [0.5, 25, 0, 0], [1, -25, 0, 0]] }, { part: "shin", rotation: [[0, 0, 0, 0], [0.25, 40, 0, 0], [0.5, 0, 0, 0]] }],
        events: [{ at: 0.5, sound: "step" }] }],
      sounds: [{ id: "step", name: "Step", layers: [{ wave: "noise", from: 300, to: 80, length: 0.2, filter: { type: "lowpass", from: 900, to: 200 } }] }],
      music: { tempo: 100, tracks: [{ wave: "square", notes: [[0, "E2", 1], [1, "G2", 1], [2, "A2", 2]] }, { wave: "kick", notes: [0, 2] }] } } }],

  // src/demo.ts: the Ridgeline Loop demo.
  ["src/demo.ts", envelope("climb", "chart", "Ridgeline Loop: the climb", { kind: "area", unit: " m", x_label: "Distance (km)", y_label: "Height", series: [{ name: "Height above sea level", points: climbProfile }] }, { source_run_id: "ridgeline" })],
  ["src/demo.ts", envelope("visitors", "chart", "Hikers through the gate each month", { kind: "bar", categories: MONTHS, series: [
    { name: "2025", values: [210, 260, 480, 910, 1620, 2380, 3140, 3020, 1890, 1040, 390, 240] },
    { name: "2026", values: [240, 310, 560, 1080, 1840, 2710, 3520, 3390, 2160, 1180, 450, null] }] }, { source_run_id: "ridgeline" })],
  ["src/demo.ts", envelope("pace", "chart", "Pace against slope", { kind: "scatter", unit: " min/km", x_label: "Slope (%)", y_label: "Pace", series: [
    { name: "Morning hikes", points: paceAgainstSlope(0) }, { name: "Afternoon hikes", points: paceAgainstSlope(0.5) }] }, { source_run_id: "ridgeline" })],
  ["src/demo.ts", envelope("forecast", "chart", "Opening day: temperature by hour", { kind: "line", unit: " °C", categories: ["06:00", "08:00", "10:00", "12:00", "14:00", "16:00", "18:00", "20:00"], series: [
    { name: "Trailhead", values: [7, 10, 15, 19, 21, 20, 16, 12] }, { name: "Summit", values: [0, 2, 6, 9, 11, 10, 7, 3] }] }, { source_run_id: "ridgeline" })],
  ["src/demo.ts", envelope("trailhead", "map", "Where the loop starts", { latitude: 46.6242, longitude: 8.0414, zoom: 14, label: "Trailhead" }, { source_run_id: "ridgeline" })],
  ["src/demo.ts", envelope("waypoints", "table", "Waypoints", { caption: "Click a column to sort by it.", columns: ["Waypoint", "km", "Height (m)", "Note"], rows: [
    ["Trailhead", 0, 1180, "Car park, water tap, map board"], ["Fern Gully", 2.4, 1410, "Shade and a stream crossing"], ["The Saddle", 4.6, 1705, "First view of the summit"],
    ["Summit", 6.3, 1922, "Exposed: turn back in high wind"], ["Lookout", 8.1, 1640, "Bench facing Mirror Tarn"], ["Mill Bridge", 10.4, 1265, "Last water before the car park"]] }, { source_run_id: "ridgeline" })],

  // src/demo-trex-script.ts: the plan (its second version), the concept numbers and the files table.
  ["src/demo-trex-script.ts", envelope("trex-plan", "steps", "T. rex: the plan", { steps: [
    { id: "concept", title: "Concept: size, stance, what it must do", state: "done" },
    { id: "blockout", title: "3D blockout: boxes for size and stance", state: "done" },
    { id: "sculpt", title: "Sculpt and polygons: smooth solids, jointed", state: "doing" },
    { id: "move", title: "Movement: seven animations", state: "todo" },
    { id: "paint", title: "Hide, and a tropical island around it", state: "todo" },
    { id: "sound", title: "Sound effects and music", state: "todo" },
    { id: "code", title: "Game code that drives it", state: "todo" },
    { id: "files", title: "Files for the engine, checked", state: "todo" }] }, { version: 2, source_run_id: "trex" })],
  ["src/demo-trex-script.ts", envelope("trex-concept", "stats", "T. rex: concept", { items: [
    { label: "Length, nose to tail", value: 12.3, unit: " m" },
    { label: "Hip height", value: 3.6, unit: " m" },
    { label: "Skull", value: 1.5, unit: " m" },
    { label: "Joints that move", value: 27 },
    { label: "Movements", value: 7, note: "idle, walk, run, sneak, attack, roar, eat" },
    { label: "Walk", value: 1.6, unit: " s", note: "one stride of both legs" }] }, { source_run_id: "trex" })],
  ["src/demo-trex-script.ts", envelope("trex-files", "table", "T. rex: files", { columns: ["Button", "File", "Holds", "Opens in"], rows: [
    ["Export glTF", "t-rex.gltf", "Model, joints, hide, 7 animations", "Blender, Unreal, Unity, three.js"],
    ["Export OBJ", "t-rex.obj", "Model at rest", "Any 3D editor"],
    ["Export STL", "t-rex.stl", "Model at rest, one solid", "3D printing, CAD"],
    ["Save WAV", "roar.wav and five more", "Each sound, and the music loop", "Any engine or editor"],
    ["Export video", "t-rex.webm", "Every animation with sound, up to 4K", "Any player"]],
    caption: "The island is scenery, so it stays out of the model files." }, { source_run_id: "trex" })],

  // The two states that carry no data, and a card whose every optional field is filled in, so
  // the checker's whole output for the interactive types is seen at least once.
  ["docs/GENERATIVE_WIDGETS.md (lifecycle_state)", envelope("still-loading", "table", "Benchmarks", {}, { lifecycle_state: "loading" })],
  ["docs/GENERATIVE_WIDGETS.md (lifecycle_state)", envelope("gave-up", "chart", "Benchmarks", { message: "The benchmark run timed out." }, { lifecycle_state: "error" })],
  ["docs/GENERATIVE_WIDGETS.md (types)", envelope("full-approval", "approval", "Rotate the staging certificate", {
    action: "Replace the TLS certificate on the staging gateway", risk: "low", command: "certctl rotate --env staging\ncertctl verify --env staging",
    details: ["The old certificate expires in 6 days", "Clients reconnect within a second"], blast_radius: "Staging only", rollback: "Re-issue the previous certificate" }, { lifecycle_state: "stale", version: 3 })],
  ["docs/GENERATIVE_WIDGETS.md (types)", envelope("full-form", "form", "Tyre order", { intro: "Sizes for the spare.", submit_label: "Order", fields: [
    { id: "name", label: "Name on the order", kind: "text", placeholder: "As on the invoice", required: true },
    { id: "notes", label: "Notes", kind: "textarea", value: "Leave at the gate.\nCall first." },
    { id: "width", label: "Width (mm)", kind: "number", value: 205 },
    { id: "rim", label: "Rim", kind: "select", options: ["15", "16", "17"], value: "16" },
    { id: "fitted", label: "Fit it for me", kind: "checkbox", value: true }] })],
  ["docs/GENERATIVE_WIDGETS.md (types)", envelope("full-poll", "poll", "Cache store", { question: "Which stores should we benchmark?", multiple: true, options: [
    { id: "mem", label: "In memory", note: "fastest, lost on restart" }, { id: "redis", label: "Redis" }, { id: "disk", label: "On disk" }] })],
  ["docs/GENERATIVE_WIDGETS.md (types)", envelope("full-diff", "diff", "Proposed edits", { subject: "config/gateway.toml", changes: [
    { id: "pool", heading: "Connection pool", before: "pool_size = 8", after: "pool_size = 64", note: "back to the value before v2.4.1" },
    { id: "timeout", heading: "Timeout", before: "", after: "timeout_ms = 2500\nretry = 2" },
    { id: "legacy", before: "legacy_mode = true", after: "" }] })],
];

const cards = [];
const seen = new Set();
for (const [from, source] of EXAMPLES) {
  const parsed = parseWidget(JSON.stringify(source));
  if (!parsed.ok) {
    console.error(`Consilium refused the example "${source.widget_id}" from ${from}: ${parsed.error}`);
    process.exit(1);
  }
  seen.add(parsed.widget.type);
  cards.push({ from, card: parsed.widget });
}
const missing = Object.keys(WIDGET_TYPES).filter((type) => !seen.has(type));
if (missing.length) {
  console.error(`Consilium has card types with no example here: ${missing.join(", ")}. Add one, then decide how Aurelia carries it.`);
  process.exit(1);
}

const text = JSON.stringify({
  about: "Cards as Consilium's parseWidget emits them. Written by tools/consilium-cards.mjs; do not edit by hand.",
  types: Object.keys(WIDGET_TYPES).sort(),
  cards,
}, null, 2) + "\n";

if (flag === "--check") {
  let current = "";
  try { current = await readFile(fixture, "utf8"); } catch { /* reported below as out of date */ }
  if (current !== text) {
    console.error("wire/scene/v1/fixtures/consilium-cards.json is out of date for this Consilium checkout. Run this script without --check, then run the tests.");
    process.exit(1);
  }
  console.log(`Up to date: ${cards.length} cards, ${seen.size} types.`);
} else {
  await writeFile(fixture, text);
  console.log(`Wrote ${cards.length} cards of ${seen.size} types to ${path.relative(process.cwd(), fixture)}.`);
}
