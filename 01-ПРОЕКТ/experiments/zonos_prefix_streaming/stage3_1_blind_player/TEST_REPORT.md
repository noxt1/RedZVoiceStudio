# TEST_REPORT - Auraloom Blind Listening Player

Дата: 2026-12-10. Утилита проверялась на реальном пакете Stage 3.1 (B:),
только чтение; все сессии - во временных папках.

## Окружение

- Windows 11 Pro 10.0.26300 (Windows 11), Python 3.14.7,
  PySide6 6.12.0 / Qt 6.12.0, QtMultimedia (FFmpeg backend).
- Аудиовыходов: 8, по умолчанию `Razer Nari Ultimate - Game`.
- Пакет: 24 WAV (mono 16-bit 44.1 kHz, 1.5-6.2 с), 12 пар.
- Манифест SHA-256: `297690d7772c9a97defa1cb2306a105edb9f525aa5ba8814dcd89f07ecc945ef`
- Ключ SHA-256: `11453a2df1f412c26237f18c7a7ed8afbc1e6033b82f0b666f2755bab3b9156f`

## Команды

```bat
cd 01-ПРОЕКТ\experiments\zonos_prefix_streaming\stage3_1_blind_player
python -m compileall -q blindplayer blind_player.py tests
python -m unittest discover -s tests -v
python blind_player.py --check
cmd /c launch_player.bat --check
```

Итог: `compileall` - OK; **37 тестов - OK** (about 5 s);
`--check` - OK; запуск через `.bat` - OK (код возврата 0).

## Проверки по требованиям

| Проверка | Статус | Чем подтверждено |
|---|---|---|
| Ровно 24 WAV найдено | PASS | `TestPackValidation.test_pack_valid_exact_24_wav_12_pairs` |
| Ровно 12 валидных пар | PASS | там же; `pairs.csv` = 12 строк, 24 уникальных id |
| Целостность манифеста | PASS | ожидаемая SHA-256 манифеста; все 26 файлов сверены; подмена WAV/отсутствие файла/подмена манифеста ловятся (`test_tampered_*`, `test_missing_wav_detected`) |
| Ключ найден и проверен | PASS | `--check` («Ключ: найден и проверен»), `TestPackValidation.test_tampered_key_detected` |
| Порядок пар рандомизирован | PASS | `test_pair_order_is_a_permutation_and_seeded` (разные зёрна - разный порядок, одно зерно - тот же) |
| A/B рандомизированы | PASS | `test_ab_assignment_is_randomized_and_seeded` (обе ориентации X/Y встречаются) |
| Нет видимых Prefix/Baseline | PASS | `TestGui.test_listening_ui_never_leaks_origin`, `test_start_and_finish_pages_have_no_origin_labels`, `test_blind_csv_has_no_origin_information`, `test_session_json_contains_no_mode_names` |
| A и B воспроизводятся | PASS | `TestPlayer.test_play_switch_pause_replay_stop_volume_seek` - реальное воспроизведение обоих вариантов, позиция растёт |
| Переключение A/B | PASS | там же; источник меняется, вариант B активен |
| Нет одновременного воспроизведения | PASS | конструктивно один `QMediaPlayer`/`QAudioOutput`; тест проверяет единственный экземпляр плеера |
| Пауза/продолжение, стоп, повтор, перемотка, громкость | PASS | там же |
| Конец файла корректен | PASS | `test_end_of_file_and_error`: позиция = длительность, состояние `ended` |
| Понятная ошибка при неиграбельном файле | PASS | там же: русское сообщение, путь в него не попадает |
| Автосохранение | PASS | `TestPersistence.*`, `TestGui.test_form_edits_persist_and_restore` |
| Восстановление сессии без перемешивания | PASS | `test_restore_keeps_order_mapping_progress_and_partial_scores`, `test_seed_is_stored_once_and_restored`; резервная копия - `test_backup_recovery_when_primary_is_corrupt` |
| Незавершённая оценка не теряется | PASS | тот же тест: частичные оценки/комментарий после перезапуска на месте |
| Ключ не раскрывается раньше времени | PASS | `test_reveal_refused_early_and_unconfirmed`; `decoded_results.csv`/отчёт до подтверждения отсутствуют |
| Повреждённая сессия не перемешивается молча | PASS | `test_corrupt_session_is_not_silently_rerandomized` |
| Правильный отчёт после завершения | PASS | `test_finish_save_then_reveal`, `test_report_counts_and_disclaimers`, `test_skipped_scores_are_not_treated_as_positive`, `test_explicit_defects_listed`, `test_decoded_csv_never_overwritten`; сквозной сценарий через окно - `TestGui.test_full_flow_through_main_window` |
| SHA-256 источников не изменились | PASS | снимок SHA-256 пакета+ключа+манифеста до/после каждого класса тестов; значения совпадают с исходными |
| Масштабирование UI (100/150/200%) | PASS (программно) | `test_scaling_and_clean_exit`: окно строится при QT_SCALE_FACTOR 1/1.5/2, min-size ограничен |
| Длинный WAV | PASS | `test_long_wav_seek_and_stop`: синтетический 40-секундный WAV, перемотка на 30 с, стоп |
| Смена аудиоустройства | PASS | `test_output_device_switch`: переключение между реальными устройствами Windows и обратно |
| Без зависаний | PASS | все тесты уложились в ~5 с; GUI-smoke завершается по таймеру |
| Чистый выход | PASS | `test_scaling_and_clean_exit`: `app.exec()` возвращает 0, процесс завершается |

