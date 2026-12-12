# Storage Inventory — Auraloom / TTS research (2026-12-08)

Read-only inventory. Nothing was deleted, moved or downloaded. Sizes are binary GB (GiB, 2^30 bytes).
Walk performed 2026-12-08 on `C:\Users\cyril\Downloads\123\redz_mx_soundboard` and all Auraloom
roots on `B:`, plus the named `C:` locations.

## Method and evidence

- Directory sizes measured with a reparse-point-skipping recursive walk (PowerShell / .NET).
  Junctions found and **not** double-counted:
  - `redz_mx_soundboard\01-ПРОЕКТ\dist\Auraloom\engine` → `02-АРХИВ\Auraloom-previous\engine`
  - `redz_mx_soundboard\03-ТЕСТОВЫЙ-EXE\Auraloom\engine` → `02-АРХИВ\Auraloom-previous\engine`
  - `B:\Auraloom-TTS-Research-2026-12-08\pythons\cpython-3.10-windows-x86_64-none` → `cpython-3.10.22-...`
- NTFS **hardlinks** are used heavily on `B:` and inside the repo kit. A naive size sum counts the
  same data several times, so the table also gives a hardlink-aware "unique" figure where it was measured.
  Evidence: `fsutil hardlink list` samples (8/8 big files in `03-old-app\engine` and `01-user-data...\engine`
  hardlinked to `02-old-engine`; 278/278 HF snapshot entries are hardlink pairs; `05-...\Auraloom-Current
  \payload\engine.zip` and `Auraloom-Previous\payload\engine.zip` are one file with two names;
  12/12 sampled files in `env\cosyvoice` are hardlinked into `uv-cache`, 8/8 in `env\chatterbox` are not).
- Copy verification: full relative-path + size manifests compared (55 558/55 558 files identical for the
  old engine across locations), SHA-256 samples matched (82.8 MB, 82.7 MB, 74.3 MB torch DLLs), and
  kit `manifest.json` / `SHA256SUMS.txt` contents compared (engine.zip SHA `9a3a04...18ace` is the same
  artifact everywhere).

## B: drive

