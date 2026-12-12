---
name: auraloom-model-store
description: >-
  Work with Auraloom's single centralized model store: AURALOOM_MODEL_HOME
  (.local\models), the HF hub cache, the resolver precedence
  (HF_HUB_CACHE > HUGGINGFACE_HUB_CACHE > AURALOOM_MODEL_HOME > HF_HOME >
  default), inventory and dedupe via tools/model_store.py, and the rule that
  weights are never committed, never duplicated and never kept for rollback.
  Use when adding, downloading, checking, moving or deleting a model, when a
  model is "installed but not found", or when disk space is reclaimed.
metadata:
  project: Auraloom
  code: tools/model_paths.py, tools/model_store.py, tools/model_registry.py
---

# Auraloom model store

Policy: `Documentation/MODEL_STORAGE_POLICY.md`. This skill is the working
procedure.

## Facts

- One store: `AURALOOM_MODEL_HOME` → default
  `C:\Users\cyril\Downloads\123\Auraloom\.local\models`
  (`%LOCALAPPDATA%\Auraloom\models` when frozen). HF cache = `<store>\hub`.
- The resolver is `tools/model_paths.py`. Never re-implement the path logic
  in a new module - import it.
- Weights are not source: no weights in Git, Obsidian, worktrees, `dist/`,
  ONEDIR, installers or temp.
- No old weight version is kept for rollback. Rollback = Git commit + config.
- User voice profiles, reference audio and settings are user data
  (`%LOCALAPPDATA%\Auraloom\workspace`) - never treated as model weights and
  never deleted by model cleanup.

## Procedure

1. **Check before downloading**
   `cd 01-ПРОЕКТ; python tools\model_store.py report`
   If the model id + revision is already ACTIVE, download nothing.
2. **Add a model** through Model Manager / `tools/download_model.py` with the
   upstream repo and revision. Record id, source repo, revision, licence and
   configuration in `MODEL_STORAGE_POLICY.md` §3 (or the catalogue) in the
   same change.
3. **Verify**
   `python -c "import model_paths; print(model_paths.hf_hub_dir())"` must
   print `<store>\hub`, and `model_registry.installed('<repo>')` must be true.
   Pinned models (ZONOS3-Mini) must keep their pinned revision - never
   "fall back" to another snapshot silently.
4. **Dedupe** (only after verifying the model is reproducible upstream):
   `python tools\model_store.py dedupe` (dry-run) then `--apply`.
   Keep `refs/main` and pinned revisions. Record every removed revision in
   `MODEL_STORAGE_POLICY.md` §4.
5. **Never** copy weights between drives/worktrees/build dirs to "have a
   backup". If a second copy exists, verify which is canonical and delete
   the other one after a hash comparison.

## Do not

- Delete a snapshot while a process uses it or while it is the only usable
  (complete) snapshot of a model.
- Delete a different ASR/MT/TTS model because it looks redundant - only
  same id + same revision are duplicates.
- Remove HF blobs by hand without checking snapshot references.
- Run `git add` on anything under `.local/` (ignored by design).
