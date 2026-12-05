# EVIDENCE REGISTER — Auraloom (Sprint 21)

Дата проверки: 2026-12-05. База: ветка `sprint-20.2-final-documentation-alignment-2026-12-05`, commit `fde0f208706fbd72d28fac462088f000de700f07`.

Уровни достоверности: **CONFIRMED** (проверено запуском/тестом/первичным источником), **REPRODUCIBLE** (воспроизводимо по процедуре), **INDIRECT** (косвенные свидетельства), **ASSUMPTION** (предположение), **UNKNOWN** (неизвестно).

## Группа E1 — Git и целостность

| ID | Утверждение | Источник | Ссылка | Дата | Метод | Результат | Достоверность | Ограничения |
|---|---|---|---|---|---|---|---|---|
| E1-01 | Текущая ветка `sprint-20.2-final-documentation-alignment-2026-12-05`, HEAD `fde0f208706fbd72d28fac462088f000de700f07` | git | `git rev-parse HEAD` | 2026-12-05 | команда | подтверждено | CONFIRMED | — |
| E1-02 | Рабочее дерево чисто, кроме неотслеживаемых DEEP_AUDIT_2026-12-04/ и STORAGE_CLEANUP_2026-12-05/ | git | `git status` | 2026-12-05 | команда | подтверждено | CONFIRMED | неотслеживаемые каталоги не коммитились |
| E1-03 | `main` на origin `9fc19e499c0b03758f12fd04cb092099884f1f98` (исторический) | git | `git log` | 2026-12-05 | команда | подтверждено | CONFIRMED | не проверялось в Sprint 21 повторно |
| E1-04 | `git diff --check` PASS | git | команда | 2026-12-05 | запуск | PASS | CONFIRMED | — |
| E1-05 | SHA-256 production profile `a009dc03589501a0226b2bd87eec798d5c0735d0bf65cf1710176ab495eafaf1` | sha256sum | `tools/commercial_release_profile.json` | 2026-12-05 | sha256sum | совпадает с историческим | CONFIRMED | — |
| E1-06 | SHA-256 commercial_profile.py `b05110ddd7451b720225f72bb2751f4fabd003ff7a198591bc9c5ef366c12391` | sha256sum | `tools/commercial_profile.py` | 2026-12-05 | sha256sum | совпадает | CONFIRMED | — |
| E1-07 | SHA-256 ci_release_gate.py `79cbb47245f127c6c8e4310dd9017aa71a8ace2b412d3954735db6ebdb35a35e` | sha256sum | `tools/ci_release_gate.py` | 2026-12-05 | sha256sum | совпадает | CONFIRMED | — |
| E1-08 | SHA-256 packaging_rules.py `d7bf7b832acd0219b169534dad624bd04e3d9ebbdb544b0d3a446b7e97b938d6` | sha256sum | `tools/packaging_rules.py` | 2026-12-05 | sha256sum | совпадает | CONFIRMED | — |
| E1-09 | SHA-256 check_distribution.py `e7863c3bca3946399b95a11c43abf42bb57f15e0c818c3ea6fe01acfb7a7a161` | sha256sum | `tools/check_distribution.py` | 2026-12-05 | sha256sum | совпадает | CONFIRMED | — |

## Группа E2 — Тесты и сборка

