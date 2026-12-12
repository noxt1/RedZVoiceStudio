/**
 * Pure rule engine of the Auraloom governance guard.
 *
 * Kept separately from the OpenCode plugin because OpenCode requires every
 * export of a plugin module to be a plugin function; this module is the
 * unit-testable half (node --test .opencode/scripts/test_governance.mjs).
 */
import { isAbsolute, normalize, resolve, sep } from "node:path";
import { homedir, tmpdir } from "node:os";

export const CANONICAL = "C:\\Users\\cyril\\Downloads\\123\\Auraloom";
const IS_WINDOWS = process.platform === "win32";
const PATH_SEP = sep;

const WEIGHT_EXT = /\.(safetensors|bin|pth|pt|ckpt|onnx|h5|gguf|engine|tflite|npz|pb)$/i;
const COPY_VERB = /\b(copy-item|copy|cp|move-item|move|mv|robocopy|xcopy|rsync)\b/i;
const ARCHIVE_VERB = /\b(compress-archive|tar|7z|zip)\b/i;
const BUILD_VERB = /\b(pyinstaller|build_kit\.py|assemble_package|makensis|iscc|build_installer|build_onedir|build_exe)\b/i;
const DELETE_VERB = /\b(remove-item|rm|del|erase|rd|rmdir)\b/i;
const DELETE_FLAG = /(-recurse|\/s\b|\s-r\b|\s-rf\b|--recursive|-force|\/q\b)/i;

export type Verdict =
  | { kind: "ok" }
  | { kind: "block"; rule: string; message: string };

const OK: Verdict = { kind: "ok" };

function block(rule: string, message: string): Verdict {
  return { kind: "block", rule, message: `Auraloom governance: ${message}` };
}

export function normPath(p: string): string {
  let out = normalize(resolve(p));
  if (out.length > 1) out = out.replace(/[\\/]+$/, "");
  return IS_WINDOWS ? out.toLowerCase() : out;
}

export function isInside(child: string, root: string): boolean {
  const c = normPath(child);
  const r = normPath(root);
  if (c === r) return true;
  return c.startsWith(r.endsWith(PATH_SEP) ? r : r + PATH_SEP);
}

/** Absolute paths mentioned in a command (best effort, never guessed). */
export function extractPaths(cmd: string): string[] {
  const out: string[] = [];
  const re = /(?:[a-zA-Z]:[\\/][^\s"'|;<>()]*|%[A-Za-z_]+%[\\/][^\s"'|;<>()]*|\$env:[A-Za-z_]+[\\/][^\s"'|;<>()]*)/g;
  let m: RegExpExecArray | null;
  while ((m = re.exec(cmd)) !== null) {
    let raw = m[0];
    raw = raw.replace(/%([A-Za-z_]+)%/g, (_a, n: string) => process.env[n] || "");
    raw = raw.replace(/\$env:([A-Za-z_]+)/gi, (_a, n: string) => process.env[n] || "");
    if (/^[a-zA-Z]:[\\/]/.test(raw)) out.push(raw);
  }
  return out;
}

/** Roots an agent may write to. Everything else is outside the sandbox. */
export function allowedRoots(): string[] {
  const roots = [CANONICAL, tmpdir()];
  const home = homedir();
  roots.push(joinSafe(home, ".config", "opencode"));
  if (process.env.APPDATA) roots.push(joinSafe(process.env.APPDATA, "obsidian"));
  if (process.env.LOCALAPPDATA) {
    roots.push(joinSafe(process.env.LOCALAPPDATA, "opencode"));
  }
  return roots;
}

function joinSafe(base: string, ...parts: string[]): string {
  return [base.replace(/[\\/]+$/, ""), ...parts].join("\\");
}

export function evaluatePath(rawPath: string, roots: string[] = allowedRoots()): Verdict {
  if (!rawPath) return OK;
  const abs = isAbsolute(rawPath) ? rawPath : resolve(CANONICAL, rawPath);
  if (roots.some((r) => isInside(abs, r))) return OK;
  return block(
    "outside-canonical",
    `${abs} is outside the canonical project directory (${CANONICAL}) and the approved external paths.`,
  );
}

