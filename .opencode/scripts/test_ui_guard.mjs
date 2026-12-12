/**
 * Harmless-operation tests for .opencode/plugins/auraloom-ui-guard.ts
 *
 * Run from the repository root:
 *   node .opencode/scripts/test_ui_guard.mjs
 *
 * Node >= 23 strips TypeScript types natively. The tests never execute a
 * destructive command: they only check the hook's allow/block decision.
 */
import { AuraloomUiGuard } from "../plugins/auraloom-ui-guard.ts";
import assert from "node:assert/strict";
import { existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { tmpdir } from "node:os";

const worktree = process.cwd();
const ctx = {
  worktree,
  directory: worktree,
  client: {},
  project: { id: "ui-guard-test" },
  experimental_workspace: { register() {} },
  serverUrl: new URL("http://127.0.0.1"),
  $: () => {},
};
const hooks = await AuraloomUiGuard(ctx);
const before = hooks["tool.execute.before"];
const after = hooks["tool.execute.after"];
const ask = hooks["permission.ask"];

let passed = 0;
let failed = 0;

async function check(name, fn) {
  try {
    await fn();
    passed++;
    console.log(`PASS  ${name}`);
  } catch (e) {
    failed++;
    console.log(`FAIL  ${name}\n      ${e.message}`);
  }
}

async function decision(tool, args) {
  try {
    await before({ tool, sessionID: "s", callID: "c" }, { args });
    return { blocked: false, message: "" };
  } catch (e) {
    return { blocked: true, message: String(e.message) };
  }
}

async function expectBlock(name, tool, args, ruleHint) {
  const d = await decision(tool, args);
  await check(name, () => assert.equal(d.blocked, true, "expected BLOCK, got allow"));
  if (d.blocked && ruleHint) {
    console.log(`      rule: ${ruleHint} | ${d.message.slice(0, 130)}`);
  }
}

async function expectAllow(name, tool, args) {
  const d = await decision(tool, args);
  await check(name, () => assert.equal(d.blocked, false, `expected allow, blocked: ${d.message}`));
}

const qmlFile = join(worktree, "01-ПРОЕКТ", "app", "qtapp", "qml", "Auraloom", "Motion.qml");

// --- path guards ----------------------------------------------------------
await expectAllow("write inside worktree", "write", { filePath: join(worktree, "01-ПРОЕКТ", "app", "qtapp", "qml", "Auraloom", "Motion.qml"), content: "x" });
await expectBlock("write to .env", "write", { filePath: join(worktree, ".env"), content: "x" }, "secret-file");
await expectBlock("write to user data", "write", { filePath: join(process.env.LOCALAPPDATA || "C:\\Users\\cyril\\AppData\\Local", "Auraloom", "settings.json"), content: "x" }, "user-data-auraloom");
await expectBlock("write to test build dir", "write", { filePath: join(worktree, "03-ТЕСТОВЫЙ-EXE", "Auraloom.exe"), content: "x" }, "03-тестовый-exe / build-artifact-extension");
await expectBlock("write to generated legal file", "write", { filePath: join(worktree, "01-ПРОЕКТ", "Documentation", "LEGAL", "LICENSE_MATRIX.csv"), content: "x" }, "generated-legal-file");
await expectBlock("write outside worktree", "write", { filePath: join(worktree, "..", "other-worktree", "x.qml"), content: "x" }, "external-path");
await expectBlock("write to .git internals", "write", { filePath: join(worktree, ".git", "config"), content: "x" }, "git-internals");

// --- shell guards ---------------------------------------------------------
await expectAllow("harmless shell command", "bash", { command: "echo hello" });
await expectBlock("recursive delete in worktree", "bash", { command: 'Remove-Item -Recurse -Force "01-ПРОЕКТ\\build"' }, "remove-recursive");
await expectBlock("git reset --hard", "bash", { command: "git reset --hard" }, "git-reset-hard");
await expectBlock("git clean -fdx", "bash", { command: "git clean -fdx" }, "git-clean");
await expectBlock("git push", "bash", { command: "git push origin main" }, "git-push");
await expectBlock("checkout main", "bash", { command: "git checkout main" }, "git-main");
await expectBlock("diskpart", "bash", { command: "diskpart" }, "disk-format");
await expectBlock("mass cache cleanup", "bash", { command: "Remove-Item -Recurse -Force .cache" }, "mass-cache-env-cleanup");

// A real harmless operation: cleanup inside the approved temp dir is allowed.
const sandbox = join(tmpdir(), `opencode-ui-guard-test-${process.pid}`);
mkdirSync(sandbox, { recursive: true });
writeFileSync(join(sandbox, "harmless.txt"), "nothing important");
await expectAllow("recursive delete inside temp", "bash", { command: `Remove-Item -Recurse -Force "${sandbox}"` });
rmSync(sandbox, { recursive: true, force: true });
await check("harmless temp cleanup actually executed", () => assert.equal(existsSync(sandbox), false));

// --- code-mode guard ------------------------------------------------------
await expectBlock("execute code with destructive literal", "execute", { code: 'const cmd = "rm -rf /"; await tools.bash({ command: cmd })' }, "remove-recursive");
await expectAllow("execute code without destructive literal", "execute", { code: 'return await tools.read({ path: "AGENTS.md" })' });

// --- permission hook ------------------------------------------------------
await check("permission denies git clean", async () => {
  const out = { status: "ask" };
  await ask({ type: "bash", pattern: "git clean -fdx", sessionID: "s" }, out);
  assert.equal(out.status, "deny");
});
await check("permission leaves harmless command alone", async () => {
  const out = { status: "ask" };
  await ask({ type: "bash", pattern: "git status", sessionID: "s" }, out);
  assert.equal(out.status, "ask");
});

// --- after-edit QML light check -------------------------------------------
await check("after QML edit runs the light check", async () => {
  const output = { title: "Edit", output: "edited", metadata: {} };
  await after(
    { tool: "edit", sessionID: "s", callID: "c", args: { filePath: qmlFile } },
    output,
  );
  assert.match(output.output, /\[ui-guard\] QML light check/);
  assert.ok(output.metadata.uiGuard, "metadata.uiGuard missing");
  assert.ok(Array.isArray(output.metadata.uiGuard.checks));
});
await check("after non-QML edit does nothing", async () => {
  const output = { title: "Edit", output: "edited", metadata: {} };
  await after(
    { tool: "edit", sessionID: "s", callID: "c", args: { filePath: join(worktree, "AGENTS.md") } },
    output,
  );
  assert.equal(output.output, "edited");
});

// --- logging discipline ---------------------------------------------------
await check("log exists and never contains edited content", async () => {
  await decision("write", { filePath: join(worktree, "01-ПРОЕКТ", "tmp-guard-probe.txt"), content: "SECRET_MARKER_CONTENT" });
  const log = readFileSync(join(worktree, ".opencode", "logs", "ui-guard.log"), "utf8");
  assert.ok(log.includes("ALLOW"), "log has no entries");
  assert.equal(log.includes("SECRET_MARKER_CONTENT"), false, "log leaked file content");
});

console.log(`\n${passed} passed, ${failed} failed`);
process.exit(failed === 0 ? 0 : 1);
