/**
 * Auraloom UI guard - project plugin for OpenCode.
 *
 * API: OpenCode 1.18.31 ships `@opencode-ai/plugin` 1.18.31. Its live hook
 * surface for project plugins is the V1 `Hooks` interface (index.d.ts):
 *   - "tool.execute.before" (input.tool/sessionID/callID, output.args)
 *   - "tool.execute.after"  (input.tool/.../args, output.title/output/metadata)
 *   - "permission.ask"      (input: Permission, output.status)
 * The V2 package in the same install is a domain API (skill/agent/command/
 * integration registration); it exposes no tool-execution hooks, so this
 * plugin intentionally implements the V1 hooks above.
 *
 * What it does:
 *   before  - write path policy (current worktree only + approved temp),
 *             protected directories/files, dangerous shell operations,
 *             destructive-command blocking, main-branch protection.
 *   ask     - denies the permission prompt for the same dangerous cases.
 *   after   - light QML check of the touched files only (qmllint if present,
 *             the vendored Qt QML linter, obvious binding issues).
 *
 * Hooks are a guard, not proof of safety. Approved cleanup must go through
 * `.opencode/scripts/cleanup_manifest.py` (allowlist manifest executor).
 *
 * Logging: `.opencode/logs/ui-guard.log` - timestamp, operation, path/kind,
 * result, rule ids and warning counts. Never file contents, command text,
 * secrets or user speech data.
 */
import type { Plugin } from "@opencode-ai/plugin";
import { appendFileSync, existsSync, mkdirSync, readdirSync, readFileSync } from "node:fs";
import { basename, extname, isAbsolute, join, normalize, relative, resolve, sep } from "node:path";
import { execFileSync } from "node:child_process";
import { homedir, tmpdir } from "node:os";

// ---------------------------------------------------------------------------
// Small utilities
// ---------------------------------------------------------------------------

const PATH_SEP = sep;
const IS_WINDOWS = process.platform === "win32";

/** Resolve + normalise for comparison (case-insensitive on Windows). */
function normPath(p: string): string {
  let out = normalize(resolve(p));
  if (out.length > 1) out = out.replace(/[\\/]+$/, "");
  return IS_WINDOWS ? out.toLowerCase() : out;
}

function isInside(child: string, root: string): boolean {
  const c = normPath(child);
  const r = normPath(root);
  if (c === r) return true;
  return c.startsWith(r.endsWith(PATH_SEP) ? r : r + PATH_SEP);
}

function relForLog(worktree: string, p: string): string {
  try {
    const rel = relative(worktree, p);
    if (rel && !rel.startsWith("..") && !isAbsolute(rel)) return rel;
  } catch {
    /* fall through */
  }
  return p;
}

function nowIso(): string {
  return new Date().toISOString();
}

function asRecord(v: unknown): Record<string, unknown> {
  return v && typeof v === "object" ? (v as Record<string, unknown>) : {};
}

function firstString(...vals: unknown[]): string {
  for (const v of vals) if (typeof v === "string" && v.length > 0) return v;
  return "";
}

// ---------------------------------------------------------------------------
// Logging (never content)
// ---------------------------------------------------------------------------

type LogEntry = {
  action: "ALLOW" | "BLOCK" | "WARN" | "ERROR" | "CHECK";
  tool: string;
  target: string;
  rule?: string;
  note?: string;
};

function makeLogger(worktree: string) {
  const logDir = join(worktree, ".opencode", "logs");
  const logFile = join(logDir, "ui-guard.log");
  let ready = false;
  return function log(entry: LogEntry): void {
    try {
      if (!ready) {
        mkdirSync(logDir, { recursive: true });
        ready = true;
      }
      const line = [
        nowIso(),
        entry.action,
        entry.tool || "-",
        entry.target || "-",
        entry.rule ? `rule=${entry.rule}` : "",
        entry.note ? `note=${entry.note}` : "",
      ]
        .filter(Boolean)
        .join(" | ");
      appendFileSync(logFile, line + "\n", "utf8");
    } catch {
      // Logging must never break the session.
    }
  };
}

// ---------------------------------------------------------------------------
// Path policy
// ---------------------------------------------------------------------------