| Path | Apparent GB | Unique GB (hardlink-aware) | Files | Purpose | Last modified | Copy of another dir? | Restorable from? | Active Auraloom component uses it? | If deleted |
|---|---|---|---|---|---|---|---|---|---|
| `B:\Auraloom-Backup-2026-12-06` | 103.59 | ≈49.7 | 178 150 | Full pre-update backup: live AppData/user data, old engine, old app build, HF model cache, registry export | 06.12.2026 | User data/engine copied from `C:`; models are a hardlinked HF-cache copy | Partly: user data from live `C:\Users\cyril\AppData\Local\Auraloom`; models by re-download; engine from repo | No | Loses the rollback point and the only local copies of several models |
| `B:\Auraloom-Backup-2026-12-06\04-models-hf` | 86.51 | ≈43.35 | 620 | HF model cache copy (snapshot names are hardlinks to the same blobs) | 04.12.2026 | Yes, mirror of an HF cache | Re-download from Hugging Face | No | 13.7 GB of models exist nowhere else on this machine (nllb 4.6, XTTS-v2 2.0, opus-mt set ≈8.9, whisper-turbo 1.6) |
| `B:\Auraloom-Backup-2026-12-06\03-old-app` | 5.71 | ≈0.29 (engine shares data with 02) | 58 850 | PyInstaller bundle of the old app build | 04.12.2026 | Its `engine\` is hardlinked to `02-old-engine` | Rebuild from repo | No | Only frees space if the whole engine hardlink group is deleted |
| `B:\Auraloom-Backup-2026-12-06\02-old-engine` | 5.42 | 5.42 | 55 558 | Old engine venv | 26.11.2026 | Byte-identical to repo `02-АРХИВ\Auraloom-previous\engine` (100 % path+size, SHA samples equal) | Repo copy or `03-old-app\engine` | No | Loses the backup engine copy; repo still has one |
| `B:\Auraloom-Backup-2026-12-06\01-user-data-and-appdata` | 5.87 | ≈0.46 (engine shares data with 02) | 63 114 | Copy of `%LOCALAPPDATA%\Auraloom` + workspace + moss-py | 05.12.2026 | Engine hardlinked to `02-old-engine`; rest is a copy of live AppData | Live `C:` AppData for current state | No | Loses the 2026-12-05 snapshot of user data |
| `B:\Auraloom-BuildWork` | 5.34 | 5.34 | 637 | Build working area: ephemeral test kit + PyInstaller `_MEI` runtime | 08.12.2026 | `temp\kit-ephemeral` has the same app.zip (SHA `bab076...`) and engine.zip as the Delivery zip | Rebuild from source | No (build temp) | Loses only a rebuildable temp copy |
| `B:\Auraloom-BuildWork\temp\kit-ephemeral` | 5.219 | 5.219 | 10 | Unpacked test kit, build 2026-12-07T16:53:57 | 07.12.2026 | Same kit as `B:\Auraloom-Delivery` zip | Rebuild / unzip Delivery | No | Same as above |
| `B:\Auraloom-BuildWork\temp\_MEI00006e5c2` | 0.111 | 0.111 | 210 | PyInstaller one-run extraction temp | 08.12.2026 | No | Regenerated on next build | No | Nothing |
| `B:\Auraloom-Delivery` | 5.22 | 5.22 | 2 | Delivered tester kit `Auraloom-Test-2026.12.10-rc5.13-8c72368.zip` (10 entries) + deletion log | 07.12.2026 | Same build as BuildWork ephemeral kit (manifest `bab076...` / `9a3a04...`) | Rebuild from source | Possibly testers | Loses the delivered artifact (can be rebuilt) |
| `B:\Auraloom-TTS-Research-2026-12-08` | 46.94 | ≈40.1 | 130 109 | TTS benchmark research: 2 isolated venvs, local HF_HOME, uv cache, CosyVoice source+weights, audio/results/logs | 08.12.2026 | No; each run recreates envs/models | Re-run (needs network) | Idle at inspection (no python process running) | Loses measured results and offline reproducibility |
| `…\env` | 13.29 | see below | 82 852 | `cosyvoice` 6.83, `chatterbox` 6.42, `tools` 0.04 | 08.12.2026 | No | Reinstall via uv/pip (network) | No | Loses the two research venvs |
| `…\env\cosyvoice` | 6.83 | ≈0 extra (hardlinked into uv-cache) | 35 476 | CosyVoice 3 venv (torch 2.7.0+cu128) | 08.12.2026 | File data shared with `uv-cache` | `uv sync` from cache (offline) | No | Frees almost nothing while the cache remains |
| `…\env\chatterbox` | 6.42 | 6.42 | 46 498 | Chatterbox venv (torch 2.7.0+cu128) | 08.12.2026 | Standalone (no hardlinks to cache) | Reinstall (network) | No | Frees 6.42 GB |
| `…\models` | 22.61 | 22.61 | 141 | `hf` HF_HOME 14.41 + `Fun-CosyVoice3-0.5B` manual copy 8.20 + ecapa | 08.12.2026 | HF_HOME partly duplicates the global HF cache by model name | Re-download | No | Loses research model copies |
| `…\models\hf\hub` | 14.41 | 14.41 | 83 | Local HF cache: central `blobs\` 12.91 GB has **zero** snapshot references; Qwen-0.6B 1.24 GB is an `.incomplete` download; chatterbox has several `.incomplete` blobs | 08.12.2026 | Separate cache from `C:\Users\cyril\.cache\huggingface` | Re-download | No | 12.91 GB orphan + ≈1.5 GB unusable partials |
| `…\models\Fun-CosyVoice3-0.5B` | 8.20 | 8.20 | 34 | Manual CosyVoice 0.5B weights (llm.pt, llm.rl.pt, flow.pt, onnx, BlankEN) | 08.12.2026 | Not the same files as the 12.91 GB orphan blobs (sizes differ) | Re-download | No | Loses the usable CosyVoice weights |
| `…\uv-cache` | 10.95 | shared 6.83 with `env\cosyvoice` | 42 569 | uv package cache; contains torch 2.7 (5.47) and torch 2.3.1 (4.11) extracted | 08.12.2026 | No | Regenerable from PyPI/uv | No | Frees 10.95 GB only if the cosyvoice venv is deleted too |
| `…\pythons` | 0.057 | 0.057 | 3 987 | uv-managed CPython 3.10 (junction to 3.10.22) | 08.12.2026 | No | `uv python install` | No | Repo pythons only |
| `B:\Auraloom-PreUpdate-2026-12-06` | 0.31 | 0.31 | 1 212 | User-data snapshot + install info taken before the update | 06.12.2026 | Copy of live workspace | Live AppData (current state) | No | Loses the pre-update snapshot |
| `B:\Auraloom-Projects-Backup-2026-12-05` | ≈0 | ≈0 | 6 | Project docs backup (index, architecture, decisions, sprint) | 05.12.2026 | No | Repo docs | No | Loses an old docs snapshot |
| `B:\Auraloom-Legal-Preflight-2026-12-07` | ≈0 | ≈0 | 5 | Legal/licence audit markdown reports | 07.12.2026 | No | No | No (reference only) | Loses audit reports (keep) |

B: Auraloom subtotal: **161.4 GB apparent / ≈100.7 GB unique**.

## C: drive

| Path | Apparent GB | Unique GB (hardlink-aware) | Files | Purpose | Last modified | Copy of another dir? | Restorable from? | Active Auraloom component uses it? | If deleted |
|---|---|---|---|---|---|---|---|---|---|
| `C:\Users\cyril\Downloads\123\redz_mx_soundboard` | 16.68 | ≈11.5 | 63 740 | Working repository (git, docs, source, built EXE, archive, test kit) | 08.12.2026 | Contains an archive copy of the old engine | Git remote / local copies | Yes (working tree) | Loses the working tree |
| `…\02-АРХИВ\Auraloom-previous\engine` | 5.42 | 5.42 | 55 558 | Archived old engine venv; **junction target** of the built app and EXE | 02.12.2026 | Identical to `B:\Auraloom-Backup-2026-12-06\02-old-engine` | B: backup | Yes, via 2 junctions | Breaks `01-ПРОЕКТ\dist\Auraloom` and `03-ТЕСТОВЫЙ-EXE\Auraloom` |
| `…\05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ` | 10.46 | ≈5.63 (engine.zip shared Current↔Previous) | 21 | Current + Previous tester kits (retention CURRENT+PREVIOUS+STAGING) | 06.12.2026 | Engine.zip identical in both; app.zip differs (315.88 vs 315.87 MB) | Rebuild via `build_kit.py` | Yes (release artifacts) | Deleting Previous frees only ≈0.32 GB (app.zip); engine.zip is hardlinked |
| `…\01-ПРОЕКТ` | 0.50 | 0.50 | 4 682 | Source, docs, tools, tests | 08.12.2026 | No | Git | Yes | Loses source/docs |
| `…\03-ТЕСТОВЫЙ-EXE` | 0.29 | 0.29 | 3 152 | Built EXE (engine is a junction, not counted) | 06.12.2026 | No | Rebuild | Yes | Loses the test build |
| `C:\Users\cyril\AppData\Local\Auraloom` | 6.18 | 6.18 | 66 661 | Active app data: `engine` 5.31, `workspace` 0.31, `components` 0.29, `moss-py` 0.19, `models` 0.03, `Auraloom` 0.05 | 08.12.2026 | Engine is 5.26 GB of 50 646 files identical to the old engine; live copy lacks the embedded python and has 533 extra files | Installer + model downloads | **Yes** | Breaks the installed app |
| `C:\Users\cyril\.cache\huggingface` | 32.91 | 32.91 | 536 | Global HF cache: MOSS-Audio 6.61, MOSS-TTS 4.36, Qwen 0.6B 2.34, Qwen 1.7B 4.23, Qwen tokenizer 0.64, Zonos 2.23, opus de-en/en-de 2.39, ECAPA 0.08, central orphan `blobs\` 9.99 | 08.12.2026 | No | Re-download | **Yes** (runtime model store) | Breaks TTS/MT until models are re-downloaded |
| `C:\Users\cyril\Documents\Auraloom-Reports` | ≈0 | ≈0 | 6 | Six MT failure/success zip reports (2.7–2.9 KB each) | 07.12.2026 | No | No | No | Loses small diagnostic reports |

C: Auraloom subtotal: **55.8 GB apparent / ≈50.5 GB unique**.

## Related but not Auraloom-specific (shared tool caches)

| Path | GB | Purpose | Can be regenerated? |
|---|---|---|---|
| `C:\Users\cyril\AppData\Local\uv` | 7.63 | Global uv package cache (not the research-local one) | Yes, by uv |
| `C:\Users\cyril\AppData\Local\pip` | 6.13 | pip wheel/download cache | Yes, by pip |
| `C:\Users\cyril\.unsloth` | 5.79 | torch inductor / Unsloth Studio cache (`TORCHINDUCTOR_CACHE_DIR` points here) | Yes, on next run |

## Totals

| Scope | Apparent | Unique (hardlink-aware) |
|---|---|---|
| Auraloom roots on B: | 161.4 GB | ≈100.7 GB |
| Auraloom locations on C: | 55.8 GB | ≈50.5 GB |
| **Auraloom total** | **217.2 GB** | **≈151.2 GB** |
| Shared tool caches (uv/pip/unsloth) | 19.6 GB | 19.6 GB |
| Drive context | B: 852.1 GB used / 101.6 free; C: 880.8 GB used / 73.0 GB free | — |
