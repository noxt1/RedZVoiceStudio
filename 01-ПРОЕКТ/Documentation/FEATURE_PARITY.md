# FEATURE_PARITY — Legacy ↔ новый интерфейс

Обязательный документ. Показывает, что перенесено из Legacy в Qt-интерфейс,
чем подтверждено и что осталось.

Легенда: `PASS` — проверено в работе; `FAIL` — не работает/отсутствует;
`UNVERIFIED` — код есть, работа не проверена; `BLOCKED` — нельзя проверить
в текущих условиях.

Проверено 2026-11-16 на `main` @ `9fc19e4` + рабочая директория.
Обновлено после спринта «обратный перевод» (входящий канал, модели).

Сверено повторно 2026-11-24 при ребрендинге Auraloom: менялись только
имена (модуль QML, spec, EXE, env-переменные) — поведение не менялось,
236 тестов зелёные, поэтому статусы ниже в силе. Актуальная сводка
состояния — `AI_HANDOFF.md`, разделы E–F.

Обновление 2026-12-03 (CR5/CR5.1): состояния TTS теперь честные —
`LOADING → WARMING → READY` только после реального тестового синтеза,
провал даёт `ERROR` с причиной; устаревшая попытка после переключения
движка выгружается и не объявляет `READY`. Перевод RU→ES не зависит от
TTS (проверено на реальных весах: перевод есть при `tts_backend=None` и
после переключения на неустановленный Qwen). См.
`AUDIT/AURALOOM_CR5_RELEASE_HANDOFF_2026-12-03.md`.

Обновление 2026-12-04 (RC5.2): вместо ручного сбора логов — одна кнопка
«Сформировать диагностический отчёт»; отчёт показывает по каждой фразе
этап, на котором она остановилась (ASR/MT/TTS/аудиовывод), со статусами
SUCCESS/FAILED/NOT_REACHED. Проверено 10 искусственными отказами в
`tests/test_diagnostics.py` (21 тест). Статусы ниже не повышались: реальный
компьютер тестера по-прежнему не проверен.

## 1. Управление движком

| Функция Legacy | Новый экран | Backend / Engine | Как проверено | Результат |
|---|---|---|---|---|
| Запуск движка и загрузка моделей | Главная → «Запустить модель» | `AppState.startEngine` → `LiveEngine.start` → `LiveTranslator.start` → `tools/live_translate.py` | runtime: `LOADING` 0.2 с → `READY` 20.4 с, лог `load_ms=22814` | PASS |
| Остановка движка | Главная → «Остановить модель» | `stop()` → `unload`+`quit` → terminate | runtime: `STOPPING` → `STOPPED`, «движок остановлен» | PASS |
| Отображение состояния | карточка движка | `AppState.engineState` ← `LiveEngine.stateChanged` | runtime + скриншот «Готов к работе» | PASS |
| Ошибки загрузки | тост + текст в карточке | `LiveEngine.errorMessage` → `AppState.syncEngineError` | runtime: убийство процесса → «движок остановился» | PASS |
| Повторный запуск после падения | Главная | `start()` сбрасывает мёртвый `proc` | runtime: крах → ERROR → повторный `READY` за 22 с | PASS |
| Прогрев как отдельное состояние (`WARMING UP`) | — | `_emit_tts_state("WARMING")` → `_warmup_tts()` | тесты `test_cr5_regressions`: WARMING → READY только после синтеза, провал → ERROR | PASS (логика; реальный синтез — только ZONOS) |
| Автозагрузка моделей при старте | Настройки → тумблер | `AppState.autoStartEngine`, `main.py` | настройка сохраняется и читается; автозапуск по умолчанию выключен | UNVERIFIED (реальный автозапуск не прогонялся) |
| Освобождение RAM/VRAM после остановки | — | `unload`/`quit`, kill процесса | лог движка: `unloaded`; замер VRAM после стопа не снимался | UNVERIFIED |

