# SPRINT 19: Production Profile Integrity & Evidence Remediation

**Дата:** 2026-12-05
**Ветка:** sprint-19-production-profile-evidence-remediation-2026-12-05
**Базовый commit:** 05bce97d0b97ba165380bedb6c8fc48d5b826266
**Статус:** Технический отчёт. Gate PASS не объявляется. Merge в main не выполнялся.

## 0. Обязательное начало — baseline

### Git
- Ветка: `sprint-18-licensing-profile-consistency-2026-12-05`
- HEAD: `05bce97d0b97ba165380bedb6c8fc48d5b826266` (совпадает с базовым)
- Рабочее дерево: чисто, кроме неотслеживаемых `DEEP_AUDIT_2026-12-04/` и `STORAGE_CLEANUP_2026-12-05/` (не трогались).

### Baseline (до изменений)
- `verify_production_profile()`: **FAIL** — `production profile changed: 95710fe610ba46e8285a0ef1d85bfeefb254f6b0b2d5a094d0fdd82af424aac2 != 0ef9b91e2f29b00f06b2609c6a281d7c5c798f0f289fad25d7cbe51c3e2968b7`
- `validate_profile()`: **PASS** (0 ошибок).
- Штатный Gate (`--commercial --bundle build/beta/payload`): **FAIL (2/4)** — `commercial-profile` FAIL (SHA mismatch), `commercial-bundle` FAIL (SHA mismatch).
- Диагностический Gate (`--unsafe-test-profile`): **FAIL (3/4)** — `commercial-profile` PASS, `commercial-bundle` FAIL (21 замечание).

## 1. Этап 1 — Production Profile Integrity

### 1.1 Причина SHA mismatch
- Производственный профиль: `01-ПРОЕКТ/tools/commercial_release_profile.json`.
- Gate читает только этот путь (см. `DEFAULT_PROFILE` / `PRODUCTION_PROFILE` в `commercial_profile.py`, `_profile_path` в `ci_release_gate.py`). Внешний профиль доступен только с `--unsafe-test-profile`.
- `PRODUCTION_PROFILE_SHA256` в `commercial_profile.py` содержал `0ef9b91e…` (закреплён в Sprint 16 и ранее).
- Sprint 16 удалил запись `piper-removed` из профиля, но не обновил закреплённый SHA. Фактический SHA стал `95710fe6…`.
- Обходных путей загрузки нет: `verify_production_profile()` сравнивает абсолютный путь и SHA; `--profile` без `--unsafe-test-profile` возвращает код 2.
- Сборочный и CI-путь используют один и тот же `verify_production_profile()` / `load_profile()`.

### 1.2 Исправление механизма целостности
- Закреплённый SHA обновлён на SHA осознанно проверенного production profile **после** evidence remediation (см. §2).
- Fail-closed сохранён: `verify_production_profile()` по-прежнему сравнивает путь и SHA; автоматическое принятие нового SHA не добавлено; проверка подписи/целостности не ослаблена.
- Новый SHA: `a009dc03589501a0226b2bd87eec798d5c0735d0bf65cf1710176ab495eafaf1`.
- Старый SHA: `0ef9b91e2f29b00f06b2609c6a281d7c5c798f0f289fad25d7cbe51c3e2968b7`.

## 2. Этап 2 — Evidence Remediation

### 2.1 Qwen3-TTS
Компоненты: `qwen3-tts-0.6b`, `qwen3-tts-1.7b`, `qwen3-tts-tokenizer-12hz`.

- Было: `status: APPROVED`, `conditions_verified: true`, `conditions: ["attribution"]` (строки). Gate сообщал: `condition #1 has no evidence record`.
- Реальное локальное evidence: `01-ПРОЕКТ/Documentation/LEGAL/THIRD_PARTY_NOTICES.md` содержит строку attribution: «Qwen3-TTS … Apache-2.0, Copyright Alibaba Cloud». Дополнительно: `Documentation/LEGAL/MODEL_LICENSES.md` (таблица Qwen3-TTS, Apache-2.0, VERIFIED) и `SPRINT_17_TTS_LICENSE_EVIDENCE_AUDIT.md`.
- Выполнено: condition оформлен как структурированная запись с полями `id`, `evidence`, `verified_at`, `result`, `component`. `evidence` указывает на реальный локальный документ `../Documentation/LEGAL/THIRD_PARTY_NOTICES.md` (относительно `tools/`). `result: pass`, `verified_at: 2026-12-05`. `conditions_verified: true` сохранён, но теперь опирается на проверяемые записи.
- Sprint 17 аудит **не** считается автоматическим доказательством выполнения всех условий профиля; evidence подтверждает только attribution-условие, которое реально зафиксировано в THIRD_PARTY_NOTICES.md.
- Статус остаётся APPROVED.

