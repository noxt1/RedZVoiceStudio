# SPRINT 18: Licensing Evidence & Release Profile Consistency Audit

**Дата:** 2026-12-05
**Ветка:** sprint-18-licensing-profile-consistency-2026-12-05
**Базовый commit:** 5d223d00a7fc60e1760ad980244bbf0a9c5bbd0e
**Статус:** Аудит и документационная синхронизация (профиль, код, Gate не изменялись)

---

## 1. Исходное состояние Git и Gate

### 1.1 Git

- **Ветка:** sprint-17-tts-licensing-evidence-audit-2026-12-05
- **HEAD:** 5d223d00a7fc60e1760ad980244bbf0a9c5bbd0e
- **Рабочее дерево:** чистое (кроме неотслеживаемых DEEP_AUDIT_2026-12-04/, STORAGE_CLEANUP_2026-12-05/)

### 1.2 Gate (исходный)

Запуск: `python tools/ci_release_gate.py --commercial --bundle build/beta/payload --unsafe-test-profile`

```
[PASS] apache-default: Apache-2.0 — дефолт релиза
[PASS] xtts-gate: XTTS заблокирован без cpml_acceptance.json
[PASS] commercial-profile: 13 components, profile=commercial
[FAIL] commercial-bundle: 21 issue(s)
GATE: FAIL (3/4)
```

**Итоговое число замечаний: 21** (подтверждено фактическим запуском Gate).

Примечание: без `--unsafe-test-profile` Gate не может загрузить профиль из-за несовпадения SHA-256 (см. раздел 4.1).

---

## 2. Таблица восьми TTS-компонентов (четыре уровня статусов)

| # | Компонент | Код | Веса | Tokenizer | Audit (Sprint 17) | Профиль | Gate | Итог |
|---|-----------|-----|------|-----------|-------------------|---------|------|------|
| 1 | ZONOS3-Mini | Apache-2.0 | Apache-2.0 | Apache-2.0 | VERIFIED_WITH_OBLIGATIONS | CONDITIONAL | FAIL (conditions not verified) | CONDITIONAL, conditions not verified |
| 2 | ZONOS3-Mini-HF | Apache-2.0 | Apache-2.0 | Apache-2.0 | VERIFIED_WITH_OBLIGATIONS | CONDITIONAL | FAIL (conditions not verified) | CONDITIONAL, conditions not verified |
| 3 | Qwen3-TTS 0.6B | Apache-2.0 | Apache-2.0 | Apache-2.0 | VERIFIED | APPROVED | FAIL (no evidence record) | APPROVED, no evidence |
| 4 | Qwen3-TTS 1.7B | Apache-2.0 | Apache-2.0 | Apache-2.0 | VERIFIED | APPROVED | FAIL (no evidence record) | APPROVED, no evidence |
| 5 | Qwen3-TTS tokenizer | Apache-2.0 | Apache-2.0 | Apache-2.0 | VERIFIED | APPROVED | FAIL (no evidence record) | APPROVED, no evidence |
| 6 | MOSS-TTS-Realtime | Apache-2.0 | Apache-2.0 | Apache-2.0 | VERIFIED/CONDITIONAL | CONDITIONAL | FAIL (conditions not verified) | CONDITIONAL, conditions not verified |
| 7 | MOSS audio tokenizer | Apache-2.0 | Apache-2.0 | Apache-2.0 | VERIFIED | CONDITIONAL | FAIL (conditions not verified) | CONDITIONAL, conditions not verified |
| 8 | Silero VAD v6 | MIT | CC BY-NC 4.0? | N/A | UNVERIFIED | CONDITIONAL (MIT) | FAIL (conditions not verified) | UNVERIFIED, conflict not resolved |
| + | XTTS-v2 | MPL-2.0 | CPML | CPML | BLOCKED | BLOCKED | N/A (bundle excluded) | BLOCKED |

**Ключевые расхождения:**
- Профиль говорит APPROVED для Qwen3-TTS, но conditions записаны как строки (не dict с evidence). Gate: "condition #1 has no evidence record".
- Профиль говорит CONDITIONAL для MOSS-Audio-Tokenizer, но Sprint 17 аудит says VERIFIED. Расхождение статусов.
- Профиль говорит weights_license: MIT для Silero VAD, но README badge говорит CC BY-NC 4.0. Конфликт не разрешён.

---

## 3. Таблица семи unknown binary artifacts

| # | Файл | Пакет | Лицензия пакета | Лицензия файла | SHA-256 | В профиле? | Gate |
|---|------|-------|------------------|----------------|---------|------------|------|
| 1 | `librosa/core/intervals.msgpack` | librosa | ISC | Не подтверждена | Не зафиксирован | Нет | FAIL (unknown binary artifact) |
| 2 | `qwen_tts/.../mel_filters.npz` | qwen_tts | Apache-2.0 | Не подтверждена | Не зафиксирован | Нет | FAIL (unknown binary artifact) |
| 3 | `scipy/stats/_sobol_direction_numbers.npz` | scipy | BSD-3 | Не подтверждена | Не зафиксирован | Нет | FAIL (unknown binary artifact) |
| 4 | `sentencepiece/package_data/*.bin` (x4) | sentencepiece | Apache-2.0 | Не подтверждена | Не зафиксирован | Нет | FAIL (unknown binary artifact) |