## 2. Живой перевод

| Функция Legacy | Новый экран | Backend / Engine | Как проверено | Результат |
|---|---|---|---|---|
| Push-to-Talk (зажать) | Главная → «Говорить (PTT)» | `pressToTalk/releaseToTalk` | runtime: микрофон открывается, 22 замера уровня, закрывается | PASS (логика) |
| PTT при незагруженных моделях | Главная | `_start_hold` не требует READY | runtime: открывается только проверка микрофона, тост-предупреждение | PASS |
| Непрерывный режим | Главная → тумблер | `setContinuous` + VAD по паузам | runtime: микрофон открыт, «непрерывный режим включён» | PASS (логика) |
| Глобальный хоткей `Alt+CapsLock` (PTT) | Настройки | `AppState.toggleHotkeys` → `hotkeys.GlobalHotkeys` | runtime: `live:ptt:down` + опрос отпускания | PASS (выбор пользователя хранится отдельно; failed → красный pill) |
| Выбор языка перевода | Главная / Настройки | `LiveEngine.setLang` → `{"cmd":"lang"}` | лог движка: `команда: lang` → `event lang es` | PASS |
| Язык собеседника (`auto`) | Главная | `setPeerLang` → `{"cmd":"peer_lang"}` | лог: `язык чужой речи: auto` | PASS |
| Живость интонации 0–3 | Голос | `setLiveliness` → `{"cmd":"liveliness"}` | лог: `живость: 2` | PASS |
| ASR русской речи | — | faster-whisper large-v3-turbo int8_float16 | e2e: reference.wav 22.5 с → текст 11 фраз | PASS |
| Перевод RU→ES | — | `Helsinki-NLP/opus-mt-ru-es` (CPU) | e2e: «Уже хочу есть. Кофе с молоком?…» → «Ya tengo hambre. ¿Café con leche?…» | PASS |
| Синтез TTS голосом пользователя | — | XTTS-v2 + кэш голоса | e2e: `chunk`-и получены, длительность аудио 22.5 с | PASS |
| Воспроизведение перевода | Главная → «Включить перевод» / Мой голос | `_emit_audio` → мост или `sounddevice` | звук в колонки намеренно не прослушивался (тест с громкостью 0) | UNVERIFIED |
| Речь реальным микрофоном | Главная | полный конвейер | в сессии микрофон давал ~0.002 RMS (тишина) | BLOCKED (нет говорящего в микрофон) |
| Выбор языка собеседника (`auto`/es/en/it/ru/…) | Перевод → «Язык собеседника» | `AppState.setPeerLang` → `set_peer_lang` | runtime: `peer_lang auto`, настройка сохраняется | PASS |
| Раздельное включение исходящего канала | Перевод → «Исходящий» | `setOutgoing` → gate в `_start_hold/_start_cont` | runtime: PTT не стартует, тост «исходящий перевод выключен» | PASS |
| Язык пользователя (источник) | Перевод → «Язык пользователя» | `set_src_lang` → `Engine.src_languages()` | runtime: доступен только `ru` (обратные веса не установлены), `es` отклонён | PASS (только ru) |
| Оригинал и перевод последней реплики | Перевод → «Последняя реплика» | `lastOut*`/`lastIn*` | runtime + скриншот `shots/live_phase1.png` | PASS |
| Одновременная работа обоих направлений | — | входящий и исходящий в одном прогоне | runtime: 1 `peer_text` + 1 `text` за один прогон | PASS |
| Захват речи собеседников | Перевод → тумблер «Переводить речь собеседника» | `startCapture` → `wasapi_loopback` (WASAPI endpoint) | runtime: захват стартует (`capture=true`), устройство выбирается автоматически | PASS (синтетика); реальный звук игры — UNVERIFIED |
| Нарезка речи собеседника на фразы | Перевод | `_on_loopback_pcm` (VAD, пауза 0.8 с, макс. 18 с) + `send_peer_pcm` | runtime: 22.5 с файла → 7 отправок, ASR вернул «Уже хочу есть.» | PASS |
| Распознавание входящей речи | Перевод | `transcribe_peer` (Whisper, `peer_lang`) | runtime: `peer_text lang=ru` для русской речи | PASS |
| Перевод входящей речи на русский (ES→RU) | Перевод | `_translate_peer_to_ru` + `Helsinki-NLP/opus-mt-es-ru` | runtime: «Hola, ¿cómo estás?» → «Привет, как дела?» + озвучка | PASS |
| Перевод входящей речи EN/IT→RU | Перевод | `_translate_peer_to_ru` | весов нет, скачивание — по мере фаз 2–3 | NOT READY (нет весов) |
| Определение языка собеседника (auto) | Перевод → «Язык собеседника: авто» | `transcribe_peer` + `PEER_LANG_MIN_CONF` | runtime: испанская фраза → `lang=es`; при уверенности ниже 0.60 фраза пропускается | PASS (порог 0.60) |
| Автоскачивание языковых пакетов | Настройки → «Автоскачивание пакетов» | `set_auto_download` → `Engine.download_package` | реальный прогон: en-ru скачан, первая фраза переведена | PASS |
| Model Manager (каталог/установка/удаление/выбор) | «Модели» → Модели | `model_registry` + `catalog`/`model_*` | работает без запущенного инференса: процесс поднимается без `load`; `test_model_manager_offline.py` | PASS |
| Три состояния модели (на диске / выбрана / работает) | «Модели» и «Главная» | `catalog[*].state`, `modelStatus` | раздельные подписи; выбор сохраняется в настройках | PASS |
| Языковые пакеты (10 языков) | «Модели» → Языковые пакеты | `packs`/`pack_*` | es READY, остальные PARTIAL/UNSUPPORTED | PASS |
| Прогресс и отмена загрузки | «Модели» → карточка | `download`-события + `model_cancel` | DOWNLOADING → CANCELLED | PASS |
| Определение языка: смена и приоритет ручного | Перевод → язык собеседника | `_detect_peer_lang` | смена после 2 фраз; ручной режим не перезаписывается | PASS |
| Режимы Fast/Balanced/Quality/Manual | Настройки → «Режим работы» | `Engine.set_mode` + `AppState.mode` | runtime: у режимов разные compute/beam/chunk; выбор сохраняется | PASS |
| Промежуточное распознавание | Перевод → «слышу: …» | `peer_partial` | 94 события, перевод только финала | PASS (инкрементальное, не потоковое) |
| Дедупликация и guards | — | `_last_translated`, `Engine.gen`, `seq` | повтор не переводится, старые чанки не играют | PASS |
| Очереди и перегрузка | — | ограничены 8/3, вытеснение | runtime: `dropped` 2, очередь 0–2 | PASS |
| Метрики и диагностика | Настройки → «Диагностика» | `metrics`/`stats` → `logs/diagnostics.log` | ASR 159–165 мс, MT 2.1 с, первый звук 451–1323 мс | PASS |
| Перезапуск движка | — | `_proc_gen` | READY → STOPPED → READY без ложного ERROR | PASS |
| Стабильность под нагрузкой | — | очереди/метрики | 6 мин, 70 сцен: 0 ошибок, очередь 0, RSS 5,1–5,4 ГБ | PASS (короткий прогон) |
| Промежуточное распознавание без перевода | «слышу: …» | `peer_partial` | 24 среза, 8/8 финалов переведены один раз | PASS |
| Поиск/остановка моделей из EXE | «Модели» | сборка + движок | остановка → RSS 1678 МБ, старт → READY | PASS |
| Все экраны в EXE | навигация | QML в бандле | «Модели», «Главная» открыты; остальные сверены в QML | ЧАСТИЧНО |
| Озвучка русского перевода в наушники | Перевод → «Переводить речь собеседника» | `incoming_speak` → `incoming_chunk` → отдельная очередь/поток | runtime: чанки пришли, поток наушников открыт, кабель не затронут | PASS |
| Отображение оригинала и перевода в истории | История / Перевод | `peerTextReady` → `HistoryModel.add("in", ru, оригинал)` | runtime: запись вида «en / оригинал» | PASS |
| Защита от аудиопетли | — | `_incoming_gate_closed` + `loopback.set_speaking` | runtime: пока играет перевод, фразы в ASR не уходят (`sent` не растёт) | PASS |