| ID | Утверждение | Источник | Ссылка | Дата | Метод | Результат | Достоверность | Ограничения |
|---|---|---|---|---|---|---|---|---|
| E2-01 | compileall PASS (app tools tests) | команда | `python -m compileall -q app tools tests` | 2026-12-05 | запуск | exit 0 | CONFIRMED | статическая проверка, не runtime |
| E2-02 | unittest discover: 733 OK, 1 skip | команда | `python -m unittest discover -s tests -q` | 2026-12-05 | запуск | 733 tests, OK (skipped=1) | CONFIRMED | часть тестов мокает аппаратные зависимости |
| E2-03 | Gate штатный FAIL (3/4): apache-default PASS, xtts-gate PASS, commercial-profile PASS, commercial-bundle FAIL (18 findings) | команда | `python tools/ci_release_gate.py --commercial --bundle ../03-ТЕСТОВЫЙ-EXE/Auraloom` | 2026-12-05 | запуск | FAIL (3/4) | CONFIRMED | bundle путь тестовый; коммерческий Setup.exe не собран |
| E2-04 | Коммерческая сборка Sprint 14: app.zip 3001 записей / 290 МБ; engine.zip 21696 записей / 4.9 ГБ | отчёт | `AUDIT/ENGINEERING_READINESS_2026-12/SPRINT_14_REPORT.md` | 2026-12-05 (исторический) | документ | зафиксировано | INDIRECT | не повторно воспроизведено в Sprint 21 |
| E2-05 | XTTS в сборке: только `app/_internal/tools/xtts_clone.py` (инструментальный модуль) | отчёт | `SPRINT_14_REPORT.md` | 2026-12-05 | документ | зафиксировано | INDIRECT | не проверено в Sprint 21 |
| E2-06 | Piper: 0 файлов в сборке | отчёт | `SPRINT_14_REPORT.md` | 2026-12-05 | документ | зафиксировано | INDIRECT | — |
| E2-07 | Импорты Engine: torch, torchaudio, transformers, faster_whisper, TTS, librosa, scipy, sentencepiece, qwen_tts — все OK | отчёт | `SPRINT_14_REPORT.md` / README | 2026-12-05 | документ | зафиксировано | INDIRECT | не проверено в Sprint 21 |
| E2-08 | check_distribution.py: notices FAIL (pre-existing path issue LICENSES/) | README / код | `tools/check_distribution.py` | 2026-12-05 | документ | зафиксировано | INDIRECT | не запускалось в Sprint 21 |

## Группа E3 — Функциональность (подтверждённая)

| ID | Утверждение | Источник | Ссылка | Дата | Метод | Результат | Достоверность | Ограничения |
|---|---|---|---|---|---|---|---|---|
| E3-01 | Сквозной пайплайн ASR→MT→TTS на файле (22.5 с → 11 фраз) | FEATURE_PARITY.md | `FEATURE_PARITY.md` §2 | 2026-11-16..24 | runtime-лог | PASS | CONFIRMED | конкретный файл/среда; не повторялось в Sprint 21 |
| E3-02 | RU→ES перевод (opus-mt-ru-es) | FEATURE_PARITY.md | §2 | 2026-11-24 | runtime | PASS | CONFIRMED | — |
| E3-03 | ES→RU входящий перевод + озвучка в наушники | FEATURE_PARITY.md | §2 | 2026-11-24 | runtime | PASS | CONFIRMED | — |
| E3-04 | IT→RU через английский (3/3 фразы) | AI_HANDOFF.md | раздел E | 2026-11-24 | runtime | PASS | CONFIRMED | — |
| E3-05 | Определение языка собеседника (auto), порог 0.60 | FEATURE_PARITY.md | §2 | 2026-11-24 | runtime | PASS | CONFIRMED | — |
| E3-06 | Мост микрофон+фразы+синтез в кабель | FEATURE_PARITY.md | §3 | 2026-11-24 | runtime | PASS | CONFIRMED | — |
| E3-07 | Защита от аудиопетли | FEATURE_PARITY.md | §2 | 2026-11-24 | runtime | PASS | CONFIRMED | — |
| E3-08 | Model Manager: каталог, выбор, стоп/старт | FEATURE_PARITY.md | §2 | 2026-11-24 | runtime | PASS | CONFIRMED | — |
| E3-09 | Банк фраз, свои фразы, история, настройки | FEATURE_PARITY.md | §5,6 | 2026-11-24 | runtime | PASS | CONFIRMED | — |
| E3-10 | Сборка EXE и запуск | FEATURE_PARITY.md | §1,2 | 2026-11-24 | runtime | PASS | CONFIRMED | onefile, Qt-модули загружены |
| E3-11 | Диагностический отчёт (ZIP) — 10 искусственных отказов | FEATURE_PARITY.md / tests | `tests/test_diagnostics.py` (21 тест) | 2026-12-04 | тесты | PASS | CONFIRMED | не реальный ПК |
| E3-12 | TTS ZONOS3-mini на встроенном промпте | AI_HANDOFF.md | раздел E | 2026-11-24 | runtime | PASS | CONFIRMED | — |
| E3-13 | Глобальный хоткей Alt+CapsLock | FEATURE_PARITY.md | §2 | 2026-11-24 | runtime | PASS | CONFIRMED | — |
| E3-14 | VB-CABLE статус "установлен" | FEATURE_PARITY.md | §3 | 2026-11-24 | runtime | PASS | CONFIRMED | — |
| E3-15 | Профили голоса: список читается | FEATURE_PARITY.md | §4 | 2026-11-24 | runtime | PASS | CONFIRMED | смена профиля UNVERIFIED |
| E3-16 | Статус "голос готов" | FEATURE_PARITY.md | §4 | 2026-11-24 | runtime | PASS | CONFIRMED | — |

