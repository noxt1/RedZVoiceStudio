# SPRINT 21 REPORT — Project Truth & Commercial Readiness

Дата: 2026-12-05. Базовая ветка: `sprint-20.2-final-documentation-alignment-2026-12-05`, commit `fde0f208706fbd72d28fac462088f000de700f07`. Новая ветка: `sprint-21-project-truth-and-commercial-readiness-2026-12-05`.

## 1. Что изучено

- Git: ветка, HEAD, статус, история (Sprint 14–20.2), защищённые файлы (SHA-256).
- Документация: `AGENTS.md`, `README.md` (корневой и Documentation), `AI_HANDOFF.md` (частично), `PRODUCT_SPECIFICATION.md`, `FEATURE_PARITY.md`, `ARCHITECTURE.md` (частично), `TEST_PLAN.md`, `ROADMAP.md`, `TTS_ENGINES.md`, `LEGAL/README.md`, `SPRINT_20_FINDINGS_MATRIX.md`, `NEXT_SPRINT_PLAN.md`, `SPRINT_20_1_REPORT.md`, `SPRINT_20_2_REPORT.md`, `SPRINT_20_REPORT.md`, `SPRINT_17_TTS_LICENSE_EVIDENCE_AUDIT.md`, `SPRINT_19_PRODUCTION_PROFILE_EVIDENCE_REMEDIATION.md`, `SPRINT_18_PROFILE_EVIDENCE_CONSISTENCY_AUDIT.md`, `SPRINT_14_REPORT.md`, `FINAL_22_FINDINGS_AUDIT.md` (исторический).
- Код и конфигурация: `app/`, `tools/` (commercial_release_profile.json, commercial_profile.py, ci_release_gate.py, packaging_rules.py, check_distribution.py, release_policy.py, qt_modules.py, tts_backends.py), `tests/` (733 теста).
- Сборка: `03-ТЕСТОВЫЙ-EXE/Auraloom` (bundle), `04-СБОРКИ-ДЛЯ-ТЕСТЕРОВ/`, `05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ/`.
- Первичные источники (через документацию): upstream LICENSE, HF API (Sprint 17/19), CPML, Unicode License, Joe & Kuo BSD.

## 2. Какие факты подтверждены

- Тесты: 733 OK, 1 skip (unittest discover, 2026-12-05).
- compileall PASS (exit 0, 2026-12-05).
- git diff --check PASS (2026-12-05).
- Gate штатный: FAIL (3/4) — apache-default PASS, xtts-gate PASS, commercial-profile PASS (SHA a009dc03...), commercial-bundle FAIL (18 findings, 741 issue-строк) — проверено запуском 2026-12-05.
- SHA-256 защищённых файлов совпадают с историческими (profile, commercial_profile.py, ci_release_gate.py, packaging_rules.py, check_distribution.py).
- Функциональность: сквозной пайплайн, RU→ES, ES→RU входящий, IT→RU, Model Manager, мост, VB-CABLE статус, история/фразы/настройки, сборка EXE — подтверждены runtime-логами (FEATURE_PARITY.md).
- Лицензии кода: Qwen3-TTS Apache-2.0 (Sprint 19), ZONOS3 Apache-2.0/MIT (Sprint 17), XTTS-v2 CPML (блокер), Qt LGPLv3, VB-CABLE donationware, piper_tts удалён.
- 18 Gate findings имеют индивидуальные карточки первопричин (ROOT_CAUSE_AND_BLOCKERS.md, SPRINT_20_FINDINGS_MATRIX.md).

## 3. Какие ошибки и противоречия предыдущей документации обнаружены

- `NEXT_SPRINT_PLAN.md` (историческая часть) содержит устаревшие числа 22/21 findings и P0/P1/P2 — явно помечены как исторические (Sprint 20.2).
- `AI_HANDOFF.md` (разделы ниже "Состояние на 2026-12-03") описывают состояние 2026-11-24/28 — устаревшие; актуальное состояние — в разделе "Состояние на 2026-12-03" и README.
- `README.md` (корневой) описывает тестовую сборку 2026.12.02-rc4, тогда как актуальная — RC5.4 (по AI_HANDOFF). Расхождение зафиксировано.
- `SPRINT_18` обнаружил 7 противоречий (Qwen APPROVED без evidence; MOSS audio tokenizer VERIFIED в аудите vs CONDITIONAL в профиле; Silero VAD конфликт; profile SHA mismatch — исправлено в Sprint 19).
- `SPRINT_17` и `SPRINT_19` имеют расхождения по статусам MOSS audio tokenizer (VERIFIED vs CONDITIONAL).
- `SPRINT_14` указывает 22 findings, Sprint 20 — 18 findings (сокращение за счёт piper-removed и переклассификации). Числа не смешиваются (актуальное — 18).

## 4. Какие выводы предыдущих спринтов оказались неверными или неполными

- Sprint 17: ZONOS3/MOSS "VERIFIED" — но условия (pin_revision, attribution, review_remote_code) не оформлены evidence → CONDITIONAL в Gate.
- Sprint 17: MOSS audio tokenizer "VERIFIED" — но профиль показывает CONDITIONAL (расхождение, Sprint 18).
- Sprint 19: Qwen3-TTS APPROVED — но без structured evidence (conditions как строки, не dict).
- Sprint 14: "745→22 findings" — историческое; актуальное 18 (Sprint 20).
- AI_HANDOFF.md (2026-11-24): "Piper удалён везде" — прав аудит 01.12 (piper_tts удалён из движка 02.12, но piper-removed запись в профиле удалена только Sprint 16).
- AI_HANDOFF.md: "XTTS → Qwen 0.6B → XTTS" — XTTS скрыт в коммерческом профиле (CPML).