## 3. Аудио и маршрутизация

| Функция Legacy | Новый экран | Backend / Engine | Как проверено | Результат |
|---|---|---|---|---|
| Выбор микрофона | Главная, Настройки | `AppState.setInDevice` → `LiveEngine.setMicDevice` | runtime: UI и движок совпадают, запоминание работает | PASS |
| Выбор устройства вывода | Главная, Настройки | `setOutDevice` | список заполняется, выбор передаётся в движок | PASS |
| Микрофон по умолчанию | Настройки | `AppState._pick_input` | маппер/Sound Mapper и виртуальные кабели пропускаются, выбран fifine | PASS |
| Индикатор уровня | Главная | `_cont_callback` → `levelChanged` → `page.micLevel` | runtime: 0.62 → 16 сегментов; шкала −55…0 дБ | PASS |
| Мост «микрофон + фразы + TTS → устройство» | Настройки → «Мост микрофон → кабель» | `AppState.toggleBridge` → `mic_bridge.MicBridge` | runtime: `bridge_on=true`, `running=true`, `push_incoming_pcm` принят, остановка чистая | PASS |
| Статус VB-CABLE | Настройки | `cable.is_installed` | runtime: «установлен» | PASS |
| Установка VB-CABLE | Настройки → «Установить VB-CABLE» | `cable.download` + installer | установка не запускалась (кабель уже стоит) | UNVERIFIED |
| Автомаршрутизация под кабель | Настройки → «Настроить под кабель» | `AppState.autoRoute` | не прогонялось | UNVERIFIED |
| Громкость голоса | Голос → слайдер | `setVoiceVolume` → `LiveEngine.setVolume` + `bridge.mic_gain` | unit: 120 % → `live._volume = 1.2` | PASS |
| Скорость речи / тон | — | — | в бэкенде таких параметров нет | FAIL (функции нет) |
| Ducking на время перевода | — | `_duck` / `bridge.set_duck` | только при включённом мосте | UNVERIFIED |