**Вывод:** Лицензии исходных Python-пакетов (ISC, Apache-2.0, BSD-3) не являются автоматическим доказательством лицензии data-файлов внутри них. Каждый файл требует отдельного evidence (LICENSE/NOTICE/официальное подтверждение + SHA-256).

---

## 4. Обнаруженные противоречия

### 4.1 Profile SHA mismatch (критическое)

- **Файл:** `01-ПРОЕКТ/tools/commercial_profile.py`, строка 43-44
- **Ожидаемый SHA:** `0ef9b91e2f29b00f06b2609c6a281d7c5c798f0f289fad25d7cbe51c3e2968b7`
- **Фактический SHA профиля:** `95710fe610ba46e8285a0ef1d85bfeefb254f6b0b2d5a094d0fdd82af424aac2`
- **Причина:** Sprint 16 удалил piper-removed из профиля, но не обновил PRODUCTION_PROFILE_SHA256 в commercial_profile.py.
- **Влияние:** Gate не может загрузить профиль без `--unsafe-test-profile`. Это блокирует коммерческую сборку.
- **Рекомендация:** Обновить PRODUCTION_PROFILE_SHA256 после осознанной правки профиля (отдельная техническая задача, не в этом спринте).

### 4.2 Qwen3-TTS: APPROVED без evidence

- **Файл:** `01-ПРОЕКТ/tools/commercial_release_profile.json`, компоненты qwen3-tts-0.6b, qwen3-tts-1.7b, qwen3-tts-tokenizer-12hz
- **Проблема:** `status: APPROVED`, `conditions_verified: true`, но conditions записаны как строки `["attribution"]` (не dict с evidence/verified_at/result). Gate: "condition #1 has no evidence record".
- **Противоречие:** Sprint 17 аудит says VERIFIED, но Gate says no evidence.

### 4.3 ZONOS3: code_license = MIT, но weights Apache-2.0

- **Файл:** `01-ПРОЕКТ/tools/commercial_release_profile.json`, компоненты zonos3-mini, zonos3-mini-hf
- **Проблема:** `code_license: "MIT"`, `weights_license: "Apache-2.0"`. Sprint 17 аудит says код MIT, веса Apache-2.0. Это корректно, но conditions записаны как строки.
- **Дополнительно:** ZONOS3-Mini-HF имеет `third_party_executable_code: true` (remote code). Sprint 17 аудит подтверждает remote code (AntSpeaker, Transformers, torchaudio).

### 4.4 MOSS-Audio-Tokenizer: CONDITIONAL в профиле, VERIFIED в аудите

- **Файл:** `01-ПРОЕКТ/tools/commercial_release_profile.json`, компонент moss-audio-tokenizer
- **Проблема:** Профиль says CONDITIONAL, Sprint 17 аудит says VERIFIED. Расхождение статусов.
- **Причина:** Профиль не обновлялся с Sprint 17. Аудит не меняет профиль.

### 4.5 Silero VAD: weights_license конфликт

- **Файл:** `01-ПРОЕКТ/tools/commercial_release_profile.json`, компонент silero-vad-v6
- **Проблема:** `weights_license: "MIT"`, `code_license: "MIT"`. Но README badge Silero VAD указывает CC BY-NC 4.0 для весов.
- **Sprint 17 аудит:** UNVERIFIED, потенциально BLOCKED.
- **Не изменялся:** по ограничениям ТЗ Sprint 17/18.

### 4.6 README: "8 TTS-движков: отсутствуют проверяемые evidence-записи"

- **Файл:** `01-ПРОЕКТ/Documentation/README.md`, строка ~126
- **Проблема:** Утверждение о "8 TTS-движков без evidence" корректно, но не разделено по компонентам. Sprint 17/18 аудит детализировал статусы.

### 4.7 NEXT_SPRINT_PLAN: MOSS-TTS статус не разделён

- **Файл:** `01-ПРОЕКТ/Documentation/AUDIT/ENGINEERING_READINESS_2026-12/NEXT_SPRINT_PLAN.md`
- **Проблема:** Sprint 17 статус says "MOSS-TTS-Realtime / MOSS audio tokenizer: VERIFIED (Apache-2.0) / CONDITIONAL" — неоднозначно. Sprint 18: разделены отдельно.

---

## 5. Перечень условий, подтверждённых первичными источниками

| Компонент | Условие | Источник | Дата проверки |
|-----------|---------|----------|---------------|
| Qwen3-TTS 0.6B | Apache-2.0 код+веса | HF model card + GitHub LICENSE | 2026-12-05 |
| Qwen3-TTS 1.7B | Apache-2.0 код+веса | HF model card + GitHub LICENSE | 2026-12-05 |
| Qwen3-TTS tokenizer | Apache-2.0 | HF model card | 2026-12-05 |
| ZONOS3-Mini | Apache-2.0 веса, MIT код | HF model card + GitHub LICENSE | 2026-12-05 |
| ZONOS3-Mini-HF | Apache-2.0 веса, MIT код | HF model card + GitHub LICENSE | 2026-12-05 |
| MOSS-TTS-Realtime | Apache-2.0 код+веса | GitHub LICENSE + HF model card | 2026-12-05 |
| MOSS audio tokenizer | Apache-2.0 код+веса | GitHub LICENSE + HF model card | 2026-12-05 |
| Silero VAD v6 (код) | MIT | GitHub LICENSE file | 2026-12-05 |
| XTTS-v2 | CPML (non-commercial) | HF mo
