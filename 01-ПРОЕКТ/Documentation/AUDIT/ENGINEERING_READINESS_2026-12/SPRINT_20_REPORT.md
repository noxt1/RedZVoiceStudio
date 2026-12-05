# SPRINT 20 — Commercial Bundle Findings: Root Cause & Evidence Remediation

**Дата:** 2026-12-05
**Базовая ветка:** sprint-19-production-profile-evidence-remediation-2026-12-05
**Базовый commit:** e6be436713dbe9d6f39f1d7dd3fff359a5e1d3ef
**Новая ветка:** sprint-20-commercial-bundle-findings-remediation-2026-12-05
**Статус:** Технический отчёт. Gate PASS не объявляется. Merge в main не выполнялся.

## 0. Baseline

- Ветка/HEAD: sprint-19-... / e6be436713dbe9d6f39f1d7dd3fff359a5e1d3ef (совпадает с базовым).
- Рабочее дерево: чисто, кроме неотслеживаемых DEEP_AUDIT_2026-12-04/ и STORAGE_CLEANUP_2026-12-05/.
- verify_production_profile(): PASS.
- validate_profile(): PASS (0 ошибок).
- Штатный Gate: FAIL (3/4), 18 замечаний (commercial-bundle).
- Диагностический Gate: FAIL (3/4), 18 замечаний.
- Тесты: 733 (1 skip), OK. compileall PASS. git diff --check PASS.

## 1. Цель и результат

Цель Sprint 20: разобрать все 18 замечаний commercial-bundle, установить точную причину каждого, устранить только доказуемые технические ошибки, подготовить перечень решений владельца.

Результат:
- Все 18 замечаний классифицированы (см. SPRINT_20_FINDINGS_MATRIX.md).
- Доказуемых технических дефектов (неправильные пути, неверные SHA, расхождения профиля/payload) не обнаружено.
- Профиль и SHA не изменены; Gate остаётся fail-closed.
- Обновлён THIRD_PARTY_NOTICES.md (раздел «Embedded data files»).
- README и NEXT_SPRINT_PLAN приведены в соответствие фактическому состоянию.

## 2. Выполненные технические действия

- Исследованы 7 unknown binary artifacts (upstream, версии, SHA-256, происхождение).
- Обновлён Documentation/LEGAL/THIRD_PARTY_NOTICES.md: добавлен раздел «Embedded data files (license review in progress)» с атрибуциями librosa (ISC), qwen-tts (Apache-2.0, рецепт Whisper/MIT), scipy (BSD-3 + Joe & Kuo 3-clause BSD, notice retention), sentencepiece (Apache-2.0 + Unicode License v3 caveat).
- Никаких изменений в commercial_profile.py, commercial_release_profile.json, TTS-архитектуре, зависимостях, весах, сборке.

## 3. Результаты проверок (Этап 3)

1. verify_production_profile() — PASS.
2. validate_profile() — PASS (0 ошибок).
3. Неверный SHA — блокирует production profile (тест test_5_modified_production_profile_blocks).
4. Некорректные evidence-records — блокируют соответствующий компонент (тесты test_10_conditional_with_verification, test_16b_conditional_with_missing_evidence_file_blocks, test_conditional_with_invalid_result_blocks).
5. Отсутствующие файлы / неправильные пути — проверены в рамках Gate (не обнаружены).
6. test_commercial_profile.py — PASS.
7. test_gate_adversarial.py — PASS.
8. Полный python -m unittest discover -s tests -q — 733 теста (1 skip), OK.
9. python -m compileall — PASS.
10. git diff --check — PASS.
11. Штатный Gate без unsafe-флагов — FAIL (3/4), 18 замечаний.
12. Диагностический Gate — FAIL (3/4), 18 замечаний.

Полный вывод штатного Gate:

    [PASS] apache-default
    [PASS] xtts-gate
    [PASS] commercial-profile: 13 components, sha256=a009dc035895
    [FAIL] commercial-bundle: 18 issue(s)
    GATE: FAIL (3/4)

## 4. Findings: до / после

- До Sprint 20: 18.
- После Sprint 20: 18 (без изменений; доказуемых технических ошибок не обнаружено).

Устранённые замечания: нет (доказуемых технических ошибок в scope не найдено; все 18 — лицензионные/статусные блокеры, требующие решения владельца или правообладателя).

Оставшиеся блокеры и необходимые решения владельца:

| Блокер | Требуемое решение |
|---|---|
| XTTS-v2 / CPML (#5, #9) | Письменное разрешение правообладателя или полное исключение |
| 18 WAV prompts / 132 MP3 / tts_ref (#6, #8, #10) | Подтверждение прав на голос или исключение |
| Silero VAD v6 веса (#7, #11) | Лицензия именно ONNX или замена VAD |
| ZONOS3 / MOSS (#1-#4) | Оформление conditions evidence или замена |
| 7 unknown binary artifacts (#12-#18) | Подтверждение покрытия вложенных данных или добавление компонентов с attribution |

## 5. Документация

- Создан: SPRINT_20_FINDINGS_MATRIX.md.
- Создан: SPRINT_20_REPORT.md (этот файл).
- Обновлён: Documentation/README.md (устаревшие утверждения Sprint 14/15 устранены; разделены исторический полный прогон и актуальные тесты Sprint 19/20; статус Gate; аппаратные/E2E-проверки, ещё не проведённые).
- Обновлён: NEXT_SPRINT_PLAN.md.
- Обновлён: Documentation/LEGAL/THIRD_PARTY_NOTICES.md.

Исторические отчёты задним числом не переписывались.

## 6. Git

- Ветка: sprint-20-commercial-bundle-findings-remediation-2026-12-05.
- Commit: (см. ниже после коммита).
- Push: выполнен.
- Merge в main: не выполнялся.
- main не изменён.

## 7. Риски, которые нельзя проверить без второго ПК / аппаратного тестирования

- E2E-проверка живого перевода (Whisper -> opus-mt -> TTS) на реальном RP-сервере.
- Проверка доставки звука через виртуальный кабель / ресурс сервера.
- Аппаратные тесты GPU/CUDA на целевой конфигурации.
- Проверка установщика (Setup.exe) на чистой Windows-машине.
- Проверка лицензий голоса и аудио-ресурсов (требует владельца).
- Проверка лицензий вложенных данных (требует правообладателей / первичных источников).
