# EXECUTION ROADMAP — Auraloom (Sprint 22)

Дата: 2026-12-05. База: ветка `sprint-22-commercial-blockers-resolution-2026-12-05`, commit `b5fef5daa71588e63629b120e85309a8bbeb1d3e`.

## Цель

Уменьшить список реальных блокеров и подготовить ясный набор решений, после которых можно довести Auraloom до коммерческого выпуска.

## Группы задач

### Группа 1. Инженерные (без решения владельца)

| ID | Задача | Зависимости | Критерий закрытия | Статус |
|---|---|---|---|---|
| E1 | Оформить structured evidence для ZONOS3-Mini (pin revision, attribution, review_remote_code=false) | LICENSE_EVIDENCE_RESULTS | Gate finding #1-#2 APPROVED | Не начато |
| E2 | Оформить structured evidence для MOSS-TTS-Realtime (remote code review, runtime package) | D6 | Gate finding #3 APPROVED или исключён | Не начато |
| E3 | Оформить structured evidence для MOSS audio tokenizer (ONNX альтернатива) | D6 | Gate finding #4 APPROVED или исключён | Не начато |
| E4 | Добавить Joe & Kuo notice в THIRD_PARTY_NOTICES.md | LICENSE_EVIDENCE_RESULTS | Gate finding #14 APPROVED | Не начато |
| E5 | Добавить Unicode License v3 notice в notices (для SentencePiece) | LICENSE_EVIDENCE_RESULTS, D8 | Gate findings #15-#18 APPROVED | Не начато |
| E6 | Добавить librosa ISC notice в notices | LICENSE_EVIDENCE_RESULTS | Gate finding #12 APPROVED | Не начато |
| E7 | Добавить Qwen Apache-2.0 notice в notices | LICENSE_EVIDENCE_RESULTS | Gate finding #13 APPROVED | Не начато |
| E8 | Заменить XTTS fixture (outgoing_ru.wav) на не-CPML образец | B3 | Gate finding #9 APPROVED | Не начато |
| E9 | Удалить XTTS из профиля/сборки (если D1 = вариант 2) | D1 | Gate finding #5 закрыт | Не начато |
| E10 | Оформить Qwen3-TTS structured evidence (conditions_verified как dict) | — | Gate: Qwen APPROVED | Не начато |
| E11 | Обновить README и Sprint 21 docs (check_distribution PASS, IT→RU, B9) | Фаза I | Документы синхронизированы | Частично (Sprint 22 docs созданы) |

### Группа 2. Решения владельца (D1-D9)

| ID | Решение | Блокирует | Статус |
|---|---|---|---|
| D1 | Судьба XTTS-v2 | E9, Gate #5 | Ожидает |
| D2 | Голосовые ресурсы | Soundboard, Gate #6/#8/#10 | Ожидает |
| D3 | Состав продукта | E2, E3, E9, профиль | Ожидает |
| D4 | Замена Silero VAD (если нужно) | Обратный канал, Gate #7/#11 | Ожидает (MIT подтверждён) |
| D5 | Лицензия кода Auraloom | LICENSE файл, notices | Ожидает |
| D6 | MOSS в коммерческой версии | E2, E3, Gate #3/#4 | Ожидает |
| D7 | Аппаратное тестирование | E2E, выпуск | Ожидает |
| D8 | Unicode NOTICE (SentencePiece) | E5, Gate #15-#18 | Ожидает (рекомендация: добавить) |
| D9 | Joe & Kuo notice (scipy) | E4, Gate #14 | Ожидает (рекомендация: добавить) |

### Группа 3. Аппаратное/E2E тестирование

| ID | Задача | Зависимости | Критерий закрытия | Статус |
|---|---|---|---|---|
| T1 | Подготовить комплект для второго ПК (Setup.exe, MANUAL_TEST, образцы, VB-CABLE) | — | Комплект готов | Не начато |
| T2 | Провести аппаратные тесты на текущем ПК (микрофон, PTT, VB-CABLE, VAD) | — | Отчёт по 6 сценариям | Не начато |
| T3 | Провести тесты на втором ПК (установка, обновление, игра) | T1 | Отчёт по 4 сценариям | Не начато |
| T4 | Проверить установку на чистом ПК (без Python) | T1 | PASS/FAIL | Не начато |

### Группа 4. Финальная приёмка

| ID | Задача | Зависимости | Критерий закрытия | Статус |
|---|---|---|---|---|
| F1 | Gate PASS (commercial-bundle) | E1-E10, D1-D9 | Gate 4/4 PASS | Не начато |
| F2 | Аппаратный PASS | T1-T4 | Все сценарии PASS | Не начато |
| F3 | Коммерческая сборка Setup.exe | F1, F2 | Setup.exe собран и проверен | Не начато |
| F4 | Публикация (merge в main, релиз) | F1, F2, F3, разрешение владельца | Релиз опубликован | Не начато (требует разрешения) |

## Критические пути

1. **D3 (состав)** → D1/D6 (XTTS/MOSS) → E9 (удаление) → F1 (Gate).
2. **D2 (голосовые ресурсы)** → Soundboard → F1.
3. **D8/D9 (notices)** → E4/E5 → F1.
4. **T1-T4 (аппаратное тестирование)** → F2 → F3.

## Что можно делать сейчас (без решений владельца)

- E4, E5, E6, E7 (добавить notices) — инженерная задача, владелец подтверждает (D8, D9).
- E8 (заменить XTTS fixture) — инженерная задача.
- E10 (оформить Qwen evidence) — инженерная задача.
- E11 (синхронизировать документы) — частично выполнено.
- T1 (подготовить комплект) — инженерная задача.
- T2 (аппаратные тесты на текущем ПК) — может проводиться на тестовой сборке (B9 исправлен).

## Что требует решения владельца

- D1, D2, D3, D5, D6, D7 — стратегические решения.
- D4, D8, D9 — подтверждение рекомендаций агента.

## Оценка времени

- Инженерные задачи (E1-E11): ~3-5 дней.
- Решения владельца (D1-D9): зависит от владельца.
- Аппаратное тестирование (T1-T4): ~2-3 дня.
- Финальная приёмка (F1-F4): ~1-2 дня после Gate PASS.

**Итого до коммерческого выпуска:** 1-2 недели после получения решений владельца.