## 4. Голос, образец, профили

| Функция Legacy | Новый экран | Backend / Engine | Как проверено | Результат |
|---|---|---|---|---|
| Запись дублей по 18 подсказкам | Голос | `VoiceController.toggleRecording` → `studio_core.Recorder` | runtime: запись стартует/останавливается; звука в микрофоне не было | UNVERIFIED (нет сигнала) |
| Сборка reference | Голос → «Собрать reference» | `buildReference` → `core.build_reference` | метод есть, сборка не прогонялась (reference уже собран) | UNVERIFIED |
| Прослушивание образца | Голос → «Прослушать образец» | `core.play_file` | не прогонялось (аудио не прослушивалось) | UNVERIFIED |
| Сравнение с образцом | Голос → «Сравнить с образцом» | `VoiceController.compare` | не прогонялось | UNVERIFIED |
| Список профилей | Голос | `AppState.profiles()` → `sp.list_profiles` | runtime: список читается | PASS |
| Смена профиля | Голос | `setProfile` → `sp.set_active_profile` | не прогонялось | UNVERIFIED |
| Статус «голос готов / нужен образец» | Голос | `hasReference()` | runtime: «Голос готов», прогресс 18/18 | PASS |
| Запись reference из старого UI (18 подсказок) | Голос | те же модули | перенесено | PASS (перенос) |
| Переключение TTS (XTTS / Qwen 0.6B / 1.7B) | Перевод | `liveEngine.setTtsEngine` → `set_tts` | IPC: XTTS → Qwen 0.6B → XTTS, `tts_ready` | PASS |
| Состояние TTS LOADING/READY/ERROR | Перевод | `liveEngine.ttsState`, `ttsStatusText` | runtime-сигналы в IPC-тесте | PASS |
| Выбор TTS сохраняется | Перевод | `AppState.ttsEngine` → `ui_settings.json` | юнит-тесты + код | PASS |
| Reference адаптируется под Qwen | Голос | `tts_backends.prepare_reference` | 13 тестов контракта | PASS |

