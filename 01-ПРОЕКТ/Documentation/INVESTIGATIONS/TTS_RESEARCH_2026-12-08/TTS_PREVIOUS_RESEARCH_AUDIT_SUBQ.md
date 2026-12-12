# TTS_PREVIOUS_RESEARCH_AUDIT_SUBQ

Independent, read-only audit of all TTS research found on this machine, with a
focus on measurement validity. Written 2026-12-08 by a subagent.

- Repository: `C:\Users\cyril\Downloads\123\redz_mx_soundboard`
- Branch: **`perf/latency-diagnosis-2026-12-07`**
- HEAD: **`8e63854f3bb6680e7de18c170a5de032fdb9eb90`**
- Working tree: 3 untracked entries only (`Documentation/AUDIT/DEEP_AUDIT_2026-12-04/`,
  `STORAGE_CLEANUP_2026-12-05/`, `DEEP_AUDIT_LATENCY_MT_LICENSES_2026-12-08.md`).
  Nothing in the repository was modified by this audit.
- `AGENTS.md` was read before any repository work.

**Why this file has a different name than requested.** The requested path
`B:\Auraloom-TTS-Research-2026-12-08\TTS_PREVIOUS_RESEARCH_AUDIT.md` already
exists (19,118 bytes, 09:54) and is one of the existing research deliverables
(`README.md` calls it "Этап 1"). The task also said not to modify existing
reports, so this audit is written next to it as `..._SUBQ.md` instead of
overwriting it.

---

## 0. Executive summary

1. **Five generations of TTS research were found**, not one: the 11.11.2026
   XTTS live-translation study (repo archive), the 24.11.2026
   XTTS-v2 / Qwen3-TTS 0.6B / 1.7B benchmark (repo `Documentation/INVESTIGATIONS`),
   the 07.12.2026 latency sprint (B: temp folder + RC5.13 audit), the
   08.12.2026 multi-model benchmark (this folder), and documentation-only work
   (TTS_MODEL_SHORTLIST, legal preflight, TTS_ENGINES.md).
2. **Only the 08.12.2026 benchmark has surviving raw data (JSON) and audio
   (WAV).** The 24.11 raw data (`out/bench_*.json`, `out/qa_audio/`) is gone;
   the 07.12 sprint kept JSON but no audio; the 11.11 report has no raw data.
3. The existing `TTS_PREVIOUS_RESEARCH_AUDIT.md` **missed the 24.11.2026
   benchmark entirely** and therefore wrongly says that Qwen 1.7B "never ran"
   and that no Qwen benchmark existed. Qwen 1.7B *was* benchmarked on 24.11
   (RTF ≈ 2.2, VRAM 4.2 GB, first sound = full synthesis).
4. The 08.12 latency protocol is mostly sound and better than earlier ones
   (first *non-silent* buffer instead of first `yield`, frozen phrases, 5 reps,
   same 10 s reference, cold/warm fields, explicit VRAM source). It still has
   specific defects: RAM provenance, unlogged GPU contention, sequential
   non-paired model runs, RTF across models with different speaking rates,
   quality scored on the last stochastic rep, and a handful of report/data
   contradictions (section 6).
5. **No listening evaluation exists anywhere**, including the 08.12 set. WER,
   CER and ECAPA are automatic proxies and must not be presented as a
   subjective voice-quality evaluation. The 08.12 reports do say this.

---

## 1. Where everything lives (verified by reading the files)

