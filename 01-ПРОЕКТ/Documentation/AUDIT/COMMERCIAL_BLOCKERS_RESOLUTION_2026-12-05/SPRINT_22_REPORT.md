# SPRINT 22 REPORT — Auraloom (Commercial Blockers Resolution)

Дата: 2026-12-05. База: ветка `sprint-22-commercial-blockers-resolution-2026-12-05`, commit (будет указан после коммита).

## 1. Цель спринта

Перейти от аудита (Sprint 21) к устранению реальных коммерческих блокеров. Провести инженерное исследование первичных источников для всех 18 findings, разрешить противоречия в карте проекта, сформировать очищенный список решений владельца, подготовить E2E-матрицу и план выхода.

## 2. Что реально исправлено

### 2.1. Фаза I — противоречия в карте проекта

1. **check_distribution.py (B10):** реально запущен на текущем HEAD → PASS (8/8). Предыдущая запись "notices FAIL" не подтверждается. B10 закрыт как ложный.
2. **IT→RU противоречие:** расследовано по коду (`tools/live_translate.py`). Разделены 6 сценариев: IT→EN→RU реализован и протестирован (3/3 фразы); прямой IT→RU зависит от весов opus-mt-it-ru (автоскачивание доступно); автоопределение языка, входящий перевод системного звука, озвучивание — реализованы.
3. **B9 зависимость от Gate:** разбита на 5 категорий; первые 3 (тестирование тестовой сборки, установка/обновление, E2E) могут выполняться сейчас, независимо от Gate.
4. **D5/D10 дублирование:** объединены в один пункт D5. D10 удалён.
5. **D8/D9 классификация:** переформулированы — D8 (Unicode NOTICE для SentencePiece), D9 (Joe & Kuo notice для scipy). Инженерное исследование проведено, внешнее разрешение не требуется.

### 2.2. Фаза II — исследование первичных источников

Проведено исследование 18 findings через первичные источники (upstream-репозитории, LICENSE, model cards, maintainer-заявления):

| Finding | Результат |
|---|---|
| #7/#11 Silero VAD | **APPROVED (MIT)** — maintainer подтвердил MIT для ONNX-весов (2026-10-25). Badge CC BY-NC — артефакт. |
| #12 librosa intervals.msgpack | **APPROVED (ISC)** — пакетная лицензия, нет отдельной. |
| #13 Qwen mel_filters.npz | **APPROVED (Apache-2.0)** — пакетная лицензия, нет отдельной. |
| #1-#2 ZONOS3-Mini | Evidence собран: MIT код + Apache-2.0 веса, remote code не нужен, pin revision, espeak-ng GPL-3.0 (opt-in, исключить). |
| #3 MOSS-TTS-Realtime | Evidence собран: Apache-2.0, remote code нужен по умолчанию (избегаемо), pin revision. |
| #4 MOSS audio tokenizer | Evidence собран: Apache-2.0, remote code нужен (ONNX альтернатива). |
| #14 scipy sobol | Evidence собран: Joe & Kuo 3-clause BSD применима, notice должен сохраняться. |
| #15-#18 SentencePiece | Evidence собран: Apache-2.0 (файлы) + Unicode-3.0 (UCD-данные), notice требуется. |
| #5 XTTS-v2 | BLOCKED (CPML) — подтверждено, не изменяется. |
| #6/#8/#10 Голосовые ресурсы | UNVERIFIED — права не подтверждены, решение владельца. |
| #9 XTTS fixture | BLOCKED (CPML-производный) — замена на не-CPML образец. |

