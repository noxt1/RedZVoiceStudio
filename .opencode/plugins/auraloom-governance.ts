/**
 * Auraloom governance guard - project plugin for OpenCode.
 *
 * API: OpenCode 1.18.31 / @opencode-ai/plugin 1.18.31 - the live hook surface is
 * the V1 `Hooks` interface:
 *   - "tool.execute.before" (input.tool/sessionID/callID, output.args)
 *   - "tool.execute.after"  (input.tool/.../args, output.title/output.metadata)
 *   - "permission.ask"      (input: Permission, output.status)
 * (Same surface as the sibling auraloom-ui-guard.ts.)
 *
 * Rules live in ../scripts/governance_rules.ts (pure, unit-testable with
 * Node's TypeScript type stripping):
 *   node --test .opencode/scripts/test_governance.mjs
 *
 * Blocked (AGENTS.md §I): clone of this project, `git worktree add`, a second
 * full Auraloom directory, copying model weights, a second HF cache, models
 * into ONEDIR/builds, new project archives, unrequested Setup/Installer/SFX/
 * ZIP/ONEDIR builds, mass destructive deletes outside the approved manifest
 * procedure, `git push`, touching main/origin-main.
 *
 * Logging: .opencode/logs/governance.log - timestamp, verdict, tool, target,
 * rule id. Never file contents, secrets or speech data.
 */
import type { Plugin } from "@opencode-ai/plugin";
import { appendFileSync, mkdirSync } from "node:fs";
import { join } from "node:path";
import {
  CANONICAL,
  evaluateCommand,
  evaluatePath,
} from "../scripts/governance_rules.ts";

type LogEntry = {
  action: "ALLOW" | "BLOCK" | "INIT";
  tool: string;
  target: string;
  rule?: string;
};

function makeLogger() {
  const dir = join(CANONICAL, ".opencode", "logs");
  const file = join(dir, "governance.log");
  let ready = false;
  return function log(entry: LogEntry): void {
    try {
      if (!ready) {
        mkdirSync(dir, { recursive: true });
        ready = true;
      }
      const line = [
        new Date().toISOString(),
        entry.action,
        entry.tool || "-",
        entry.target || "-",
        entry.rule ? `rule=${entry.rule}` : "",
      ].filter(Boolean).join(" | ");
      appendFileSync(file, line + "\n", "utf8");
    } catch {
      // logging must never break a session
    }
  };
}

function asRecord(v: unknown): Record<string, unknown> {
  return v && typeof v === "object" ? (v as Record<string, unknown>) : {};
}

function firstString(...vals: unknown[]): string {
  for (const v of vals) if (typeof v === "string" && v.length > 0) return v;
  return "";
}

function commandOf(tool: string, args: Record<string, unknown>): string {
  const t = tool.toLowerCase();
  if (t === "bash" || t === "shell" || t === "execute_command") {
    return firstString(args.command, args.cmd);
  }
  return "";
}

const WRITE_TOOLS = new Set(["write", "edit", "multiedit", "patch", "apply_patch", "create", "update", "delete", "move", "copy"]);

export const AuraloomGovernance: Plugin = async () => {
  const log = makeLogger();
  const buildApproved = () => process.env.AURALOOM_BUILD_APPROVED === "1";
  // Evidence that the plugin really loaded and which hooks it exposes.
  log({ action: "INIT", tool: "plugin", target: "auraloom-governance",
        rule: "hooks=tool.execute.before,permission.ask" });

  return {
    "tool.execute.before": async (input, output) => {
      const tool = String(input.tool ?? "");
      const args = asRecord(output?.args);

      const cmd = commandOf(tool, args);
      if (cmd) {
        const verdict = evaluateCommand(cmd, { buildApproved: buildApproved() });
        if (verdict.kind === "block") {
          log({ action: "BLOCK", tool, target: "command", rule: verdict.rule });
          throw new Error(verdict.message);
        }
        log({ action: "ALLOW", tool, target: "command" });
        return;
      }

      if (tool.toLowerCase() === "execute") {
        const code = firstString(args.code, args.source);
        const literals = code.match(/`[^`]*`|"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'/g) || [];
        for (const raw of literals) {
          const literal = raw.slice(1, -1);
          if (literal.length === 0 || literal.length > 4000) continue;
          const verdict = evaluateCommand(literal, { buildApproved: buildApproved() });
          if (verdict.kind === "block") {
            log({ action: "BLOCK", tool, target: "code", rule: verdict.rule });
            throw new Error(verdict.message + " (detected inside execute code)");
          }
        }
        return;
      }

      if (WRITE_TOOLS.has(tool.toLowerCase())) {
        const targets: string[] = [];
        for (const key of ["filePath", "file_path", "path", "file", "filename", "target", "destination", "source"]) {
          const v = args[key];
          if (typeof v === "string" && v.length > 0) targets.push(v);
        }
        for (const t of targets) {
          const verdict = evaluatePath(t);
          if (verdict.kind === "block") {
            log({ action: "BLOCK", tool, target: t, rule: verdict.rule });
            throw new Error(verdict.message);
          }
        }
        if (targets.length > 0) log({ action: "ALLOW", tool, target: targets.join(",") });
      }
    },

    "permission.ask": async (input, output) => {
      const permission = asRecord(input);
      const type = String(permission.type ?? "");
      const pattern = firstString(permission.pattern, permission.title);
      const meta = asRecord(permission.metadata);
      const command = firstString(meta.command, pattern);
      if (type === "bash" && command) {
        const verdict = evaluateCommand(command, { buildApproved: buildApproved() });
        if (verdict.kind === "block") {
          output.status = "deny";
          log({ action: "BLOCK", tool: "permission:bash", target: "command", rule: verdict.rule });
        }
      }
    },
  };
};