| Artifact | Path | Date | What survives |
|---|---|---|---|
| XTTS live-translation study | `...\02-АРХИВ\research\ОТЧЁТ-ЖИВОЙ-ПЕРЕВОД.md` + `bench_xtts_stream.py` and 30 sibling scripts | 11.11.2026 | Markdown report + scripts; **no raw JSON, no audio** |
| XTTS / Qwen 0.6B / 1.7B benchmark | `01-ПРОЕКТ\Documentation\INVESTIGATIONS\TTS_BENCHMARK_2026-11-24.md` | 24.11.2026 | Markdown only; `out/bench_*.json`, logs and `out/qa_audio/` are **gone** (gitignored) |
| Latency sprint raw data | `B:\Auraloom-BuildWork\tmp\auraloom-tts-sprint-2026-12-07\` | 07.12.2026 | `zonos_curve.json`, `qwen_probe.json`, `pipeline_overlap.json`, MOSS logs/tensors, scripts |
| Zonos MoE paired A/B | script `B:\Auraloom-BuildWork\tmp\zonos_paired.py`; output recovered from the OpenCode shell store | 07.12.2026 | Console output only: 5-word 6641→4436 ms (−33.2 %), 7-word 5711→3809 ms (−33.3 %), 2-word 3898→2744 ms (−29.6 %) |
| Zonos stability run | `B:\Auraloom-BuildWork\tmp\stability_after.txt` (UTF-16) | 07.12.2026 | 10 phrases: first chunk min 3541 / median 3882 / max 4209 ms, RSS 2909→2974 MB, VRAM 3246 MB |
| RC5.13 latency audit | `01-ПРОЕКТ\Documentation\AUDIT\LATENCY_DIAGNOSIS_RC513_2026-12-07.md` | 07.12.2026 | Summary of the sprint above |
| MT audit (newer than RC513) | `01-ПРОЕКТ\Documentation\AUDIT\DEEP_AUDIT_LATENCY_MT_LICENSES_2026-12-08.md` | 08.12.2026 | Refutes RC513 MT numbers (see C13) |
| 08.12 benchmark | `B:\Auraloom-TTS-Research-2026-12-08\` | 08.12.2026 | 6 results JSON sets, 5 quality JSONs, 5 mem JSONs, 78 synthesis WAVs + refs, logs, scripts, 5 reports |
| Shortlist (docs only) | `B:\Auraloom-BuildWork\TTS_MODEL_SHORTLIST_2026-12-07.md` | 07.12.2026 | Vendor/documentation claims, explicitly not measurements |
| Legal preflight | `B:\Auraloom-Legal-Preflight-2026-12-07\01_ZONOS_QWEN_AUDIT.md`, `04_XTTS_MOSS_EXCLUSION_AUDIT.md` | 07.12.2026 | Licence evidence; no benchmarks |
| Canonical engine doc | `01-ПРОЕКТ\Documentation\TTS_ENGINES.md` | 28.11.2026 | Old single-run numbers with no provenance (see C14) |
| Legacy studio audio | `%LOCALAPPDATA%\Auraloom\workspace\out\wav|ogg|mp3\mx_*.wav` | 13-15.11.2026 | Product output, not research; model/config not recorded |

Searches performed: recursive name and content search for TTS/XTTS on `B:\`,
`C:\Users\cyril\Downloads`, `Documents`, `Desktop`, the Obsidian vault
(0 TTS notes), `%LOCALAPPDATA%\Auraloom`, the repository, and the OpenCode
shell-output store. No TTS research was found in the vault.

---

## 2. Timeline of comparative tests (restored history)

### 2.1 11.11.2026 - XTTS-v2 live translation (earliest XTTS study)

Conditions: RTX 5080, 31 GB RAM, owner's 24 s reference, Spanish output.
Measured (as reported): XTTS `inference_stream` first sound **340-420 ms**,
streaming RTF 0.40-0.55; faster-whisper ASR 130-150 ms; opus-mt 33-70 ms
(median 78); end-to-end first sound ~520-800 ms; XTTS load 8.5 s; conditioning
latents 1.37 s first / 0.03 s cached.

Validity notes: single-session, no repetition count, no GPU-load record, no
raw data, no audio. "First sound" is the first generator buffer, not the
device output. The recommendation of CosyVoice3 in that report relied on the
vendor "150 ms" claim, which the 08.12.2026 measurements do not reproduce.

### 2.2 24.11.2026 - XTTS-v2 vs Qwen3-TTS 0.6B vs 1.7B

Conditions: RTX 5080, driver 621.24, torch 2.11+cu128, 48.94 s reference
(`workspace/reference.wav`, the same file that still exists today), 3 Spanish
texts (8 / 26 / 67 words), warm process, warmup + 3 reps, `temperature=0.7,
top_p=0.9`, no flash-attn. Raw data gone.

| Model | RTF | First sound | VRAM reserved / allocated | Cold load |
|---|---:|---:|---:|---:|
| XTTS-v2 | 0.42-0.47 | 186-191 ms | 2246 / 1832 MB | 20.6 s (9.3-9.9 warm cache) |
| Qwen 0.6B | 2.18-2.20 | = full synthesis | 2510 / 2113 MB | 10.2 s |
| Qwen 1.7B | 2.20-2.22 | = full synthesis | 4444 / 4047 MB | 12.0 s |

This report is the strongest historical cross-check for the 08.12 VRAM
numbers: the 08.12 torch allocated peaks are 2113.8 MB (0.6B) and 4047.9 MB
(1.7B) - essentially identical to the 24.11 values. That is good evidence the
08.12 runs loaded the models they claim.

Validity notes: `nvidia-smi` memory showed other GPU processes (9744 / 5088 /
7034 MB in the three cases), and GPU utilisation was measured at the whole-GPU
level (Qwen 16.7 % avg / 57 % max; XTTS 29.6 % / 91 %). Only Spanish texts;
the 48.94 s reference was used in a different mode than the 08.12 10 s clip.

### 2.3 07.12.2026 - latency sprint (Zonos, Qwen probe, MOSS, MT overlap)

Conditions: **GPU shared with RedM and Wallpaper Engine, 96-97 % load,
8.8-9.7 GB VRAM used by other processes** (stated in RC513 §16; this is the one
past session that recorded its contention). Reference: full `reference.wav`
(30 s in Zonos prompt). No audio saved.

Recovered results:
- Zonos first-clause curve (2 reps per length): 2 words 3278 ms, 4 words
  3708, 6 words 4482, 8 words 5306, 14-word full text first chunk 4170/4972,
  whole phrase 9150/9538 ms. RTF of the full text ≈ 1.34.
- Zonos MoE fast path, paired alternating A/B in one process (5 rounds each):
  −33.2 %, −33.3 %, −29.6 % (see section 1).
- Qwen 0.6B probe: first sound = full synthesis, **25,680 / 30,568 ms**
  (median 28,124) on 4.08-4.96 s audio, VRAM 2114 MB, load 17.9 s, 30 s
  reference.
- MOSS staged: first frame 3395 ms (30 s ref) / 3313 ms (3 s ref), 331-430 ms
  per 80 ms frame, RTF 4.1-5.4; full stack blocked by VRAM (OOM in the 26.11
  log, access violation on 07.12).
- MT overlap: the deterministic gain is the MT tail, **538 ms**; the prototype
  "first audible 5111 vs baseline 7185 ms" is **not** a controlled A/B - the
  baseline is arithmetic (MT full median + TTS first-chunk median from other
  runs) and the TTS arm itself differed by ~1.5 s from the isolated TTS runs.
  RC513 §16.4 says this explicitly.

### 2.4 08.12.2026 - Zonos vs Qwen 0.6B/1.7B vs CosyVoice 3 vs Chatterbox V3

Conditions: one 10 s reference (`audio/ref/ref10.wav`, 24 kHz mono,
peak-normalised) for all models, 18 frozen phrases (9 ru + 9 es; 3 short,
3 medium, 3 long per language), 1 discarded run per phrase only for the two
engine-venv models, then 5 reps (Qwen 1.7B: 6 phrases × 2 reps), sequential
over ~2 h on one RTX 5080 while Wallpaper Engine was claimed to be running.
Torch VRAM is in-process; RAM numbers come from separate probes (section 4.5).

| Model | TTFA short ru | TTFA med ru | TTFA long ru | Full long ru | RTF median | VRAM reserved | RAM (probe) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Zonos3-Mini | 1219 | 1771 | 1651 | 4641 | 0.576 | 3064 MB | 3092 MB |
| Qwen 0.6B | 4851 | 8629 | 18171 | 18171 | 2.641 | 2650 MB | 2594 MB |
| Qwen 1.7B | 6009 | 8596 | 19448 | 19448 | 2.54 | 4426 MB | 4527 MB |
| CosyVoice 3 | 3386 | 4302 | 6205 | 7331 | 1.228 | 4066 MB | 7171 MB |
| Chatterbox V3 | 2950 | 3531 | 7058 | 7058 | 1.10 | 4194 MB | 5174 MB |

(The medians are bucket medians computed by `scripts/make_csv.py`; the
per-phrase values are in `results/*.json`.)

### 2.5 Documentation-only work

`TTS_MODEL_SHORTLIST_2026-12-07.md` compares 16 models from primary licence
sources and vendor docs - no local runs. `TTS_ENGINES.md` documents the
shipping engines. Legal preflight audits licences only. These are useful for
candidate selection, not for performance evidence.

---

## 3. Test-condition matrix

| Dimension | 11.11 XTTS | 24.11 XTTS/Qwen | 07.12 sprint | 08.12 benchmark |
|---|---|---|---|---|
| Phrases | Mexican-Spanish studio phrases | 3 es texts, frozen | 1 es text (+1 ru for pipeline) | 18 frozen ru/es phrases |
| Reference | owner 24 s | owner 48.94 s | owner 48.94 s (30 s in Zonos) | owner 10 s excerpt |
| Reps | n/r | 3 after warmup | 2 (curve), 2 (probe) | 5 (2 for 1.7B) |
| GPU contention | not recorded | other processes in VRAM; util measured | 96-97 % (game) | claimed Wallpaper Engine 30-40 %, **not logged** |
| Cold/warm | warm only | warm process | warm, one process | load/warmup fields; per-phrase discard only for Zonos/Qwen |
| Raw data | none | none | JSON | JSON + WAV |
| Listening | no | no | no | no |

**Conclusion:** no two of these generations are directly comparable in
absolute terms - different phrases, references, repetition counts and GPU
states. Only within-session comparisons are defensible.

---

## 4. Measurement validity, metric by metric

### 4.1 TTFA (time to first audible)

08.12 definition (`scripts/bench_common.py`): time from iterator start to the
first buffer whose peak ≥ 0.01, i.e. the first **non-silent** buffer. This is
an honest improvement over the earlier "first `yield`" metric (which counted
silence) used on 24.11 and 07.12.

Strengths: one implementation for all models; for Qwen and Chatterbox it is
correctly reported as equal to full synthesis (their `generate` has no
incremental API - verified again here: every run has `first_audible ==
total`); for CosyVoice and Zonos it really is earlier than the full phrase on
long texts.

Limits:
- It is measured inside Python, not at the audio device. It excludes playback
  buffering, resampling to the device and queueing. It is "first synthesized
  audible buffer", not "first sound the user hears".
- The 0.01 peak threshold can count a click as audible; not an issue with the
  observed peaks (0.28-0.99) but not a robust voice-activity detector.
- If a model produced only silence, the code silently falls back to
  `total`, which would look like a valid TTFA. Not triggered here.
- For Zonos, TTFA is the first **clause** (the app splits text); the report's
  explanation that long phrases can have shorter first clauses than medium
  ones is a plausible hypothesis, but clause lengths were not recorded, so it
  is not measured.

### 4.2 Full generation time

`total_ms` is taken when the iterator is exhausted, so it is a real full
synthesis time for all five configurations, including all clauses for Zonos
and the whole stream for CosyVoice. Good.

### 4.3 RTF

Definition: `total_ms / (audio_seconds * 1000)` - synthesis time over produced
audio time; >1 means slower than real time. This is the conventional direction
and is applied consistently.

Caveats:
- It is a ratio of medians (median total / median audio), not the median of
  per-run ratios. Minor, but mixing runs can bias it.
- The models do not speak at the same rate. For the same 23-word ru text,
  Zonos produced 12.7 s of audio vs 6.8-8.5 s for the others. A model that
  inserts pauses or speaks slowly gets a *better* RTF for the same text.
  RTF is therefore not a like-for-like speed comparison across models; total
  time per phrase is the fairer cross-model number (Zonos still wins it).
- Some Zonos short phrases have per-phrase RTF > 1 (es_s1 1.03, ru_s2 0.872),
  so "RTF < 1 only for Zonos" is true only for the median, not every phrase.
- The report's Zonos range "0.52-0.85" excludes the short-phrase values
  0.85-1.03; the actual per-phrase range is 0.509-1.03.

### 4.4 Cold vs warm

- `load_ms_cold` (fresh process) and `warmup_ms` (first synthesis) are stored per
  model. Good in principle.
- "Cold" means cold model/process, not cold disk cache: identical loads differ
  by 2x across processes (Qwen 1.7B 29.4 s in the benchmark vs 20.3 s in the
  probe; Chatterbox 14.3 s vs 20.5 s vs 791 s).
- Only Zonos and Qwen discard one synthesis per phrase before measuring.
  CosyVoice and Chatterbox do not (`bench_cosyvoice.py`,
  `bench_chatterbox.py`). Measured effect: the first rep is not slower on
  average (CosyVoice −2.9 %, Chatterbox −0.7 %, Zonos −2.2 %, Qwen −0.3 %), so
  the inconsistency does not visibly bias these results - but the report's
  claim of an identical protocol is inaccurate.
- Qwen 1.7B's warmup was 4.8 s while its cold load was 29.4 s; the report text
  swaps these sources (C6).

### 4.5 RAM and VRAM

VRAM: `torch.cuda.max_memory_allocated/reserved` in the benchmark process -
credible, and independently corroborated by the 24.11 allocated values
(2113 vs 2113.8 MB; 4047 vs 4047.9 MB for 1.7B).

RAM: **not credible as presented.** All benchmark JSONs except Qwen 1.7B
contain `"ram_peak_mb": 0.0` - the in-run measurement failed. The RAM values
in the report and CSV come from separate `mem_*.json` probes, and those files
are not consistent with the logs that supposedly produced them:

| mem JSON (used by report/CSV) | Corresponding log |
|---|---|
| `mem_chatterbox.json`: load 791,372 ms, reserved 3806 MB, RAM 5174.5 MB | `mem_cb.log` printed load 20,473 ms, reserved 3818 MB, **RAM 0.0** |
| `mem_cosyvoice.json`: load 15,140 ms, RAM 7171.4 MB | `mem_cv.log` printed load 16,993 ms, **RAM 0.0** |
| `mem_qwen3-tts-0.6b.json`: load 24,444 ms, RAM 2593.7 MB | `mem_qwen06.log` **failed** (OSError: weights missing in `models/hf` snapshot) |
| `mem_zonos3-mini.json`: RAM 3092.2 MB | no log |
| `mem_qwen3-tts-1.7b.json`: RAM 4526.6 MB | no log |

The JSON files have later timestamps than their logs, so a later unlogged run
probably overwrote them - but that cannot be proven from the surviving
artifacts. The Chatterbox probe's 791 s "load" is not a plausible clean model
load and should disqualify that probe as a memory baseline. Only the Zonos RAM
value is independently corroborated: `stability_after.txt` (07.12) measured
RSS 2909→2974 MB for the same model. **Treat the other RAM numbers as
UNVERIFIED.** Also note `ram_peak_mb` is the peak working set of the probe
process (including CUDA context, Python, torch), not the model's own memory.

### 4.6 GPU contention and statistical design

- The 08.12 report asserts Wallpaper Engine took ~2.1 GB and 30-40 % GPU for
  all runs. No `nvidia-smi` log exists in the artifacts, so this cannot be
  verified. It matters because the 07.12 session explicitly recorded 96-97 %
  contention, and the 08.12 absolute numbers are ~2-3x better - consistent with
  lighter contention, but also with the shorter reference.
- Models were measured **sequentially, not interleaved or randomised**, over
  two hours. If contention drifted, cross-model differences are confounded.
  The report's "same for all models, therefore comparable" is an assumption.
- Within each phrase there are 5 reps (2 for 1.7B), no confidence intervals.
  Observed spread is large (e.g. Chatterbox ru_s1 2102-3262 ms; CosyVoice
  es_m1 4570-6231 ms). Cross-model differences below ~15-20 % should not be
  treated as real.
- No paired A/B across models exists in the 08.12 set (unlike the 07.12 MoE
  probe, which *was* paired and alternated - that is a better design).

### 4.7 WER / CER

Implementation (`scripts/quality.py`): faster-whisper large-v3-turbo, CUDA
fp16, language forced per phrase; normalisation lowercases, strips accents
(via NFD), punctuation and digits are kept; WER = word edit distance / ref
words; CER = character edit distance on joined strings. This is a reasonable
implementation and is applied identically to all models.

Limits:
- One ASR model; its errors are indistinguishable from TTS errors (e.g.
  Chatterbox "как дело?" may be either).
- The metric has a ceiling: WER median is 0.000 for all five models, so it
  cannot rank them. Only a few rows are non-zero.
- Quality is computed on the **saved WAV = last repetition**, not on the
  median run. For Qwen ru_s1 the last rep was 2.64 s vs a 1.84 s median; for
  CosyVoice ru_l1 7.24 s vs 6.36 s median. One stochastic sample per phrase.
- Reference audio and output are normalised differently per model (different
  sample lengths, no fixed gain), which can affect ASR.

### 4.8 ECAPA speaker similarity

Cosine similarity of SpeechBrain ECAPA-VoxCeleb embeddings between the 10 s
reference and each output. Useful as a timbre/clone proxy, with limits:
- It is **not** naturalness, prosody, emotion or metallic-artifact detection;
  it says nothing about seams between clauses or chunks.
- It is **duration-sensitive**: across phrases within a model, corr(audio
  duration, ECAPA) is 0.67 (Zonos), 0.48 (Qwen 0.6B), 0.74 (Qwen 1.7B),
  0.77 (CosyVoice), 0.56 (Chatterbox). Models that generate longer audio tend
  to score higher, so cross-model ECAPA comparisons are biased by speaking
  rate and by whichever phrase lengths each model produced.
- Minimum values are low and are hidden by the medians in the reports:
  Zonos 0.421, Qwen 0.6B 0.421, Qwen 1.7B 0.524, CosyVoice 0.484,
  Chatterbox 0.411 (all on some phrase).

**No subjective listening was done anywhere.** The 08.12 reports state this;
it must remain the headline quality status (`UNVERIFIED`).

### 4.9 Qwen 0.6B vs 1.7B identity

No mix-up was found. Evidence: distinct engine names in JSON and logs
(`qwen3-tts-0.6b` / `-1.7b`), distinct VRAM (2650 vs 4426 MB reserved; 2114 vs
4048 MB allocated), distinct WAV hashes and durations, distinct quality rows
(e.g. ru_s1 ECAPA 0.4641 vs 0.5238). The near-identical RTF (2.5-2.7) is a real
finding, not a naming error - the 24.11 independent benchmark found the same
(RTF ≈ 2.2 for both). The report's 1.7B "cold load 20.3 s" is a source mix-up
(C6), not a model mix-up.

---

## 5. What each dataset can and cannot support

| Claim | Supported? | Evidence |
|---|---|---|
| Qwen3-TTS has no incremental API in `qwen-tts 0.1.1` | **Yes** | 07.12 probe: tuple return with `stream=True`; 08.12 every run first==total |
| Zonos first audio = first clause, not frame streaming | **Yes** | Code + chunks + TTFA<total only on multi-clause texts |
| Zonos is fastest first-audio among the five on 08.12 | **Yes, within-session** | 1.22 s vs 2.95-4.85 s bucket medians |
| Zonos has RTF < 1 | **Median yes** | 0.576 median; some shorts > 1 |
| CosyVoice has genuine streaming output | **Yes** | TTFA < total on several long phrases |
| Chatterbox has no streaming API | **Yes** | Source + all runs first==total |
| CosyVoice has best voice-clone timbre | **Provisional** | ECAPA median 0.734, but duration-biased and no listening |
| Chatterbox has best Russian timbre | **Provisional** | ECAPA ru median 0.770, min 0.411, no listening |
| RAM footprints | **Unverified** | Probe JSONs contradict logs; only Zonos corroborated |
| Absolute latencies generalise to a free GPU | **No** | GPU contention not logged; sequential design |
| Qwen is unusable live | **Yes for this configuration** | RTF 2.5-2.7 and no streaming |
| CosyVoice 150 ms first chunk | **No** | Measured 3.1-6.7 s TTFA |

---

## 6. Contradictions found

### 6.1 Existing `TTS_PREVIOUS_RESEARCH_AUDIT.md` vs the actual record

- **C1.** It says Qwen 1.7B "не запускался ни разу" and that Qwen research was
  "только зонд". False: `TTS_BENCHMARK_2026-11-24.md` §4.3/§8 benchmarked
  Qwen 1.7B (3 reps, VRAM 4.2 GB, RTF 2.2).
- **C2.** It says RAM "не измерялась ни в одном прошлом отчёте". False as
  stated: the 24.11 report measured RSS after load/unload, and the 07.12
  `stability_after.txt` records RSS 2909→2974 MB. (It is true that no earlier
  report measured a *peak during synthesis*.)
- **C3.** It explains the Qwen 25.7 s → 4.85 s difference (×5) by GPU
  contention alone. The two runs also differ in reference length (30 s vs
  10 s) and text, so the attribution is not proven. The 24.11 run (48.94 s
  reference, lighter load) gave RTF 2.2, i.e. between the two.
- **C4.** It explains the Zonos ×2.8 difference by GPU contention alone.
  Same-session data show that a 30 s vs 10 s reference alone costs ×1.24-1.60
  (median ≈ ×1.4): `results/zonos3-mini.json` vs `zonos3-mini_ref10.json`.
  So roughly half of that ×2.8 is reference length, not load.
- **C5.** It does not mention the 24.11 benchmark or the 11.11 XTTS study at
  all, so its history is incomplete.

### 6.2 `TTS_BENCHMARK_REPORT.md` / `TTS_RECOMMENDATION.md` vs the data files

- **C6.** §7 says Qwen 1.7B "Cold load 20,3 с (primer: 29,4 с в отдельном
  запуске)". `results/qwen3-tts-1.7b.json` has `load_ms_cold = 29406` and the
  CSV prints 29406; 20.3 s is `mem_qwen3-tts-1.7b.json`'s load. The two
  sources are inverted in the text.
- **C7.** §3.4 says Chatterbox "RAM peak 5 174 МБ на прогоне (5 260 МБ в
  отдельной пробе)". The benchmark run's `ram_peak_mb` is 0.0; 5174.5 is from
  `mem_chatterbox.json`. The 5260 MB value has no traceable source in the
  artifacts.
- **C8.** §4 lists "единственные ненулевые" WER errors for CosyVoice as
  es_m2 and es_l2. `quality_cosyvoice3.json` has **four** non-zero rows:
  es_l2 0.20, es_l3 0.037, es_m2 0.286, es_m3 0.125.
- **C9.** §1 claims "1 отбрасываемый прогон на фразу + 5 замеров" for all
  models. Only `bench_engine.py` does the discard; `bench_cosyvoice.py` and
  `bench_chatterbox.py` do a single global warmup and keep all reps.
- **C10.** `TTS_MODEL_COMPARISON.csv` says Zonos "Потоковая выдача = нет",
  while the report §3.1 explains Zonos clause streaming and
  `results/zonos3-mini_ref10.json` has `stats.streaming = true`. The CSV
  checks a payload key that `bench_engine.py` never writes.
- **C11.** The report's Zonos RTF range 0.52-0.85 and "RTF < 1 only Zonos"
  ignore per-phrase values up to 1.03 (es_s1).
- **C12.** `TTS_RECOMMENDATION.md` §2.4 asserts Zonos has "нет швов внутри
  клаузы". This is an auditory property and no listening was done; it is
  unsupported (Zonos splits text into clauses by design).
- **C13.** `TTS_RECOMMENDATION.md` §2.7 repeats the MT gains "MT на CUDA
  (−0.6…−0.7 с)" and CPU fp32 being faster. The newer
  `DEEP_AUDIT_LATENCY_MT_LICENSES_2026-12-08.md` (F1/F2) reports the opposite
  from paired tests: fp16 faster than fp32 (62 vs 130 ms; 280 vs 555 ms) and
  CUDA 276 vs CPU 282 ms on a long phrase. The RC513 numbers were taken under
  different conditions and are now refuted.
- **C14.** `TTS_RECOMMENDATION.md` §3 says to listen to "18 фраз × 4 модели".
  There are 78 synthesis WAVs (18×4 + 6 for Qwen 1.7B), and Qwen 1.7B covers
  only 6 phrases.
- **C15.** §7 justifies the shortened 1.7B protocol by "~1,5 часа" for the full
  one. The measured pace (~11 s per synthesis) implies roughly 20-30 minutes
  for 18 phrases × 6 syntheses. The shortening is defensible; the estimate is
  inflated.

### 6.3 Cross-report contradictions (history)

- **C16.** XTTS first-sound: 340-420 ms (11.11), 186-191 ms (24.11 backend),
  153 ms (24.11 IPC client). Three different definitions/conditions, quoted
  separately without reconciliation.
- **C17.** `TTS_ENGINES.md` has a third set of numbers: XTTS first sound
  1.15 s; Qwen 0.6B warmup 6.1 s / synthesis 2.35 s / first sound 4.3 s;
  Qwen 1.7B first sound 6.1 s; "RTF 1.8-3.0". The 24.11 report measured
  Qwen 0.6B synthesis 7.39 s (short), warmup 3.70 s; 08.12 measured TTFA
  4.85 s (short ru). No source or date is attached to the TTS_ENGINES table.
- **C18.** The old Zonos "~3 s floor" (docs) vs 1.2 s now: explained by the
  reference length and GPU contention, neither controlled across documents.
- **C19.** Qwen 0.6B absolute time appears as 25.7 s (07.12 probe), 7.4-56.8 s
  (24.11), 4.85-23.8 s (08.12). All can be true under their conditions, but
  they are often quoted as one "Qwen is slow" fact.

---

## 7. Duplicated / identical result sets

- **WAV duplicates:** of 83 WAVs, 81 SHA-256 hashes are unique. The only
  duplicated group is the three `audio/ref/tts_ref/*_reference.wav` files
  (SHA-256 `DD79BA152C2497A1…`), which are byte-identical - expected, because
  all three engines were given the same 10 s reference. No two synthesis
  outputs are identical, so there is no evidence of copied audio between
  models.
- **JSON duplicates:** the two Zonos result sets (`zonos3-mini.json` with the
  30 s reference and `zonos3-mini_ref10.json` with 10 s) have identical
  structure but different numbers - distinct runs, not a copy.
- **Repeated evidence presented as multiple facts:** the 07.12 Zonos
  numbers (≈3.3 s for a 2-word clause, RTF ≈1.3) appear in RC513, the
  previous research audit, the shortlist and the recommendation - it is one
  dataset cited four times, not four replications. The same is true of the
  24.11 Qwen numbers in `TTS_ENGINES.md` and the 24.11 report.
- **Near-identical values:** Qwen 1.7B `ram_peak_mb` is 4527.2 in the
  benchmark and 4526.6 in the probe. They come from different processes
  (different load times and VRAM), so this is probably a real coincidence
  driven by model weights - but it is another reason the RAM column needs
  provenance before being trusted.

---

## 8. Audio available for listening

All files below are 24 kHz mono 16-bit PCM and were saved by the 08.12.2026
benchmark. **Each WAV is the LAST repetition of its phrase, not the median
run.** For Qwen 1.7B it is the last of 2 reps; for the others the last of 5.
All were conditioned on `audio/ref/ref10.wav` (10 s, owner's voice). No
listening was performed for this audit - this is only an inventory.

Reference audio:
- `audio\ref\ref10.wav` - 10.00 s - the shared reference for all 08.12 runs.
- `audio\ref\reference.wav` - 48.94 s @ 44.1 kHz - full owner recording;
  byte-identical to `%LOCALAPPDATA%\Auraloom\workspace\reference.wav`.
- `audio\ref\tts_ref\{qwen3-tts-0.6b,qwen3-tts-1.7b,zonos3-mini}_reference.wav`
  - 9.98 s each, byte-identical to each other - the per-engine derived
  reference actually passed to Zonos/Qwen.

Synthesis WAVs (duration in seconds):

| Model / config | Files |
|---|---|
| Zonos3-Mini, ref10, 5 reps | `zonos3-mini\` ru_s1 1.51 · ru_s2 1.46 · ru_s3 1.60 · ru_m1 3.05 · ru_m2 2.19 · ru_m3 3.18 · ru_l1 9.39 · ru_l2 5.53 · ru_l3 11.78 · es_s1 0.87 · es_s2 1.02 · es_s3 2.35 · es_m1 4.20 · es_m2 3.13 · es_m3 2.98 · es_l1 10.92 · es_l2 5.26 · es_l3 17.73 |
| Qwen3-TTS 0.6B, 5 reps | `qwen3-tts-0.6b\` ru_s1 2.64 · ru_s2 2.16 · ru_s3 1.76 · ru_m1 3.68 · ru_m2 3.12 · ru_m3 2.80 · ru_l1 7.04 · ru_l2 6.16 · ru_l3 8.48 · es_s1 1.52 · es_s2 2.00 · es_s3 2.48 · es_m1 3.76 · es_m2 2.96 · es_m3 3.44 · es_l1 8.32 · es_l2 5.44 · es_l3 9.12 |
| Qwen3-TTS 1.7B, 2 reps | `qwen3-tts-1.7b\` ru_s1 2.48 · ru_m1 3.36 · ru_l1 7.36 · es_s1 1.52 · es_m1 3.12 · es_l1 8.16 (only 6 phrases) |
| CosyVoice 3 (0.5B-2512), 5 reps | `cosyvoice3\` ru_s1 1.36 · ru_s2 2.08 · ru_s3 2.20 · ru_m1 3.00 · ru_m2 2.92 · ru_m3 4.44 · ru_l1 7.24 · ru_l2 6.48 · ru_l3 7.60 · es_s1 1.40 · es_s2 2.44 · es_s3 2.96 · es_m1 4.24 · es_m2 3.12 · es_m3 3.44 · es_l1 11.32 · es_l2 6.56 · es_l3 9.48 |
| Chatterbox Multilingual V3, 5 reps | `chatterbox\` ru_s1 1.72 · ru_s2 3.16 · ru_s3 1.60 · ru_m1 3.32 · ru_m2 3.00 · ru_m3 3.92 · ru_l1 7.04 · ru_l2 5.36 · ru_l3 8.40 · es_s1 1.28 · es_s2 2.16 · es_s3 2.84 · es_m1 2.80 · es_m2 3.12 · es_m3 5.24 · es_l1 7.64 · es_l2 4.64 · es_l3 8.88 |

Not available for listening:
- The 30 s-reference Zonos run - its WAVs were overwritten by the ref10 run.
- 24.11 Qwen/XTTS audio (`out/qa_audio/`) - deleted with the gitignored `out/`.
- 07.12 sprint audio - none was saved.
- Legacy `workspace\out\wav\mx_*.wav` (34 phrases × 4 variants, 13-15.11) -
  exists, but the model/config is not recorded, so it cannot be attributed.

---

## 9. Recommended re-measurement (evidence-driven, shortest path)

1. Re-log GPU state (`nvidia-smi` every second) during every run and
   interleave models round-robin per phrase instead of running each model in
   one block; report medians with min-max and a paired comparison.
2. Fix the RAM probe (or drop the RAM column): the current `peak_ram_mb`
   returns 0 in-process, and the surviving probe JSONs cannot be reconciled
   with their logs.
3. Score quality on the median run (or all runs), not the last one; report
   ECAPA per phrase together with audio duration, and treat it as timbre only.
4. Keep one reference clip across sessions and state it in every comparison;
   re-run the 30 s reference for Zonos if old numbers are quoted.
5. Listening by a human is still the only way to evaluate prosody, seams and
   metallic artifacts; the WAV inventory in section 8 is the material.

---

## 10. Limits of this audit

- Read-only: I inspected files, JSON and logs; I did not re-run any model and
  did not listen to audio.
- Probes from the parent session were inspected only where needed for
  provenance (shell-output store, logs); no unrelated session data was used.
- Numbers from reports whose raw data is gone (11.11, 24.11) are quoted as
  reported, not independently reproduced.
- GPU contention during the 08.12 runs cannot be established from the
  surviving artifacts either way.
