# STAGE 6 — Engine Integration & Multi-Model Runtime

| Field | Value |
|---|---|
| Date | 2026-12-12 |
| Branch | `integration/stage6-engine-integration-2026-12-12` |
| Base | `asr-memory-attribution-2026-12-11` @ **`a401459`** (verified single base; contains Stage 5.3 `e5f5073`, Streaming Engine `479c944`, memory follow-up `be76ef6`, Listening Tool 2.0 `206a2e2`, ASR attribution `a401459`) |
| `main` | **`9fc19e4`** — untouched, not merged, not pushed |
| Push / merge | none |
| Owner decision | Streaming Engine integration allowed; Zonos keeps **Full Synthesis** (verified fallback) and gains **Prefix Streaming** (preferred in the experimental configuration). No claim that Prefix is objectively better: the owner reported no significant audible difference/degradation, and the Human Listening Gate stays `INCONCLUSIVE` (D-36). No new multi-day blind test was run. |
| Working tree before work | tracked tree clean; only untracked `Documentation/AUDIT/` files (left untouched) |

Why this base: `main` (`9fc19e4`) contains none of the Stage 5 / Streaming Engine
work. The chosen tip is the newest commit of the single lineage that contains
every verified result; no branch was merged. `docs/auraloom-gpt-handoff-2026-12-11`
(`f861933`) was read with `git show` for its `GPT_HANDOFF.md` but is not an
ancestor and was not merged.

---

## 1. Architecture map

Facts were established from code and the component registry, not assumed.

### 1.1 BEFORE (as found at `a401459`)

| Component | Current version | API / contract | Independent update | State |
|---|---|---|---|---|
| Application Core / GUI | `2026.12.10-rc5.13` (`app/branding.py`) | QML ↔ AppState/LiveEngine; IPC v3 client (`app/live_client.py`) | **No** — ships with the app payload/installer | Implemented |
| Streaming Engine | none (package had no version) | `auraloom_stream.core` I‑01…I‑03 contracts; prototype runtime | **No** — not registered in Component Lifecycle, not imported by production | Prototype (L1/L2), no product path |
| Audio Module | app payload | Internal Python API; `SinkLedger`, ACK I‑03, bounded PCM queues (D‑32) | **No** | Implemented in app |
| Model Manager | app/engine code | `tools/model_registry.py` + `model_discovery.py`; HF cache / `%LOCALAPPDATA%` | **Models yes (level B), code no** | Implemented |
| ASR / MT / TTS providers | engine payload | `TtsBackend` + `ENGINE_SPECS`; faster-whisper; opus-mt chains | Runtime selection yes; **code update no** (inside engine runtime) | Implemented / partial |
| Runtime / Dependencies | `engine.runtime` record | `component_runtime.RuntimeUpdater`, manifest of the engine tree | **Yes** (engine runtime) | Implemented |
| Component Lifecycle | tools `component_*` | `ComponentManifest`, orchestrator, rollback, health, compatibility | Ships with the app; manages others | Implemented |

Unfinished mechanisms/debt found: VAD/segmentation has no contract; the
ACK/credit scheduler is designed but not in the runtime; real PortAudio
callback is not wired into `auraloom_stream`; TTS backends are code inside the
engine runtime; the MT.Marian “component” artifact is `live_translate.py`
itself, so MT and the runtime share one file.

### 1.2 AFTER (this branch)

| Component | Current version | API / contract | Independent update | State |
|---|---|---|---|---|
| Application Core / GUI | unchanged `2026.12.10-rc5.13` | IPC v3 unchanged; additive fields only (`mode`, `modes`, `stream_component`, `streaming`) | **No** | Implemented; component card now updates both modules |
| **Streaming Engine** | **`engine.streaming` 1.0.0** | **API 1.0.0**; requires `engine.runtime` API `>=1.0.0`; host `>=2026.12.10`; Python `>=3.12`; numpy `>=1.26` | **Yes** — real Component Lifecycle update/rollback proven | Integrated into the engine host behind `AURALOOM_STREAMING_ENGINE` with fallback; provider registry, profiles, hot-swap |
| Audio Module | unchanged | unchanged | **No** | Unchanged (playback stays the single product owner) |
| Model Manager | unchanged | one catalog (`model_registry`) | Models yes, code no | Unchanged; a component update was proven not to touch model/settings files |
| ASR / MT / TTS providers | unchanged weights | **provider contract 1.0.0** in `auraloom_stream.providers` (stage‑independent lifecycle, TTS modes) | Code: no (exception documented); selection/swap: yes | Registry integrated at the engine level |
| Runtime / Dependencies | `engine.runtime` 1.0.0 | same `RuntimeUpdater`; manifest now carries platform/arch/channel/resources | **Yes** | Unchanged mechanism; core update preserves user data and the streaming component |
| Component Lifecycle | unchanged | `ComponentManifest` extended additively: `platform`, `arch`, `update_channel`, `resources`; compatibility validates platform/arch | Ships with the app | Extended, not duplicated |

