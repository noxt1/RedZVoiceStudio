# HUMAN_LISTENING_REPORT - Stage 3.1 human listening gate

Owner's blind A/B listening results for the Zonos prefix-streaming prototype,
normalized from the actual session data on disk. The agent cannot hear; it did
not add any score or judgment of its own. Every number below is derived from
`blind_results.csv` / `decoded_results.csv` / `session.json` by
`check_human_gate.py` (see `human_gate_summary.json`).

| Field | Value |
|---|---|
| Package | `01-ПРОЕКТ/experiments/zonos_prefix_streaming/stage3_1_human_gate/` |
| Session | `BL-20261210-CE4847` (the only session found on disk) |
| Player | Auraloom Blind Listening Player **1.0.0** |
| Listening window | 2026-12-10 18:13:58 → last rating 18:27:47 (UTC+03:00) |
| Key revealed / session saved | 18:28:51 / 18:29:17 (UTC+03:00) |
| Listener | owner (single listener, one session) |
| Pack | `stage3-1-t7-297690d7772c`, manifest SHA-256 `297690d7772c9a97defa1cb2306a105edb9f525aa5ba8814dcd89f07ecc945ef` |
| Source location | `B:\Auraloom-BuildWork\tmp\stage3-1-t7\listening_results\` (read-only; copies here are byte-identical) |
| Pairs completed | **12 of 12** |
| Overall decisions | **12 of 12** |
| Criterion scores collected | **1 of 120** (5 criteria × 2 variants × 12 pairs) |
| Human Listening Gate | **INCONCLUSIVE** (see §10) |

## 1. Blind methodology

Each pair contains two WAVs of the same phrase, synthesized with the same model
snapshot (`Zyphra/ZONOS3-Mini-hf`), the same reference and the same seed: one is
the installed HF **full synthesis (Baseline)**, the other is the **prefix
stream (Prefix)**. Files were copied byte-for-byte into the pack under neutral
random ids; pair order and the X/Y position inside each pair were randomized
with a seeded generator and frozen in `session.json`. The key mapping
(pair → file → mode) lives outside the pack (`listening_key.csv`).

The player showed only A/B. The listener could rate each variant on five 1–5
criteria (skippable), choose an overall outcome (A / B / tie; "both
unacceptable" is a separate outcome the player supports), set confidence
(high / medium / low), and write a free-text comment. The key was revealed only
after all 12 pairs were completed and the owner explicitly confirmed it; the
session status is `revealed`.

## 2. Preferences

| Outcome | Pairs | Pair ids |
|---|---|---|
| Prefix | **2** | `BP-5E7E2F`, `BP-49F2D8` |
| Baseline | **0** | - |
| Tie | **10** | `BP-0C0730`, `BP-45AE77`, `BP-13927A`, `BP-CF967F`, `BP-8F6776`, `BP-4DC167`, `BP-BEE90F`, `BP-940F20`, `BP-E317AD`, `BP-27132E` |
| Both unacceptable | **0** | - |

Shares: Prefix 2/12 = **16.7 %** of all pairs, Baseline 0/12 = **0 %**, ties
10/12 = **83.3 %**. Of the **2 decided pairs** (non-tie) Prefix won **2/2 =
100 %**, Baseline 0/2 = 0 %. The two shares answer different questions; ties
are not wins and are never merged into either side.

## 3. Per-pair results (all 12, session order)

`A`/`B` are the blind slots; the mode is only shown here, after the reveal.

| # | Pair id | Pack pair | Phrase | A (file / mode) | B (file / mode) | Outcome | Preference | Confidence |
|---|---|---|---|---|---|---|---|---|
| 1 | `BP-0C0730` | 6 | `s3_ru_m3` | 4f304831 / Baseline | 48f33781 / Prefix | tie | Ничья | high |
| 2 | `BP-45AE77` | 3 | `s3_ru_m1` | 7bf221de / Baseline | 78799efe / Prefix | tie | Ничья | medium |
| 3 | `BP-5E7E2F` | 10 | `s3_ru_m5` | cd146c62 / Baseline | 5c9c461e / Prefix | **B** | **Prefix** | high |
| 4 | `BP-13927A` | 5 | `s3_ru_s1` | d5044876 / Baseline | 8dd08eae / Prefix | tie | Ничья | high |
| 5 | `BP-CF967F` | 7 | `s3_es_m3` | 1b29af12 / Baseline | 563ada39 / Prefix | tie | Ничья | *not set* |
| 6 | `BP-8F6776` | 9 | `s3_es_m5` | e5d1d2ff / **Prefix** | 79eb93ad / Baseline | tie | Ничья | medium |
| 7 | `BP-49F2D8` | 11 | `s3_ru_l1` | 8bfdf719 / **Prefix** | 7301fda5 / Baseline | **A** | **Prefix** | medium |
| 8 | `BP-4DC167` | 8 | `s3_es_l1` | 914d8b02 / **Prefix** | 63029ef0 / Baseline | tie | Ничья | high |
| 9 | `BP-BEE90F` | 2 | `s3_es_m2` | 3ec82d85 / Baseline | f4b59d82 / Prefix | tie | Ничья | medium |
| 10 | `BP-940F20` | 12 | `s3_ru_m7` | f1e2edb0 / **Prefix** | a22835b4 / Baseline | tie | Ничья | high |
| 11 | `BP-E317AD` | 1 | `s3_es_s1` | 8e469713 / **Prefix** | 80e40849 / Baseline | tie | Ничья | medium |
| 12 | `BP-27132E` | 4 | `s3_ru_m2` | afed5962 / Baseline | 25b0e463 / Prefix | tie | Ничья | medium |

Corpus: 7 Russian (`ru`) and 5 Spanish (`es`) phrases. The A slot held the
Prefix in 8 pairs and the Baseline in 4 (seeded randomization).

## 4. Per-criterion scores actually collected

Only **one** criterion cell was filled in the whole session: pair 1,
naturalness of A = **3** (A is the Baseline). Everything else was skipped by
the listener.

| Criterion | Prefix (n) | Baseline (n) | Distribution |
|---|---|---|---|
| Naturalness | no scores (0) | **mean 3.00, median 3** (1) | `{3: 1}` |
| Pronunciation | no scores (0) | no scores (0) | - |
| Intonation | no scores (0) | no scores (0) | - |
| Artifacts | no scores (0) | no scores (0) | - |
| Intelligibility | no scores (0) | no scores (0) | - |

A mean/median with n = 1 is mathematically defined but carries no information
about a population and is not a quality estimate. Skipped criteria are not
treated as good scores - they are simply absent.

## 5. Missing / incomplete data

- **119 of 120** criterion cells are empty (the player marks criteria as
  optional; the listener skipped them).
- **1 of 12** confidence values is not set (pair 5).
- 0 missing overall decisions, 0 duplicated pair ids, 0 invalid winners,
  0 invalid score values, 0 missing timestamps, 0 rows without comment.
- No pair was marked "both unacceptable".

This is incompleteness, not corruption: the blind CSV, decoded CSV and session
JSON agree cell by cell (checked in §8).

## 6. Owner remarks (verbatim; trailing whitespace only removed)

- Pair 1 (`BP-0C0730`, tie): «не стал, не стал заполнять все пункты, естественно произношения интонации, потому что они все на среднем уровне.»
- Pair 2 (`BP-45AE77`, tie): «Точно так же среднее значение и ещё ошибка в слове «мост». Неестественно выделяет букву м вначале моста»
- Pair 3 (`BP-5E7E2F`, **Prefix**): «здесь было все чётко, поэтому. ну, в варианте б вот прям интонации попадал прям четвёрочка. из 5»
- Pair 4 (`BP-13927A`, tie): «здесь тоже + - средне, но неплохо.»
- Pair 5 (`BP-CF967F`, tie): «все, все так же неплохо, но такое ощущение, как будто у него интонация пьяного человека.не сильно пьяного, но такого знаешь или сильно расслабленного.»
- Pair 6 (`BP-8F6776`, tie): «слушай, я не знаю, какое произношение именно там должно быть, но мне кажется часть. букв не чётко выговаривает и получаются слова, как потеряются, возможно, в разговорном испанском, это нормально и это понимают. я бы, допустим, ну мне было бы сложно различить. возможно, носителю языка это будет легко.»
- Pair 7 (`BP-49F2D8`, **Prefix**): «ну тоже средняя, но неплохо, то есть. если это будет быстро выводиться, то это все отлично.»
- Pair 8 (`BP-4DC167`, tie): «ну, одинаково хорошо. добавить нечего.»
- Pair 9 (`BP-BEE90F`, tie): «ну, опять как будто я сильно расслабленный человек либо выпивший.»
- Pair 10 (`BP-940F20`, tie): «ну, примерно оба неплохо звучат очень неплохо на четвёрочку. из 5»
- Pair 11 (`BP-E317AD`, tie): «ну смотри смотри ола теряется он как будто проглатывает его возможно это так и должно быть так что в принципе неплохо.»
- Pair 12 (`BP-27132E`, tie): «ну слушай, как бы дублирование голоса неплохое, а вот подача вопросительности не достаёт. тяжело понять, что это предложение вопросительного характера, успеет ли он до закрытия магазина?»

## 7. Repeated remarks / defect themes

The listener's remarks are free text and **never name A or B**, and 10 of 12
pairs are ties, so a remark cannot be assigned to Prefix or Baseline. A
deterministic keyword scan (documented in `check_human_gate.py`) finds:

| Theme | Pairs |
|---|---|
| relaxed / "intoxicated" intonation | 5, 9 |
| unclear pronunciation / swallowed letters | 2, 6, 11 |
| question intonation missing | 12 |
| voice duplication | 12 |

Reading: these are recurring *listener observations across pairs*, not proven
per-mode defects. In the two pairs the listener decided, the comments are
positive/neutral for the winning variant (pair 3 praises B's intonation; pair 7
says "средняя, но неплохо"). No critical defect (hallucination, repeated
phrase, skipped sentence part, wrong language, cut ending) was reported in any
pair. Absence of reported defects is not proof that none exist - the listener
is not a measuring instrument and skipped every criterion scale.

## 8. Integrity verification (performed before the verdict)

| Check | Result |
|---|---|
| Exactly 12 pairs, 12 unique pair ids, A and B present for every pair | PASS |
| Winner valid and timestamp present for all 12; confidence values valid | PASS |
| No duplicated pair ids / variant ids (24 unique variants) | PASS |
| Each variant maps to the correct source WAV (session slot+file ↔ `listening_pairs.csv`) | PASS (12/12) |
| Prefix/Baseline correctly identified (key ↔ decoded modes; one of each per pair) | PASS (12/12) |
| Winner → preference mapping (A/B/tie → Prefix/Baseline/Ничья) | PASS (12/12) |
| blind CSV ↔ decoded CSV ↔ session.json: scores, winner, confidence, comment, timestamp | PASS (all identical) |
| Session payload SHA-256 (`908a755b50c5...68ff`) recomputed with the player's canonical-JSON algorithm | PASS |
| `session.json.bak` vs `session.json` | identical except `updated_at` (18:28:51 vs 18:29:17) and the derived payload hash; all 12 score entries equal |
| Pack manifest SHA-256 = `297690d7...945ef` (also stored in the session) | PASS |
| Key SHA-256 = `11453a2d...56f` (Stage 3.1 manifest) | PASS |
| Pair list SHA-256 = `3acaa7e3...527` (= `listening_pack/pairs.csv`) | PASS |
| 24 WAV + `pairs.csv` + `LISTEN_README.txt`: 26/26 SHA-256 match the pack manifest; WAVs mono/16-bit/44.1 kHz, 1.53–9.27 s | PASS |
| Player's own generated report (12/12, 1/120, 2/0/10/0) vs recomputed data | PASS |

No hash mismatch and no ambiguous decoding was found, so the verdict is not
blocked. `listening_manifest.json` does **not** exist on disk; the pack manifest
is `listening_pack_sha256.txt` (included). The original results directory was
only read; the copies in this package are byte-identical (see
`integrity_manifest.sha256`).

## 9. Statistics and what they can support

- **Preference:** 2 Prefix, 0 Baseline, 10 ties. The exact sign test on the 2
  decided pairs gives a two-sided p = **0.5** (one-sided Prefix p = 0.25) under
  the stated assumptions (independent pairs, p = 0.5 under H0, ties excluded).
  This is **not significant**; with n = 2 it has no inferential power. It is
  reported only to show that no significance is being claimed.
- **Confidence:** 5 high, 6 medium, 0 low, 1 not set. High confidence in a tie
  still means "no preference", not "proven equal".
- **Criteria:** 1 score in total - no comparison between modes is possible.
- **Defects:** no per-mode attribution is possible (see §7).

Admissible now: on this pack, this listener expressed two preferences and both
were for Prefix, never for Baseline; 10 pairs produced no preference; no
critical defect was reported; the data are intact and complete as a session.

Premature: "Prefix sounds better", "Prefix is equal to Baseline", "Prefix is
production-ready", "Prefix has better intelligibility/naturalness/intonation",
"no artifacts exist", "the results generalize to other listeners, voices or
languages". With 2 decided pairs and one listener, the data support none of
these.

## 10. Verdict

| Question | Verdict |
|---|---|
| **Human Listening Gate** | **INCONCLUSIVE** - 12/12 pairs completed, but only 2 decided pairs, 0 Baseline wins, 10 ties and 1/120 criterion scores; no statistically supportable advantage |
| **Prefix proven perceptual advantage?** | **No - INSUFFICIENT EVIDENCE.** 2 wins in 2 decided pairs is not an advantage: the sign test is p = 0.5 (two-sided), and 10 ties leave the true preference unknown |
| **Recurring quality problems?** | Listener remarks recur (relaxed intonation, unclear pronunciation, missing question intonation), but **none is attributable to Prefix or Baseline** and none is a reported critical defect; no per-mode defect pattern is proven |
| **May the next Stage 3 step proceed?** | **Not as a human-gate PASS.** A step that depends on proven perceptual quality or production readiness may not proceed. Further research (more listeners, per-variant criterion ratings, larger sample) may proceed; the Stage 3.1 technical T7 conclusion is unaffected |
| **May production integration of Prefix be considered?** | **No.** 2-vs-0 with 10 ties is not grounds for integration; absence of a clear loss is not proof of readiness |

The pre-declared protocol rule "the streamed file must not lose clearly (wins
fewer than 40 % of decided pairs → fail signal)" did not trigger: Prefix won
2/2 decided pairs. But 2/12 overall explicit wins is far from a PASS, and the
protocol itself says the final verdict stays UNVERIFIED until the owner fills
the results - it is now filled, and the result is inconclusive rather than a
pass.

## Appendix - source inventory (SHA-256 of the copies in this package)

| File | SHA-256 |
|---|---|
| `blind_results.csv` | `73c9fd2dc47c660f65db6f092f27184f254f723254854b27b9357c5692cea593` |
| `decoded_results.csv` | `cf2584ede1c04b02f4b7644b16eaba4e0df48ea108716820ac3892ce43acd565` |
| `session.json` | `97e3d8173e28869f56138e8e3a02b80e0662014a4c1530166587125f7232fb84` |
| `session.json.bak` | `898bbcd5cd6c64819b15187119f7f1e8d5483f6a6e9c04b5c2bbf5a11062e976` |
| `listening_key.csv` | `11453a2df1f412c26237f18c7a7ed8afbc1e6033b82f0b666f2755bab3b9156f` |
| `listening_pairs.csv` | `3acaa7e399191dbd73e0226aeb30c3634e007ba5b77ba6a3add6fc981c48e527` |
| `listening_pack_sha256.txt` | `297690d7772c9a97defa1cb2306a105edb9f525aa5ba8814dcd89f07ecc945ef` |
| `player_HUMAN_LISTENING_REPORT.md` | `e1e65f06b4c2a5e1b4ab7310b8b03e85dce03c782eb1ac5801ce64614f548ea0` |

All other files in the package (docs, summary, scripts) are listed in
`integrity_manifest.sha256`. Reproduce with:

```bat
python check_human_gate.py --pack-dir B:\Auraloom-BuildWork\tmp\stage3-1-t7\listening_pack -v
python -m unittest discover -s . -p "test_*.py" -v
```
