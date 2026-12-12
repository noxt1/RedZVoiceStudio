# Auraloom Deep Audit — Action Plan

## P0 — блокеры коммерческого распространения

| # | Проблема | Доказательство | Решение | Сложность |
|---|---|---|---|---|
| 1 | XTTS-v2 CPML | `Documentation/LEGAL/MODEL_LICENSES.md`, `tools/release_policy.py` | получить разрешение Coqui или исключить XTTS из коммерческой сборки | M |
| 2 | Голосовые подсказки UNVERIFIED | `voices/prompts/manifest.json`, app.zip содержит 18 WAV | получить разрешение или удалить/заменить WAV | S/M |
| 3 | RC5.7 не проверена на втором ПК | diagnostic archive, commit `97326ad` | запустить на кириллическом профиле и сохранить архив | M |

## P1 — стабильность и качество

| # | Проблема | Доказательство | Решение | Сложность |
|---|---|---|---|---|
| 4 | Падающий тест model download | `tests/test_model_download.py`, `tools/model_registry.py` | согласовать критерий `installed()` и fixture | S |
| 5 | CI красный | GitHub Actions run `47322726218` | исправить `validate_ephemeral` для разных дисков | S |
| 6 | Remote main отстаёт | git diff 149 commits | решить стратегию публикации веток/PR | M |
| 7 | Нет UI Third-party notices | `DISTRIBUTION_COMPLIANCE.md` | добавить экран и ссылку на Qt sources | M |

## P2 — технический долг

| # | Проблема | Доказательство | Решение | Сложность |
|---|---|---|---|---|
| 8 | Документация устаревает | README 2026-12-03 vs RC5.7 | обновить версии и проверенные состояния | M |
| 9 | Нет model-backed CI | `run_tests.py models` | отдельный runner с engine и весами | L |
| 10 | Исторические ветки и PR | git branch list | архивировать/закрыть старые | S |

## P3 — улучшения

- Обновить Actions на Node 24.
- Добавить soak-тест.
- Улучшить очистку temp-файлов.
- Синхронизировать количество тестов в документации.

## Рекомендуемый порядок

1. Проверить RC5.7 на целевом ПК.
2. Закрыть XTTS и WAV блокеры.
3. Исправить CI и падающий тест.
4. Обновить GitHub state и документацию.
5. Добавить UI notices и soak-тесты.