## 5. Какие первопричины установлены

- B1: Gate FAIL из-за 18 компонентов UNVERIFIED/CONDITIONAL/BLOCKED/не покрытых.
- B2: XTTS-v2 CPML (BLOCKED).
- B3: XTTS fixture CPML-производный.
- B4: голосовые ресурсы без подтверждения прав.
- B5: Silero VAD веса UNVERIFIED (README badge ≠ доказательство).
- B6: ZONOS3/MOSS условия не оформлены evidence.
- B7: 7 бинарных таблиц data ≠ code, не покрыты профилем.
- B8: код Auraloom без лицензии.
- B9: отсутствие аппаратного/E2E-тестирования.
- B10: check_distribution notices FAIL (path issue).

Зависимости между препятствиями зафиксированы в ROOT_CAUSE_AND_BLOCKERS.md.

## 6. Какие инженерные решения приняты

- Категории A/B/C (Sprint 20.1) сохранены и уточнены: #9 fixture → A (B только при сохранении файла); #14 scipy → C (без B).
- Silero #7/#11 — один лицензионный объект (один SHA), два Gate ID.
- SentencePiece #15-#18 — четыре отдельных файла с индивидуальными SHA.
- ZONOS3/MOSS #1-#4 — четыре отдельных компонента.
- Прогрессом считается устранение реального риска или получение достоверного доказательства, а не количество коммитов/нахождение проблем.
- Gate PASS не объявляется без фактического штатного PASS.
- Merge в main не выполняется.
- Коммерческая сборка не планируется до Gate PASS.

## 7. Какие вопросы остались только за владельцем

10 вопросов (D1-D10): судьба XTTS-v2, голосовые ресурсы, состав коммерческого продукта, замена Silero VAD, лицензия кода Auraloom, MOSS в коммерческой версии, аппаратное тестирование, Unicode License v3, Joe & Kuo BSD, лицензия кода (отдельный вопрос). См. OWNER_DECISIONS.md.

## 8. Какие документы созданы и обновлены

Созданы в `Documentation/AUDIT/PROJECT_TRUTH_AND_READINESS_2026-12-05/`:
- `MASTER_PROJECT_STATE.md` — единая карта фактического состояния.
- `EVIDENCE_REGISTER.md` — реестр доказательств (6 групп, ~50 записей).
- `LICENSE_AND_DISTRIBUTION_MATRIX.md` — полная матрица распространения.
- `ROOT_CAUSE_AND_BLOCKERS.md` — реестр препятствий с зависимостями.
- `OWNER_DECISIONS.md` — 10 вопросов владельца.
- `FINAL_EXECUTION_ROADMAP.md` — план выхода к готовому продукту.
- `EXECUTIVE_SUMMARY.md` — краткое заключение.
- `SPRINT_21_REPORT.md` — этот отчёт.

Обновлены:
- `Documentation/README.md` — добавлена ссылка на новый пакет (см. ниже).

## 9. Какие проверки реально выполнены

- `git status` / `git branch` / `git rev-parse HEAD` — подтверждено (2026-12-05).
- `python -m compileall -q app tools tests` → PASS (exit 0).
- `python -m unittest discover -s tests -q` → 733 OK, 1 skip.
- `git diff --check` → PASS.
- `python tools/ci_release_gate.py --commercial --bundle ../03-ТЕСТОВЫЙ-EXE/Auraloom` → FAIL (3/4).
- `sha256sum` защищённых файлов → совпадают с историческими.
- Чтение документации и кода — выборочно (AI_HANDOFF, PRODUCT_SPECIFICATION, FEATURE_PARITY, SPRINT_20_FINDINGS_MATRIX, NEXT_SPRINT_PLAN, LEGAL/*, tools/*).

## 10. Что не удалось проверить и почему

- `ARCHITECTURE.md` полностью не прочитан (файл большой, лимит инструмента) — использованы AI_HANDOFF и FEATURE_PARITY.
- `AI_HANDOFF.md` полностью не прочитан (893 строк) — использованы первые ~200 строк и разделы.
- `TTS_ENGINES.md` не прочитан полностью — использованы README и SPRINT_17.
- `TEST_PLAN.md`, `ROADMAP.md` не прочитаны полностью — использованы README и FEATURE_PARITY.
- Аппаратное тестирование, E2E-тестирование, установка на чистом ПК — не выполнялись (нет железа/времени).
- Воспроизводимость коммерческой сборки не подтверждена повторным прогоном.
- `check_distribution.py` не запускался в Sprint 21 (использованы исторические данные).
- Первичные источники (upstream LICENSE, HF API) не запрашивались повторно — использованы данные Sprint 17/19.

## 11. Текущий статус Gate

Штатный Gate: FAIL (3/4). `apache-default` PASS, `xtts-gate` PASS, `commercial-profile` PASS, `commercial-bundle` FAIL (18 findings). Gate PASS не объявляется.

## 12. Точный commit SHA и URL ветки

- Базовый commit: `fde0f208706fbd72d28fac462088f000de700f07`.
- Новая ветка: `sprint-21-project-truth-and-commercial-readiness-2026-12-05`.
- Commit SHA: `a7656adb9d639ef96c75f2f7bc1c4a7b94b99e56`.
- URL: `https://github.com/noxt1/RedZVoiceStudio.git` (origin).

## 13. Подтверждение, что main не изменён

`main` не изменялся. Ветка создана от `sprint-20.2-final-documentation-alignment-2026-12-05`. Merge в main не выполнялся.