## 5. Фразы и озвучка

| Функция Legacy | Новый экран | Backend / Engine | Как проверено | Результат |
|---|---|---|---|---|
| Банк фраз (33) | Фразы | `AppState.phraseBank` ← `core.load_lines` + `custom_phrases.json` | runtime: 34 при добавленной, 33 в базе | PASS |
| Добавление своей фразы | Фразы → «Добавить фразу» | `addPhrase` → `custom_phrases.json` | runtime: id 101 добавлен и удалён | PASS |
| Удаление своей фразы | Фразы → «Удалить выбранные» | `deletePhrase` | runtime: удалено, файл очищен | PASS |
| Копирование фразы | Фразы | QML `TextEdit.copy()` | статически проверено | UNVERIFIED |
| Прослушивание фразы | Фразы → ▶ | `playPhrase` → `bridge.play_phrase` / устройство | аудио не прослушивалось; несуществующий id не падает | UNVERIFIED |
| Язык банка фраз (es/en/ow/it) | Настройки | `setBankLang` | runtime: переключение работает | PASS |
| Массовая озвучка 31 реплики (XTTS) | — | `tools/voice_everything.py` и др. | CLI-инструменты, экрана в новом UI нет | FAIL (не перенесено) |
| Сборка серверного ресурса для RedM | — | `core.export_server_resource` | экрана в новом UI нет | FAIL (не перенесено) |
| Оверлей субтитров | — | `tools/overlay_win.py` | экрана в новом UI нет | FAIL (не перенесено) |
| Проверки качества (rules/sync/similarity) | — | `tools/check_*.py`, `voice_similarity.py` | экрана в новом UI нет | FAIL (не перенесено) |

## 6. История, настройки, служебное

| Функция Legacy | Новый экран | Backend / Engine | Как проверено | Результат |
|---|---|---|---|---|
| История переводов | История | `HistoryModel.add` из `main.py` (`textReady`/`peerTextReady`) | runtime: out и in добавляются, направления верные | PASS |
| Проиграть из истории | История → ▶ | `LiveEngine.replay` | вызов не падает | UNVERIFIED (звук не слушался) |
| Копировать / удалить запись | История | `TextEdit.copy()`, `HistoryModel.removeAt` | runtime: удаление и очистка работают | PASS |
| Счётчик записей | История | `historyModel.count()` | runtime: «Всего записей: 2» | PASS |
| Подсказки (info-тосты) | Настройки | `setHints`, фильтр в `main.qml` | runtime: сохраняется в `ui_settings.json` | PASS |
| Режим экрана (окно/полный) | Настройки | `setFullscreen` → `visibility` окна | runtime: применение при переключении не открывалось | UNVERIFIED |
| Сохранение настроек | Настройки | `ui_settings.json` | runtime: значения записаны и прочитаны | PASS |
| Диагностика `--diag-voice-all`, панель задачи | — | legacy Tk | в новом UI нет | FAIL (не перенесено) |
| Защита от двух экземпляров | — | `studio_paths.single_instance_lock` | не проверялось | UNVERIFIED |
| Обновление VRAM/GPU | Главная | `nvidia-smi` раз в 4 с | runtime: «8.7 / 16 GB» | PASS |

## 7. Пояснения к FAIL

