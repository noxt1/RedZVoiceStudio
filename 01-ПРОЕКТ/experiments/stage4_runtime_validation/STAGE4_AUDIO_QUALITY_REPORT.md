# STAGE4_AUDIO_QUALITY_REPORT

Objectively measurable quality proxies for the three modes of the real
ZONOS3-Mini adapter, plus the blind listening pack. ASR/SNR/spectral numbers
are auxiliary only - they never replace listening.

- Branch: `integration/stage4-runtime-validation-2026-12-10`, base `bf4ac2f`
- Command: `python experiments/stage4_runtime_validation/stage4_quality.py`
- Raw: `B:\Auraloom-Stage4-Runtime-2026-12-10\raw\quality.json`,
  `prefix_parity.json`; WAVs: `...\audio\`; blind pack: `...\listening_pack\`
- Same phrase, seed and parameters in every mode; 12 phrases.

## 1. Are the modes producing the same audio?

The first naive comparison (sample-aligned) said correlation ~0, which would
have been a false quality alarm. Best-lag comparison shows why:

| Metric (12 phrases) | Value |
|---|---|
| Generated rows: prefix vs whole decode | **identical** (exact element-wise, 3/3 checked; 35/41 rows) |
| Best-lag correlation of waveforms | **P50 0,9994; min 0,99841** |
| Lag | **-200,0 ms in 12/12** |
| Length ratio prefix/whole | 0,88-0,98 |

The prefix stream simply does not include the 200 ms of leading silence that
the whole decode emits first (the same trim the product applies with
`_trim_lead_silence`). After alignment the waveforms are the same speech.
There is no measured quality degradation of prefix against baseline at the
waveform level.

## 2. Artifact proxies

| Mode | Suspicious seams | Dropout runs | Max level jump | Max trailing silence |
|---|---|---|---|---|
| prefix | 0 | 0 | 0,1523 | 0,89 s |
| streaming | 0 | 0 | 0,2321 | 0,89 s |
| baseline | 0 | 0 | 0 | 0,89 s |

Level jumps are chunk-boundary RMS changes (auxiliary; a listening test decides
whether they are audible). No dropouts, no suspicious seams in any mode.

## 3. ASR round-trip

**BLOCKED.** The faster-whisper weights are 0-byte placeholders in the local HF
cache and downloading is not allowed in this task. No WER is reported - a
number would be invented.

Also not run: pronunciation, question/exclamation intonation, repeats, cut
endings, voice stability, reference timbre - these need listening.

## 4. Blind listening pack

Prepared at `B:\Auraloom-Stage4-Runtime-2026-12-10\listening_pack`:

- 36 WAVs (12 phrases x 3 modes), neutral names `clip_XX.wav`, shuffled with a
  fixed seed;
- `key.csv` (file -> phrase_id -> mode) stored inside the pack folder but
  separate from the audio; `manifest_sha256.json` for integrity;
- `SCORES_TEMPLATE.csv` with separate 1-5 scales for **naturalness**,
  **intelligibility**, **intonation**, **artifacts**, plus listener and notes.

**Human Listening Gate: OPEN** - no scores exist yet. It has its own
PASS/FAIL/INCONCLUSIVE criteria and cannot be closed by this report. The
pack contains generated benchmark audio only; no user speech, no reference
voice audio (the reference is read in place, never copied).

## 5. No superiority claim

Prefix has a measured TTFA advantage (latency report). Quality preference is
not claimed: the waveforms are near-identical to baseline and human
preference remains `INCONCLUSIVE` from Stage 3.1, now pending this new pack.
