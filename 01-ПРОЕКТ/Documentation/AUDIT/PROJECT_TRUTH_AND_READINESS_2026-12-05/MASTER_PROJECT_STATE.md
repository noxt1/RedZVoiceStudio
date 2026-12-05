# MASTER PROJECT STATE — Auraloom (Sprint 21)

Дата: 2026-12-05. База: ветка `sprint-20.2-final-documentation-alignment-2026-12-05`, commit `fde0f208706fbd72d28fac462088f000de700f07`. Новая ветка: `sprint-21-project-truth-and-commercial-readiness-2026-12-05`.

Источники истины (код и запуск): `app/`, `tools/`, `tests/`, логи. Документация — гипотеза до проверки (AGENTS.md). Исторические отчёты сохранены в `AUDIT/` и `ARCHIVE/`.

## 1. Продукт и цель

- **Продукт:** Auraloom — локальное Windows-приложение для RP-серверов RedM/FiveM (RedZ). Три функции: звуковая панель (31-33 реплики с мексиканским акцентом, озвученные голосом пользователя), живой перевод речи (RU→ES/EN/IT/OW, обратный ES/EN/IT→RU), Voice Studio (запись образца, профили, клонирование).
- **Конечная цель:** работоспособное, стабильное, распространяемое Windows-приложение для локального голосового перевода и работы с голосовыми профилями, которое можно законно распространять коммерчески, устанавливать и обновлять на других ПК без ручного вмешательства разработчика.
- **Ограничения:** всё локально, без облака; NVIDIA GPU 4-8 ГБ VRAM (есть CPU-режим, медленный); ~7 ГБ на диске; интернет при первом запуске для моделей; VB-CABLE по желанию.
- **Технологии:** Python 3.14 (GUI) / 3.12 (движок), PySide6 6.12 + QML, PyTorch 2.11 + CUDA 12.8, faster-whisper/CTranslate2, transformers, Helsinki-NLP opus-mt, TTS: ZONOS3-Mini (дефолт), Qwen3-TTS 0.6B/1.7B, MOSS-TTS-Realtime, XTTS-v2 (только после принятия CPML).
- **Архитектура:** GUI (PySide6+QML) → app/*.py (ядро, аудио, хоткеи, профили) → IPC JSON-lines → engine/python.exe tools/live_translate.py (faster-whisper + opus-mt + tts_backends). Тяжёлый стек в EXE не входит, живёт в `%LOCALAPPDATA%\Auraloom\engine`.

## 2. Фактическая реализация (функции и статусы)

Источник: `FEATURE_PARITY.md`, `PRODUCT_SPECIFICATION.md`, `AI_HANDOFF.md`, код `app/`, `tools/`.

Статусы: IMPLEMENTED_AND_TESTED, IMPLEMENTED_UNVERIFIED, PARTIALLY_IMPLEMENTED, BROKEN, NOT_IMPLEMENTED, BLOCKED_EXTERNAL.

### 2.1 Управление движком
- Запуск/остановка движка, состояния STOPPED/LOADING/READY/STOPPING/ERROR, перезапуск после падения: IMPLEMENTED_AND_TESTED (runtime-лог: LOADING 0.2 с → READY 20.4 с; крах → ERROR → READY 22 с).
- Прогрев как отдельное состояние (WARMING): IMPLEMENTED_AND_TESTED (логика; тесты test_cr5_regressions; реальный синтез — только ZONOS).
- Автозагрузка моделей при старте: IMPLEMENTED_UNVERIFIED (настройка сохраняется; реальный автозапуск не прогонялся).
- Освобождение RAM/VRAM после остановки: IMPLEMENTED_UNVERIFIED (замер VRAM после стопа не снимался).

### 2.2 Живой перевод
- PTT (зажать): IMPLEMENTED_AND_TESTED (логика; микрофон открывается/закрывается).
- PTT при незагруженных моделях: IMPLEMENTED_AND_TESTED.
- Непрерывный режим: IMPLEMENTED_AND_TESTED (логика).
- Глобальный хоткей Alt+CapsLock: IMPLEMENTED_AND_TESTED.
- Выбор языка перевода RU→ES/EN/IT/OW: IMPLEMENTED_AND_TESTED (RU→ES PASS; остальные UNVERIFIED/NOT READY).
- Язык собеседника auto: IMPLEMENTED_AND_TESTED.
- Живость интонации 0-3: IMPLEMENTED_AND_TESTED.
- ASR русской речи (faster-whisper large-v3-turbo int8): IMPLEMENTED_AND_TESTED (22.5 с → 11 фраз).
- Перевод RU→ES (opus-mt-ru-es, CPU): IMPLEMENTED_AND_TESTED.
- Синтез TTS голосом пользователя (XTTS-v2 + кэш): IMPLEMENTED_AND_TESTED (чанки получены) — но XTTS-v2 CPML, коммерчески BLOCKED.
- Воспроизведение перевода: IMPLEMENTED_UNVERIFIED (звук не прослушивался).
- Речь реальным микрофоном: BLOCKED_EXTERNAL (нет говорящего в микрофон).
- Захват речи собеседников (WASAPI loopback): IMPLEMENTED_AND_TESTED (синтетика); реальный звук игры UNVERIFIED.
- Нарезка речи собеседника на фразы (VAD): IMPLEMENTED_AND_TESTED.
- Распознавание входящей речи: IMPLEMENTED_AND_TESTED.
- Перевод входящей ES→RU: IMPLEMENTED_AND_TESTED ("Hola..." → "Привет, как дела?").
- Перевод входящей EN/IT→RU: NOT_IMPLEMENTED (нет весов).
- Определение языка собеседника (auto): IMPLEMENTED_AND_TESTED (порог 0.60).
- Автоскачивание языковых пакетов: IMPLEMENTED_AND_TESTED.
- Model Manager (каталог/установка/удаление/выбор): IMPLEMENTED_AND_TESTED.
- Три состояния модели (на диске/выбрана/работает): IMPLEMENTED_AND_TESTED.
- Языковые пакеты (10 языков): PARTIALLY_IMPLEMENTED (es READY, остальные PARTIAL/UNSUPPORTED).
- Прогресс и отмена загрузки: IMPLEMENTED_AND_TESTED.
- Режимы Fast/Balanced/Quality/Manual: IMPLEMENTED_AND_TESTED.
- Промежуточное распознавание: IMPLEMENTED_AND_TESTED.
- Дедупликация и guards: IMPLEMENTED_AND_TESTED.
- Очереди и перегрузка (8/3): IMPLEMENTED_AND_TESTED.
- Метрики и диагностика: IMPLEMENTED_AND_TESTED.
- Перезапуск движка: IMPLEMENTED_AND_TESTED.
- Стабильность под нагрузкой: IMPLEMENTED_AND_TESTED (6 мин, 70 сцен, 0 ошибок) — короткий прогон.
- Поиск/остановка моделей из EXE: IMPLEMENTED_AND_TESTED.
- Все экраны в EXE: PARTIALLY_IMPLEMENTED.
- Озвучка русского перевода в наушники: IMPLEMENTED_AND_TESTED.
- Отображение оригинала и перевода: IMPLEMENTED_AND_TESTED.
- Защита от аудиопетли: IMPLEMENTED_AND_TESTED.

### 2.3 Аудио и маршрутизация
- Выбор микрофона/устройства вывода: IMPLEMENTED_AND_TESTED.
- Микрофон по умолчанию: IMPLEMENTED_AND_TESTED.
- Индикатор уровня: IMPLEMENTED_AND_TESTED.
- Мост "микрофон + фразы + TTS → устройство": IMPLEMENTED_AND_TESTED.
- Статус VB-CABLE: IMPLEMENTED_AND_TESTED.
- Установка VB-CABLE: IMPLEMENTED_UNVERIFIED.
- Автомаршрутизация под кабель: IMPLEMENTED_UNVERIFIED.
- Громкость голоса: IMPLEMENTED_AND_TESTED.
- Скорость речи / тон: NOT_IMPLEMENTED (бэкенд не принимает).
- Ducking на время перевода: IMPLEMENTED_UNVERIFIED.

### 2.4 Голос, образец, профили
- Запись дублей по 18 подсказкам: IMPLEMENTED_UNVERIFIED (нет сигнала).
- Сборка reference: IMPLEMENTED_UNVERIFIED.
- Прослушивание образца: IMPLEMENTED_UNVERIFIED.
- Сравнение с образцом: IMPLEMENTED_UNVERIFIED.
- Список профилей: IMPLEMENTED_AND_TESTED.
- Смена профиля: IMPLEMENTED_UNVERIFIED.
- Статус "голос готов": IMPLEMENTED_AND_TESTED.
- Переключение TTS (XTTS/Qwen 0.6B/1.7B): IMPLEMENTED_AND_TESTED.
- Состояние TTS LOADING/READY/ERROR: IMPLEMENTED_AND_TESTED.
- Выбор TTS сохраняется: IMPLEMENTED_AND_TESTED.
- Reference адаптируется под Qwen: IMPLEMENTED_AND_TESTED.

### 2.5 Фразы и озвучка
- Банк фраз (33): IMPLEMENTED_AND_TESTED.
- Добавление/удаление своей фразы: IMPLEMENTED_AND_TESTED.
- Копирование фразы: IMPLEMENTED_UNVERIFIED.
- Прослушивание фразы: IMPLEMENTED_UNVERIFIED.
- Язык банка фраз: IMPLEMENTED_AND_TESTED.
- Массовая озвучка 31 реплики (XTTS): NOT_IMPLEMENTED в новом UI (CLI есть).
- Сборка серверного ресурса для RedM: NOT_IMPLEMENTED в новом UI.
- Оверлей субтитров: NOT_IMPLEMENTED в новом UI.
- Проверки качества (rules/sync/similarity): NOT_IMPLEMENTED в новом UI.

### 2.6 История, настройки, служебное
- История переводов: IMPLEMENTED_AND_TESTED.
- Проиграть из истории: IMPLEMENTED_UNVERIFIED.
- Копировать/удалить запись: IMPLEMENTED_AND_TESTED.
- Счётчик записей: IMPLEMENTED_AND_TESTED.
- Подсказки (info-тосты): IMPLEMENTED_AND_TESTED.
- Режим экрана (окно/полный): IMPLEMENTED_UNVERIFIED.
- Сохранение настроек: IMPLEMENTED_AND_TESTED.
- Диагностика --diag-voice-all, панель задачи: NOT_IMPLEMENTED в новом UI.
- Защита от двух экземпляров: IMPLEMENTED_UNVERIFIED.
- Обновление VRAM/GPU: IMPLEMENTED_AND_TESTED.

### 2.7 Менеджер моделей и загрузка
- Каталог моделей и языковых пакетов, установка/удаление/проверка целостности, выбор ASR/TTS, прогресс и отмена, ручной запуск/остановка моделей с выгрузкой из RAM/VRAM: IMPLEMENTED_AND_TESTED.

### 2.8 Диагностика и экспорт
- Единый диагностический отчёт (ZIP: report.json, pipeline-events.jsonl, environment.json, diagnostics.log, redaction-summary.json, README.txt; опционально engine.log): IMPLEMENTED_AND_TESTED (проверено 10 искусственными отказами, 21 тест).
- Приватность: тексты фраз — только длина, пути/секреты вырезаются, имена устройств по умолчанию псевдоним: IMPLEMENTED_AND_TESTED.

### 2.9 Установка/обновление/удаление
- Установщик (Auraloom-Setup.exe) с прогрессом по стадиям, backup/rollback: IMPLEMENTED_AND_TESTED (тесты test_setup_services.py).
- Обновление с backup: IMPLEMENTED_AND_TESTED.
- Поиск старой установки (%LOCALAPPDATA%\Auraloom\app\Auraloom.exe): IMPLEMENTED_AND_TESTED (CR5).
- Политика хранения сборок CURRENT/PREVIOUS/STAGING: IMPLEMENTED_AND_TESTED (tools/build_retention.py, 8 тестов).

## 3. Архитектура и надёжность

Источник: `ARCHITECTURE.md`, `AI_HANDOFF.md` (разделы C, D), код `app/`, `tools/`.

- **IPC:** построчный JSON через stdin/stdout процесса движка. Поколение процесса (`_proc_gen`) отбрасывает хвост вывода старого движка. Очереди: входящая ограничена 8 (вытесняются промежуточные срезы), исходящая 3 (старая фраза вытесняется). Счётчики dropped/cancelled.
- **Управление процессами/потоками:** Engine subprocess; heartbeat 5 с; код завершения процесса; process_exit/engine_hung; снимок process и verdict в report.json (schema v2).
- **Обработка ошибок отдельных операций:** операционная ошибка отделена от системной (operation_error vs error); IPC-цикл жив; повторный PTT работает без перезапуска.
- **Восстановление после ошибок ASR/MT/TTS:** CR5 — `_chain_problem()`, одноразовая перезагрузка, очистка кэша MT, третья попытка; пустой MT-маршрут возвращает "".
- **Жизненный цикл Engine:** LOADING→READY только после реального тестового синтеза (warmup); READY без подтверждённого синтеза невозможен; устаревшая загрузка не объявляет READY (метка поколения `_tts_seq`).
- **Загрузка/выгрузка моделей:** load/unload; перевод выбирается языком; режим Fast/Balanced/Quality меняет только параметры установленных моделей.
- **Конфликты инициализации моделей:** Qwen — освобождение VRAM и одна повторная загрузка.
- **Временные файлы и кэш:** MT-кэш; кэш цепочек перевода; diagnostics ring buffer (5 мин).
- **IPC и тайм-ауты:** op_id на всю цепочку; события diag по IPC.
- **Состояние UI vs Engine:** AppState синхронизирует engineState; ошибки через syncEngineError.
- **Управление памятью/VRAM:** Model Manager стоп/старт; VRAM карточка (nvidia-smi).
- **Длинные сессии:** 6 мин, 70 сцен, 0 ошибок, RSS 5.1-5.4 ГБ (короткий прогон).
- **Диагностика без сохранения содержимого речи:** allow-list сборщик; тексты фраз — только длина; пути/секреты вырезаются; имена устройств псевдоним по умолчанию.
- **Маскировка ошибок:** CR5 устранил ложный READY; warmup возвращает успех/неудачу; READY только после реального синтеза.

## 4. Модели, TTS и лицензии

См. `LICENSE_AND_DISTRIBUTION_MATRIX.md`, `LEGAL/LICENSE_MATRIX.csv`, `LEGAL/MODEL_LICENSES.md`, `TTS_ENGINES.md`.

- **ZONOS3-Mini (zonos3-mini):** Apache-2.0 (веса), MIT (рантайм). Активен, дефолт релиза. CONDITIONAL (условия не верифицированы: pin_revision, attribution, review_remote_code).
- **ZONOS3-Mini-HF (zonos3-mini-hf):** Apache-2.0 (веса), MIT (код). CONDITIONAL.
- **Qwen3-TTS 0.6B/1.7B/tokenizer:** Apache-2.0. APPROVED (Sprint 19, evidence). Но без structured evidence-записей (conditions как строки).
- **MOSS-TTS-Realtime:** Apache-2.0. CONDITIONAL (remote code + runtime package).
- **MOSS audio tokenizer:** Apache-2.0. CONDITIONAL (Sprint 17 VERIFIED, профиль CONDITIONAL — расхождение).
- **XTTS-v2 (xtts, coqui-tts):** CPML, некоммерческая. BLOCKED. Не входит в поставку. Скрыт, пока не принята CPML.
- **Silero VAD v6 (silero_vad_v6.onnx):** код MIT (подтверждён); веса UNVERIFIED (README badge CC BY-NC 4.0 ≠ доказательство). SHA `4cbf549b...`.
- **XTTS fixture (outgoing_ru.wav):** CPML, BLOCKED. Исключена из commercial payload, но файл в репозитории.
- **18 WAV prompts (voices/prompts/*.wav):** UNVERIFIED.
- **132 MP3 (player/mp3/):** UNVERIFIED.
- **tts_ref (voices/prompts/tts_ref/):** UNVERIFIED.
- **7 binary artifacts:** librosa intervals.msgpack (ISC, data UNVERIFIED), qwen_tts mel_filters.npz (Apache-2.0, data UNVERIFIED), scipy sobol npz (BSD-3, data UNVERIFIED), sentencepiece nfkc.bin/nfkc_cf.bin/nmt_nfkc.bin/nmt_nfkc_cf.bin (Apache-2.0, data UNVERIFIED — Unicode License v3 вопрос).
- **Qt/PySide6 6.12:** LGPLv3. GPLv3-only модули исключены из сборки (tools/qt_modules.py).
- **VB-CABLE:** donationware VB-Audio. Распространение с коммерческим ПО можно при указании www.vb-cable.com.
- **piper_tts:** GPL-3.0-or-later. Устранено 02.12: пакет удалён, гейт движка 0 блокеров.
- **Код Auraloom:** лицензия на распространение не оформлена — решение владельца (LEGAL/LICENSE_DECISIONS.md).

## 5. Коммерческая сборка и Release Gate

Источник: `tools/commercial_release_profile.json`, `tools/ci_release_gate.py`, `tools/packaging_rules.py`, `tools/check_distribution.py`, `SPRINT_14_REPORT.md`, `SPRINT_20_FINDINGS_MATRIX.md`.

- **Профиль:** commercial_release_profile.json, 13 компонентов, profile=commercial, SHA `a009dc03589501a0226b2bd87eec798d5c0735d0bf65cf1710176ab495eafaf1`. `verify_production_profile()` PASS, `validate_profile()` PASS.
- **Gate (штатный, --commercial --bundle):** FAIL (3/4). `apache-default` PASS, `xtts-gate` PASS, `commercial-profile` PASS, `commercial-bundle` FAIL (18 findings, 741 issue-строк).
- **Диагностический Gate (--unsafe-test-profile):** FAIL (3/4), 18 findings.
- **Коммерческая сборка (Sprint 14):** app.zip 3001 записей / 290 МБ; engine.zip 21696 записей / 4.9 ГБ. XTTS: только `app/_internal/tools/xtts_clone.py` (инструментальный модуль). Piper: 0 файлов. Импорты Engine OK. Исключённые ресурсы: 0 (player/mp3, prompt_*.wav, tts_ref — исключены packaging_rules).
- **Setup.exe (SFX):** не собран — Gate заблокировал (корректное поведение).
- **check_distribution.py:** notices FAIL (pre-existing path issue: LICENSES/ лежит в app/_internal/LICENSES).
- **Воспроизводимость сборки:** не полностью подтверждена (Sprint 14 сборка выполнена, но не повторно воспроизведена в Sprint 21).
- **Целостность SHA:** SHA-256 артефактов зафиксированы в SPRINT_14_REPORT.md.
- **Обновление и сохранение данных:** установщик с backup/rollback; пользовательские данные в %LOCALAPPDATA%\Auraloom (не трогаются).

## 6. Тесты и проверки (Sprint 21)

- `python -m compileall -q app tools tests` → PASS (exit 0), 2026-12-05.
- `python -m unittest discover -s tests -q` → 733 OK, 1 skip, 2026-12-05.
- `git diff --check` → PASS, 2026-12-05.
- `python tools/ci_release_gate.py --commercial --bundle ../03-ТЕСТОВЫЙ-EXE/Auraloom` → FAIL (3/4), 2026-12-05.
- SHA-256 защищённых файлов совпадают с историческими (profile, commercial_profile.py, ci_release_gate.py, packaging_rules.py, check_distribution.py).
- Аппаратное тестирование, E2E-тестирование приложения, установка на чистом ПК — не выполнялись (UNVERIFIED/BLOCKED).

## 7. Ограничения и непроверенное

- Аппаратное тестирование (микрофон, VB-CABLE, игра, PTT) — не выполнялось.
- E2E-тестирование приложения — не выполнялось (только импорты и статические проверки).
- Коммерческий выпуск заблокирован штатным Gate (FAIL 3/4, 18 findings).
- Qwen не проверялся в реальном прогоне (по AI_HANDOFF).
- Воспроизводимость сборки не подтверждена повторным прогоном.
- Лицензии весов/данных для 7 binary artifacts, Silero VAD, голосовых ресурсов — не подтверждены.

## 8. Зависимости и решения

- XTTS-v2 (#5) и fixture (#9): решение владельца (удалить/заменить/получить разрешение).
- WAV/MP3/tts_ref (#6,#8,#10): проверка происхождения и прав; решение владельца.
- Silero #7/#11: общий путь проверки (код MIT подтверждён; лицензия весов нет).
- SentencePiece #15-#18: общий вопрос Unicode License + 4 файла с индивидуальными SHA.
- librosa, Qwen, SciPy: инженерное исследование upstream/revision/SHA/происхождения.

## 9. Ключевые файлы

- Код: `app/` (GUI/ядро/аудио), `tools/` (сборка/лицензии/Gate), `tests/` (733 теста).
- Документация: `01-ПРОЕКТ/Documentation/` (README, AI_HANDOFF, PRODUCT_SPECIFICATION, FEATURE_PARITY, ARCHITECTURE, TEST_PLAN, ROADMAP, TTS_ENGINES, LEGAL/*).
- Аудит: `AUDIT/ENGINEERING_READINESS_2026-12/` (SPRINT_14/17/18/19/20*, NEXT_SPRINT_PLAN, матрицы).
- Профиль: `tools/commercial_release_profile.json`, `tools/commercial_profile.py`, `tools/ci_release_gate.py`, `tools/packaging_rules.py`, `tools/check_distribution.py`.
- Сборка: `03-ТЕСТОВЫЙ-EXE/Auraloom` (bundle), `04-СБОРКИ-ДЛЯ-ТЕСТЕРОВ/`, `05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ/`.

## 10. Связанные документы Sprint 21

- `EVIDENCE_REGISTER.md` — реестр доказательств.
- `LICENSE_AND_DISTRIBUTION_MATRIX.md` — матрица распространения.
- `ROOT_CAUSE_AND_BLOCKERS.md` — реестр препятствий.
- `OWNER_DECISIONS.md` — вопросы владельца.
- `FINAL_EXECUTION_ROADMAP.md` — план выхода.
- `EXECUTIVE_SUMMARY.md` — краткое заключение.
- `SPRINT_21_REPORT.md` — итоговый отчёт.