1. **Прогрев отдельным состоянием.** Движок отдаёт одно событие `ready` после
   полной загрузки; промежуточных «warming» нет. Ввести `WARMING UP` можно
   только эвристикой по времени — требует решения (см. ROADMAP 2.1).
2. **Скорость/тон.** `live_translate.py` принимает `lang`, `peer_lang`,
   `liveliness`; параметров темпа и тона нет.
3. **Массовая озвучка, сборка ресурса, оверлей, проверки качества.** Это
   CLI-инструменты, работавшие из Tk-вкладок «Проверка» и «В игру». В новый
   UI они не перенесены — это основной объём незакрытой совместимости.
4. **Входящий TTS в наушники.** Подключён: тумблер на странице «Перевод»,
   озвучка идёт отдельной шиной (наушники), в кабель не попадает.
   Ограничение — нет локальных весов перевода на русский (см. §8).

## 8. Обратный перевод и выбор моделей

| Функция | Как проверено | Результат |
|---|---|---|
| Отчёт о реально установленных моделях | `{"cmd":"models"}` → `Engine.models_info()` | PASS — 1 ASR, 1 TTS, `ru->es` установлен, `es/en/it->ru` нет |
| Список моделей в настройках | `liveEngine.asrModels/ttsModel/mtSummary()` | PASS — показываются только установленные, фиктивного выбора нет |
| Переключение ASR | `{"cmd":"set_asr"}` → `Engine.set_asr` | PASS (unit) — механизм работает, отказывает для неустановленной модели |
| Сохранение языка, входящего перевода, громкости, модели | `ui_settings.json` | PASS — `peer_lang=es`, `incoming_volume=120`, `incoming_on=true` |
| Входящий перевод на русский: ES | `Helsinki-NLP/opus-mt-es-ru` (594 МБ) установлен | PASS — целостность (файлы + загрузка модели + 3 фразы) и сквозной runtime |
| Входящий перевод на русский: EN/IT | — | NOT READY — веса будут загружены по мере фаз 2–3 |
| Автоскачивание пакетов | `{"cmd":"set_auto_download"}` + `download_package` | UNVERIFIED — код готов, реальная загрузка не запускалась (пакет уже стоял) |

Причина `BLOCKED` фиксируется в UI: при распознанной иностранной фразе
показывается «нет модели перевода es->ru: фраза распознана, но не переведена».

## 9. Итог

| Статус | Кол-во |
|---|---|
| PASS | 60 |
| FAIL | 6 |
| UNVERIFIED | 13 |
| BLOCKED | 1 |

`FEATURE_PARITY` не закрыт: основные риски — нет весов обратного перевода,
реальная речь через микрофон и небранные CLI-сценарии (массовая озвучка,
сборка ресурса, оверлей, проверки качества).

## 10. RC2 — исправления после ручного тестирования RC1

| Функция | Где | Backend | Как проверено | Результат |
|---|---|---|---|---|
| Скачивание модели с реальным прогрессом | Модели | `downloadModel` → `model_download` → `download_model.py` | реальная загрузка 4,5 МБ в изолированный кэш; 10 тестов на дочернем процессе; гейт 4/4 | PASS (сеть), визуально UNVERIFIED |
| Отмена и повтор загрузки | Модели | `model_cancel` → terminate | тесты: CANCELLED, повтор после отмены, частичный кэш не считается установленным | PASS |
| События загрузки в UI | Модели | `download`, `download_run` | тест маршрутизации `live_client` | PASS |
| Выбор TTS обновляется сразу | Перевод/Модели | `setTtsEngine` | 6 тестов LiveEngine + сохранение в `ui_settings.json` | PASS |
| «Выбрана» ≠ «Работает» | Модели | `ttsEngine`, `ttsActiveEngine`, `ttsState` | тесты: выбор при остановленном/работающем движке, ошибка ≠ READY | PASS |
| Листание 18 подсказок | Голос | `currentPromptRu`, `currentPromptText` (свойства) | 9 тестов: вперёд/назад, границы, сверка с манифестом | PASS (код), визуально UNVERIFIED |
| Прослушивание эталона | Голос | `previewPrompt` → `voices/prompts/*.wav` | файлы в бандле (18 WAV), тест отсутствующего файла | PASS (файлы), на слух UNVERIFIED |
| Несколько дублей одной подсказки | Голос | `voice_takes.new_take_path` | 2 записи → 2 файла; манифест; старые `take_NN.wav` видны | PASS |
| Сборка reference из дублей разных сессий | Голос | `buildReference` → `core.build_reference` | тест: выбраны 2 файла из разных дат, оба ушли в сборку | PASS |