type PathRule = {
  id: string;
  reason: string;
  match: (p: string) => boolean;
};

const PROTECTED_SEGMENTS = [
  "02-архив",
  "03-тестовый-exe",
  "04-сборки-для-тестеров",
  "05-комплект-для-тестеров",
  "voice_samples",
  ".ecapa",
  "secrets",
  ".credentials",
  "licenses",
];

const PROTECTED_EXTENSIONS = [
  ".exe",
  ".msi",
  ".dmg",
  ".pkg",
  ".zip",
  ".wav",
  ".gguf",
  ".safetensors",
  ".ckpt",
  ".pt",
  ".pth",
  ".onnx",
  ".sqlite",
  ".db",
  ".pem",
  ".key",
  ".crt",
  ".pfx",
];

function segmentsOf(p: string): string[] {
  return p
    .split(/[\\/]+/)
    .filter(Boolean)
    .map((s) => (IS_WINDOWS ? s.toLowerCase() : s));
}

function hasSegment(p: string, name: string): boolean {
  const want = IS_WINDOWS ? name.toLowerCase() : name;
  return segmentsOf(p).includes(want);
}

function buildPathRules(worktree: string): PathRule[] {
  const rules: PathRule[] = [];
  const localAppData = process.env.LOCALAPPDATA || "";
  const appData = process.env.APPDATA || "";

  rules.push({
    id: "user-data-auraloom",
    reason: "Auraloom user data (settings, voice profiles, history) - never modified by an agent",
    match: (p) =>
      (localAppData !== "" && isInside(p, join(localAppData, "Auraloom"))) ||
      (appData !== "" && isInside(p, join(appData, "Auraloom"))),
  });

  for (const seg of PROTECTED_SEGMENTS) {
    rules.push({
      id: `protected-dir:${seg}`,
      reason: `protected directory "${seg}" (archive/build/licence/user data)`,
      match: (p) => hasSegment(p, seg),
    });
  }

  rules.push({
    id: "git-internals",
    reason: ".git internals are changed only through git",
    match: (p) => hasSegment(p, ".git"),
  });

  rules.push({
    id: "working-build",
    reason: "working build / ONEDIR package",
    match: (p) =>
      hasSegment(p, "onedir") ||
      hasSegment(p, "auraloom-staging") ||
      p.toLowerCase().includes("\\package\\auraloom") ||
      (segmentsOf(p).includes("build") && isInside(p, worktree)) ||
      (segmentsOf(p).includes("dist") && isInside(p, worktree)),
  });

  rules.push({
    id: "build-artifact-extension",
    reason: "binary/model/audio artifact (build output or user data)",
    match: (p) => {
      const ext = extname(p).toLowerCase();
      if (!PROTECTED_EXTENSIONS.includes(ext)) return false;
      // Executables/installers/packages are never edited in place.
      if ([".exe", ".msi", ".dmg", ".pkg", ".zip"].includes(ext)) return true;
      // Model/audio/db material outside the worktree or in a protected corner
      // is user/model data; an ordinary tracked source-tree file may be a
      // developer fixture and is allowed.
      if (!isInside(p, worktree)) return true;
      return PROTECTED_SEGMENTS.some((s) => hasSegment(p, s));
    },
  });

  rules.push({
    id: "secret-file",
    reason: "secret / environment file",
    match: (p) => {
      const b = basename(p).toLowerCase();
      return (
        b === ".env" ||
        b.startsWith(".env.") ||
        b.endsWith(".secrets") ||
        b === "reference.wav" ||
        b === "reference_test.wav"
      );
    },
  });

  rules.push({
    id: "generated-legal-file",
    reason: "generated legal file - regenerate with tools/legal_report.py, do not edit by hand",
    match: (p) => {
      const b = basename(p).toLowerCase();
      return b === "license_matrix.csv" || b === "license_matrix.json" || b === "sbom.spdx.json";
    },
  });

  return rules;
}

function classifyPath(p: string, rules: PathRule[]): PathRule | null {
  for (const rule of rules) {
    try {
      if (rule.match(p)) return rule;
    } catch {
      /* a broken rule must not allow silently */
    }
  }
  return null;
}

