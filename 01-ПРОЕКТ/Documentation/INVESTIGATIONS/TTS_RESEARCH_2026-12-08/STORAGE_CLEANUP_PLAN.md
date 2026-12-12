# Storage Cleanup Plan — Auraloom / TTS research (2026-12-08)

**Nothing is deleted automatically.** This is a read-only analysis; every action below needs an explicit
decision by the owner. Sizes are GiB. Hardlink-aware: on NTFS a file with several names occupies space
once, so "freeing X GB" is only true when the last name of the data is removed.

Evidence base: `STORAGE_INVENTORY.md` (same folder), manifests, SHA-256 samples and `fsutil hardlink list` checks.

## 1. Must keep

| Item | GB | Why |
|---|---|---|
| `C:\Users\cyril\Downloads\123\redz_mx_soundboard` working tree (unique) | ≈11.5 | Source of truth; contains git history and the release kit |
| `…\02-АРХИВ\Auraloom-previous\engine` | 5.42 | Junction target of `01-ПРОЕКТ\dist\Auraloom\engine` and `03-ТЕСТОВЫЙ-EXE\Auraloom\engine`; deleting it breaks the built app and EXE |
| `C:\Users\cyril\AppData\Local\Auraloom` | 6.18 | Live app data, installed engine, workspace, voice profiles |
| `C:\Users\cyril\.cache\huggingface` model dirs used at runtime (MOSS 10.97, Qwen 7.21, Zonos 2.23, opus-mt de-en/en-de 2.39, ECAPA 0.08) | ≈22.9 | Runtime models for TTS/MT; `AGENTS.md` protects user data and models |
| `B:\Auraloom-Delivery\Auraloom-Test-…zip` and repo `05-…\Auraloom-Current` | 5.22 + ≈5.63 | Delivered/current test artifacts (retention CURRENT+PREVIOUS) |
| `B:\Auraloom-TTS-Research-2026-12-08` results, audio, logs, scripts, src, docs | ≈0.03 | Irreplaceable benchmark measurements and reports |
| `B:\Auraloom-Backup-2026-12-06` | ≈49.7 unique | The only rollback point and the only copies of nllb/XTTS/opus-mt/whisper models; `AGENTS.md` says old builds and models are kept for rollback |
| `B:\Auraloom-Legal-Preflight-2026-12-07` | ≈0 | Legal audit reports |
| `B:\Auraloom-Projects-Backup-2026-12-05`, `Auraloom-PreUpdate-2026-12-06` | 0.31 | Small docs/user-data snapshots |

## 2. Move to one permanent store

Goal: every large artifact should exist in exactly one canonical place.

| Artifact | Current copies | Proposed single store |
|---|---|---|
| HF model weights | `C:` global HF cache 32.91 · `B:` backup ≈43.35 unique · research HF_HOME 14.41 | Keep active models in `C:\Users\cyril\.cache\huggingface` (app default). Keep rollback-only models in the `B:` backup, but as one verified HF cache, not a second full mirror. Research should use `HF_HOME` pointing at the shared cache instead of downloading again. |
| Old engine venv (5.42) | Repo archive (junction target) · `B:` backup `02-old-engine` (hardlinked to `03-old-app` and `01-user-data`) | Repo archive stays (junctions need it). Backup keeps one hardlink group only. |
| Tester kit (engine.zip 5.2 + app.zip) | Repo Current/Previous (engine hardlinked) · `B:` BuildWork ephemeral · `B:` Delivery zip | Delivery zip is the delivered artifact; the build temp copy should not survive a finished build. |
| Research venvs / packages | `env\cosyvoice` (hardlinked to `uv-cache`) · `env\chatterbox` (standalone) · `uv-cache` | If the run is over: delete venvs and keep (or delete) the uv cache. If reproducibility matters offline, keep `uv-cache` and delete the venvs (recreate offline from cache). |
| Research models | `models\hf\hub` (12.91 orphan blobs + partials) · `models\Fun-CosyVoice3-0.5B` 8.20 · global HF cache | One HF cache. Verify the manual CosyVoice copy is the only complete one before touching it. |

## 3. Safe-to-delete candidates (high confidence)