## 11. RC3 — исправления по ручной проверке RC2

| Функция | Где | Как проверено | Результат |
|---|---|---|---|
| Русский микрофон заглушён весь непрерывный режим | LiveEngine | 12 тестов состояний (`test_duck_states`), диагностика `duck` | PASS (логика), на слух UNVERIFIED |
| PTT: русский возвращается после последнего чанка | LiveEngine | тест `ptt_released_after_last_chunk_restores_russian` | PASS |
| Переключатель «Русский микрофон в кабеле» на Главной | HomePage.qml | QML-проба (скриншот), `setCableMic` на живом мосту | PASS (UI), звук UNVERIFIED |
| Мониторинг исходящего перевода: ошибка видна | MicBridge, LiveEngine, AppState | 8 тестов моста; `monitorStatus` в UI | PASS (состояние), на слух UNVERIFIED |
| Маршруты: TTS → кабель+наушники, входящий → только наушники | MicBridge | тесты очередей `_stream_q`/`_mon_q` | PASS |
| Создание профиля из отмеченных | VoiceController | 7 интеграционных тестов (`test_profile_build`) | PASS |
| Обновление выбранного профиля | VoiceController | тест `updates_active_profile_in_place` | PASS |
| Новый профиль активен после перезапуска | `active_profile.txt` | тест `creates_profile_and_activates_it` + чтение файла | PASS |
| Ошибка сборки не портит старый reference | `build_reference` + атомарная замена | тест `failed_build_keeps_previous_reference` | PASS |
| Отметка дубля без пересборки списка | TakesModel | 7 тестов (`test_take_list_model`) | PASS |
| Сворачивание групп по датам | TakesModel, VoicesPage | тест `collapse_hides_only_that_date...` | PASS |
| Навигация 18 подсказок на экране | VoicesPage.qml | `tests/qml_rc3_shots.py`: тексты из окна + скриншоты | PASS (offscreen) |
| Прогресс языкового пакета в карточке | LiveEngine, ModelsPage | 6 тестов (`test_pack_progress`) | PASS (события), реальная загрузка UNVERIFIED |
| Немецкий не попадает в исходящие языки | AppState | `test_german_not_in_outgoing_targets` | PASS |
| Тёмный трек прокрутки Voice Studio | VoicesPage.qml | qmllint + скриншот | PASS |
| Шумоподавление | — | отчёт + стенд | UNVERIFIED/BLOCKED (нет записей и устройств) |
| GUI-установщик Auraloom | Setup.exe | `tools/installer/wizard.py` + `pages/` | detection → options → location → progress → finish | PASS (offscreen + clean install) |
| Обновление без потери данных | Setup → «Обновить» | `services/install.py` (backup, staging, rollback) | SHA-проверка, backup, откат при ошибке | PASS (локальный прогон) |
| Удаление с сохранением данных | Setup → «Удалить» | `install.uninstall` | по умолчанию данные остаются | PASS |
| PTT: неподдерживаемая частота | PTT | `LiveEngine._open_input` | перебор частот, ошибка+повтор | PASS (unit) / UNVERIFIED (устройство) |
| Список устройств | Настройки | `hotkeys.list_devices` | дедуп host API, чистые имена | PASS (unit) |
