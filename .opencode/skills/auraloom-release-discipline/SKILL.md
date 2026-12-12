---
name: auraloom-release-discipline
description: >-
  Keep Auraloom's versions and artifacts disciplined: the working version is
  the branch HEAD, the rollback point is a Git tag (prerel-*), no ONEDIR/EXE/
  Setup/SFX/ZIP build is produced unless explicitly requested, existing builds
  are retained or deduplicated under the retention policy, and main/origin-main
  are never touched. Use when preparing, judging or rolling back a version,
  when a build is requested, or when old packages/installers are cleaned up.
metadata:
  project: Auraloom
  policy: BUILD_RETENTION.md
---

# Auraloom release discipline

## Two logical versions, one checkout

- **Working**: the branch HEAD (`integration/...`), built from the canonical
  directory.
- **Pre-release / rollback**: a Git tag on a known-good commit
  (e.g. `prerel-stage6.1-2e292a8`). A tag is not a second folder, ONEDIR or EXE.
- Rollback procedure: `git checkout <tag>` (read-only inspection) or
  `git switch -c rollback/<tag> <tag>`; use compatible runtime config; no
  weight rollback (models are re-downloadable, see model store skill).
- `main` and `origin/main` stay untouched. Never merge into `main`, never push.

## Builds

- No build without an explicit owner request. Allowed kinds only:
  ONEDIR, QA/test build, kit via `tools/build_kit.py --bundle` (staging +
  verify + rotate), ephemeral experiments via `--ephemeral` in system temp.
- Retention: CURRENT + PREVIOUS + STAGING only (`BUILD_RETENTION.md`,
  `tools/build_retention.py`). Dated version directories are forbidden.
- A transfer ZIP is not a version slot. Do not keep ten copies of the same
  installer: keep the verified delivery record, delete the extracted copies.
- Every build must be traceable to a commit; record it in `RELEASE_HISTORY.md`.

## Evidence

Before deleting an old build/package, answer in writing:

1. Which commit does it come from? Is that commit in Git history?
2. Is it a delivery record (release/evidence) or just a rebuildable output?
3. Does its removal lose anything not reproducible (logs, manifests,
   SHA256SUMS, user test data)?
4. Is the same payload preserved in a kept ZIP or in the current package?

Only then delete, and record it in `CLEANUP_REPORT.md`.

## Release checks

`01-ПРОЕКТ/AGENTS.md` §III.3 commands (`compileall`, unittest, ci_release_gate,
check_engine_licenses, kit_smoke). A green `compileall` is not runtime proof:
UI and audio need a real launch, hardware needs `MANUAL_TEST.md`.
