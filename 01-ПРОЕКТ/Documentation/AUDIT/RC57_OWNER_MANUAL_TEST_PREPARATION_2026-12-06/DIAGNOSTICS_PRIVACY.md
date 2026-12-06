# Диагностика и приватность (RC5.7, 2026-12-06)

## Найденный архив

`%LOCALAPPDATA%\Auraloom\workspace\reports\Auraloom-Diagnostic-20261206-093853.zip`
(3773 Б, 06.12 09:38) — последний на момент аудита. Создан **до** установки
сборки с исправлениями, поэтому отражает прежнее поведение.

Состав: `report.json`, `pipeline-events.jsonl`, `environment.json`,
`redaction-summary.json`, `README.txt`, `diagnostics.log`.

Факты из архива:

- `report_schema_version = 2`, `verdict = FAIL`, `reason_code = MT_FAILED`,
  `failed_stage = MT_LOAD`, `status = FAILED`, процесс `RUNNING`.
- Инцидент: `stage = MT_LOAD`, `reason_code = spm_load_failed`,
  `error_chars = 4879`, `traceback_chars = 0`, поля кадров нет — это
  подтверждает, что архив собран старой сборкой.
- Этапы: `MT_LOAD FAILED`, остальные `NOT_REACHED`/`RUNNING`.
- В архиве нет `phrase_text`, `message_text`, `translation_text`,
  `live_engine.log`; текстов речи, переводов и аудио нет.
- `settings.json` встречается только как название правила в
  `redaction-summary.json.removed`, а не как файл.

## Проверка текущего кода

`tools/diagnostics_core.py`:

- строгий allow-list событий; текстовые поля (`text`, `ru`, `es`,
  `transcript`, `translation`, `phrase_text`, `message_text`, `error`,
  `traceback`) сохраняются только как `{"chars": N}`;
- `traceback` дополнительно даёт `frames` (файл, строка, функция);
- `redact_text` убирает Windows/POSIX-пути, e-mail и секреты
  (`sk-`, `hf_`, `ghp_`, `bearer/token/api_key/...`);
- `build_report` пишет `diagnostics.log` из уже очищенных событий, сырые
  логи не читает.

## Найденный и исправленный дефект

В production-пути `error_fields()` traceback редактировался **до**
извлечения кадров, поэтому в кадре оставалось `<путь пользователя>` вместо
имени файла — место отказа найти было нельзя. Теперь кадры снимаются с
исходного traceback (наружу только basename, строка, функция), а
`sanitize_event` повторно валидирует их allow-list-ом. Регрессионный тест:
`test_error_fields_keep_real_frame_file`.

Синтетический ZIP после исправления:

```
FRAMES: [{'file': 'synthetic_zip.py', 'line': 23, 'func': '<module>'},
         {'file': 'synthetic_zip.py', 'line': 19, 'func': 'outer'},
         {'file': 'synthetic_zip.py', 'line': 15, 'func': 'inner'}]
LEAK_SPEECH: False   LEAK_PATH: False   HAS_FRAME_IN_ZIP: True
```

## Тесты приватности

- `tests/test_privacy_allowlist.py` — 5 тестов: маркеры речи/секретов/путей
  не попадают в реальный ZIP; вложенные словари и списки не обходят
  allow-list; имена устройств только при согласии.
- `tests/test_diagnostics.py` — 28 тестов, включая сценарии отказов и
  проверку кадров.

## Ограничения

- Свежий ZIP из **установленной** сборки после этих правок не собирался:
  для этого нужно запустить приложение (запрещено на основном ПК).
- Проверка выполнена на синтетическом ZIP, собранном текущим кодом.
- Сбор отчёта не останавливает Engine: это подтверждено кодом
  (`app/diagnostics.py` пишет в рабочем потоке) и тестами; вживую не
  воспроизводилось.