## Группа E4 — Лицензии (первичные источники)

| ID | Утверждение | Источник | Ссылка | Дата | Метод | Результат | Достоверность | Ограничения |
|---|---|---|---|---|---|---|---|---|
| E4-01 | Qwen3-TTS (0.6B/1.7B/tokenizer): Apache-2.0 код+веса | Sprint 17/19 | `SPRINT_17_TTS_LICENSE_EVIDENCE_AUDIT.md`, `SPRINT_19_PRODUCTION_PROFILE_EVIDENCE_REMEDIATION.md` | 2026-12-05 | HF API | APPROVED (Sprint 19) | CONFIRMED | conditions как строки, не dict (нет structured evidence) |
| E4-02 | ZONOS3-Mini: Apache-2.0 (веса), MIT (рантайм) | Sprint 17 | `SPRINT_17_TTS_LICENSE_EVIDENCE_AUDIT.md` | 2026-12-05 | первичный источник | VERIFIED_WITH_OBLIGATIONS | CONFIRMED (код/веса) | условия (pin_revision, attribution, review_remote_code) не оформлены evidence |
| E4-03 | MOSS-TTS-Realtime: Apache-2.0 код+веса | Sprint 17 | `SPRINT_17_TTS_LICENSE_EVIDENCE_AUDIT.md` | 2026-12-05 | первичный источник | VERIFIED (код+веса) / CONDITIONAL (remote code + runtime package) | CONFIRMED (код/веса) | remote code, runtime package не оформлены |
| E4-04 | MOSS audio tokenizer: Apache-2.0 код+веса | Sprint 17 | `SPRINT_17_TTS_LICENSE_EVIDENCE_AUDIT.md` | 2026-12-05 | первичный источник | VERIFIED (Sprint 17) / CONDITIONAL (профиль) | CONFIRMED (код/веса) | расхождение с профилем (Sprint 18) |
| E4-05 | XTTS-v2: CPML, некоммерческая, redistribution prohibited | LEGAL/MODEL_LICENSES.md | `Documentation/LEGAL/MODEL_LICENSES.md` | 2026-12-05 | первичный источник (CPML) | BLOCKED | CONFIRMED | требуется письменное разрешение Coqui или замена |
| E4-06 | Silero VAD v6: код MIT (подтверждён); веса UNVERIFIED | Sprint 17/19 | `SPRINT_17_TTS_LICENSE_EVIDENCE_AUDIT.md`, README badge CC BY-NC 4.0 | 2026-12-05 | первичный источник | MIT (код) / UNVERIFIED (веса) | CONFIRMED (код) / UNKNOWN (веса) | README badge не является доказательством для ONNX-файла |
| E4-07 | Qt/PySide6 6.12: LGPLv3 | LEGAL/README.md, qt_modules.py | `Documentation/LEGAL/README.md` | 2026-12-05 | первичный источник | LGPLv3 | CONFIRMED | GPLv3-only модули исключены из сборки |
| E4-08 | VB-CABLE: donationware VB-Audio | LEGAL/README.md | `Documentation/LEGAL/README.md` | 2026-12-05 | первичный источник | donationware | CONFIRMED | распространение с коммерческим ПО можно при указании www.vb-cable.com |
| E4-09 | piper_tts: GPL-3.0-or-later, устранено 02.12 (пакет удалён) | README / HISTORY | `README.md` | 2026-12-05 | документ | устранено | CONFIRMED | — |
| E4-10 | Код Auraloom: лицензия на распространение не оформлена | LEGAL/LICENSE_DECISIONS.md | `Documentation/LEGAL/LICENSE_DECISIONS.md` | 2026-12-05 | документ | решение владельца | CONFIRMED | — |
| E4-11 | 18 WAV prompts: права не подтверждены | packaging_rules / README | `Documentation/LEGAL/MODEL_LICENSES.md` | 2026-12-05 | документ | UNVERIFIED | UNKNOWN | — |
| E4-12 | 132 MP3: права не подтверждены | packaging_rules / README | `Documentation/LEGAL/MODEL_LICENSES.md` | 2026-12-05 | документ | UNVERIFIED | UNKNOWN | — |
| E4-13 | tts_ref: права не подтверждены | packaging_rules / README | `Documentation/LEGAL/MODEL_LICENSES.md` | 2026-12-05 | документ | UNVERIFIED | UNKNOWN | — |
| E4-14 | 7 binary artifacts: лицензии пакетов известны (ISC, Apache-2.0, BSD-3, Apache-2.0), data ≠ code | Sprint 16 | `NEXT_SPRINT_PLAN.md` (историческая часть) | 2026-12-05 | документ | не добавлены в профиль | CONFIRMED (пакеты) / UNKNOWN (данные) | требуется первичное подтверждение для каждого файла |
| E4-15 | Unicode License v3 применимость к скомпилированным таблицам SentencePiece — не подтверждена | Sprint 16 | `NEXT_SPRINT_PLAN.md` | 2026-12-05 | документ | UNKNOWN | UNKNOWN | требуется первичный источник |
| E4-16 | Joe & Kuo 3-clause BSD применимость к scipy sobol таблице — не подтверждена | Sprint 16 | `NEXT_SPRINT_PLAN.md` | 2026-12-05 | документ | UNKNOWN | UNKNOWN | требуется сохранение уведомления |