## Что не проверялось (ограничения)

- Живое прослушивание человеком: звук проверен программно (состояние плеера,
  позиция, конец файла), а не ушами. Ни один человек ещё не слышал пары.
- Визуальный осмотр интерфейса человеком: окно строится и работает offscreen;
  реальные шрифты/перекрытия на конкретном мониторе не проверены.
- Диалог показа ключа в сквозном тесте подтверждался автоматически.
- Кнопка «Выбрать папку пакета записей…» (нативный диалог) в тестах не открывалась.
- Громкость - это громкость `QAudioOutput`, а не системный уровень Windows.
- `QTest.qWait` с мультимедийным backend зависал на конце файла - тесты
  используют явный `processEvents()`-цикл; сам плеер не зависал.
- Оценки и отчёт: проверены на синтетических данных теста; реальных оценок
  пользователя пока нет.

## 2026-12-11 - версия 2.0.0 (переиспользуемый инструмент, JSON-экспорт)

Изменения: произвольное число пар и произвольные имена режимов; выбор
«не могу оценить»; отдельная отметка «фразы различаются / пара
недействительна»; JSON-экспорт `blind_results.json` / `decoded_results.json`
(с `hidden_mapping` только после показа ключа); сохранение сразу после каждой
оценки; `pair_number` и флаги в CSV/JSON.

Проверено в этот день (при активном memory-attribution прогоне, без запуска
плеера, GPU и реальных моделей):

```bat
python -m compileall -q blindplayer blind_player.py tests
python -m unittest -v test_blind_player.TestPackValidation TestGenericPack
    TestRandomization TestPersistence TestFlowAndReport TestGui
    test_blind_player.TestCli.test_check_mode
cmd /c launch_player.bat --check
```

- `compileall` - OK.
- **36 тестов - OK** (2,4 с), в том числе новые: произвольный пакет на 2 пары
  с режимами `engine_a`/`engine_b`, `cannot` + недействительная пара в JSON/CSV,
  JSON-экспорт после сохранения и после показа ключа, сохранение после каждой
  оценки, отсутствие утечек в blind JSON.
- `launch_player.bat --check` - код возврата 0; пакет 12 пар/24 WAV, ключ
  скрыт.

Не запускалось в этот день (остаётся на после hourly-прогона):
`TestPlayer` (реальное воспроизведение), `TestCli.test_launcher_check`,
`TestCli.test_scaling_and_clean_exit`, живой GUI-осмотр и ручное
прослушивание. Статус этих пунктов - `UNVERIFIED`, не PASS и не FAIL.