### 2.2 MOSS Audio Tokenizer
- Было: `status: CONDITIONAL`, `conditions: ["pin_revision", "review_remote_code", "attribution"]`, `conditions_verified: false`.
- Проверка (Sprint 17): точная ревизия `3cd226ba2947` подтверждена HF API; remote code отсутствует (по аудиту Sprint 17: «Remote code: Нет»); runtime package не требуется (нет remote code); лицензия Apache-2.0 (код + веса).
- Статус: лицензия подтверждена, но условия не оформлены структурированными evidence-записями, и `review_remote_code` остаётся неподтверждённым как формальное условие (remote code отсутствует, но формальный review не задокументирован). Поэтому статус **не** повышен до APPROVED.
- Итог: остаётся CONDITIONAL, `conditions_verified: false`. Условия не смешаны с MOSS-TTS-Realtime.
- MOSS-TTS-Realtime отдельно проверен: остаётся CONDITIONAL (remote code + runtime package). Без изменений.

### 2.3 Silero VAD v6
Критическое расхождение: код MIT, веса — README badge указывает CC BY-NC 4.0, фактическая лицензия ONNX-файла не установлена.

- Точный ONNX-файл: `faster_whisper/assets/silero_vad_v6.onnx`. SHA-256: `4cbf549b8326f60f80f2536d9eefeb450a9abe83365a098031c89719f1be17d2` (сохранён).
- Лицензия кода: MIT (подтверждено, `code_license: MIT` сохранено).
- Лицензия весов: не подтверждена. Заявление `weights_license: MIT` убрано.
- Установлено: `weights_license: UNVERIFIED`, `commercial_use: unverified`, `redistribution: unverified`, `status: UNVERIFIED`.
- README badge (CC BY-NC 4.0) не считается окончательным доказательством лицензии именно используемого файла.
- Компонент остаётся блокирующим (UNVERIFIED входит в BLOCKING_STATUSES).
- Компонент не объявляется коммерчески разрешённым.

### 2.4 Ограничения scope
Не выполнялось: 7 unknown binary artifacts, XTTS-v2/CPML, 18 legacy WAV, 132 MP3, tts_ref, замена TTS-движка, зависимости, перепаковка, сборка Setup.exe, аудиопайплайн.

## 3. Этап 3 — Синхронизация, тестирование, отчёт

### 3.1 Обновлённый профиль и SHA
- `commercial_release_profile.json`: Qwen3 conditions → structured; Silero VAD → UNVERIFIED.
- `commercial_profile.py`: `PRODUCTION_PROFILE_SHA256` = `a009dc03589501a0226b2bd87eec798d5c0735d0bf65cf1710176ab495eafaf1`.

### 3.2 Тесты
Обязательные проверки:
1. `verify_production_profile()` — **PASS**.
2. `validate_profile()` — **PASS** (0 ошибок).
3. Тест неверного SHA — FAIL (существующий `test_5_modified_production_profile_blocks`).
4. Тест внешнего профиля — FAIL (`test_3_profile_flag_cannot_replace_production`, `test_4_missing_production_profile_blocks`).
5. Тест корректного production profile — PASS (`test_production_profile_structure_is_valid`).
6. Тесты структурированных evidence-записей — PASS (`test_10_conditional_with_verification`).
7. Тест отсутствующего/пустого evidence-файла — PASS (`test_16b_conditional_with_missing_evidence_file_blocks`).
8. Тест недопустимого результата condition — PASS (новый `test_conditional_with_invalid_result_blocks`).
9. Существующий набор тестов commercial profile / release gate — **70 тестов PASS**.
10. `compileall` для изменённых Python-модулей — PASS.
11. `git diff --check` — PASS.

Изменён тест `test_profile_links_silero_with_hash_and_conditional_status` → `test_profile_links_silero_with_hash_and_unverified_status` (статус теперь UNVERIFIED, weights_license UNVERIFIED, code_license MIT).

### 3.3 Release Gate

**Основной — штатный production:**
```
python tools/ci_release_gate.py --commercial --bundle build/beta/payload
```
- Exit code: 1
- Результат: GATE: FAIL (3/4)
- Замечания: 18 (в `commercial-bundle`)
- Этап остановки: `commercial-bundle` (после успешного `commercial-profile`).
- Вывод:
  - `[PASS] apache-default`
  - `[PASS] xtts-gate`
  - `[PASS] commercial-profile: 13 components, sha256=a009dc035895`
  - `[FAIL] commercial-bundle: 18 issue(s): zonos3-mini-hf, zonos3-mini, moss-tts-realtime, moss-audio-tokenizer (CONDITIONAL without verified evidence); xtts-v2 (BLOCKED); +13`

