# Auraloom Sprint 1 — Stabilization of Tests and CI

## Исходное состояние

- Ветка: `fix/rc54-mt-download-root-cause-2026-12-04`
- HEAD: `97326adc2a9505769fe3c5a3d5dddf3a832ec4f5`
- Рабочее дерево до изменений: чистое, кроме незакоммиченных отчётов аудита в `Documentation/AUDIT/DEEP_AUDIT_2026-12-04/`
- Remote: `origin https://github.com/noxt1/RedZVoiceStudio.git`
- Локальная ветка опережает `origin/main` на 149 коммитов; push/merge не выполнялись.

## Прочитанные документы

- `README.md` (корень), `AGENTS.md`
- `01-ПРОЕКТ/Documentation/README.md`
- `01-ПРОЕКТ/Documentation/AI_HANDOFF.md`
- `01-ПРОЕКТ/Documentation/TEST_PLAN.md` (поиск тестовых контрактов)
- `01-ПРОЕКТ/Documentation/ARCHITECTURE.md` (поиск статусов)
- `01-ПРОЕКТ/.github/workflows/development-ci.yml`
- Исходники: `tools/build_kit.py`, `tools/model_registry.py`, `tools/live_translate.py`, `app/qtapp/live_engine.py`
- Тесты: `tests/test_build_retention.py`, `tests/test_model_download.py`, `tests/test_model_manager_states.py`

## Найденные причины

### 1. CI: временные каталоги на разных дисках

`validate_ephemeral()` использовал `os.path.commonpath([real, temp])` и `os.path.commonpath([real, repo])`. На Windows-раннере GitHub репозиторий и системный temp могут лежать на разных дисках, поэтому `commonpath` бросает `ValueError`. В исходной реализации этот `ValueError` обрабатывался как некорректный путь, из-за чего разрешённый внешний временный каталог на другом диске отклонялся.

Исправление: проверка принадлежности вынесена в `_path_contains()`, где `ValueError` от `commonpath` трактуется как «путь не внутри parent», а не как ошибка ввода. Относительные пути и symlink уже разрешаются через `realpath(abspath(path))` до проверки.

### 2. Установленность модели

`model_registry.installed()` требует в snapshot `config.json` и непустые весы. Тест `test_installed_model_is_not_downloaded_again` создавал только `model.safetensors` без `config.json`, поэтому модель считалась неустановленной, `_repo_ready()` возвращал False, и загрузка шла через `CONNECTING/DOWNLOADING`.

Исправление принято по варианту A: fixture приведена к реальной структуре установленного HF-снапшота (`config.json` + непустые веса). Требование `config.json` не ослаблено.

## Изменённые файлы

- `tools/build_kit.py` — безопасная проверка путей в `validate_ephemeral()`.
- `tests/test_build_retention.py` — регрессионные проверки путей (относительный путь, корень репозитория, symlink, разные диски, нормализация, пограничные пути).
- `tests/test_model_download.py` — fixture установленной модели приведена к контракту (`config.json` + веса).
- `tests/test_model_manager_states.py` — добавлен класс `EngineStatusRegressionTests` (8 сценариев статусов Engine/моделей).
- `Documentation/README.md`, `Documentation/AI_HANDOFF.md` — синхронизированы числа тестов.
- `Documentation/AUDIT/SPRINT_1_STABILIZATION/SPRINT_1_REPORT.md` — этот отчёт.

## Добавленные тесты

- `test_ephemeral_rejects_relative_path_into_repository`
- `test_ephemeral_rejects_repo_root_itself`
- `test_ephemeral_rejects_symlink_into_repository`
- `test_ephemeral_handles_cross_drive_paths`
- `test_ephemeral_rejects_empty_and_non_temp_paths`
- `EngineStatusRegressionTests` (8 тестов: старт/загрузка компонентов, MT не установлен, ошибка MT, восстановление ERROR→READY, неожиданный выход процесса, обновление GUI после error/ready, отсутствие ложного общего READY).

## Результаты тестов

- `python -m compileall app tools tests`: PASS, exit 0.
- `python tools/run_tests.py core`: PASS, 341 тестов, 0 failures, 1 skip.
- `python tools/run_tests.py ui`: PASS, 304 теста, 0 failures, 0 skips.
- `python tools/run_tests.py models`: SKIP, 0 тестов, 1 skip (нет `torch`/весов в окружении Python 3.14).
- `python -m unittest discover -s tests`: PASS, 645 тестов, 1 skip.
- `python tools/ci_release_gate.py --policy-only`: PASS, 2/2.

Причины skip:

- `tests.test_translation_completeness.TranslationCompletenessTest`: нет `torch`/`transformers` в Python 3.14; model-backed проверка требует Python движка с весами.
- `tests.test_preflight.RunChecksTest.test_no_engine_skips_torch`: ожидаемый skip без движка.

ResourceWarning:

- core: `gc: 53 uncollectable objects at shutdown`.
- ui: `gc: 24 uncollectable objects at shutdown`.

Эти предупреждения не вызывают падений и связаны с PySide6/GC; в рамках спринта не исправлялись.

Временные файлы: unittest создаёт temp-каталоги и очищает их через `TemporaryDirectory`/`shutil.rmtree(ignore_errors=True)`; постоянных артефактов сборки не создавалось.

## Проверка CI

Проверен `.github/workflows/development-ci.yml`:

- runner: `windows-latest`;
- Python 3.12;
- зависимости: `numpy soundfile PySide6`;
- core и ui запускаются через `tools/run_tests.py`;
- policy-only через `ci_release_gate.py --policy-only`;
- model-backed тесты намеренно пропускаются в CI с причиной.

Предупреждение для отдельной задачи: Actions используют `actions/checkout@v4` и `actions/setup-python@v5`, которые сейчас предупреждают о Node 20; обновление до Node 24 не выполнялось, так как не является непосредственной причиной сбоя.

## Оставшиеся ограничения

- RC5.7 не проверена на втором ПК с кириллическим профилем.
- Model-backed тесты не запускались из-за отсутствия torch/весов.
- Лицензионные блокеры (XTTS-v2 CPML, 18 голосовых WAV) не затрагивались.

## Статус

- PASS — все обязательные критерии спринта выполнены.
- Commit SHA: заполняется после создания коммита.
PY
echo done