| # | Path | Frees | Evidence |
|---|---|---|---|
| 1 | `B:\Auraloom-TTS-Research-2026-12-08\models\hf\hub\blobs` (orphan central blobs) | **12.91 GB** | 25 blob files; 0 snapshot references (all snapshot symlinks point to per-model `blobs\`); `hf cache verify` recommended before deletion |
| 2 | `…\models\hf\hub\…\*.incomplete` (Qwen-0.6B 1.24, chatterbox ≈0.24, CosyVoice 0.03) | **≈1.51 GB** | Partial downloads; Qwen 0.6B exists complete in the `C:` HF cache |
| 3 | `B:\Auraloom-BuildWork\temp\kit-ephemeral` | **5.22 GB** | Ephemeral build kit; same manifest as the Delivery zip; `tmp\` idle since 07.12 |
| 4 | `B:\Auraloom-BuildWork\temp\_MEI00006e5c2` | **0.11 GB** | PyInstaller runtime temp |
| 5 | `…\env\cosyvoice` **and** `…\uv-cache` together | **10.95 GB** | 12/12 sampled files are hardlinked; deleting both frees the union once. Deleting only one frees ≈0–4.1 GB |
| 6 | `…\env\chatterbox` | **6.42 GB** | Standalone venv, rebuildable (needs network) |

Subtotal: **≈37.1 GB** (without the `C:` caches), if the TTS run is finished.

Cache hygiene outside the Auraloom scope (safe, regenerates automatically):

| # | Path | Frees | Evidence |
|---|---|---|---|
| 7 | `C:\Users\cyril\.cache\huggingface\hub\blobs` (orphan central blobs) | **9.99 GB** | 47 files; no snapshot references the central `blobs\` dir (all symlinks resolve to per-model `blobs\`) |
| 8 | `C:\Users\cyril\AppData\Local\pip` | 6.13 GB | pip cache |
| 9 | `C:\Users\cyril\AppData\Local\uv` | 7.63 GB | uv cache |
| 10 | `C:\Users\cyril\.unsloth` | 5.79 GB | torch inductor cache |

## 4. Needs verification

| Item | Potential GB | What must be checked first |
|---|---|---|
| `B:\Auraloom-TTS-Research-2026-12-08\models\Fun-CosyVoice3-0.5B` (8.20) | 8.20 | Is it the only complete CosyVoice weight set? The 12.91 orphan blobs are different files (sizes differ). Keep if it is the only usable copy. |
| Whole `B:\Auraloom-Backup-2026-12-06` HF cache | ≈43.35 | Owner decision: rollback needed? 29.7 GB duplicate models present in `C:`; 13.7 GB exist only here. Restorable only by re-download. |
| `B:\Auraloom-Backup-2026-12-06` engine/app group (02 + 03-engine + 01-engine) | 5.42 | They are one hardlink group; only deleting all names frees space. Repo has another identical engine copy. |
| `B:\Auraloom-Delivery` zip | 5.22 | Owner: are testers still using this build? It can be rebuilt. |
| Repo `05-…\Auraloom-Previous\payload\app.zip` | 0.32 | Retention policy keeps CURRENT+PREVIOUS; only app.zip is a real second copy (engine.zip is hardlinked) |
| `C:` HF cache non-active model dirs | up to 9.99 + stale models | Which models does the app actually load? Central blobs look orphaned; run `hf cache verify` and check the engine's model list |
| Is the TTS research run finished? | gates 37.1 GB above | No python process from the research folder was running at inspection time, but the folder was written today (08.12.2026) |

## 5. Reclaimable GB

| Tier | GB | Notes |
|---|---|---|
| A. Safe now (orphans, partials, build temp) | **19.8** | Items 1–4 |
| B. Safe if the TTS run is finished | **25.6** | Items 5–6 (+8.2 after CosyVoice verification) |
| C. Shared cache hygiene | **29.5** | Items 7–10 |
| D. Owner decision (backups, delivery, repo kit) | **54.3** | Backup models 43.35 + backup engine group 5.42 + Delivery 5.22 + Previous app.zip 0.32 |
| **Total ceiling** | **≈129.2 GB** | 109.6 GB of it is Auraloom-attributable; 19.6 GB is shared tool caches |

Conservative recommendation: start with Tier A → 19.8 GB. Then, once the owner confirms the research
is finished and the models are not needed offline, Tier B → 45.4 GB. Leave Tier D for an explicit
rollback-policy decision.

## 6. Do not delete

- Anything in `C:\Users\cyril\AppData\Local\Auraloom` (live user data; `AGENTS.md` §2.3).
- `02-АРХИВ\Auraloom-previous\engine` while the two junctions point at it.
- The current test kit and the `B:` backup before an owner decision.
- Active HF model directories used by the app.
- The TTS research reports, results, audio and logs (`README.md`, `TTS_*.md`, `results\`, `audio\`, `logs\`, `scripts\`, `src\`).

## 7. Why TTS research keeps eating disk

Each research run provisions a fresh isolated environment instead of reusing existing data:
two full CUDA venvs (13.29 GB), its own uv cache (10.95 GB, hardlinked into one venv),
its own `HF_HOME` (14.41 GB, of which 12.91 GB is already orphaned) and manual weight copies (8.20 GB).
The same models are downloaded again although the global HF cache already holds them
(Qwen-0.6B is even an unfinished re-download), and HF caches never prune orphan blobs.
Meanwhile the `B:` backup keeps a second full HF mirror (≈43.35 GB unique) and the old engine exists
in four places (repo archive, backup `02-old-engine`, backup `03-old-app`, live AppData).