**Дополнительный — диагностический:**
```
python tools/ci_release_gate.py --commercial --bundle build/beta/payload --unsafe-test-profile
```
- Exit code: 1
- Результат: GATE: FAIL (3/4)
- Замечания: 18
- Различия между режимами: нет (после исправления SHA оба режима используют один и тот же production profile; диагностический флаг больше не нужен дл

### 3.4 Документация
- Создан: `SPRINT_19_PRODUCTION_PROFILE_EVIDENCE_REMEDIATION.md` (этот файл).
- Обновлён: `README.md` (Silero VAD → UNVERIFIED, Qwen3 evidence, Gate 18 замечаний).
- Обновлён: `NEXT_SPRINT_PLAN.md` (статус Sprint 19).

## 4. Сводная таблица уровней

| Компонент | License status | Evidence status | Profile status | Gate status |
|---|---|---|---|---|
| zonos3-mini-hf | Apache-2.0 (код MIT+веса) | conditions не верифицированы | CONDITIONAL, verified=false | блокирует bundle |
| zonos3-mini | Apache-2.0 | conditions не верифицированы | CONDITIONAL, verified=false | блокирует bundle |
| qwen3-tts-0.6b | Apache-2.0 | attribution → THIRD_PARTY_NOTICES.md (verified) | APPROVED, verified=true | не блокирует |
| qwen3-tts-1.7b | Apache-2.0 | attribution → THIRD_PARTY_NOTICES.md (verified) | APPROVED, verified=true | не блокирует |
| qwen3-tts-tokenizer-12hz | Apache-2.0 | attribution → THIRD_PARTY_NOTICES.md (verified) | APPROVED, verified=true | не блокирует |
| moss-tts-realtime | Apache-2.0 | remote code + runtime package не верифицированы | CONDITIONAL, verified=false | блокирует bundle |
| moss-audio-tokenizer | Apache-2.0 | conditions не оформлены | CONDITIONAL, verified=false | блокирует bundle |
| xtts-v2 | CPML (BLOCKED) | n/a | BLOCKED | блокирует bundle |
| silero-vad-v6 | код MIT, веса UNVERIFIED | не верифицированы | UNVERIFIED | блокирует bundle |
| voice-prompts-legacy-18wav | UNVERIFIED | нет | UNVERIFIED | блокирует bundle |
| player-mp3-phrase-audio | UNVERIFIED | нет | UNVERIFIED | блокирует bundle |
| tools-fixture-outgoing-ru-wav | CPML (BLOCKED) | n/a | BLOCKED | блокирует bundle |
| zonos3-tts-ref-reference | UNVERIFIED | нет | UNVERIFIED | блокирует bundle |

## 5. Оставшиеся неопределённости
- Лицензия весов Silero VAD v6 не установлена (README badge CC BY-NC 4.0 ≠ доказательство для конкретного ONNX-файла).
- Условия ZONOS3 (pin_revision, attribution, review_remote_code для HF) не оформлены evidence-записями.
- Условия MOSS-TTS-Realtime (remote code, runtime package) не оформлены evidence-записями.
- Условия MOSS audio tokenizer не оформлены evidence-записями.
- 7 unknown binary artifacts, XTTS-v2/CPML, 18 legacy WAV, 132 MP3, tts_ref — вне scope.
- Gate по-прежнему FAIL. Коммерческая сборка не готова.

## 6. Что ещё блокирует коммерческий выпуск
- ZONOS3-Mini/HF (CONDITIONAL, conditions не верифицированы)
- MOSS-TTS-Realtime (CONDITIONAL, remote code + runtime package)
- MOSS audio tokenizer (CONDITIONAL, conditions не верифицированы)
- XTTS-v2 (BLOCKED, CPML)
- Silero VAD v6 (UNVERIFIED, лицензия весов не подтверждена)
- 18 legacy WAV prompts (UNVERIFIED)
- 132 MP3 (UNVERIFIED)
- tts_ref (UNVERIFIED)
- XTTS fixture (BLOCKED)
- 7 unknown binary artifacts (не в профиле)

## Git
- Новая ветка: `sprint-19-production-profile-evidence-remediation-2026-12-05`.
- Merge в main не выполнялся.