## Группа E5 — Неподтверждённое / не проверенное

| ID | Утверждение | Источник | Ссылка | Дата | Метод | Результат | Достоверность | Ограничения |
|---|---|---|---|---|---|---|---|---|
| E5-01 | Аппаратное тестирование (микрофон, VB-CABLE, игра, PTT) не выполнялось | README / MANUAL_TEST.md | `Documentation/MANUAL_TEST.md` | 2026-12-05 | документ | не выполнялось | UNKNOWN | требует физического ПК и устройства |
| E5-02 | E2E-тестирование приложения не выполнялось (только импорты и статические проверки) | README | `Documentation/README.md` | 2026-12-05 | документ | не выполнялось | UNKNOWN | — |
| E5-03 | Установка на чистом ПК не проверялась | README | `Documentation/README.md` | 2026-12-05 | документ | не выполнялось | UNKNOWN | — |
| E5-04 | Qwen не проверялся в реальном прогоне | AI_HANDOFF.md | `AI_HANDOFF.md` | 2026-12-05 | документ | не проверялся | UNKNOWN | — |
| E5-05 | Воспроизводимость коммерческой сборки не подтверждена повторным прогоном | README / SPRINT_14 | `SPRINT_14_REPORT.md` | 2026-12-05 | документ | не подтверждено | UNKNOWN | — |
| E5-06 | check_distribution.py notices FAIL (pre-existing path issue) | README | `Documentation/README.md` | 2026-12-05 | документ | FAIL | INDIRECT | не запускалось в Sprint 21 |

## Группа E6 — Архитектура и надёжность (косвенное)

| ID | Утверждение | Источник | Ссылка | Дата | Метод | Результат | Достоверность | Ограничения |
|---|---|---|---|---|---|---|---|---|
| E6-01 | IPC JSON-lines, поколение процесса, очереди 8/3 | AI_HANDOFF.md / ARCHITECTURE.md | `Documentation/ARCHITECTURE.md` | 2026-12-05 | код + логи | описано | CONFIRMED (код) | runtime-проверка частичная |
| E6-02 | Готовность Engine READY только после реального синтеза (warmup) | FEATURE_PARITY.md / tests | `tests/test_cr5_regressions.py` | 2026-12-05 | тесты | PASS | CONFIRMED | реальный синтез — только ZONOS |
| E6-03 | Восстановление после ошибок MT (chain problem, reload, cache clear) | FEATURE_PARITY.md / tests | `tests/test_cr5_regressions.py` | 2026-12-05 | тесты | PASS | CONFIRMED | — |
| E6-04 | Длинные сессии: 6 мин, 70 сцен, 0 ошибок, RSS 5.1-5.4 ГБ | FEATURE_PARITY.md | §2 | 2026-11-24 | runtime | PASS | CONFIRMED | короткий прогон, не полная нагрузка |
| E6-05 | Диагностика без сохранения содержимого речи (allow-list, псевдонимы) | FEATURE_PARITY.md / tests | `tests/test_diagnostics.py` | 2026-12-05 | тесты | PASS | CONFIRMED | — |
| E6-06 | Защита от аудиопетли | FEATURE_PARITY.md | §2 | 2026-11-24 | runtime | PASS | CONFIRMED | — |

Примечания:
- Исторические отчёты (Sprint 14/15) не считаются доказательством текущего состояния без подтверждения актуальной реализацией (AGENTS.md).
- Статусы UNVERIFIED/CONDITIONAL не повышаются без достаточного evidence (Sprint 20).
- Отсутствие лицензии не считается доказательством запрета; отсутствие запрета — не доказательство разрешения.
