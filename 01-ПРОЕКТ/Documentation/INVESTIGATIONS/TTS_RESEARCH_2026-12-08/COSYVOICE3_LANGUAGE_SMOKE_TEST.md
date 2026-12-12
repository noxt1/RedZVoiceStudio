# CosyVoice 3 Language Smoke Test

- Date: 2026-12-08
- Repository: `C:\Users\cyril\Downloads\123\redz_mx_soundboard`, branch `perf/latency-diagnosis-2026-12-07`, HEAD `8e63854f3bb6680e7de18c170a5de032fdb9eb90` (verified).
- Model: Fun-CosyVoice3-0.5B-2512, HF revision `29e01c4e8d000f4bcd70751be16fa94bf3d85a18`, local `models\Fun-CosyVoice3-0.5B`.
- Environment: `env\cosyvoice3-venv`, Python 3.10.22, torch 2.7.0+cu128, RTX 5080, fp32 (`fp16=False`), 24 kHz output.
- Reference voice: `audio\ref\ref10.wav` (10 s, Russian speaker) with its transcript as the prompt text, zero-shot mode, `stream=True`.
- Set: 30 phrases - 10 RU, 10 ES, 5 name/number, 5 conversational (`scripts\smoke_phrases.json`).
- Artifacts: all 30 WAVs in `audio\smoke\cosyvoice3\`, timings in `results\smoke_cosyvoice3.json`, evaluation in `results\smoke_cosyvoice3_asr.json` (+ `smoke_cosyvoice3_asr_table.txt`).

## 1. How the output was judged

No human listening was performed by the agent. Pronunciation/intelligibility was judged with an **ASR round-trip**: each WAV is transcribed by faster-whisper `Systran/faster-whisper-medium` (language auto-detected, beam 5), then compared with the input text by case/punctuation-insensitive CER and WER.

What this measures: whether the words are intelligible and in the right language. What it does **not** measure: naturalness, emotion, accent pleasantness - no MOS is claimed.

## 2. Aggregate results

| Language | n | CER median | CER mean | WER median | WER mean | Language mismatches | Empty outputs | Loops |
|---|---|---|---|---|---|---|---|---|
| RU | 20 | 0.000 | 0.066 | 0.000 | 0.114 | 1 | 0 | 0 |
| ES | 10 | 0.873 | 0.660 | 1.000 | 0.799 | 9 | 0 | 0 |

| Bucket | n | CER median | WER median | Language mismatches |
|---|---|---|---|---|
| plain (RU+ES) | 20 | 0.079 | 0.208 | 9 |
| name/number | 5 | 0.171 | 0.250 | 1 |
| conversational | 5 | 0.000 | 0.000 | 0 |

## 3. Per-phrase findings

Representative rows from the ASR round-trip (full table in `smoke_cosyvoice3_asr_table.txt`):

| id | expected | ASR heard | finding |
|---|---|---|---|
| ru_01 | Привет, как дела? | Привет, как дела? | exact |
| ru_04 | Где находится ближайшая аптека? | где находится ближайшая аптека. | exact words |
| ru_06 | Мой друг живёт в большом городе. | Мои друзья живут в большом городе. | number/case error (singular -> plural) |
| ru_08 | Мы встретимся завтра в семь вечера. | Мы встретимся завтра в 7 вечера. | number; text-match penalty is an ASR digit artefact |
| ru_09 | Он говорит по-русски очень быстро. | Он говорит по-русски очень быстро. | exact |
| ru_10 | Дети играют во дворе. | Дети играют во дворе. | exact |
| es_01 | Hola, ¿cómo estás? | Hola, cómo estás? | understood, but classified RU 0.43 |
| es_02 | Necesito comprar un billete de tren. | НЕСИСИТО КОМПРАР УН БИЕТЕ ДЕ ТРЕН | Spanish words rendered with Russian phonetics/accent |
| es_04 | ¿Dónde está la farmacia más cercana? | ДОНДЕ, ДОНДЕ ИСТА ЛА ФАРМАСИЯ МА СЕРКАНА? | Russian-accented, words duplicated/mangled |
| es_05 | No entiendo, repita por favor. | I don't understand. Please repeat. | language switches to English (translation-like) |
| es_06 | Mi amigo vive en una ciudad grande. | Meu amigo vive em uma cidade grande. | detected as Portuguese |
| es_07 | ¿Cuánto cuesta esta camisa? | ¿Cuánta cuesta esta camisa? | the one clearly Spanish output |
| es_08 | Nos vemos mañana a las siete de la tarde. | Назовем османьяна ала сета де ла тарда. | Russian-accented |
| es_09 | Él habla español muy rápido. | Я был Испанемом и Рапидом | unintelligible |
| es_10 | Los niños juegan en el patio. | Лос-Ниньас, Хуэган и Нэл-Паттью | Russian-accented |
| num_01 | Артур Морган и Джон Марстон. | Артур Морган и Джон Марстон | names correct; detected Bulgarian 0.50 |
| num_02 | Мне нужны двадцать патронов. | Мне нужны 20 патронов. | number spoken, ASR wrote digits |
| num_04 | Это стоит триста пятьдесят долларов. | Это стоит 350 долларов. | number spoken, ASR wrote digits |
| num_05 | Шериф Датч Ван дер Линде. | Шериф Дачван Дерлинде | name mangled (Van der Linde -> Дерлинде) |
| conv_01..05 | - | exact match on all five | 0 CER |

## 4. Reading

- **Russian: usable in this configuration.** 20/20 phrases produced audio, median CER 0. RU word errors were a singular/plural agreement and a name, not garbage.
- **English/Spanish accents and the language ID problem:** the reference prompt is a Russian speaker. Whisper classified 9/10 Spanish outputs as RU/PT/EN. The output keeps Spanish words but with Russian phonetics, which is what a listener would hear as a strong Russian accent.
- **Names/numbers:** numbers are spoken, but `Van der Linde` was merged into one word. The CosyVoice frontend has only Chinese and English normalization branches, so Russian digits are verbalised with the English `inflect` engine (source audit, `COSYVOICE3_STREAMING_AUDIT.md` §4) - a concrete defect for RU text with digits.

## 5. Timings observed (not the official benchmark)

Across the 30 phrases: first-audible chunk median 3 700 ms (range 3 218-21 035 ms; the 21 s outlier is the first phrase after load), total median 3 748 ms, RTF median 1.38 (mean 1.77, max 12.75 on the first phrase). VRAM peak 3 530 MB allocated / 3 798 MB reserved. These numbers were taken while other setup jobs were running on the machine; the controlled numbers are in `COSYVOICE3_BENCHMARK_RESULTS.md`.

## 6. Can it be fixed?

- The frontend is **zh/en only** at the audited commit: RU/ES text falls into the English branch (English number verbalisation, English punctuation splitting) - source-verified.
- Options, in increasing cost: (a) a reference voice in the target language (the accent is carried by the prompt; not tested here), (b) external G2P/phonemisation for RU/ES fed as phoneme tokens, (c) frontend patches. Only (a) is a configuration change; (b) and (c) are code changes and were not done.
- Because Spanish was judged through a Russian-accented prompt, the finding is "ES is not usable with this RU prompt", not "CosyVoice cannot speak Spanish". A Spanish-prompt retest is the honest next step - **not run** in this pass.

## 7. Limitations

- ASR round-trip, not a listening test; no MOS.
- Whisper writes numbers as digits; those rows overstate CER.
- One reference voice, one seed per phrase, one repetition; variance not characterised here.
