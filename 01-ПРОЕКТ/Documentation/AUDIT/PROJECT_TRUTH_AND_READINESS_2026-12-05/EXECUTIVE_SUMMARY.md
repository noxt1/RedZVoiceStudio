# EXECUTIVE SUMMARY — Auraloom (Sprint 21)

Дата: 2026-12-05. База: ветка `sprint-20.2-final-documentation-alignment-2026-12-05`, commit `fde0f208706fbd72d28fac462088f000de700f07`. Новая ветка: `sprint-21-project-truth-and-commercial-readiness-2026-12-05`.

## Где проект находится фактически

Auraloom — локальное Windows-приложение (PySide6+QML GUI, Python 3.14; движок Python 3.12) для RP-серверов RedM/FiveM: звуковая панель (31-33 реплики), живой перевод речи RU→ES/EN/IT/OW, обратный канал ES/EN/IT→RU, Voice Studio (запись образца, профили, клонирование). Тяжёлый стек (torch/CUDA/модели) живёт отдельно в `%LOCALAPPDATA%\Auraloom\engine`, GUI общается с ним по JSON-lines. Тестовая сборка RC5.4 передана тестерам. Коммерческий выпуск заблокирован.

## Насколько близок к коммерческому выпуску

Технически: ядро реализовано и проверено тестами/логами (733 теста OK, 1 skip; compileall PASS). Коммерческий Gate — FAIL (3/4): `commercial-profile` PASS, `commercial-bundle` FAIL (18 findings, 741 issue-строк). Setup.exe не собран (корректно, Gate блокирует). Аппаратное тестирование и E2E-тестирование приложения не выполнялись.

## Что реально блокирует выпуск

1. Лицензионные/статусные блокеры в коммерческом payload: 18 findings `commercial-bundle` (ZONOS3/MOSS CONDITIONAL без evidence; XTTS-v2 CPML BLOCKED; 18 WAV / 132 MP3 / tts_ref UNVERIFIED; Silero VAD веса UNVERIFIED; 7 вложенных бинарных таблиц UNVERIFIED).
2. Отсутствие письменных разрешений/доказательств от правообладателей (Coqui/CPML, Silero, Unicode Consortium, Joe & Kuo, Alibaba Cloud, HF).
3. Неоформленная лицензия кода Auraloom (решение владельца).
4. Отсутствие аппаратного/E2E-тестирования и подтверждённой установки на чистом ПК.

## Что уже доказано

- Тесты: 733 OK, 1 skip; compileall PASS; `git diff --check` PASS (проверено 2026-12-05).
- Gate: `apache-default` PASS, `xtts-gate` PASS, `commercial-profile` PASS (SHA `a009dc03...`), `commercial-bundle` FAIL (18 findings) — проверено запуском.
- SHA-256 защищённых файлов совпадают с историческими (profile/commercial_profile/ci_release_gate/packaging_rules/check_distribution).
- Профиль не изменялся (Sprint 16–20.2).
- Функциональность: сквозной пайплайн ASR→MT→TTS проверен на файле; RU→ES перевод; ES→RU входящий; Model Manager; мост; VB-CABLE статус; истории/фразы/настройки; сборка EXE и запуск (см. FEATURE_PARITY.md).
- Лицензии кода: Qwen3-TTS Apache-2.0 (Sprint 19, evidence); ZONOS3 Apache-2.0/MIT (Sprint 17); XTTS-v2 CPML (блокер).

## Что пока не доказано

- Лицензии весов Silero VAD v6 (ONNX) — не установлена (только README badge CC BY-NC 4.0, не доказательство).
- Права на 18 WAV prompts, 132 MP3, tts_ref — не подтверждены.
- Лицензии вложенных данных (7 binary artifacts) — data ≠ code, не подтверждены.
- Условия ZONOS3/MOSS (pin_revision, attribution, review_remote_code, remote code, runtime package) — не оформлены как structured evidence.
- Применимость Unicode License v3 к скомпилированным таблицам SentencePiece — не подтверждена.
- Применимость Joe & Kuo 3-clause BSD (с сохранением уведомления) к scipy sobol таблице — не подтверждена.
- Аппаратное тестирование (микрофон, VB-CABLE, игра, PTT) — не выполнялось.
- E2E-тестирование приложения и установка на чистом ПК — не выполнялись.
- Qwen не проверялся в реальном прогоне (по AI_HANDOFF).

## Какие решения необходимы

См. `OWNER_DECISIONS.md`. Ключевые: судьба XTTS-v2 (удалить/заменить/получить разрешение), голосовые ресурсы (подтвердить права или исключить), состав коммерческого продукта, замена Silero VAD при отсутствии лицензии, лицензия кода Auraloom.

## Следующий крупный этап

Работа по категориям A/B/C: (1) инженерное оформление evidence для #12-#18 (C), (2) получение/фиксация разрешений от правообладателей (B), (3) решения владельца по составу (A). Затем повторный Gate. Коммерческая сборка — только после Gate PASS. Merge в main — только по отдельному разрешению.

Подробные документы: `MASTER_PROJECT_STATE.md`, `EVIDENCE_REGISTER.md`, `LICENSE_AND_DISTRIBUTION_MATRIX.md`, `ROOT_CAUSE_AND_BLOCKERS.md`, `OWNER_DECISIONS.md`, `FINAL_EXECUTION_ROADMAP.md`, `SPRINT_21_REPORT.md`.
