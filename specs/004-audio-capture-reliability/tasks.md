# Tasks 004 — захват и выход в кабель

## Жизненный цикл захвата

- [x] T001 `set_capture_device` не падает без `_loopback_capture`, пытается
      создать его и возвращает `(ok, message)`.
      Доказательство: `test_set_capture_device_without_capture_is_reported`.
- [x] T002 `get_capture_devices(mode)` больше не меняет режим: список строится
      чистой `_capture_entries(mode)`.
      Доказательство: `test_reading_devices_does_not_change_mode`.
- [x] T003 Обновление списка сохраняет устройство по имени, а не по индексу.
      Доказательство: `test_refresh_keeps_selected_device_by_name`.
- [x] T004 Пропавшее устройство не подменяется молча.
      Доказательство: `test_missing_device_is_not_replaced_silently`.
- [x] T005 Выбор переживает перезапуск: `workspace/last_capture.json`
      (режим + имя), восстановление при пустом выборе.
      Доказательство: `test_capture_choice_survives_restart_by_name`.
- [x] T006 `stop_capture` останавливает поток и при снятом флаге; повторный
      start не создаёт второй поток (существующий тест
      `test_no_double_capture_stream`).
      Доказательство: `test_stop_capture_stops_stream_even_if_flag_is_clear`.

## Лимитер выхода в кабель

- [x] T007 Проверить фактическое место ограничения: `_emit_chunk` в коде нет,
      смесь ограничивает `mic_bridge._soft_limit`. Handoff описывал устаревший
      код.
- [x] T008 Замер перегруза: асимптота 1.0 давала 155 отсчётов ≥ 0.9999 при
      ×4 на речи и 1584 клипованных int16 на `outgoing_ru.wav ×4`.
- [x] T009 Потолок лимитера `LIMIT_CEILING = 0.98`; повторный замер — ноль
      клипованных отсчётов при ×4 и ×8.
      Доказательство: `tests/test_audio_limiter.py` (5 тестов).
- [x] T010 Тихая часть сигнала не «подкачивается»: ниже порога массив не
      меняется побитово.

## Сквозная проверка

- [x] T011 `tools/live_path_check.py` — 5/5: потери, микрофон+перевод, duck,
      очистка, предел очереди 30 с.
- [x] T012 Полный набор — 327 тестов, `OK (skipped=1)`; `compileall` exit 0;
      `test_launch.py` — QML OK.

## Не проверено

- [ ] T013 Живой Discord и игра со вторым участником — **BLOCKED**: нет
      второго участника и доступа к серверу. `MANUAL_RESULTS.md` не повышен.
- [ ] T014 Реальный Stereo Mix/CABLE Output в этой сессии не захватывался:
      проверены API-контракты и синтетический тракт, не физическое устройство.
