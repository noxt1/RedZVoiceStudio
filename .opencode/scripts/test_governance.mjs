// Unit tests for the Auraloom governance rule engine.
// Run with Node >= 22.18 (native TypeScript type stripping):
//   node --test .opencode/scripts/test_governance.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { tmpdir } from "node:os";
import { join } from "node:path";
import {
  CANONICAL,
  evaluateCommand,
  evaluatePath,
} from "../scripts/governance_rules.ts";

const blocked = (cmd, opts) => {
  const v = evaluateCommand(cmd, opts);
  assert.equal(v.kind, "block", `expected BLOCK: ${cmd}`);
  return v.rule;
};
const allowed = (cmd, opts) => {
  const v = evaluateCommand(cmd, opts);
  assert.equal(v.kind, "ok", `expected ALLOW: ${cmd} -> ${JSON.stringify(v)}`);
};

test("forbidden git operations are blocked", () => {
  assert.equal(blocked("git worktree add B:/Auraloom-Dev/w2 feature"), "worktree-add");
  assert.equal(blocked("git clone https://github.com/noxt1/RedZVoiceStudio.git C:/tmp/Auraloom-copy"), "clone-same-project");
  assert.equal(blocked("git push origin integration/ui-final-2026-12-12"), "git-push");
  assert.equal(blocked("git checkout main"), "git-main");
  assert.equal(blocked("git merge feature/x main"), "git-main");
});

test("mass destructive deletes are blocked outside the approved procedure", () => {
  assert.equal(blocked(`Remove-Item -Recurse -Force ${CANONICAL}\\01-РџР РћР•РљРў\\app`), "mass-delete");
  assert.equal(blocked("rm -rf /some/dir"), "mass-delete");
  allowed(`Remove-Item -Recurse -Force ${join(tmpdir(), "opencode", "scratch")}`);
  allowed("python .opencode\\scripts\\cleanup_manifest.py --manifest m.json --execute --confirm TOKEN");
});

test("model weight copies and second caches are blocked", () => {
  assert.equal(blocked("Copy-Item C:\\store\\model.safetensors D:\\backup\\model.safetensors"), "weight-copy");
  assert.equal(blocked("robocopy C:\\store D:\\backup weights.bin"), "weight-copy");
  assert.equal(blocked('$env:HF_HOME = "D:\\hf-cache"'), "second-hf-cache");
});

test("unrequested builds are blocked unless approved", () => {
  assert.equal(blocked("pyinstaller --onedir app/auraloom.spec"), "unrequested-build");
  assert.equal(blocked("python tools\\build_kit.py --bundle commercial"), "unrequested-build");
  allowed("pyinstaller --onedir app/auraloom.spec", { buildApproved: true });
});

test("extra project directories and archives are blocked", () => {
  assert.equal(blocked("New-Item -ItemType Directory C:\\Users\\cyril\\Downloads\\Auraloom-2026-12-12"), "second-project-dir");
  assert.equal(blocked("Compress-Archive -Path C:\\x\\Auraloom -DestinationPath B:\\Auraloom-ProjectArchive.zip"), "project-archive");
});

test("normal development commands are not blocked", () => {
  allowed("git status --short --branch");
  allowed("git commit -m \"fix(engine): bounded queue\"");
  allowed("python -m unittest discover -s tests -q");
  allowed("python -m compileall -q app tools tests");
  allowed("Copy-Item README.md 02-РђР РҐРР’\\README.md");
  allowed("python tools\\model_store.py report");
  allowed("git log --oneline -5");
});

test("write path control: canonical, temp and approved externals only", () => {
  const ok = (p) => assert.equal(evaluatePath(p).kind, "ok", p);
  const no = (p) => assert.equal(evaluatePath(p).kind, "block", p);
  ok(join(CANONICAL, "01-РџР РћР•РљРў", "Documentation", "README.md"));
  ok(join(tmpdir(), "opencode", "note.md"));
  ok(join(process.env.APPDATA || "", "obsidian", "obsidian.json"));
  no("C:\\Windows\\System32\\drivers\\etc\\hosts");
  no("B:\\Auraloom-Backup-2026-12-06\\CURRENT_STATE.md");
  no("D:\\elsewhere\\copy.md");
});

