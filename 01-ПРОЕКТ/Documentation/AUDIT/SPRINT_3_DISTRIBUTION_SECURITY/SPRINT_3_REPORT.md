# Sprint 3 — безопасность диагностики и надёжность распространения

Дата: 2026-12-04  
Ветка: `fix/rc54-mt-download-root-cause-2026-12-04`  
HEAD до коммита: `a3ef2f0`  
Python: 3.14.7

## 1. Краткое резюме

Проведён аудит четырёх областей: диагностический ZIP, временные файлы загрузки моделей, исполнение удалённого кода моделей (`trust_remote_code`), полнота third-party notices и процесс установки/обновления.

Подтверждённые результаты:

- диагностический ZIP формируется только по строгому allow-list; сырые логи, фразы, пути пользователя и секреты в архив не попадают;
- найден и исправлен небольшой дефект редактирования путей Windows, записанных через прямой слеш;
- добавлена очистка остаточных `auraloom_dl_*` файлов после аварийного завершения движка;
- `trust_remote_code=True` используется только для ZONOS3-Mini; конкретная ревизия модели в коде не закреплена, это остаётся риском;
- third-party notices дополнены MOSS runtime и VB-CABLE;
- полный end-to-end тест установщика/обновления на отдельном ПК не выполнялся; выводы по установщику сделаны по коду и статическим проверкам.

XTTS-v2 и 18 WAV по-прежнему остаются `BLOCKED` / `UNVERIFIED`; в рамках спринта они не объявлялись разрешёнными.

## 2. Аудит диагностических архивов

Проверен путь:

- `app/diagnostics.py::Diagnostics.build()` → `core.build_report()`;
- `tools/diagnostics_core.py::build_report()`;
- `sanitize_event()`, `_safe_value()`, `_safe_environment()`, `_safe_config()`;
- `redact_text()`, `_pseudonymise_devices()`;
- чтение логов через `read_log_tail()`.

Что попадает в архив:

- `report.json`, `pipeline-events.jsonl`, `environment.json`, `redaction-summary.json`, `README.txt`, `diagnostics.log`;
- только события из кольцевого буфера, прошедшие allow-list;
- очищенное окружение: версии, ОС, CPU/RAM/GPU, безопасная конфигурация, состояние процесса.

Что не попадает:

- аудио, полные фразы и переводы;
- сырые `diagnostics.log`, `live_engine.log`;
- `settings.json`, токены, пароли, переменные окружения;
- абсолютные пути пользователя, имя пользователя, hostname;
- веса и кэш моделей, история, образцы голоса;
- имена устройств без явного согласия.

## 3. Таблица рисков утечки данных

| Риск | Где мог проявиться | Статус | Комментарий |
|---|---|---|---|
| Текст фраз/переводов | `text`, `ru`, `es`, `error`, `traceback` | Исправлено ранее / подтверждено | В отчёт попадает только длина (`chars`) |
| Вложенные словари/списки | `meta`, `error`, `traceback` | Подтверждено | `_safe_value()` не рекурсивно пропускает произвольные объекты |
| Неизвестные ключи | произвольные поля событий | Подтверждено | Неизвестные ключи отбрасываются |
| Имена аудиоустройств | `device`, `input_device`, `output_device` | Подтверждено | Без согласия псевдонимизируются/удаляются |
| Пути Windows | `error`, `traceback`, конфиг | Исправлено в этом спринте | Прямые и обратные слеши редактируются |
| E-mail | тексты ошибок | Подтверждено | `_EMAIL` заменяет на `<почта>` |
| Секреты | тексты ошибок | Подтверждено | `_SECRET_PATTERNS` заменяет токены/ключи/пароли |
| Сырые логи | `diagnostics.log`, `live_engine.log` | Подтверждено | В ZIP не включаются, даже если существуют на диске |
| `settings.json` | отчёт | Подтверждено | Не включается |

## 4. Тесты на фиктивных секретах

Проверены:

- `tests/test_privacy_allowlist.py` — строгий allow-list, вложенные объекты, списки, переменные окружения, имена устройств;
- `tests/test_diagnostics.py` — фразы, пути, e-mail, токены, сырые логи;
- новый тест `test_windows_path_with_forward_slashes_redacted` — путь `C:/Users/secretuser/app.py` не попадает в ZIP.

Реальные пользовательские секреты в тестах не использовались. Все тесты пройдены.

## 5. Временные файлы и аварийная очистка

Проверены сценарии жизненного цикла:

1. Успешная загрузка — `auraloom_dl_{stamp}.jsonl/.err` удаляются в `finally`.
2. Ошибка загрузки — удаляются в `finally`, сообщение об ошибке берётся из `.err`.
3. Отмена пользователем — процесс завершается, файлы удаляются в `finally`.
4. Завершение Engine во время операции — если процесс убит, `finally` не выполняется, файлы могут остаться.
5. Принудительное завершение приложения — аналогично п. 4.
6. Повторный запуск после аварии — добавлена очистка старых `auraloom_dl_*` при запуске движка.

Добавлено:

- `cleanup_stale_download_temps()` в `tools/live_translate.py`;
- вызов при старте движка;
- `tests/test_temp_cleanup.py`.

Что сохраняется для диагностики:

- `workspace/logs/diagnostics.log`, `report_*.txt`, отчёты Voice Studio;
- пользовательские данные `%LOCALAPPDATA%\Auraloom\workspace`.

Что удаляется:

- `auraloom_dl_*.jsonl/.err` старше 1 часа;
- `phrases_payload_*.json` после успешной задачи;
- временный `.reference-*.wav` при ошибке сборки reference;
- staging `.staging` установщика в `finally`.