**Итог:** из 18 findings закрыты (APPROVED): 3 finding ID (#7/#11, #12, #13). Evidence собран для 8 finding ID (#1-#4, #14, #15-#18). Остаются BLOCKED/UNVERIFIED: 5 finding ID (#5, #6, #8, #9, #10).

### 2.3. Фаза III — решения владельца

Создан очищенный OWNER_DECISIONS.md с 9 вопросами (D1-D9). D5/D10 объединены. D8/D9 переформулированы. Вопросы, на которые агент ответил самостоятельно, вынесены в LICENSE_EVIDENCE_RESULTS.md.

### 2.4. Фаза IV — E2E-матрица

Создана E2E_READINESS_MATRIX.md с 24 сценариями, разделёнными на 5 категорий (автоматизированные, текущий ПК, второй ПК, микрофон/аудио, игровая сессия). Аппаратный PASS не заявляется на основании unit-тестов.

### 2.5. Продуктовый состав

Создан PRODUCT_COMMERCIAL_SCOPE.md с сравнением минимального (MVP) и полного коммерческого состава. Рекомендация: промежуточный состав (MVP + Soundboard при положительном D2).

### 2.6. План выхода

Создан EXECUTION_ROADMAP.md с 4 группами задач (инженерные, решения владельца, аппаратное тестирование, финальная приёмка), критическими путями и оценкой времени (1-2 недели после решений владельца).

## 3. Что подтверждено первичными источниками

- Silero VAD: MIT (maintainer snakers4, Discussion #817, 2026-10-25).
- SentencePiece: Apache-2.0 (репозиторий) + Unicode-3.0 (UCD-данные).
- scipy sobol: Joe & Kuo 3-clause BSD (применима к данным).
- librosa intervals.msgpack: ISC (пакетная).
- Qwen mel_filters.npz: Apache-2.0 (пакетная, derived from librosa ISC).
- ZONOS3-Mini: MIT код + Apache-2.0 веса, remote code не нужен.
- MOSS-TTS-Realtime: Apache-2.0, remote code нужен по умолчанию.
- MOSS audio tokenizer: Apache-2.0, remote code нужен (ONNX альтернатива).
- XTTS-v2: CPML (BLOCKED).
- check_distribution.py: PASS (8/8) на текущем HEAD.

## 4. Какие findings закрыты и почему

- #7/#11 (Silero VAD): MIT подтверждён primary source (maintainer). Gate finding закрыт.
- #12 (librosa intervals): ISC — пакетная лицензия, нет отдельной. Gate finding закрыт.
- #13 (Qwen mel_filters): Apache-2.0 — пакетная лицензия, нет отдельной. Gate finding закрыт.

## 5. Какие остались и почему

- #5 (XTTS-v2): CPML BLOCKED — требуется решение владельца (D1).
- #6/#8/#10 (голосовые ресурсы): UNVERIFIED — права не подтверждены, требуется решение владельца (D2).
- #9 (XTTS fixture): CPML-производный — инженерная задача (замена), не требует решения владельца.
- #1-#4 (ZONOS3/MOSS): CONDITIONAL — evidence собран, требуется оформление + решение владельца (D3, D6).
- #14 (scipy sobol): UNVERIFIED → evidence собран — требуется добавить Joe & Kuo notice (инженерная задача + D9).
- #15-#18 (SentencePiece): UNVERIFIED → CONDITIONAL — evidence собран, требуется добавить Unicode NOTICE (инженерная задача + D8).

## 6. Изменения в коде

**Не вносились.** Sprint 22 — аналитически-документационный спринт. Изменения кода не производились (за исключением документации и создания доказательных материалов). Условия для изменений кода (точная первопричина, тест до/после, обоснование) не были применимы, т.к. инженерные задачи (E1-E11) не выполнялись в рамках этого спринта.

## 7. Тесты, реально выполненные

- `python tools/check_distribution.py --dist ../03-ТЕСТОВЫЙ-EXE/Auraloom` → PASS (8/8), exit 0.
- `python -m compileall -q app tools tests` → PASS (из Sprint 21, не повторялся; код не изменялся).
- `python -m unittest discover -s tests -q` → 733 OK, 1 skip (из Sprint 21; код не изменялся).
- `git diff --check` → PASS.

## 8. Проверки, не выполненные

- `ci_release_gate.py --commercial` не запускался повторно (код/профиль не изменялись; результат Sprint 21: FAIL 3/4).
- Аппаратное/E2E-тестирование не выполнялось.
- Первичные источники для голосовых ресурсов не исследовались (права владельца).
- ARCHITECTURE.md/TTS_ENGINES.md/TEST_PLAN.md не прочитаны полностью (лимит инструмента).

## 9. Решения, требующиеся от владельца

9 вопросов (D1-D9), см. OWNER_DECISIONS.md. Критичные для Gate: D1, D2, D3, D4, D6, D8, D9. Юридические/стратегические: D5. Организационные: D7.

## 10. Gate status

- **До Sprint 22:** FAIL (3/4) — apache-default PASS, xtts-gate PASS, commercial-profile PASS, commercial-bundle FAIL (18 findings).
- **После Sprint 22:** FAIL (3/4) — код/профиль не изменялись. Gate PASS не объявляется. Количество неопределённых findings уменьшено с 18 до 5 (плюс 8 с уточнённым evidence).

## 11. Branch и commit SHA

- Ветка: `sprint-22-commercial-blockers-resolution-2026-12-05`
- Commit (пакет): `a84152cc5fae5b1347ab9ec6639a7de6824e9706`.
- Base: `sprint-21-project-truth-and-commercial-readiness-2026-12-05`, commit `b5fef5daa71588e63629b120e85309a8bbeb1d3e`.

## 12. Доказательство, что main не изменён

- `origin/main` = `9fc19e499c0b03758f12fd04cb092099884f1f98` (не изменялся).
- Merge в main не выполнялся.
- Все изменения только в ветке `sprint-22-commercial-blockers-resolution-2026-12-05`.

## 13. Созданные документы

Каталог: `01-ПРОЕКТ/Documentation/AUDIT/COMMERCIAL_BLOCKERS_RESOLUTION_2026-12-05/`

1. BLOCKERS_STATUS.md
2. LICENSE_EVIDENCE_RESULTS.md
3. OWNER_DECISIONS.md
4. PRODUCT_COMMERCIAL_SCOPE.md
5. E2E_READINESS_MATRIX.md
6. EXECUTION_ROADMAP.md
7. SPRINT_22_REPORT.md

Обновлён: `Documentation/README.md`.
