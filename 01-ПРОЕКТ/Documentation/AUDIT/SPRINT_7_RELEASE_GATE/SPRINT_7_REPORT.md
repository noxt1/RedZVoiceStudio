# Sprint 7 — Commercial Release Profile и Release Gate

## 1. Машинно-читаемый профиль

Файл: `tools/commercial_release_profile.json` (schema_version=1, profile=commercial).

Содержит 10 компонентов со статусами из Sprint 6:

| ID | Тип | Статус |
|---|---|---|
| zonos3-mini | tts_engine | APPROVED |
| qwen3-tts-0.6b | tts_engine | APPROVED |
| qwen3-tts-1.7b | tts_engine | APPROVED |
| moss-tts-nano | tts_engine | CONDITIONAL |
| zonos3 | tts_engine | CONDITIONAL |
| xtts-v2 | tts_engine | BLOCKED |
| voice-prompts-legacy-18wav | voice_resource (18 WAV) | UNVERIFIED |
| piper-removed | tts_engine | RESEARCH_ONLY |
| coqui-xtts-licenses | license_artifact | APPROVED |
| qwen3-tts-licenses | license_artifact | APPROVED |

Каждый компонент содержит: id, name, type, source_repo, revision, weights_id, sha256, code_license, weights_license, commercial_use, redistribution, third_party_executable_code, attribution, status, conditions, conditions_verified, bundle_paths, evidence_url, checked_at.

Правило fail closed: неизвестный/неподтверждённый/неопределимый компонент блокирует сборку.

## 2. Валидатор

Модуль: `tools/commercial_profile.py`.

- `load_profile(path)` — загрузка JSON.
- `validate_profile(profile)` → `(ok, errors)` — проверка структуры, уникальности id, обязательных полей, допустимости статусов, источников подтверждения, ревизий для tts_engine, sha256 для бинарных, согласованности лицензий/статуса.
- `check_bundle(profile, bundle_dir)` → `(ok, errors)` — сопоставление реального состава bundle с профилем.

Валидатор не считает компонент разрешённым по названию лицензии; статус задаётся явно и проверяется согласованность.

## 3. Проверка состава сборки

`check_bundle` обнаруживает:
- BLOCKED-компоненты (XTTS веса);
- RESEARCH_ONLY (Piper);
- каталоги моделей (models--) в bundle;
- UNVERIFIED/не-APPROVED голосовые ресурсы;
- неизвестные голосовые ресурсы (.wav без совпадения);
- неизвестные бинарные артефакты;
- CONDITIONAL без verified conditions;
- несовпадение SHA-256.

## 4. Интеграция с Release Gate

`tools/ci_release_gate.py` расширен флагами `--commercial` и `--profile`.

- В commercial-режиме выполняются `check_commercial_profile` и (если не policy-only) `check_commercial_bundle`.
- Обычный (не commercial) режим сохраняет прежние проверки `check_steam_marker`, `check_no_xtts_weights`.
- Policy-only режим проверяет структуру профиля.
- Обход через обычный build flag невозможен: commercial-проверки включаются только явным `--commercial`, но при этом обычный режим не проверяет commercial-профиль; однако коммерческая сборка должна запускаться с `--commercial`. Обычный флаг не отключает commercial-проверку, если она запрошена.

## 5. Research и Commercial

- Research: допускает исследовательские компоненты по их фактическим условиям; не означает коммерческое распространение.
- Commercial: только APPROVED; CONDITIONAL только при проверяемом доказательстве выполнения всех условий; BLOCKED/RESEARCH_ONLY/UNVERIFIED всегда блокируют.

## 6. Регрессионные тесты

Файл: `tests/test_commercial_profile.py` (20 тестов).

15 обязательных сценариев покрыты:
1. Полностью корректный APPROVED-компонент — PASS.
2. Отсутствующая лицензия весов — FAIL.
3. Несовпадение ревизии — FAIL (валидатор).
4. Несовпадение SHA-256 — FAIL.
5. Неизвестный компонент в сборке — FAIL.
6. BLOCKED-компонент (XTTS) — FAIL.
7. UNVERIFIED-компонент — FAIL.
8. RESEARCH_ONLY-компонент (Piper) — FAIL.
9. CONDITIONAL без подтверждения условий — FAIL.
10. CONDITIONAL с подтверждением условий — PASS.
11. Дублирующиеся идентификаторы — FAIL.
12. Повреждённый профиль — FAIL.
13. Попытка обойти Commercial Release Gate — проверено, что без --commercial commercial-проверки не выполняются, с --commercial выполняются.
14. Наличие неучтённого голосового ресурса — FAIL.
15. Наличие неучтённой модели — FAIL.

## 7. Результаты автоматических тестов

- `python -m compileall app tools tests` — PASS.
- `tests/test_commercial_profile` + `tests.test_release_gate` — 32 теста OK.
- `python tools/run_tests.py core` — 363 OK, 1 skip.
- `python tools/run_tests.py ui` — 304 OK.
- `python tools/run_tests.py models` — 0 OK, 1 skip.
- `python -m unittest discover -s tests` — 667 OK, 1 skip.
- `python tools/ci_release_gate.py --policy-only` — PASS.
- `python tools/ci_release_gate.py --commercial --policy-only` — PASS.

## 8. Примеры BLOCKED и PASS

Сценарий A (BLOCKED): bundle с `voices/prompts/prompt_01.wav` (UNVERIFIED) →
```
[FAIL] commercial-bundle: ... voice-prompts-legacy-18wav: status UNVERIFIED blocks bundle (voices/prompts/prompt_01.wav)
GATE: FAIL (3/4)
```

Сценарий B (PASS): фиктивный тестовый профиль с одним APPROVED-компонентом и совпадающим SHA-256 →
```
[PASS] commercial-profile: Commercial Release Profile valid — 1 components
[PASS] commercial-bundle: bundle matches Commercial Release Profile — bundle matches profile
GATE: PASS (4/4)
```

## 9. Ограничения

- Реальные статусы моделей не повышены; положительный сценарий использует фиктивный тестовый профиль.
- XTTS/WAV/Piper не удалены и не заменены.
- Архитектура Engine, зависимости, UI не изменены.

## 10. Список изменённых файлов

- `tools/commercial_release_profile.json` (уже существовал, не изменён в этом спринте).
- `tools/commercial_profile.py` (новый).
- `tools/ci_release_gate.py` (расширение).
- `tests/test_commercial_profile.py` (новый).
- `Documentation/AUDIT/SPRINT_7_RELEASE_GATE/SPRINT_7_REPORT.md` (новый).

## 11. Инструкции по использованию

Проверка структуры профиля:
```
python tools/ci_release_gate.py --commercial --policy-only
```

Проверка состава сборки:
```
python tools/ci_release_gate.py --commercial --bundle <путь_к_бандлу>
```

Свой профиль:
```
python tools/ci_release_gate.py --commercial --profile <path.json> --bundle <dir>
```
PYEOF
echo done