Ограничение: очистка старых временных файлов выполняется только при следующем запуске движка; файлы активной загрузки не удаляются.

## 6. Проверка `trust_remote_code`

Использование:

- `tools/tts_backends.py::Zonos3Backend.load()` вызывает `AutoModel.from_pretrained(..., trust_remote_code=True)` для `Zyphra/ZONOS3-Mini-hf`;
- `tools/moss_tts_worker.py` использует `trust_remote_code=True` для кодека MOSS;
- XTTS, Qwen3-TTS, MOSS основной адаптер не используют `trust_remote_code` для весов через `transformers` в основном процессе.

Установлено:

- сторонний код исполняется только для ZONOS3-Mini (и кодека MOSS в отдельном воркере);
- модели Apache-2.0, ревизии SHA зафиксированы в документации;
- в коде ревизия не передаётся в `from_pretrained`, используется локальный снапшот кэша или текущая версия репозитория;
- подмена кода возможна при повреждении кэша или при загрузке без локального снапшота.

Рекомендация: закрепить ревизию в `ENGINE_SPECS` и передавать `revision=` в `from_pretrained`, а также проверять локальный снапшот по SHA. В рамках спринта механизм не отключался, чтобы не сломать работу модели.

## 7. Third-party notices

Состояние:

- `Documentation/LEGAL/THIRD_PARTY_NOTICES.md` и `voices/THIRD-PARTY-NOTICES.md` существуют;
- уведомления входят в `LICENSES/` комплекта, проверяются `check_distribution.py`;
- в этом спринте дополнены MOSS runtime и VB-CABLE;
- XTTS-v2 и 18 WAV остаются `BLOCKED` / `UNVERIFIED` и не включены в список подтверждённых прав.

Открытый пункт:

- экран «О программе / Third-party notices» в интерфейсе пока отсутствует; тексты уведомлений доступны в `LICENSES/THIRD_PARTY_NOTICES.md`.

## 8. Установщик и обновление

Проверено по коду:

- `tools/installer/install.py` сохраняет пользовательские данные (`%LOCALAPPDATA%\Auraloom\workspace`) и не трогает их;
- движок не переписывается, если совпадает подпись (`.auraloom-engine.sig`);
- старый Engine закрывается через `_close_running()` перед заменой;
- создаётся резервная копия `app/` и `install.json`;
- при ошибке выполняется `_restore()`;
- paths обрабатываются через `os.path.abspath`, Python корректно работает с кириллицей;
- временная staging-папка удаляется в `finally`.

Ограничения:

- полный end-to-end тест установки/обновления на отдельном ПК/VM не выполнялся;
- резервная копия включает `app/`, но не весь `engine/`;
- прерывание процесса между `_rm(app_dst)` и `os.replace()` может потребовать ручного восстановления из `.backup`;
- `_close_running()` использует PowerShell и путь с одинарными кавычками; путь с апострофом не проверялся.

## 9. Исправленные дефекты

1. `tools/diagnostics_core.py`: редактирование Windows-путей с прямым слешем (`C:/Users/...`).
2. `tools/live_translate.py`: очистка остаточных `auraloom_dl_*` после аварийного завершения.
3. `voices/THIRD-PARTY-NOTICES.md`: дополнены MOSS runtime и VB-CABLE.
4. Тесты: `tests/test_diagnostics.py`, `tests/test_temp_cleanup.py`.

## 10. Результаты тестирования

| Проверка | Результат |
|---|---|
| `python -m compileall app tools tests` | PASS, exit 0 |
| Целевые тесты диагностики | PASS |
| Целевые тесты временных файлов | PASS |
| Целевые тесты загрузки моделей | PASS, включены в discover |
| `python tools/run_tests.py core` | PASS, 341 OK, 1 skip |
| `python tools/run_tests.py ui` | PASS, 304 OK |
| `python tools/run_tests.py models` | PASS, 0 OK, 1 skip |
| `python -m unittest discover -s tests` | PASS, 647 OK, 1 skip |
| `python tools/ci_release_gate.py --policy-only` | PASS, 2/2 |

SKIP не считается PASS. Model-backed тесты пропущены из-за отсутствия torch/весов в окружении проверки, как и в Sprint 1/2.

## 11. Оставшиеся риски и ограничения

- Реальный GitHub CI не запускался.
- `ResourceWarning` (53 core, 24 ui) не исправлялись.
- Полный installer/update end-to-end не проверялся на втором ПК.
- `trust_remote_code` для ZONOS3 не закреплён по ревизии.
- XTTS-v2 и 18 WAV остаются неразрешёнными для коммерческой поставки.
- Экран third-party notices в UI отсутствует.

## 12. Изменённые файлы

- `01-ПРОЕКТ/tools/diagnostics_core.py`
- `01-ПРОЕКТ/tools/live_translate.py`
- `01-ПРОЕКТ/tests/test_diagnostics.py`
- `01-ПРОЕКТ/tests/test_temp_cleanup.py`
- `01-ПРОЕКТ/voices/THIRD-PARTY-NOTICES.md`
- `01-ПРОЕКТ/Documentation/AUDIT/SPRINT_3_DISTRIBUTION_SECURITY/SPRINT_3_REPORT.md`

## Готовность к следующему этапу

Проект готов к следующему этапу с ограничениями. Требуют проверки на втором ПК:

1. Полная установка и обновление через `Auraloom-Setup.exe` на чистой Windows.
2. Поведение при прерывании обновления и восстановление из `.backup`.
3. Пути с кириллицей в `%LOCALAPPDATA%` и в каталоге установки.
4. Поведение после принудительного завершения приложения и повторного запуска (очистка `auraloom_dl_*`).
5. Работа `trust_remote_code` модели ZONOS3 при отсутствии сети.