# MODEL STORAGE POLICY

- **Status:** ACCEPTED (owner policy 2026-12-12), implemented in the consolidation of 2026-12-12.
- **Code:** `tools/model_paths.py` (single resolver), `tools/model_store.py` (inventory/dedupe), consumers in `tools/model_registry.py`, `tools/tts_backends.py`, `tools/download_model.py`, `tools/component_runtime.py`, `app/studio_paths.py`, `app/live_client.py`, `app/qtapp/main.py`, `app/voice_studio.py`.

## 1. Owner policy

- Auraloom does not maintain proprietary trained weights. It uses existing
  pretrained upstream models; custom training/fine-tuning is not an
  established deliverable.
- Weights are **not source code**: never committed to Git, never stored in
  Obsidian.
- **Never duplicate weights** between drives, worktrees, app versions or
  build directories. At most **one local copy** of each required
  model/revision in the centralized model store.
- Duplicate snapshots, redundant caches and obsolete weights **may be
  deleted** after verifying they can be reproduced from upstream.
- Model Manager downloads missing models from their original upstream
  repositories.
- Every model records **model ID, source repository, revision, licence and
  required configuration** in Git-controlled documentation.
- Old weight versions are **not** preserved for rollback: application
  rollback uses Git commits + compatible runtime config.
- A cache is not retained merely because it was downloaded in the past:
  if disk space requires it, the whole pretrained cache may be removed and
  re-downloaded later.
- **User-specific voice profiles, reference audio, settings and other
  runtime data are preserved separately** - they are not pretrained
  weights.

## 2. The single store

| Item | Value |
|---|---|
| `AURALOOM_MODEL_HOME` | `C:\Users\cyril\Downloads\123\Auraloom\.local\models` (source checkout); `%LOCALAPPDATA%\Auraloom\models` when frozen |
| HF hub cache | `<AURALOOM_MODEL_HOME>\hub` |
| Layout | standard HF cache: `models--<org>--<name>\{blobs,snapshots,refs}` + shared `hub\blobs` |
| In Git? | No - `.local/` is in `.gitignore`; weight extensions are ignored too |

Resolution order (first set wins, implemented once in `tools/model_paths.py`):

1. `HF_HUB_CACHE`
2. `HUGGINGFACE_HUB_CACHE`
3. `AURALOOM_MODEL_HOME` (cache in `<home>\hub`)
4. `HF_HOME` (cache in `<home>\hub`)
5. default store above

`TRANSFORMERS_CACHE` is deliberately **not** honoured: current
transformers/huggingface_hub no longer read it, so following it would show a
path nothing downloads into.

`apply_env()` runs at GUI start and for every engine child process, so GUI,
engine, downloader and TTS backends all see the same hub. Model Manager shows
`store`, `path` and `revision` for every catalog row (engine `catalog` event)
and `model_store` in `models` events.

## 3. Inventory (2026-12-12, after migration)

Role: ASR = speech recognition, MT = translation, TTS = synthesis,
VOICE-ID = speaker verification. State: ACTIVE = `refs/main` (or pinned
revision) usable; UNUSED = present but no usable weights.

| Model ID | Revision | Role | State | Consumers |
|---|---|---|---|---|
| mobiuslabsgmbh/faster-whisper-large-v3-turbo | 0a363e9161cb | ASR | ACTIVE | live_translate ASR (primary) |
| Helsinki-NLP/opus-mt-en-ru | bb09c99d1800 | MT | ACTIVE | ru->en routes |
| Helsinki-NLP/opus-mt-ru-en | fbd6dc73284f | MT | ACTIVE | en->ru routes |
| Helsinki-NLP/opus-mt-es-ru | e49a0dcda47b | MT | ACTIVE | es->ru |
| Helsinki-NLP/opus-mt-ru-es | f7fd0cd65fab | MT | ACTIVE | ru->es |
| Helsinki-NLP/opus-mt-en-es | 5bc4493d463c | MT | ACTIVE | en->es |
| Helsinki-NLP/opus-mt-en-it | be5a254d936f | MT | ACTIVE | en->it |
| Helsinki-NLP/opus-mt-es-it | fceafc8047ea | MT | ACTIVE | es->it |
| Helsinki-NLP/opus-mt-de-en | 1a922f3b32a8 | MT | ACTIVE | de->en |
| Helsinki-NLP/opus-mt-en-de | 6183067f769a | MT | ACTIVE | en->de |
| Zyphra/ZONOS3-Mini-hf | e39d30df5601 (pinned) | TTS | ACTIVE | default engine `zonos3-mini` |
| Qwen/Qwen3-TTS-12Hz-0.6B-Base | 5d83992436ea | TTS | ACTIVE | `qwen3-tts-0.6b` |
| Qwen/Qwen3-TTS-12Hz-1.7B-Base | fd4b25438912 | TTS | ACTIVE | `qwen3-tts-1.7b` |
| Qwen/Qwen3-TTS-Tokenizer-12Hz | 7dd38ad4e9ba | TTS | ACTIVE | Qwen TTS codec |
| OpenMOSS-Team/MOSS-TTS-Realtime | 75682787d8e2 | TTS | ACTIVE | `moss-tts-realtime` (research) |
| OpenMOSS-Team/MOSS-Audio-Tokenizer | 3cd226ba2947 | TTS | ACTIVE | MOSS codec |
| speechbrain/spkrec-ecapa-voxceleb | 0f99f2d0ebe8 | VOICE-ID | ACTIVE (speechbrain layout) | voice verification |

