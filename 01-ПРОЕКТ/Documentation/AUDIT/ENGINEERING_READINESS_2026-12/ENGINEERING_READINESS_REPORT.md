# Engineering Readiness Report — Auraloom

Дата: 2026-12-05. Ветка: `fix/rc54-mt-download-root-cause-2026-12-04`. HEAD: `5d05737be8100db2b01fd33e99fba3ff7d29ab77` (Sprint 11). Рабочая копия: `C:/Users/cyril/Downloads/123/redz_mx_soundboard`.

## 1. Что реально проверено

- `git status`: только два неотслеживаемых каталога аудита (`DEEP_AUDIT_2026-12-04/`, `STORAGE_CLEANUP_2026-12-05/`); исходники не изменены до этого спринта.
- `python -m compileall -q app tools tests`: PASS (exit 0).
- `python -m unittest discover -s tests -q`: PASS — **732 теста, 1 skip**, 22.9 с.
- `ci_release_gate.py --bundle ../03-ТЕСТОВЫЙ-EXE/Auraloom` (обычный): **FAIL 3/4** — `steam-marker` не найден (ожидаемо для тестового профиля без маркера).
- `ci_release_gate.py --commercial --policy-only`: **PASS 3/3**.
- `ci_release_gate.py --commercial --bundle ../03-ТЕСТОВЫЙ-EXE/Auraloom`: **FAIL 3/4** — `commercial-bundle`: 745 замечаний (компоненты без проверяемых доказательств, UNVERIFIED/BLOCKED в составе).
- `check_engine_licenses.py --engine C:/Users/cyril/AppData/Local/Auraloom/engine`: 142 пакета, 1 GPL (`piper_tts` 1.8.0) — это установленная пользовательская копия движка, не бандл.
- `tests.test_gate_adversarial` + `test_commercial_profile` + `test_release_gate`: 81 тест, OK.

## 2. Архитектура и контракты

- Путь GUI → Live Client → Engine → ASR → MT → TTS → audio output прослеживается по коду (`app/qtapp/live_engine.py`, `tools/live_translate.py`, `app/mic_bridge.py`, `app/cable.py`).
- IPC: JSON-lines через stdin/stdout; контракты покрыты `test_protocol_report`, `test_bridge_monitor`, `test_engine_monitor`.
- MT cyrillic-path: обработан через 8.3 short path / staging (`tools/live_translate.py`, `tools/model_registry.py`); покрыто `test_spm_unicode_path`.
- Диагностический ZIP: allow-list проверяется `test_privacy_allowlist`; экспорт не должен падать приложение (тесты `test_report_export_subprocess`).
- Engine restart / cancel: покрыто частично (`test_realtime_pipeline`, `test_latency_and_stop`).

## 3. Тесты

- Всего: 732 (discover). 1 skip.
- Пропуски: 1 (условие запуска — см. `TEST_COVERAGE_STATUS.md`).
- Тесты с заглушками: MT-цепочки используют mock-эффекты в отдельных тестах; реальное поведение проверяется `test_mt_chain_integrity`, `test_mt_quality`.
- Требуют GPU/модели/железо: см. `KNOWN_LIMITATIONS.md`.

## 4. Сборка

- Полный цикл `source → app.zip → engine.zip → kit → installer` не пересобирался в этом спринте (дисковое пространство освобождено, но перезапись `Auraloom-Current` запрещена до успешной временной проверки).
- Политика ротации: `BUILD_RETENTION.md`, `tools/build_retention.py`, 9 тестов OK.
- `packaging_rules.py` и `test_packaging_rules` присутствуют.

## 5. Release Gate

- Обычный режим: 3/4 PASS на тестовом бандле (steam-marker отсутствует — ожидаемо).
- Commercial режим: profile PASS, bundle FAIL (745 замечаний). Основные причины:
  - CONDITIONAL-компоненты без проверяемых доказательств (zonos3-mini, zonos3-mini-hf, moss-*).
  - APPROVED TTS без проверяемых доказательств (qwen3-tts-*).
  - UNVERIFIED/BLOCKED компоненты в составе (voice-prompts-legacy-18wav, player-mp3, tts_ref, XTTS fixture).
- Известные обходы (Sprint 8) закрыты кодом Sprint 9; adversarial-тесты (42) зелёные.

## 6. Лицензии

- Матрица: 216 компонентов (151 VERIFIED, 62 VERIFIED_WITH_OBLIGATIONS, 1 BLOCKED, 1 UNVERIFIED, 1 N/A) — по ROADMAP.
- Блокеры коммерческого выпуска: XTTS-v2 (CPML, BLOCKED), 18 WAV prompts (UNVERIFIED), 132 MP3 (UNVERIFIED), tts_ref (UNVERIFIED), XTTS fixture (BLOCKED).
- Piper удалён из продукта; `piper_tts` может оставаться в пользовательской установленной копии движка (GPL) — не в бандле.

## 7. Диагностика и приватность

- `test_privacy_allowlist` PASS.
- Экспорт ZIP не должен собирать речевое содержимое; allow-list проверяется автоматически.

## 8. Установщик и обновление

- Реальный запуск Windows Setup в этом окружении не выполнялся (нет чистой VM). Обозначено как непроверенное.
- Код установщика и `shortcuts.py` присутствуют; тесты `test_setup_services` PASS.

## 9. Известные ограничения

- См. `KNOWN_LIMITATIONS.md`.
- Аппаратное тестирование (микрофон, VB-CABLE, игра, PTT в фокусе игры) не выполнялось и не может быть выполнено агентом.

## 10. Что можно считать готовым к аппаратному тестированию

- Базовый код компилируется, тесты зелёные, контракты IPC описаны, диагностический экспорт приватен.
- Не готово к коммерческому распространению: остаются BLOCKED/UNVERIFIED компоненты в составе поставки.