// ---------------------------------------------------------------------------
// Command analysis
// ---------------------------------------------------------------------------

type CommandRule = {
  id: string;
  reason: string;
  pattern: RegExp;
};

const COMMAND_RULES: CommandRule[] = [
  {
    id: "remove-recursive",
    reason: "recursive/forced deletion",
    pattern: /\b(remove-item|rm|del|erase|rd|rmdir)\b[^\n]*(?:-recurse|\/s\b|\s-r\b|\s-rf\b|--recursive|-force|\/q\b)/i,
  },
  {
    id: "pipeline-delete",
    reason: "deletion of whatever a command enumerates",
    pattern: /\|\s*(remove-item|del|erase|rm)\b/i,
  },
  {
    id: "git-clean",
    reason: "git clean destroys untracked work",
    pattern: /\bgit\s+clean\b[^\n]*-[a-z]*[fdx]/i,
  },
  {
    id: "git-reset-hard",
    reason: "git reset --hard destroys uncommitted work",
    pattern: /\bgit\s+reset\b[^\n]*--hard/i,
  },
  {
    id: "git-discard",
    reason: "discarding working-tree changes",
    pattern: /\bgit\s+(checkout|restore)\b[^\n]*(?:--\s+\.|\s\.\s*$|\s\*)/i,
  },
  {
    id: "git-push",
    reason: "push is forbidden in this worktree",
    pattern: /\bgit\s+push\b/i,
  },
  {
    id: "git-main",
    reason: "main/master must not be checked out or modified here",
    pattern: /\bgit\s+(checkout|switch)\s+(main|master)\b|\bgit\s+branch\s+-D\s+(main|master)\b/i,
  },
  {
    id: "disk-format",
    reason: "disk/partition destruction",
    pattern: /\b(diskpart|clear-disk|initialize-disk|remove-partition|format-volume)\b|\bformat(\.com)?\s+[a-z]:/i,
  },
  {
    id: "system-power",
    reason: "system power state",
    pattern: /\b(shutdown|restart-computer|stop-computer)\b/i,
  },
  {
    id: "recycle-bin",
    reason: "recycle bin holds user data",
    pattern: /\bclear-recyclebin\b/i,
  },
  {
    id: "registry-delete",
    reason: "destructive registry change",
    pattern: /\breg\s+delete\b/i,
  },
  {
    id: "mass-cache-env-cleanup",
    reason: "mass cache/venv cleanup",
    pattern:
      /\b(remove-item|rm|del|erase|rd|rmdir)\b[^\n]*(?:\.venv|venv|__pycache__|\.cache|huggingface|node_modules|\.ecapa)/i,
  },
];

/** Literal command a shell tool would run, if any. */
function commandOf(tool: string, args: Record<string, unknown>): string {
  const t = tool.toLowerCase();
  if (t === "bash" || t === "shell" || t === "execute_command") {
    return firstString(args.command, args.cmd);
  }
  return "";
}

/**
 * Extract likely filesystem paths from a command string and resolve known
 * environment prefixes. Unknown variables stay unresolved (empty).
 */