No second Component Lifecycle Manager, Model Manager or model catalog was
created.

---

## 2. What was integrated

### 2.1 The Streaming Engine in the product engine host

`tools/streaming_host.py` connects the existing prototype to the real engine:

* two `StreamSession`s (`out-1`, `in-1`) with independent queues, seq,
  cancellation, MT context, statistics and sinks;
* ASR/MT/TTS are the existing `Engine.transcribe`, `Engine.translate_text*`
  and `Engine._tts_stream` wrapped as adapters — one model stack, no duplicate;
* `chunk_consumer` hands audio to the existing `_emit_chunk` /
  `_emit_incoming_chunk`, so the GUI keeps playback ownership (no second
  audio owner);
* `request_observer` emits the existing `done` / `incoming_done` events and a
  privacy-linted `stream_metrics` record;
* outgoing `translate`/`speak` run through the OUTGOING session; incoming
  `incoming_speak` text runs through the INCOMING session (text-originated
  request: ASR/MT skipped, same queue/cancel/telemetry/sinks);
* `cancel` / `stop` map onto both sessions without touching the other
  direction;
* `status`/`health` report the streaming snapshot additively, including which
  component artifact was activated;
* if the host cannot start, `Engine.streaming` stays `None` and the old path
  runs unchanged (fallback), with the reason in `_streaming_error`.

`stream_component_loader.py` resolves the **active** `engine.streaming`
artifact from the existing component registry and puts it on `sys.path`
(zip or directory); without one it uses the bundled package. Rollback is a
registry path change.

### 2.2 TTS modes: Full and Prefix

* `auraloom_stream/providers.py`: TTS capabilities declare `tts_modes`,
  `native_streaming`, `full_generation_only`; `resolve_tts_mode()` raises
  `UnsupportedTtsMode` instead of imitating streaming.
* `tools/zonos_prefix/` is the product integration of the Stage 1 prefix
  decoder on the installed HF port (provenance retained: Apache-2.0 HF port,
  MIT upstream Zyphra code). Generation is bounded; `available(model)` is a
  real capability probe.
* `Zonos3Backend.stream_modes()` = `("full",)` or `("full", "prefix")` by real
  availability; `set_stream_mode("prefix")` validates the loaded model;
  `stream()` dispatches to the prefix decoder only in prefix mode.
* `Engine._apply_tts_mode()` keeps the working mode if prefix is unavailable
  and records why. The GUI shows the mode only when more than one exists.

**GPU run (real Zonos3-Mini, prompt_01.wav, one process, mode switches):**

| Mode | First chunk (ms) | Total (ms) | Chunks | Audio (s) |
|---|---|---|---|---|
| Full | 987 | 1938 | 6 | 2.51 |
| Prefix | 643 | 1478 | 4 | 2.02 |
| Full | 860 | 1788 | 6 | 2.51 |
| Prefix | 547 | 1379 | 4 | 2.02 |

VRAM reserved 2720 MB. These are backend first-chunk numbers, **not T7**. No
quality claim: the owner's listening gate remains `INCONCLUSIVE`.

### 2.3 Provider registry (ASR, MT, TTS independently)

`auraloom_stream/providers.py` — one registry, three independent stages.
Lifecycle: discovery/registration → compatibility (API semver, platform,
arch, RAM/VRAM) → load → warm-up (READY only after real audio) → request →
cancel → health → unload/failure. A state machine rejects illegal
transitions. Selecting is a setting; activating is a fact; the two are
separate fields. One stage's failure never changes another stage's record
(regression-tested).

### 2.4 Hardware profiles

