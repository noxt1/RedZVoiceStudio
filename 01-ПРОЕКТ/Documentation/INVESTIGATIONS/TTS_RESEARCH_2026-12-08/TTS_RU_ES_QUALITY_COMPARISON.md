# TTS RU/ES Quality Comparison

- Date: 2026-12-08
- Repository: `C:\Users\cyril\Downloads\123\redz_mx_soundboard`, branch `perf/latency-diagnosis-2026-12-07`, HEAD `8e63854f3bb6680e7de18c170a5de032fdb9eb90` (verified).
- Engines: Zonos upstream reference (`77a3baf`) vs CosyVoice 3 (`Fun-CosyVoice3-0.5B-2512`, revision `29e01c4`).
- Set: the same 30 phrases for both (10 RU, 10 ES, 5 name/number, 5 conversational), same reference voice (`audio\ref\ref10.wav`, 10 s Russian speaker).
- WAVs kept: `audio\smoke\cosyvoice3\` (30), `audio\smoke\zonos3-upstream\` (30) - 84 s and ~74 s of audio.
- Evaluation: ASR round-trip with faster-whisper `Systran/faster-whisper-medium` (language auto-detected), CER/WER against the input text; per-phrase tables in `results\smoke_*_asr_table.txt`.

## 1. Aggregate

| Engine | Language | n | CER median | CER mean | WER median | WER mean | Language mismatches | Empty | Loops |
|---|---|---|---|---|---|---|---|---|---|
| Zonos upstream | RU | 20 | 0.000 | 0.062 | 0.000 | 0.088 | 1 | 0 | 0 |
| Zonos upstream | ES | 10 | **0.000** | **0.030** | **0.000** | **0.054** | **1** | 0 | 0 |
| CosyVoice 3 | RU | 20 | 0.000 | 0.066 | 0.000 | 0.114 | 1 | 0 | 0 |
| CosyVoice 3 | ES | 10 | 0.873 | 0.660 | 1.000 | 0.799 | 9 | 0 | 0 |

## 2. Per-phrase evidence

- **RU is comparable.** Both engines reproduce 10/10 plain Russian phrases with CER ~0. Differences are minor: CosyVoice turned `Мой друг живёт` into `Мои друзья живут` (agreement error); Zonos dropped the `ё` accent (`живет`) - the same row, smaller error. Both mangle `Van der Linde` (`Дачван Дерлинде` vs `Дач-Ван Дюрлинди`).
- **ES separates the engines.** Zonos produced Spanish that Whisper identified as Spanish on 9/10 phrases (`Hola, ¿cómo estás?`, `Necesito comprar un billete de tren.`, `¿Dónde está la farmacia más cercana?`, ...) with median CER 0. CosyVoice produced Spanish words with Russian phonetics: Whisper heard `НЕСИСИТО КОМПРАР УН БИЕТЕ ДЕ ТРЕН`, `ДОНДЕ, ДОНДЕ ИСТА ЛА ФАРМАСИЯ МА СЕРКАНА?` and classified 9/10 as non-Spanish (RU/PT/EN).
- **Numbers** are spoken by both; the CER penalty is an ASR artefact (Whisper writes `20`, `350`). Both read the numbers correctly in context.
- **Names** are the shared weak spot (CER 0.17 median for the name/number bucket in both).

## 3. Blind comparison pack

`python scripts\make_blind_pack.py B:\Auraloom-TTS-Research-2026-12-08\quality_pack ...` produced `quality_pack\blinded\B000.wav` ... `B059.wav` plus `quality_pack\key.csv` (blind id -> engine/phrase, fixed seed).

The agent cannot listen; **no MOS or preference is claimed**. A human can score the 60 blinded files and decode them with `key.csv` afterwards.

## 4. Honest limits

- ASR round-trip measures intelligibility, not naturalness, emotion or accent pleasantness.
- One seed per phrase, one reference voice; no variance study.
- Whisper-medium itself makes mistakes (digits, `amigo/amico`); rows were read, not just aggregated.
- CosyVoice ES was tested with a Russian prompt; a Spanish prompt could change the result (not tested).
- Zonos here is the upstream fp32 reference; the installed HF port may sound different.