function extractPaths(cmd: string): string[] {
  const found: string[] = [];
  const re =
    /(?:[a-zA-Z]:[\\/][^\s"'|;<>()]*|\\\\[^\s"'|;<>()]+|~[\\/][^\s"'|;<>()]*|(?:%[A-Za-z_]+%|\$\{?env:[A-Za-z_]+\}?)[\\/][^\s"'|;<>()]*)/g;
  let m: RegExpExecArray | null;
  while ((m = re.exec(cmd)) !== null) {
    let raw = m[0];
    raw = raw.replace(/%([A-Za-z_]+)%/g, (_all, name: string) => process.env[name] || "");
    raw = raw.replace(/\$\{?env:([A-Za-z_]+)\}?/gi, (_all, name: string) => process.env[name] || "");
    if (raw.startsWith("~")) raw = join(homedir(), raw.slice(1));
    if (/^[a-zA-Z]:[\\/]/.test(raw) || raw.startsWith("\\\\")) {
      found.push(raw);
    }
  }
  return found;
}

type CommandVerdict =
  | { kind: "ok" }
  | { kind: "block"; rule: string; message: string };

function analyseCommand(cmd: string, pathRules: PathRule[]): CommandVerdict {
  if (!cmd.trim()) return { kind: "ok" };
  const matched = COMMAND_RULES.filter((r) => r.pattern.test(cmd));
  if (matched.length === 0) return { kind: "ok" };

  const paths = extractPaths(cmd);
  const tempRoot = tmpdir();
  const allInTemp = paths.length > 0 && paths.every((p) => isInside(p, tempRoot));
  if (allInTemp) return { kind: "ok" };

  for (const p of paths) {
    const rule = classifyPath(p, pathRules);
    if (rule) {
      return {
        kind: "block",
        rule: `${matched[0].id}+${rule.id}`,
        message:
          `Blocked: "${matched[0].reason}" targets a protected path (${rule.reason}). ` +
          `Approved cleanup must use .opencode/scripts/cleanup_manifest.py with an explicit manifest.`,
      };
    }
  }

  return {
    kind: "block",
    rule: matched.map((r) => r.id).join(","),
    message:
      `Blocked: "${matched[0].reason}" is not allowed directly. ` +
      `If this is an approved cleanup, write an allowlist manifest and run ` +
      `.opencode/scripts/cleanup_manifest.py --manifest <file> --execute --confirm <token>.`,
  };
}

/** String literals inside code-mode JS, used for a coarse execute guard. */
function stringLiterals(code: string): string[] {
  const out: string[] = [];
  const re = /`([^`]*)`|"((?:[^"\\]|\\.)*)"|'((?:[^'\\]|\\.)*)'/g;
  let m: RegExpExecArray | null;
  while ((m = re.exec(code)) !== null) {
    const v = m[1] ?? m[2] ?? m[3] ?? "";
    if (v.length > 0 && v.length < 4000) out.push(v);
  }
  return out;
}

const WRITE_ISH = /\b(write|append|remove|unlink|rm|rename|copy|mkdir|exec|spawn|delete|truncate)\b/i;

// ---------------------------------------------------------------------------
// QML light check (after edits)
// ---------------------------------------------------------------------------

type QmlCheck = { errors: string[]; warnings: string[]; ran: string[] };

function findPythonProjectRoot(worktree: string): string {
  // The repo keeps the app under "01-ПРОЕКТ" (Cyrillic). Find it without
  // hard-coding the exact name: first top-level dir containing app/qtapp/qml.
  try {
    for (const entry of readdirSync(worktree, { withFileTypes: true })) {
      if (!entry.isDirectory()) continue;
      const candidate = join(worktree, entry.name);
      if (existsSync(join(candidate, "app", "qtapp", "qml", "main.qml"))) return candidate;
    }
  } catch {
    /* fall through */
  }
  if (existsSync(join(worktree, "app", "qtapp", "qml", "main.qml"))) return worktree;
  return "";
}

function findQmllint(): string {
  const explicit = process.env.AURALOOM_QMLLINT;
  if (explicit && existsSync(explicit)) return explicit;

  const exe = IS_WINDOWS ? "pyside6-qmllint.exe" : "pyside6-qmllint";
  const dirs: string[] = [];
  const appData = process.env.APPDATA;
  if (appData) {
    const pyDir = join(appData, "Python");
    try {
      for (const d of readdirSync(pyDir)) dirs.push(join(pyDir, d, "Scripts"));
    } catch {
      /* ignore */
    }
  }
  const localAppData = process.env.LOCALAPPDATA;
  if (localAppData) {
    const programs = join(localAppData, "Programs", "Python");
    try {
      for (const d of readdirSync(programs)) dirs.push(join(programs, d, "Scripts"));
    } catch {
      /* ignore */
    }
  }
  for (const d of dirs) {
    const candidate = join(d, exe);
    if (existsSync(candidate)) return candidate;
  }
  return "";
}

function runQmllint(qmllint: string, qmlRoot: string, file: string): { out: string; code: number } {
  try {
    const out = execFileSync(qmllint, ["-I", qmlRoot, file], {
      encoding: "utf8",
      timeout: 8000,
      stdio: ["ignore", "pipe", "pipe"],
      windowsHide: true,
    });
    return { out: String(out), code: 0 };
  } catch (e) {
    const err = e as { stdout?: unknown; stderr?: unknown; status?: number };
    const text = `${err.stdout ?? ""}${err.stderr ?? ""}`;
    return { out: String(text), code: typeof err.status === "number" ? err.status : 1 };
  }
}

function runProjectLinter(worktree: string, file: string): { out: string; code: number } | null {
  const script = join(
    worktree,
    ".opencode",
    "skills",
    "qt-qml-review",
    "references",
    "lint-scripts",
    "qt_qml_lint.py",
  );
  if (!existsSync(script)) return null;
  try {
    const out = execFileSync("python", [script, file], {
      encoding: "utf8",
      timeout: 8000,
      stdio: ["ignore", "pipe", "pipe"],
      windowsHide: true,
    });
    return { out: String(out), code: 0 };
  } catch (e) {
    const err = e as { stdout?: unknown; stderr?: unknown; status?: number };
    return {
      out: String(`${err.stdout ?? ""}${err.stderr ?? ""}`),
      code: typeof err.status === "number" ? err.status : 1,
    };
  }
}

/** Cheap structural checks: brace balance, duplicate ids, self-referential bindings. */
function obviousQmlIssues(source: string): string[] {
  const issues: string[] = [];

  let depthCurly = 0;
  let depthParen = 0;
  let depthBracket = 0;
  let inLineComment = false;
  let inBlockComment = false;
  let quote = "";

  for (let i = 0; i < source.length; i++) {
    const ch = source[i];
    const next = source[i + 1];
    if (inLineComment) {
      if (ch === "\n") inLineComment = false;
      continue;
    }
    if (inBlockComment) {
      if (ch === "*" && next === "/") {
        inBlockComment = false;
        i++;
      }
      continue;
    }
    if (quote) {
      if (ch === "\\") {
        i++;
      } else if (ch === quote) {
        quote = "";
      }
      continue;
    }
    if (ch === "/" && next === "/") {
      inLineComment = true;
      i++;
      continue;
    }
    if (ch === "/" && next === "*") {
      inBlockComment = true;
      i++;
      continue;
    }
    if (ch === '"' || ch === "'" || ch === "`") {
      quote = ch;
      continue;
    }
    if (ch === "{") depthCurly++;
    else if (ch === "}") depthCurly--;
    else if (ch === "(") depthParen++;
    else if (ch === ")") depthParen--;
    else if (ch === "[") depthBracket++;
    else if (ch === "]") depthBracket--;
    if (depthCurly < 0 || depthParen < 0 || depthBracket < 0) break;
  }
  if (depthCurly !== 0 || depthParen !== 0 || depthBracket !== 0) {
    issues.push(
      `unbalanced delimiters ({}:${depthCurly} ():${depthParen} []:${depthBracket}) - syntax error likely`,
    );
  }

  const ids = new Map<string, number>();
  const idRe = /^\s*id:\s*([A-Za-z_][A-Za-z0-9_]*)/gm;
  let m: RegExpExecArray | null;
  while ((m = idRe.exec(source)) !== null) {
    ids.set(m[1], (ids.get(m[1]) ?? 0) + 1);
  }
  for (const [id, count] of ids) {
    if (count > 1) issues.push(`duplicate id "${id}" (${count} times)`);
  }

  // property <type> <name>: <name> ...  -> obvious self reference
  const selfRe = /^\s*property\s+[A-Za-z_][\w.]*\s+([A-Za-z_][A-Za-z0-9_]*)\s*:\s*([^\n]*)$/gm;
  while ((m = selfRe.exec(source)) !== null) {
    const name = m[1];
    const expr = m[2];
    const selfWord = new RegExp(`(^|[^\\w.])${name}([^\\w.]|$)`);
    if (selfWord.test(expr) && !/\bparent\b/.test(expr)) {
      issues.push(`binding "${name}" references itself: ${expr.trim().slice(0, 80)}`);
    }
  }

  return issues;
}