`auraloom_stream/profiles.py` — Auto, Light, Balanced, Quality, Custom.
Every requirement is a `SourcedValue` with `MEASURED` / `DERIVED` /
`ESTIMATED` / `UNVERIFIED` and a note; unknown VRAM resolves to Light with an
explicit UNVERIFIED note instead of an invented requirement. On an RTX 5080
(16 GB) **Balanced (Prefix)** and **Quality (Full)** are both available;
weaker machines resolve to Light with smaller ASR and CPU MT. Sources:
Stage 5 Zonos peak ~6.3 GB VRAM, 2026-12-11 real-model reserved 3244–3260 MB,
Stage 3.1 T7 numbers.

### 2.5 Hot-swap

`auraloom_stream/switching.py` — select → compatibility → resource decision
(both fit / unload required / insufficient / unknown) → prepare → load →
warm-up → readiness → wait for the operation boundary → activate → unload the
old provider when unused. If VRAM cannot hold both, a controlled
unload→load is used and the pause is visible. On failure the previous working
provider is restored if possible, the user's selection is kept, and the
reason is reported. Load/warm-up times are recorded; zero pause is never
promised.

### 2.6 GUI

Existing `ttsEngine` (selected) vs `ttsActiveEngine` (last reported) is kept;
added `ttsReadyEngine` (active only when READY), `ttsMode`, `ttsModes`,
`setTtsMode()`, and a mode combo that appears only when the backend really
implements more than `full`. The component card updates both MT.Marian and the
Streaming Engine. TTS changes never touch ASR/MT.

### 2.7 Model Manager

Unchanged and single-catalog. The component update test proves the HF cache
marker and `settings.json` are byte-identical after updating
`engine.streaming`; the streaming manifest declares no model weights,
revisions or downloads.

---

## 3. API contracts and compatibility

| Module | Provides | Requires | Compatible with |
|---|---|---|---|
| `engine.streaming` | API `1.0.0` (`api_contract=1` legacy major) | `engine.runtime` API `>=1.0.0`; Auraloom host `>=2026.12.10`; engine `>=1.0.0`; Python `>=3.12` | Win32/x64, channel `experimental` |
| `engine.runtime` | API `1.0.0` | Python of the engine venv | Any platform of the install |
| `mt.marian` | API `1.0.0` | engine runtime | Independent record |
| TTS provider contract | `1.0.0` | stage `tts` | Modes `full`, `prefix` only if implemented |
| ASR / MT provider contracts | `1.0.0` | stage `asr` / `mt` | Languages declared per provider |

Compatibility is fail-closed: unknown contract versions are incompatible
(existing `CompatibilityValidator` semantics, unchanged).

### Exceptions where components must update together

1. `engine.streaming` ↔ `engine.runtime` when the runtime changes Python/numpy
   ABI or the engine API major version.
2. `mt.marian` ↔ `engine.runtime`: the MT artifact is `live_translate.py`
   inside the runtime tree; a runtime update replaces that file. Documented
   debt, not hidden.
3. TTS backend code ships inside the engine runtime today: the *provider
   contract* is independent, the *code artifact* is shared.

---

## 4. Install / update / rollback scheme

Levels are strictly separated:

* **A. Software components** → Component Lifecycle
  (`ComponentManager` + `UpdateOrchestrator` + `RuntimeUpdater` +
  `RollbackManager`).
* **B. Neural models** → Model Manager / HF cache (never in the installer).
* **C. Active configuration** (engine, provider, model, TTS mode, profile) →
  settings + registry selection; never a component update.

Per-component update: check → current/target shown → compatibility →
stage only that package → SHA-256 integrity → health checks → activate →
post-activation integration check → rollback on failure. The working version
is kept until the new one passes; the journal keeps history.

---

## 5. The 12 scenarios

Run: `python experiments\stage6_integration_2026-12-12\scenarios.py`
→ **12/12 passed**. Report: `B:\Auraloom-Stage6-Work\scenarios\scenarios-latest.json`.