export type CommandOptions = { buildApproved?: boolean; roots?: string[] };

export function evaluateCommand(cmd: string, opts: CommandOptions = {}): Verdict {
  const text = String(cmd || "");
  if (!text.trim()) return OK;
  const lower = text.toLowerCase();
  const paths = extractPaths(text);

  // 1. Git-level structural rules -------------------------------------------
  if (/\bgit\s+worktree\s+add\b/i.test(text)) {
    return block("worktree-add", "`git worktree add` is forbidden: one checkout only (AGENTS.md §I.5).");
  }
  if (/\bgit\s+clone\b/i.test(text) &&
      /(auraloom|redz_mx_soundboard|redzvoicestudio)/i.test(text)) {
    return block("clone-same-project", "cloning the same project is forbidden: one working directory (AGENTS.md §I.1).");
  }
  if (/\bgit\s+push\b/i.test(text)) {
    return block("git-push", "`git push` is forbidden without an explicit owner request (AGENTS.md §I.6).");
  }
  if (/\bgit\s+(checkout|switch)\s+(main|master)\b/i.test(text) ||
      /\bgit\s+merge\b[^\n]*\b(main|master)\b/i.test(text) ||
      /\bgit\s+branch\s+-D\s+(main|master)\b/i.test(text)) {
    return block("git-main", "main/origin-main are untouchable: never checkout, merge into or delete them.");
  }

  // 2. Mass destructive deletes ---------------------------------------------
  if (DELETE_VERB.test(lower) && DELETE_FLAG.test(lower)) {
    const approved = /cleanup_manifest\.py/i.test(text);
    const inTemp = paths.length > 0 && paths.every((p) => isInside(p, tmpdir()));
    if (!approved && !inTemp) {
      return block(
        "mass-delete",
        "recursive delete is allowed only through the approved cleanup procedure (.opencode/scripts/cleanup_manifest.py with a verified manifest), never directly.",
      );
    }
  }

  // 3. Model weights ---------------------------------------------------------
  if (COPY_VERB.test(lower) && WEIGHT_EXT.test(lower)) {
    return block(
      "weight-copy",
      "copying/moving model weights is forbidden: one physical copy in the centralized store (AGENTS.md §I.3).",
    );
  }
  if (/(hf_home|hf_hub_cache|huggingface_hub_cache|transformers_cache)/i.test(lower) &&
      /(setx|set-itemenv|\$env:|export\s|mkdir|new-item)/i.test(lower)) {
    const storeRoot = CANONICAL + "\\.local\\models";
    const targets = paths.filter((p) => /huggingface|hf|cache|models/i.test(p));
    if (targets.length > 0 && targets.every((p) => !isInside(p, storeRoot))) {
      return block("second-hf-cache", "a second HF cache is forbidden: all models live in .local\\models (AGENTS.md §I.3).");
    }
  }

  // 4. Extra full project directories and archives ---------------------------
  if (/(mkdir|new-item|copy-item|robocopy|xcopy)/i.test(lower)) {
    for (const p of paths) {
      const base = normPath(p).split(/[\\/]/).pop() || "";
      if (base.startsWith("auraloom") && !isInside(p, CANONICAL)) {
        return block("second-project-dir", "a second full Auraloom directory is forbidden (AGENTS.md §I.1).");
      }
    }
  }
  if (ARCHIVE_VERB.test(lower)) {
    const projectArchive = paths.some((p) => /auraloom[-_ ]?(project)?archive/i.test(p)) ||
      /auraloom-archive|projectarchive/i.test(lower);
    if (projectArchive) {
      return block("project-archive", "new project archives are forbidden: Git history is the only copy (AGENTS.md §I.1-I.2).");
    }
  }

  // 5. Builds ---------------------------------------------------------------
  if (BUILD_VERB.test(lower) && !opts.buildApproved) {
    return block(
      "unrequested-build",
      "no build without an explicit owner request: set AURALOOM_BUILD_APPROVED=1 only when the owner asked for this build (AGENTS.md §I.4).",
    );
  }

  return OK;
}
