import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { chmodSync, existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import test from "node:test";

const adapter = fileURLToPath(new URL("../tools/noca_provider.py", import.meta.url));
const python = process.env.PYTHON ?? (process.platform === "win32" ? "python" : "python3");
const base = { target: "smoke-main", task_id: "t1" };
const query = "--approve-tools\n$(touch x); open the calendar";

function call(request, env = {}, args = []) {
  const done = spawnSync(python, [adapter, ...args], {
    input: typeof request === "string" ? request : JSON.stringify(request),
    encoding: "utf8",
    env: { ...process.env, AURELIA_NOCA_BIN: "/nonexistent/noca", ...env }
  });
  assert.equal(done.stderr, "");
  return JSON.parse(done.stdout);
}

// A stand-in for the NOCA CLI that records its arguments. It is a script, so not on Windows.
function fakeNoca(t, { version = "0.0.2", runtime = "native", reply = '{"status":"running"}', stdoutBytes = 0 } = {}) {
  const dir = mkdtempSync(join(tmpdir(), "noca-"));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const bin = join(dir, "noca");
  const log = join(dir, "log");
  writeFileSync(bin, `#!${process.execPath}
const args = process.argv.slice(2);
require("node:fs").appendFileSync(${JSON.stringify(log)}, JSON.stringify(args) + "\\n");
if (args[0] === "version") console.log("noca ${version} (commit: x, built: y)");
else if (args.includes("info")) console.log(JSON.stringify({ sandbox: { agent_runtime: ${JSON.stringify(runtime)} } }));
else if (${stdoutBytes}) process.stdout.write("x".repeat(${stdoutBytes}));
else console.log(${JSON.stringify(reply)});
`);
  chmodSync(bin, 0o755);
  return {
    env: { AURELIA_NOCA_BIN: bin },
    calls: () => (existsSync(log) ? readFileSync(log, "utf8").trim().split("\n").map(line => JSON.parse(line)) : [])
  };
}
const posix = { skip: process.platform === "win32" };

test("bad requests are refused before NOCA is looked for", () => {
  for (const request of [
    "nope", [], { operation: "destroy", ...base }, { operation: ["start"] }, { operation: "status", target: "smoke-main" },
    { operation: "status", ...base, target: "--config=x" }, { operation: "status", ...base, task_id: "../t" },
    { operation: "propose", ...base, query: " " }, { operation: "propose", ...base, query, approve_tools: true },
    { operation: "events", ...base, limit: true }
  ]) {
    assert.match(call(request).error.code, /^(invalid_request|unknown_operation)$/, JSON.stringify(request));
  }
  assert.equal(call({ operation: "health" }).error.code, "not_installed");
});

test("start needs the approval for exactly what was proposed", posix, t => {
  const noca = fakeNoca(t);
  const { approval } = call({ operation: "propose", ...base, query }).data;
  for (const change of [{ query: "something else" }, { target: "other" }, { task_id: "t2" }, { approval: "" }]) {
    const reply = call({ operation: "start", ...base, query, approval, ...change }, noca.env);
    assert.equal(reply.error.code, "approval_mismatch");
  }
  assert.deepEqual(noca.calls(), []);
  assert.equal(call({ operation: "start", ...base, query, approval }, noca.env).ok, true);
  // The query stays one argument, so it cannot turn into a flag.
  assert.deepEqual(noca.calls().at(-1), ["task", "start", "smoke-main", "--task-id", "t1", `--query=${query}`]);
});

test("start refuses a runtime that skips tool approval", posix, t => {
  const { approval } = call({ operation: "propose", ...base, query }).data;
  for (const runtime of ["codex", ""]) {
    const noca = fakeNoca(t, { runtime });
    const reply = call({ operation: "start", ...base, query, approval }, noca.env);
    assert.equal(reply.error.code, "runtime_refused");
    assert.ok(noca.calls().every(args => !args.includes("start")));
  }
});

test("reads label NOCA output as untrusted and reject unchecked versions", posix, t => {
  const reply = call({ operation: "status", ...base }, fakeNoca(t).env);
  assert.deepEqual(reply.data, { untrusted: true, noca: { status: "running" } });
  assert.equal(call({ operation: "status", ...base }, fakeNoca(t, { reply: "oops" }).env).error.code, "invalid_reply");
  assert.deepEqual(call({ operation: "health" }, fakeNoca(t, { version: "0.0.1" }).env).data,
    { version: "0.0.1", supported: true });
  const newer = fakeNoca(t, { version: "0.0.3" });
  assert.deepEqual(call({ operation: "health" }, newer.env).data, { version: "0.0.3", supported: false });
  assert.equal(call({ operation: "status", ...base }, newer.env).error.code, "unsupported_version");
});

test("child output is stopped at the bound instead of collected without limit", posix, t => {
  const tooMuch = fakeNoca(t, { stdoutBytes: 1024 * 1024 + 1 });
  const reply = call({ operation: "status", ...base }, tooMuch.env);
  assert.equal(reply.ok, false);
  assert.equal(reply.error.code, "reply_too_large");
});