| # | Scenario | Level | Result |
|---|---|---|---|
| 1 | Streaming Engine update only | component | PASS (other components unchanged) |
| 2 | TTS update without GUI/ASR/MT | providers | PASS |
| 3 | ASR update without TTS/MT | providers | PASS |
| 4 | Component update preserves models/settings | model-cache | PASS |
| 5 | TTS Full→Prefix→Full without restart | providers + GPU smoke | PASS |
| 6 | TTS provider switch preserves profile/routing | providers | PASS |
| 7 | Incompatible module version blocked | component | PASS (REFUSED) |
| 8 | Corrupted package not activated | component | PASS (REFUSED) |
| 9 | Error after install → automatic rollback | component | PASS |
| 10 | Switch during active session waits for boundary | providers | PASS |
| 11 | Rollback restores previous working version | component | PASS |
| 12 | Core update preserves data and modules | runtime | PASS |

Honest limitation of the whole table: these are integration-level runs
(real orchestrator, real runtime transaction, real registry, real files).
They are **not** GUI click-through on the installed application and no real
audio device was opened; the GPU Full/Prefix evidence is the separate run in
§2.2.

---

## 6. Tests actually run

| Check | Result |
|---|---|
| Full project suite (`python -X faulthandler -m unittest discover -s tests -q`) | **1577 OK, 1 skip**, 92.0 s, exit 0 (`B:\Auraloom-Stage6-Work\full-suite-2.log`) |
| Streaming suite (`tests\streaming`) | 226 OK |
| New tests | providers, profiles, switching, manifest, runtime text/consumer, host, component manifest |
| GPU Zonos modes | Full/Prefix/Full/Prefix, 0 errors (§2.2) |
| Real engine launch with IPC v3 (`AURALOOM_STREAMING_ENGINE=1`) | boot, ping, status with two sessions `out-1`/`in-1`, shutdown |
| `compileall` | changed files exit 0 |
| QML offscreen load | exit 0 |

No test was disabled or weakened.

---

## 7. Supported models and limits

* ASR: faster-whisper (large-v3-turbo default; smaller models in Light).
* MT: opus-mt chains (49 Apache-2.0 + 3 CC-BY-4.0).
* TTS: Zonos3-Mini (**Full** and **Prefix**), Qwen3-TTS 0.6B/1.7B,
  MOSS-TTS-Realtime; XTTS only per release policy (CPML, not commercial).
* One TTS model in memory (SR-10): the two sessions have independent
  queues but synthesis still serializes on one GPU.
* Prefix mode is Zonos-only and experimental; Full remains the verified
  fallback.
* Hardware profiles are sourced declarations; only this machine (RTX 5080)
  has measured values.

---

## 8. Remaining UNVERIFIED

1. **T7** on the integrated path and on the owner's headset; no 500 ms claim.
   Stage 3.1 T7 (Prefix 1448.6/1397.9/1479.2 ms vs Full 2321.1/3032.7/4848.6 ms)
   was not re-measured here.
2. **Human listening** of this integrated build; no new blind test was run by
   owner decision. The gate stays `INCONCLUSIVE`.
3. Mid-clause cancellation of a running Zonos generation (cooperative only).
4. Host-memory floor creep attributed to the ASR native allocator; no plateau
   proven within 60 minutes.
5. GUI click-through of all 12 scenarios on the installed app; real
   microphone/cable/game route.
6. A full ONEDIR application build: this stage delivers a component-level
   runnable test kit (see `README-ЗАПУСК.md`), not a new installer; the
   application build pipeline is unchanged.
7. WER on real human speech; absolute translation quality.

---

## 9. Reproduce

```bat
cd 01-ПРОЕКТ
python -m unittest discover -s tests\streaming -t tests -q
python experiments\stage6_integration_2026-12-12\scenarios.py
python tools\streaming_engine_integration.py --component-root "%LOCALAPPDATA%\Auraloom\components" --mode update
python tools\build_stage6_test_kit.py
set AURALOOM_STREAMING_ENGINE=1
```

---

## 10. Test kit

| Field | Value |
|---|---|
| Archive | `B:\Auraloom-Stage6-Work\delivery\Auraloom-Stage6-Streaming-Integration-20261212-110941.zip` |
| SHA-256 | `f08112d03d1d4e57b7b79fc1dc14306dfc542a14f46553de9949bdcf9b7e2d06` |
| Launch | `python check_stage6_kit.py` (Python 3.12+ with numpy) |
| Apply to Auraloom | `python tools\streaming_engine_integration.py --component-root "%LOCALAPPDATA%\Auraloom\components" --mode update` |
| Enable | `set AURALOOM_STREAMING_ENGINE=1` (optional `AURALOOM_TTS_STREAM_MODE=prefix`) |