function lightQmlCheck(worktree: string, file: string): QmlCheck {
  const result: QmlCheck = { errors: [], warnings: [], ran: [] };
  const projectRoot = findPythonProjectRoot(worktree);
  const qmlRoot = projectRoot ? join(projectRoot, "app", "qtapp", "qml") : "";
  if (!existsSync(file)) {
    result.warnings.push(`file no longer exists: ${file}`);
    return result;
  }

  const qmllint = findQmllint();
  if (qmllint && qmlRoot) {
    result.ran.push("qmllint");
    const { out, code } = runQmllint(qmllint, qmlRoot, file);
    const lines = out.split(/\r?\n/).filter((l) => /(Error|Warning):/i.test(l));
    for (const line of lines) {
      const clean = line.replace(/\x1b\[[0-9;]*m/g, "").trim();
      if (/error:/i.test(clean) || code !== 0) result.errors.push(clean);
      else result.warnings.push(clean);
    }
    if (code !== 0 && lines.length === 0) result.errors.push(`qmllint exited ${code}`);
  } else {
    result.warnings.push("qmllint not available - syntax check skipped");
  }

  const lint = runProjectLinter(worktree, file);
  if (lint) {
    result.ran.push("qt_qml_lint");
    const findings = lint.out
      .split(/\r?\n/)
      .map((l) => l.trim())
      .filter(Boolean)
      .slice(0, 12);
    for (const f of findings) result.warnings.push(`qt_qml_lint: ${f}`);
  } else {
    result.warnings.push("project QML linter not found - skipped");
  }

  try {
    const source = readFileSync(file, "utf8");
    result.ran.push("structural");
    result.warnings.push(...obviousQmlIssues(source));
  } catch {
    result.warnings.push("could not read the file for structural checks");
  }

  return result;
}

// ---------------------------------------------------------------------------
// Plugin
// ---------------------------------------------------------------------------

export const AuraloomUiGuard: Plugin = async (ctx) => {
  const worktree = ctx.worktree || ctx.directory || process.cwd();
  const pathRules = buildPathRules(worktree);
  const log = makeLogger(worktree);
  const tempRoot = tmpdir();

  function checkTargetPath(rawPath: string): { ok: true } | { ok: false; rule: string; message: string } {
    const abs = isAbsolute(rawPath) ? rawPath : resolve(worktree, rawPath);
    const protectedRule = classifyPath(abs, pathRules);
    if (protectedRule) {
      return {
        ok: false,
        rule: protectedRule.id,
        message:
          `Auraloom UI guard: ${protectedRule.reason}. Refusing to modify ` +
          `${relForLog(worktree, abs)}. User data, references, voice profiles, archives, ` +
          `working builds and main are never changed silently.`,
      };
    }
    if (isInside(abs, worktree) || isInside(abs, tempRoot)) return { ok: true };
    return {
      ok: false,
      rule: "external-path",
      message:
        `Auraloom UI guard: ${abs} is outside this worktree ` +
        `(${worktree}) and outside the approved temp directory. ` +
        `Work only in the assigned worktree.`,
    };
  }

  return {
    "tool.execute.before": async (input, output) => {
      const tool = String(input.tool ?? "");
      const args = asRecord(output?.args);

      // 1. Shell commands ---------------------------------------------------
      const cmd = commandOf(tool, args);
      if (cmd) {
        const verdict = analyseCommand(cmd, pathRules);
        if (verdict.kind === "block") {
          log({ action: "BLOCK", tool, target: "command", rule: verdict.rule });
          throw new Error(verdict.message);
        }
        log({ action: "ALLOW", tool, target: "command" });
        return;
      }

      // 2. Code-mode execute: coarse scan of literals ----------------------
      if (tool.toLowerCase() === "execute") {
        const code = firstString(args.code, args.source);
        if (code) {
          for (const literal of stringLiterals(code)) {
            const verdict = analyseCommand(literal, pathRules);
            if (verdict.kind === "block") {
              log({ action: "BLOCK", tool, target: "code", rule: verdict.rule });
              throw new Error(verdict.message + " (detected inside execute code)");
            }
            const abs = isAbsolute(literal) ? literal : "";
            if (abs && WRITE_ISH.test(code)) {
              const pathCheck = checkTargetPath(abs);
              if (!pathCheck.ok) {
                log({ action: "BLOCK", tool, target: relForLog(worktree, abs), rule: pathCheck.rule });
                throw new Error(pathCheck.message);
              }
            }
          }
        }
        return;
      }

      // 3. File-writing tools ---------------------------------------------
      const writeLike = new Set([
        "write",
        "edit",
        "multiedit",
        "patch",
        "apply_patch",
        "create",
        "update",
        "delete",
        "move",
        "copy",
      ]);
      if (writeLike.has(tool.toLowerCase())) {
        const targets: string[] = [];
        for (const key of ["filePath", "file_path", "path", "file", "filename", "target", "destination", "source"]) {
          const v = args[key];
          if (typeof v === "string" && v.length > 0) targets.push(v);
        }
        if (targets.length === 0) {
          log({ action: "WARN", tool, target: "-", rule: "no-path" });
          return;
        }
        for (const t of targets) {
          const check = checkTargetPath(t);
          if (!check.ok) {
            log({ action: "BLOCK", tool, target: relForLog(worktree, t), rule: check.rule });
            throw new Error(check.message);
          }
        }
        log({ action: "ALLOW", tool, target: targets.map((t) => relForLog(worktree, t)).join(",") });
      }
    },

    "permission.ask": async (input, output) => {
      const permission = asRecord(input);
      const type = String(permission.type ?? "");
      const pattern = firstString(permission.pattern, permission.title);
      const meta = asRecord(permission.metadata);
      const command = firstString(meta.command, pattern);

      if (type === "bash" && command) {
        const verdict = analyseCommand(command, pathRules);
        if (verdict.kind === "block") {
          output.status = "deny";
          log({ action: "BLOCK", tool: "permission:bash", target: "command", rule: verdict.rule });
          return;
        }
      }

      if (type === "edit" && pattern) {
        const check = checkTargetPath(pattern);
        if (!check.ok) {
          output.status = "deny";
          log({ action: "BLOCK", tool: "permission:edit", target: relForLog(worktree, pattern), rule: check.rule });
        }
      }
        // Never force "allow": the user's permission settings stay in charge.
    },

    "tool.execute.after": async (input, output) => {
      const tool = String(input.tool ?? "").toLowerCase();
      if (tool !== "edit" && tool !== "write" && tool !== "multiedit" && tool !== "patch" && tool !== "apply_patch") {
        return;
      }
      const args = asRecord(input.args);
      const file = firstString(args.filePath, args.file_path, args.path, args.file);
      if (!file || extname(file).toLowerCase() !== ".qml") return;
      const abs = isAbsolute(file) ? file : resolve(worktree, file);

      const check = lightQmlCheck(worktree, abs);
      const count = check.errors.length + check.warnings.length;
      log({
        action: count > 0 ? "WARN" : "CHECK",
        tool,
        target: relForLog(worktree, abs),
        note: `${check.errors.length} error(s), ${check.warnings.length} warning(s), ran=${check.ran.join("+") || "none"}`,
      });

      const lines: string[] = [];
      lines.push("");
      lines.push(`[ui-guard] QML light check: ${check.errors.length} error(s), ${check.warnings.length} warning(s)`);
      for (const e of check.errors.slice(0, 8)) lines.push(`  ERROR ${e}`);
      for (const w of check.warnings.slice(0, 8)) lines.push(`  warn  ${w}`);
      if (count > 8) lines.push(`  ... ${count - 8} more (see .opencode/logs/ui-guard.log)`);
      const text = lines.join("\n").slice(0, 1800);

      if (typeof output.title === "string" && output.title.length > 0) {
        output.title = output.title.includes("[ui-guard]") ? output.title : `${output.title} [ui-guard]`;
      }
      if (typeof output.output === "string") {
        output.output = output.output + text;
      } else if (output.output != null) {
        output.output = String(output.output) + text;
      }
      const meta = asRecord(output.metadata);
      meta.uiGuard = {
        errors: check.errors.length,
        warnings: check.warnings.length,
        checks: check.ran,
        log: ".opencode/logs/ui-guard.log",
      };
      output.metadata = meta;
    },
  };
};