Physical size of the store after migration: **33.54 GiB unique bytes**
(hardlink/symlink aware), measured 2026-12-12 after the clean-up below. No
second HF cache remains on C: or B: (the research cache and the backup model
mirror were removed under this policy - see `CLEANUP_REPORT.md`).

## 4. Deduplication record (2026-12-12)

Removed from the store (obsolete non-main snapshots; each is re-downloadable
from its upstream repo by the exact revision SHA):

| Model | Revision removed | Size |
|---|---|---|
| Helsinki-NLP/opus-mt-en-es | fdaddf76f50fcc1583ba42f95965862a7ab30f97 | 0.29 GiB |
| Helsinki-NLP/opus-mt-en-ru | 3ff4dbd98515ba253f08f183e0de0b7ccf189ee3 | 0.29 GiB |
| Helsinki-NLP/opus-mt-es-it | 07e5ba2c117aa16aad88b2ac3bc0aa1dd5936ab8 | 0.28 GiB |
| Helsinki-NLP/opus-mt-es-ru | 8dd15f44a404ebd3b43be0d1d802674b50a40906 | 0.29 GiB |
| Helsinki-NLP/opus-mt-ru-en | 7c84e70e05294db4fead6135d04585020413f78b | 0.29 GiB |
| Helsinki-NLP/opus-mt-ru-es | 6d7aef0aae17f047b9943932eced7abe03d4fae8 | 0.29 GiB |

The working revision (`refs/main`) was never changed. Stale `refs/pr/*`
entries that pointed at these revisions are metadata only.

Also removed on 2026-12-12 (all re-downloadable from upstream):

| Item | Reason |
|---|---|
| `dropbox-dash/faster-whisper-large-v3-turbo` | unused mirror of the Whisper model, no weights of its own (metadata only) |
| `Helsinki-NLP/opus-mt-fr-ru` cache | incomplete download (tokenizer/config only, no weights) - Model Manager re-downloads when fr->ru is needed |
| `unsloth/bge-small-en-v1.5` cache | config-only leftover, no code references |
| old non-main snapshots of 6 opus-mt models | obsolete revisions, recorded above |

During this clean-up the huggingface_hub cache API removed a shared Whisper
blob that the active ASR snapshot used; this was detected immediately and the
model was re-downloaded from upstream at the pinned revision `0a363e9161cb`
(verified `installed=True`). Lesson recorded: only the library's own
`delete_revisions` is used, and the ASR/TTS models are re-verified after any
cache deletion.

## 5. Rules for Model Manager

1. Show only real state: installed means a complete snapshot with non-empty
   weights; show the exact path, revision and store.
2. Reuse the cache: `snapshot_download(..., cache_dir=<hub>)` never
   re-downloads identical blob files.
3. Never silently change the working revision: pinned models (`ZONOS3_MINI`)
   refuse a different snapshot instead of falling back to `main`.
4. Never delete a model that is loaded or that another engine needs.
5. Downloads always come from the upstream repository recorded in the
   catalogue; no private mirrors.

## 6. What is NOT in the store

- Voice profiles, reference audio, settings, history:
  `%LOCALAPPDATA%\Auraloom\workspace` (user data - never deleted by model
  cleanup).
- Model *code* packages that are Python repos (e.g. MOSS-TTS checkout):
  `%LOCALAPPDATA%\Auraloom\models\MOSS-TTS` and `moss-py`; these are code,
  not weights.
- Builds, ONEDIR packages, installers: they must never carry weights; see
  `GIT_WORKFLOW.md` and `RELEASE_HISTORY.md`.

## 7. Verification

```powershell
cd C:\Users\cyril\Downloads\123\Auraloom\01-ПРОЕКТ
python tools\model_store.py report
python tools\model_store.py dedupe        # dry-run; --apply to execute
```

Expected: one ACTIVE snapshot per model ID, no second HF cache on any drive,
and `hf_hub_dir()` equals `<AURALOOM_MODEL_HOME>\hub`.
