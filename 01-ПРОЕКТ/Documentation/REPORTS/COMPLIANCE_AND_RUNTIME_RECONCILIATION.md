# COMPLIANCE AND RUNTIME RECONCILIATION

- **Дата:** 2026-12-08
- **Ветка:** `fix/compliance-policy-2026-12-08` (создана от `docs/project-audit-2026-12-08`)
- **База ветки:** `2c90e5c519c814797efdd6e564d94f8d4ec035a4` («docs(project): consolidate documentation and evidence registers»)
- **Коммит кода:** `1fed1d82cac1d0d73028ecfb086d3ccbded3f526` («fix(compliance): enforce per-edition TTS policy and pin Zonos revision»)
- **HEAD на старте юнита 4–8:** `1e776977748981cd6525bc2c3ba5f5d56ced836d` («docs(report): compliance and runtime reconciliation for TTS editions»)
- **Направления:** 1–3 выполнены предыдущим юнитом (код + тесты); 4–8 выполнены в этом отчёте
  (документационный юнит: код не менялся); 9–11 сведены в раздел E.

Статусы уверенности: `VERIFIED` / `VERIFIED_WITH_OBLIGATIONS` / `APPROVED` / `UNVERIFIED` /
`BLOCKED` / `NOT_APPLICABLE` (LEGAL), `MEASURED` / `DERIVED` / `ESTIMATED` / `NOT VERIFIED` /
`OWNER-OBSERVED` (TEST_RESULTS). «В документе написано» не равно «проверено».

---

## A. Git state

| Параметр | Значение |
|---|---|
| Ожидаемая ветка на старте этого юнита | `fix/compliance-policy-2026-12-08` |
| Фактическая ветка | `fix/compliance-policy-2026-12-08` — совпала |
| Ожидаемый HEAD | `1e77697` (коммит отчёта предыдущего юнита) |
| Фактический HEAD | `1e776977748981cd6525bc2c3ba5f5d56ced836d` — совпал |
| `main` = `origin/main` | `9fc19e499c0b03758f12fd04cb092099884f1f98` (2026-11-14), не изменялся |
| Ahead / behind vs `main` на `1e77697` | **239 впереди, 0 позади** (`git rev-list --left-right --count main...HEAD`) |
| После коммита этого отчёта | 240 впереди, 0 позади (один docs-коммит) |
| Коммиты юнита 1–3 | `1fed1d8` (код и тесты), `1e77697` (отчёт) — оба на ветке |
| Чужая незавершённая работа | 3 untracked объекта в `Documentation/AUDIT/` оставлены как есть: не коммитились, не удалялись |
| Push/merge | не выполнялись |

---

## B. Направления 1–3 (выполнены предыдущим юнитом)

### 1. XTTS: безусловный запрет в коммерческой редакции

- **Проблема:** принятие CPML (`cpml_acceptance.json`) включало XTTS-v2 даже в коммерческой/Steam-сборке.
- **Подтверждено:** да. До правки `tools/release_policy.py:126-129` `engine_allowed("xtts")` возвращал только `cpml_accepted(workspace)` без учёта редакции; `DECISIONS.md` D-01 фиксирует статус `NOT ENFORCED`, `README.md` §«Известные расхождения» и `LEGAL/MODEL_LICENSES.md` §XTTS описывают то же.
- **Файлы/строки (после правки):**
  - `tools/release_policy.py:45-48` — единый allowlist по редакциям; в `commercial` XTTS отсутствует.
  - `tools/release_policy.py:87-100` — `current_edition()`: Steam-маркер/`AURALOOM_EDITION=commercial` → `commercial`; иначе `research`.
  - `tools/release_policy.py:186-199` — `engine_allowed()` проверяет редакцию **до** CPML-файла.
  - `tools/release_policy.py:202-218` — `blocked_reason()` объясняет запрет редакции.
  - `tools/tts_backends.py:756` — вторая линия защиты в `XttsBackend.load()`: прямой обход фабрики не включает движок.
  - `tools/ci_release_gate.py:120-211` — гейт проверяет обе редакции: в commercial принятие CPML не открывает XTTS.
- **Причина:** редакция не участвовала в решении; CPML-файл был единственным ключом.
- **Исправление:** редакция стала первичным фильтром. В commercial XTTS запрещён безусловно; в research по-прежнему доступен только после принятия CPML. Research-код XTTS не удалён.
- **Тесты:** `tests/test_engine_edition_policy.py` (запрет в commercial, запрет при наличии CPML, Steam, runtime bypass, работа research); `tests/test_release_gate.py` (гейт XTTS в обеих редакциях).

### 2. MOSS: единый allowlist по редакциям

- **Проблема:** MOSS-TTS-Realtime был доступен как обычный движок, хотя `DECISIONS.md` D-03 исключает его из коммерческой композиции (статус `PARTIAL`).
- **Подтверждено:** да. `DECISIONS.md` D-03; MOSS числился в `APACHE_ENGINES`, в каталоге Model Manager и в UI настроек.
- **Файлы/строки (после правки):**
  - `tools/release_policy.py:39-52` — единственный источник allowlist: `COMMERCIAL_ENGINES` без MOSS, `RESEARCH_ONLY_ENGINES` с MOSS.
  - `tools/tts_backends.py:274-281` — `engine_ids()` фильтрует каталог по редакции.
  - `tools/tts_backends.py:403-417` — `model_installed()` не считает MOSS установленным в commercial.
  - `tools/tts_backends.py:1476` — guard в `MossRealtimeBackend.load()`.
  - `tools/packaging_rules.py:235-237` — commercial app.zip исключает MOSS worker, `moss-py/`, `models/MOSS-TTS/`.
  - `tools/commercial_profile.py:39,345,527` — профиль не принимает MOSS-компоненты, а MOSS-артефакт в бандле блокируется.
  - `tools/ci_release_gate.py:214-263` — новая проверка `engine-editions`.
- **Причина:** решение владельца было записано, но не выведено в код единообразно.
- **Исправление:** один allowlist в `release_policy`; каталог, загрузчик, упаковка, профиль и гейт выводятся из него. В research MOSS остаётся доступен (тестовая конфигурация), в commercial — нет. Решение D-03 не менялось.
- **Тесты:** `tests/test_engine_edition_policy.py` (`MossEditionTests`, `CommercialPackagingTests`, `CommercialProfileTests`); `tests/test_release_gate.py`.

### 3. Zonos: пин ревизии

- **Проблема:** `hf_snapshot()` брал `refs/main` или самый свежий снапшот, а загрузчик при отсутствии локальной модели передавал repo id в `from_pretrained` (сеть). Профиль пинил `e39d30df…`, но загрузчик это игнорировал.
- **Подтверждено:** да. `AI_HANDOFF.md` (ZONOS3: «грузит без пина ревизии»), `LEGAL/MODEL_LICENSES.md` §Zonos, `commercial_release_profile.json` (`zonos3-mini-hf.revision = e39d30df…`).
- **Файлы/строки (после правки):**
  - `tools/tts_backends.py:186` — `ZONOS3_HF_REVISION = "e39d30df560125d9c434acd5cb0e83e4c2d64e0d"`, сверен с профилем.
  - `tools/tts_backends.py:327-352` — `hf_snapshot(repo, revision)`: с ревизией возвращается только точный снапшот, без `refs/main` и mtime-фолбэка.
  - `tools/tts_backends.py:381-400` — `snapshot_fingerprint()`: SHA-256 critical-файлов + размеры весов.
  - `tools/tts_backends.py:1191-1224` — `_resolve_snapshot()`: проверка ревизии, понятная ошибка, явный research-обход только вне commercial.
  - `tools/tts_backends.py:1226-1248` — `local_files_only=True`: сеть не может подменить ревизию.
  - `tools/tts_backends.py:1342-1352` — ревизия, политика, хеши в `stats()` → `tts_ready` диагностика.
- **Причина:** пин существовал только в документах/профиле, а не в пути загрузки.
- **Исправление:** загрузчик берёт ровно `e39d30df…`; другая ревизия отклоняется с ошибкой, уже скачанные модели не удаляются и работают офлайн; `trust_remote_code` ограничен закреплённым снапшотом, critical-файлы хешируются.
- **Проверка на реальном кэше:** `hf_snapshot` вернул `...\snapshots\e39d30df560125d9c434acd5cb0e83e4c2d64e0d`; 7 critical-файлов захеджированы; веса `model.safetensors` 2 393 730 512 Б, `voices.safetensors` 239 960 Б.
- **Тесты:** `tests/test_zonos_revision_pin.py` (ожидаемая ревизия принята; другая отклонена; `refs/main` не перебивает пин; неполный снапшот отклонён; нет сетевого фолбэка; хеши; диагностика; research-обход только вне commercial; пин профиля == пин загрузчика).

---

## C. Доступность движков в коммерческой редакции

| Движок | Лицензия | commercial | research | Основание |
|---|---|---|---|---|
| `zonos3-mini` | Apache-2.0 (веса; HF-код Apache-2.0, upstream GitHub MIT) | да | да | дефолт; профиль `APPROVED` |
| `qwen3-tts-0.6b` | Apache-2.0 | да | да | профиль `APPROVED` |
| `qwen3-tts-1.7b` | Apache-2.0 | да | да | профиль `APPROVED` |
| `moss-tts-realtime` | Apache-2.0 | **нет** | да | `DECISIONS.md` D-03 |
| `xtts` | CPML 1.0 (веса), MPL-2.0 (код) | **нет (безусловно)** | да, только при принятой CPML | `DECISIONS.md` D-01; CPML |

Источник allowlist: `tools/release_policy.py:45-48`. В commercial принятие CPML не меняет строку XTTS.

---

## D. Направления 4–8 (документационный юнит)

Код не изменялся. Проверки: чтение кода и документов; сверка SHA установленного
Silero ONNX; пробная упаковка **вымышленных** файлов во временном каталоге;
повторный полный прогон тестов на `1e77697`.

### 4. LEGAL-аудит: сверка юридических утверждений с кодом, зависимостями и упаковкой

**Метод.** Прочитаны `LEGAL/*`, `DECISIONS.md`, профиль, политика и правила
упаковки; проверены фактические файлы в рабочем дереве и установленном движке;
коммерческое исключение голосовых ресурсов проверено пробной упаковкой
вымышленных файлов (`prompt_01.wav`, `tts_ref/*.wav`, `mp3/*.mp3`,
`tools/fixtures/*.wav`) через `build_kit.zip_tree(skip_if=commercial_excluded)` и
`build_installer.materialize_app(commercial=True)`. Реальная коммерческая
дистрибуция **не собиралась** (запрещено), коммерческий payload на диске
отсутствует.

#### 4.1. Модели TTS

| Компонент | Версия/ревизия | Источник | Лицензия | Коммерч. использование | Ограничения | Фактическое использование | В поставке? | Документы-доказательства | Проверка |
|---|---|---|---|---|---|---|---|---|---|
| ZONOS3-Mini (HF-порт) | HF `e39d30df560125d9c434acd5cb0e83e4c2d64e0d` (пин в коде и профиле); upstream `2921b8821772b0bd10a04456863d21abf9d2f283` | `Zyphra/ZONOS3-Mini-hf` (веса + custom code), GitHub `Zyphra/ZONOS3-Mini` | Веса Apache-2.0 (карточка HF); код HF-репозитория Apache-2.0 (карточка); upstream GitHub MIT (по аудиту Sprint 17) | Разрешено | Сохранить Apache-2.0 NOTICE/copyright (и MIT для upstream, если используется); `trust_remote_code` исполняет код модели; ревизия должна быть закреплена | TTS по умолчанию | Веса **нет** (скачиваются); remote code исполняется из закреплённого снапшота | `LEGAL/MODEL_LICENSES.md` §Zonos; профиль; §B3 этого отчёта | Лицензия `VERIFIED` по карточкам; ревизия `ENFORCED` кодом `1fed1d8`; notices `PENDING`. Расхождение «код MIT/ Apache» объяснено: MIT относится к upstream GitHub, Apache-2.0 — к HF-репозиторию, чей код исполняется |
| Qwen3-TTS 0.6B/1.7B + tokenizer | `5d83992436ea` / `fd4b25438912` / `7dd38ad4e9ba` | `Qwen/*` HF | Apache-2.0 | Разрешено | Apache-2.0 notice + copyright | Альтернативные TTS | Веса нет (скачиваются) | `MODEL_LICENSES.md` §Qwen | `VERIFIED` |
| XTTS-v2 | `tts-hub/XTTS-v2` sha `345b56f6fbe2`; `coqui-tts` 0.28.0 | HF `tts-hub/XTTS-v2`; Coqui TTS | Веса: CPML 1.0 (**некоммерческая**); код: MPL-2.0 | **Запрещено** для весов; MPL-код допустим | CPML: никакого коммерческого использования весов; MPL: доступность исходников пакета и изменённых файлов | Research-движок; в commercial запрещён безусловно (`release_policy`, guard `tts_backends.py:756`) | Веса нет; код `coqui-tts` в движке; XTTS-fixture исключён из commercial | `MODEL_LICENSES.md` §XTTS; `DECISIONS.md` D-01; §B1 | Политика `ENFORCED` (код + тесты); правового разрешения на веса нет → `BLOCKED` |
| MOSS-TTS-Realtime + MOSS-Audio-Tokenizer | `42e27c572225` / `3cd226ba2947`; runtime GitHub | `OpenMOSS-Team/*` HF; `OpenMOSS/MOSS-TTS` | Apache-2.0 | По лицензии разрешено, **но исключено владельцем** | Apache-2.0 notice; remote code в worker; ~11 ГБ VRAM | Research only; в commercial нет (D-03) | Веса нет; runtime ставится отдельно; commercial app.zip исключает worker/moss-py/models | `MODEL_LICENSES.md` §MOSS; `DECISIONS.md` D-03 | Лицензия `VERIFIED`; исключение `ENFORCED` (тесты `1fed1d8`). Это решение владельца, не лицензионный запрет |

#### 4.2. Библиотеки

| Компонент | Версия | Лицензия | Коммерч. | Ограничения | В поставке? | Проверка |
|---|---|---|---|---|---|---|
| Qt / PySide6 / shiboken6 | 6.12.0 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only | Да (LGPL) | ONEDIR, заменяемые DLL, тексты лицензий, исходники Qt, уведомление; GPLv3-only модули запрещены | Да (app) | `VERIFIED_WITH_OBLIGATIONS`; ONEDIR и исключение GPL-модулей — в коде |
| PyInstaller (bootloader) | 6.22.3 | GPL-2.0-or-later WITH exception | Да | Исключение для проприетарных сборок; текст исключения в notices | Да (EXE) | `VERIFIED_WITH_OBLIGATIONS` |
| coqui-tts | 0.28.0 | MPL-2.0 | Да | Уведомление + исходники пакета/изменённых файлов | Да (engine) | `VERIFIED_WITH_OBLIGATIONS` |
| lameenc / soxr / num2words | 1.9.0 / 1.1.0 / 0.5.14 | LGPL-3.0-or-later / LGPL-2.1-or-later / LGPL | Да | Уведомление и возможность замены (site-packages) | Да (engine) | `VERIFIED_WITH_OBLIGATIONS` |
| torch, torchaudio, transformers, tokenizers, safetensors, huggingface_hub, faster-whisper, ctranslate2, qwen_tts, librosa, scipy, numpy, soundfile/libsndfile, sounddevice/PortAudio, PyAudioWPatch, Pillow, onnxruntime, pandas … | по `LICENSE_MATRIX.csv` | MIT / BSD / Apache-2.0 / ISC / PSF / LGPL (libsndfile) | Да | Сохранить уведомления; для LGPL — заменяемость | Да (app/engine) | Полная матрица: 216 строк (151 VERIFIED, 62 WITH_OBLIGATIONS, 1 BLOCKED, 1 NOT_APPLICABLE, 1 UNVERIFIED). Последний engine-гейт: 141 пакет, 0 несовместимых, 7 `UNVERIFIED` (B11, 2026-12-06) |
| NVIDIA CUDA/cuDNN | с torch cu128 | NVIDIA CUDA Toolkit EULA / cuDNN SLA | Да | Условия NVIDIA, товарные знаки, текст лицензии в уведомления | Да (engine) | `VERIFIED_WITH_OBLIGATIONS` |
| piper_tts | 1.8.0 | GPL-3.0-or-later | **Нет** | Удалён из движка 02.12.2026 | Нет | `FIXED` — engine gate 0 блокеров |

#### 4.3. Голосовые ресурсы

| Компонент | Версия/размер | Источник | Лицензия | Коммерч. | Ограничения | Фактическое использование | В поставке? | Доказательства | Проверка |
|---|---|---|---|---|---|---|---|---|---|
| 18 WAV prompts + `manifest.json` | `prompt_01..18.wav`, 96 756–190 964 Б; manifest 6 835 Б | `rhasspy/piper-voices` `es/es_MX/claude/high` | **UNVERIFIED** (MODEL_CARD называет Apache-2.0 только для датасета; отдельного LICENSE нет) | Не подтверждено | Нельзя описывать как Apache-2.0; нужен ответ HirCoir либо замена/исключение | Voice Studio подсказки: `studio_paths.seed_workspace()` копирует их в workspace; `prompt_library` играет; если файлов нет — подсказка не звучит | Test-бандл: да (факт: 19 файлов в текущем ONEDIR). Commercial payload: **исключаются кодом** | `MODEL_LICENSES.md` §Голос; `manifest.json`; `packaging_rules.py:231` | `UNVERIFIED` — юридически не закрыто |
| `tts_ref` reference WAV | `zonos3-mini_reference.wav`, 177 644 Б | Производный от голосового образца (`tts_backends.prepare_reference` пишет в `tts_ref/`) | **UNVERIFIED** | Не подтверждено | Те же права на голос | Reference для Zonos/Qwen; файл лежит в `voices/prompts/tts_ref/` | Test-бандл: да. Commercial payload: **исключается кодом** | `packaging_rules.py:232`; §D4 | `UNVERIFIED` |
| 132 MP3 реплик | `player/mp3/mx_*.mp3` | Озвучка фраз (голос пользователя/проекта) | **UNVERIFIED** | Не подтверждено | Права на голос и озвучку | Звуковая панель: `app_state.playPhrase()` читает их; `player/index.html` играет `mp3/mx_${id}.mp3` | Test-бандл: да (132). Commercial payload: **исключаются кодом** | `DECISIONS.md` D-02; `packaging_rules.py:233` | `UNVERIFIED` |
| XTTS fixture | `tools/fixtures/outgoing_ru.wav`, 118 828 Б | Синтез XTTS (CPML) | Производное CPML-весов | **Нет** | Не распространять | Тест/бенч | Commercial payload: **исключается кодом** (`packaging_rules.py:238`) | `AI_HANDOFF.md`; `packaging_rules.py` | `UNVERIFIED/BLOCKED` |

**Проверка исключения (вымышленные файлы, temp, без сборки дистрибутива).**
`COMMERCIAL` app.zip сохранил `player/index.html`, `sounds/keep.ogg`,
`tools/live_translate.py`, `voices/prompts/manifest.json`; **исключил**
`voices/prompts/prompt_01.wav`, `voices/prompts/tts_ref/zonos3-mini_reference.wav`,
`player/mp3/mx_01.mp3`, `tools/fixtures/outgoing_ru.wav`. `materialize_app(commercial=True)`
дал тот же результат (исключено 4 файла). Test-архив содержит все файлы.
Путь `build_kit.build_payload()` передаёт `skip_if=packaging_rules.commercial_excluded`
только при `--edition commercial`/`--no-docs` (`build_kit.py:469`); установщик делает
то же (`build_installer.py:231`).

**Почему «файла нет в архиве» недостаточно.** Рантайм всё равно умеет их
загружать, если они есть: `seed_workspace()` (WAV), `playPhrase()` (MP3),
`player/index.html` (MP3), `prepare_reference()` (`tts_ref`). Отсутствие файлов
не ломает приложение (подсказка/аудио просто не появляются), но:
1. тестовый ONEDIR и `03-ТЕСТОВЫЙ-EXE` содержат эти файлы (факт);
2. в commercial они исключаются из payload, но остаются в рабочей папке
   разработчика/тестовой сборке;
3. права `UNVERIFIED` — это риск распространения производных записей, а не
   только «файл не попал в архив».

**Матрица.** `LICENSE_MATRIX.csv/json` и `SBOM.spdx.json` **сгенерированы**
`tools/legal_report.py`; вручную не правятся. В матрице **нет строки Silero VAD**
и нет строк для `tts_ref`, 132 MP3, XTTS-fixture. Чтобы их добавить, нужно
изменить список `MODELS` (или эквивалент) в `tools/legal_report.py` и
перегенерировать матрицу — это **кодовая правка вне этого юнита**.

**Итог по разделу 4.** Противоречия, снятые сверкой: XTTS-политика (теперь
безусловный commercial-запрет), MOSS (лицензия Apache против исключения D-03),
Silero (единый статус MIT/APPROVED с остаточным оформлением), Zonos
(MIT/Apache и ревизия). Остаются: права на голосовые WAV/MP3/tts_ref, полные
notices, строка Silero в матрице, ревизия upstream Silero, лицензия
собственного кода Auraloom.

### 5. Офлайн-реальность: все сетевые вызовы

Проверено чтением кода. «Полностью офлайн» **неверно** для продукта; офлайн
только основной голосовой тракт после установки моделей.

| # | Файл/функция | Назначение | Куда | Когда | Отключаемо? | Влияет на основной живой перевод? |
|---|---|---|---|---|---|---|
| 1 | `app/translate.py:42-48` `translate_ru_to()` (вызов из `app/voice_studio.py:633` `translate_all_languages`) | Неофициальный перевод RU→ES/EN/IT для пользовательской фразы | `https://translate.googleapis.com/translate_a/single` | При добавлении своей фразы в legacy-интерфейсе, только для текста с русскими буквами | Нет переключателя; офлайн деградирует до исходного текста | **Нет** — живой тракт переводит локальным Marian в движке |
| 2 | `app/cable.py:225-263` `download()` (`voice_studio.py:1636`, `app_state.py:1735`) | Скачать пакет установщика VB-CABLE | `download.vb-audio.com` | По действию пользователя «установить/скачать драйвер» | Да: положить пакет вручную в `installers/`; SHA-256 и подпись проверяются | Нет |
| 3 | `tools/download_model.py` (движок, команды `model_download`/`pack_install`) | Скачать веса/языковой пакет | huggingface.co (HF Hub) | По действию пользователя или `auto_download` | Да, если модели уже установлены | **Нужно до первого запуска**; после установки не участвует |
| 4 | `tools/model_discovery.py` (команда `refresh_catalog`) | Обновить каталог моделей/лицензий | `huggingface.co/api/models` | По кнопке обновления каталога | Да — не обновлять | Нет |
| 5 | Загрузка моделей: `WhisperModel(name)` и `AutoModelForSeq2SeqLM.from_pretrained()` в `tools/live_translate.py:1261,2487` | Разрешение из HF-кэша (метаданные/при отсутствии — скачивание) | huggingface.co | При загрузке ASR/MT | Только через окружение (`HF_HUB_OFFLINE=1`), которое приложение не выставляет; Zonos-загрузчик уже `local_files_only=True` | Да, только на этапе загрузки; сам перевод после загрузки локальный. `DERIVED` из кода и поведения huggingface_hub, не тестировалось |
| 6 | `tools/support_reporter.py` `SupportReporter.send()` | Добровольная отправка диагностики | `AURALOOM_SUPPORT_ENDPOINT` | Только при настроенном endpoint, согласии и вызове | Да (не настроен) | Нет; в `app/` не вызывается и в `APP_TOOL_FILES` не входит |
| 7 | `app/qtapp/qml/pages/ModelsPage.qml:597` `Qt.openUrlExternally` | Открыть ссылку на страницу модели в браузере | внешний браузер | По клику пользователя | Да | Нет |
| 8 | Проверка обновлений приложения | **Не реализована** (автообновление — `PLANNED`, B-03); `RuntimeUpdater` работает с локальным комплектом | — | — | — | Нет |

**Классификация.**
- **Локальный основной голосовой тракт:** микрофон → ASR → MT → TTS → воспроизведение
  после установки весов идёт локально, без облачных вызовов (код `live_translate.py`;
  Marian/Whisper/Zonos загружаются из локального кэша).
- **Функции, требующие сети:** первичная установка/скачивание моделей и пакетов,
  обновление каталога, скачивание установщика VB-CABLE, перевод своих фраз в
  legacy-интерфейсе (Google), внешние ссылки.
- **Целевая полностью офлайн-архитектура:** заявлена в ROADMAP (§0) как цель, но
  **не достигнута**: нет предустановленных пакетов моделей, офлайн-каталога,
  локального MT для пользовательских фраз и встроенного VB-CABLE; `HF_HUB_OFFLINE`
  не выставляется.

**Предложение локальной альтернативы для перевода пользовательских фраз (не реализовано):**
направить `translate_all_languages()` в уже существующую локальную цепочку Marian
движка (маршруты `voice_lang`, IPC-команда `translate`/прямой вызов цепочки) или в
небольшую локальную MT-модель; если локальной модели нет — вернуть исходный текст с
явным сообщением, а не молча. Альтернатива, если сеть нужна: явное согласие с показом,
что текст уходит третьей стороне. Ничего из этого не реализовано в этом юните.

### 6. Латентность: разделение метрик и запись RC5.13

В `TEST_RESULTS.md` добавлены: статус `OWNER-OBSERVED`, разделение
capture/ASR/MT/TTFA/first chunk/playback start/E2E/full playback и запись **E20**
(RC5.13, практический тест владельца: **5–10 с на фразу**, текст корректный,
узкое место — генерация голоса; `OWNER-OBSERVED`, независимо не воспроизведено;
источник — владелец, контекст зафиксирован в
`AUDIT/LATENCY_DIAGNOSIS_RC513_2026-12-07.md` §1, §5).

**Цели продукта, а не результаты:** желаемая P50 ≤ 500 мс, приемлемая ≤ 1 с
(ROADMAP Stage 5). Они **не достигнуты**: E9 (500 мс с текущим Zonos недостижимы),
E20 (5–10 с у владельца). Перцентили для E20 не выдумывались: одно наблюдение
владельца не даёт P50/P90.

### 7. Брендинг RedZ в пользовательских документах

- **Изменено:** позиционирование в корневом `README.md` и `01-ПРОЕКТ/README.md`:
  Auraloom — самостоятельный локальный голосовой переводчик для RedM/FiveM,
  Discord и игр, а не приложение только для RP-сервера RedZ.
- **Изменено:** утверждения «всё локально, без интернета» заменены на честную
  формулировку: основной голосовой тракт локальный после установки моделей,
  но продукт не полностью офлайн (см. §D5).
- **Сохранено намеренно (совместимость):** имя папки-ресурса
  `redz_mx_soundboard`, `LEGACY_DATA_DIRS=("RedZVoiceStudio",)`, remote
  `noxt1/RedZVoiceStudio`, упоминания правил/сообщества RedZ как контекста
  интеграции. Идентификаторы кода не переименовывались.
- **Осталось:** `Documentation/README.md` и `PRODUCT_SPECIFICATION.md` всё ещё
  описывают продукт как приложение «для игрока RP-сервера RedZ»; это внутренние
  документы вне ownership юнита. Не удалены и не переписаны.

### 8. Тестовые документы против Git

| Утверждение | К какому коммиту относится | Проверка 2026-12-08 |
|---|---|---|
| **933 OK, 1 skip** (A10) | Код `8e63854`; повторено на `8b393fb` (A10b, docs-коммит поверх) | `MEASURED` в `TEST_RESULTS.md`; на более поздний HEAD не переносится |
| **960 OK, 1 skip** | Код `1fed1d8` (policy-юнит); отчёт `1e77697` | В этом юните **повторено на `1e77697`**: 960 OK, 1 skip, 58,4 с (`A10c`) |
| Тесты на последнем коммите кода | `1fed1d8` — последний code-коммит ветки | Да: `1e77697` — docs-only поверх него, код не менялся |
| Последние коммиты documentation-only? | `2c90e5c`, `1e77697`, коммит этого отчёта | Да (только `.md`) |
| Наследование результатов | `PROJECT_STATUS.md`: «последний проверенный коммит `8b393fb`»; `TEST_RESULTS.md` A10/A10b | Корректно, если явно указан SHA. `Documentation/README.md` пишет «933» при HEAD `f006de6` — это наследование от `8b393fb`, а не прогон на `f006de6` |
| Ahead/behind vs `main` | `main` = `9fc19e4` (2026-11-14) | На `1e77697`: **239/0**; после этого docs-коммита: **240/0** |

Разница 933 → 960 = 27 новых тестов policy-юнита
(`test_engine_edition_policy.py`, `test_zonos_revision_pin.py`,
`test_release_gate.py`). Оба числа не являются «текущим HEAD» без указания SHA.

---

## E. Single source of truth (направление 11)

| Вопрос | Авторитетный источник | Остальные документы должны ссылаться, а не повторять |
|---|---|---|
| Стратегический план и этапы | `ROADMAP.md` | `PROJECT_STATUS.md`, отчёты |
| Текущее состояние, ветка, HEAD | `PROJECT_STATUS.md` + `git` | `README.md` (индекс) |
| Тесты и замеры | `TEST_RESULTS.md` | `PROJECT_STATUS.md`, `ROADMAP.md` |
| Общие решения | `DECISIONS.md` | отчёты |
| Юридические решения | `LEGAL/LICENSE_DECISIONS.md` | `DECISIONS.md` (ссылка) |
| Юридическое досье и статусы компонентов | `LEGAL/README.md` + `MODEL_LICENSES.md` / `SOFTWARE_DEPENDENCIES.md` | notices, матрица |
| Матрица лицензий и SBOM | `LICENSE_MATRIX.csv/json`, `SBOM.spdx.json` — **генерируются** `tools/legal_report.py` | никто не правит вручную |
| Состав дистрибутива (app/engine/installer) | `tools/packaging_rules.py` | `app/auraloom_qa.spec`, `build_kit.py`, `build_installer.py` |
| Доступность TTS по редакциям | `tools/release_policy.py` | `tts_backends.py`, `ci_release_gate.py`, UI |
| Коммерческий профиль компонентов | `tools/commercial_release_profile.json` | гейт, отчёты |
| Релизный гейт | `tools/ci_release_gate.py` | CI, отчёты |
| Уведомления для поставки | `LEGAL/THIRD_PARTY_NOTICES.md` | About-экран, `LICENSES/` |
| Архитектура | `ARCHITECTURE.md` | `AI_HANDOFF.md` (исторический снимок) |
| Сверка направлений 4–8 | этот отчёт | `TEST_RESULTS.md`, `DECISIONS.md` (записи D-11…D-15) |

Правило: числа (тесты, версии, ревизии, размеры) хранятся в одном месте, остальные
документы ссылаются на него. `B:`-материалы и `AI_HANDOFF.md` — предварительные
или исторические, не источник текущего состояния.

---

## F. Нерешённые вопросы / противоречия для владельца

1. **MOSS: лицензия против решения.** `LEGAL/README.md` и `MODEL_LICENSES.md` подтверждают Apache-2.0, но D-03 исключает MOSS из commercial по техническим причинам (экспериментальный, ~11 ГБ VRAM, remote code). Технически запрет теперь enforced; вернуть MOSS можно только новым решением владельца.
2. **UI настроек.** `app/qtapp/app_state.py:762` (MOSS) и `:766-767` (XTTS после CPML) всё ещё показывают пункты в commercial. Выбор блокируется runtime-политикой, но список вне ownership этого юнита — нужен отдельный фикс.
3. **Маркер не-Steam commercial.** Поддержаны `steam_release.flag`, `commercial_release.flag` и `AURALOOM_EDITION=commercial`. Текущие build-скрипты кладут только Steam-маркер; для не-Steam commercial упаковка должна положить `commercial_release.flag` (build_kit/build_installer не входят в ownership). До этого commercial-редакция для не-Steam сборки не объявляется.
4. **`trust_remote_code`.** Необходим для Zonos HF. Пин + хеши critical-файлов + `local_files_only` снижают риск, но не изолируют исполняемый код. Нужен процесс обновления ревизии с ревью remote code.
5. **Zonos upstream `2921b882` в профиле.** Продукт использует HF-сборку `e39d30df`, но компонент upstream остаётся в `commercial_release_profile.json`. Документы не переписывались (documentation unit).
6. **Полное хеширование весов.** На старте веса учитываются размером (2,4 ГБ хешировать каждый раз недопустимо по времени); `file_sha256()` доступен для ручной проверки. Нужна ли автоматическая проверка весов по расписанию — решать владельцу.
7. **Silero VAD: матрица и ревизия.** Статус MIT/APPROVED подтверждён правообладателем и MIT-лицензией faster-whisper 1.2.1, но строки в `LICENSE_MATRIX` нет (`legal_report.py` не знает компонент), upstream-ревизия не закреплена (`revision: null` в профиле), полного MIT-notice нет. Это оформление, а не смена лицензии; требует кодовой правки `legal_report.py` + перегенерации.
8. **Голосовые ресурсы.** Коммерческое исключение WAV/MP3/tts_ref/XTTS-fixture проверено в коде (и пробой), но реального commercial payload на диске нет; тестовый ONEDIR содержит эти файлы; права `UNVERIFIED`. Нужно решение владельца: разрешение правообладателя, замена или окончательное исключение.
9. **Сеть в пользовательских фразах.** Неофициальный Google-endpoint в `app/translate.py` остаётся; локальная альтернатива (§D5) не реализована. Нужно решение: локальный MT, согласие или удаление функции.
10. **Полный офлайн.** `HF_HUB_OFFLINE` не выставляется; ASR/MT-загрузчики могут обращаться к HF за метаданными даже при кэше. Нужен явный офлайн-режим и предустановленные пакеты, если «полностью офлайн» остаётся целью.
11. **Брендинг.** Внутренние документы (`Documentation/README.md`, `PRODUCT_SPECIFICATION.md`) сохраняют RedZ-only формулировки; технические идентификаторы (`redz_mx_soundboard`, `RedZVoiceStudio`) сохранены намеренно.
12. **Устаревшие HEAD в документах.** `Documentation/README.md` и `PROJECT_STATUS.md` указывают `f006de6`/`236` и старую ветку; фактически `1e77697`/`239` (до этого коммита). Эти файлы вне ownership юнита.

---

## G. Статус

| Направление | Статус |
|---|---|
| 1. XTTS: безусловный запрет в commercial | **DONE** (код + тесты, `1fed1d8`) |
| 2. MOSS: единый allowlist по редакциям | **DONE** (код + тесты, `1fed1d8`) |
| 3. Zonos: пин ревизии | **DONE** (код + тесты, `1fed1d8`); remote-code риск задокументирован |
| 4. LEGAL-аудит | **DONE (документация)** — компоненты сверены; остаются права на голос, notices, строка Silero в матрице |
| 5. Офлайн-реальность | **DONE (инвентаризация)** — «полностью офлайн» не заявляется; локальная альтернатива предложена, не реализована |
| 6. Латентность | **DONE (реестр)** — метрики разделены, E20 добавлена как `OWNER-OBSERVED`; цели не достигнуты |
| 7. Брендинг | **DONE частично** — пользовательские README исправлены; внутренние документы помечены |
| 8. Тесты vs Git | **DONE** — 933 → `8e63854`/`8b393fb`; 960 → `1fed1d8`, повторено на `1e77697` |
| 11. Single source of truth | **DONE** — таблица §E |

### Выполненные проверки

```
git status / git log / git rev-list --left-right --count main...HEAD   # 239/0 на 1e77697
python -m unittest discover -s tests -q                                # 960 OK, 1 skip (58,4 с) на 1e77697
пробная упаковка вымышленных файлов (temp)                             # commercial: 4 файла исключены; installer: то же
git diff --check                                                      # без ошибок
```

Ограничения: production/commercial сборка не выполнялась (запрещена);
commercial payload на диске отсутствует; живой синтез и реальные голосовые
устройства не проверялись; сетевые вызовы перечислены по коду, не перехватом
трафика; лицензии Zonos/Silero не перепроверялись у правообладателя в этом
юните.

---

## H. Стадия 2 (2026-12-08): legal / packaging / notices unit

Разделы A–G выше не переписаны: это отдельная запись следующего юнита.

- **Ветка:** `fix/compliance-policy-2026-12-08`
- **HEAD на старте:** `554832f5aebd801b5fd5c7a2d877c8289d17f267`
  («fix(compliance): enforce TTS edition policy in UI and verify Zonos
  revisions») — совпал с ожидаемым.
- **main:** `9fc19e4` не изменялся; push/merge не выполнялись.
- **Ahead/behind vs main на `554832f`:** **241 впереди, 0 позади**.
- Чужая незавершённая работа (untracked `Documentation/AUDIT/…`) не
  коммитилась и не удалялась.

### H1. Сверка компонентов (задача 1)

Проверялись фактические файлы и версии, а не только документы:

| Компонент | Факт | Источник | Совпадает с досье? |
|---|---|---|---|
| Silero VAD v6 ONNX | 1 245 151 Б, SHA-256 `4cbf549b…be17d2` | `engine/Lib/site-packages/faster_whisper/assets/silero_vad_v6.onnx`; `commercial_release_profile.json:158` | да; upstream-ревизия не закреплена (`:156` `revision: null`) |
| faster-whisper | 1.2.1 (MIT, SYSTRAN) | `faster_whisper-1.2.1.dist-info` | да (`THIRD_PARTY_NOTICES.md`) |
| coqui-tts | 0.28.0 (MPL-2.0) | `coqui_tts-0.28.0.dist-info` | да |
| OPUS-MT | 52 модели: 49 Apache-2.0, 3 CC-BY-4.0 | `tools/mt_licenses.json` | да (`MODEL_LICENSES.md`) |
| PyInstaller | 6.22.3 | `requirements-app.txt` | нет: notices писали «6.22» — исправлено на 6.22.3 |
| PySide6 / shiboken6 | 6.12.0 | `requirements-app.txt` | да |
| Zonos runtime-ревизия | `e39d30df560125d9c434acd5cb0e83e4c2d64e0d` | `tools/tts_backends.py:186`, профиль `:11` | да; upstream `2921b882…` остаётся только provenance (профиль `:40`) |
| Голосовые ресурсы | 18 WAV 96 756–190 964 Б, manifest 6 835 Б, `tts_ref` 177 644 Б, XTTS-fixture 118 828 Б, 132 MP3 | рабочее дерево и test-ONEDIR | да (`MODEL_LICENSES.md`, notices) |

### H2. Дефект генератора матрицы (исправлен)

**Подтверждено:** в `LICENSE_MATRIX` не было строк Silero VAD, `tts_ref`,
MP3-реплик и XTTS-fixture, хотя Silero ONNX входит в `ENGINE_REQUIRED`
(`packaging_rules.py:138`) и в профиль (`APPROVED`), а остальные файлы есть в
тестовом комплекте (`DECISIONS.md` D-04/D-11, `LEGAL/README.md` блокер 4).

**Правка:** `tools/legal_report.py` — добавлен `ASSET_COMPONENTS` (4 строки),
`AUDIT_DATE` = 2026-12-08, имя/namespace SBOM = `rc5-13`. CSV вручную не
правился.

**Перегенерация:** `python tools/legal_report.py --engine
..\02-АРХИВ\Auraloom-previous\engine --out Documentation\LEGAL` → **220 строк**
(было 216): `VERIFIED` 152, `VERIFIED_WITH_OBLIGATIONS` 62, `UNVERIFIED` 3,
`BLOCKED` 2, `NOT_APPLICABLE` 1.

**Нет потери записей:** engine scan 141 = 141 строка, `mt_licenses` 52 = 52,
`APP_PACKAGES` 10 = 10, `MODELS` 13 = 13. **Детерминизм:** повторный прогон в
temp дал побайтово те же `LICENSE_MATRIX.csv` (`DB606E53…`),
`LICENSE_MATRIX.json` (`908B55D8…`) и `SBOM.spdx.json` (`AB5ABB…`).

### H3. Notices

- В `LEGAL/THIRD_PARTY_NOTICES.md` добавлен **полный MIT-текст** для
  поставляемого Silero ONNX (Copyright (c) 2020-present Silero Team).
- Остаются неполными: Apache-2.0 NOTICE Zonos, полные тексты
  Unicode/SentencePiece, Joe & Kuo (SciPy), ISC librosa.
- В test-ONEDIR уезжает **старая** копия notices
  (`_internal/LICENSES/THIRD_PARTY_NOTICES.md`): она обновится только новой
  сборкой, которая в этом юните не выполнялась.

### H4. Лицензия собственного кода

Файла `LICENSE` нет; лицензия не выведена и не придумана. Записано как
открытый вопрос владельца **Q-06** в `LEGAL/LICENSE_DECISIONS.md` и как
`OWNER_POLICY_PENDING` в `LEGAL/README.md`. Слои прав (код Auraloom /
сторонний код / модели / веса / обучающие данные / voice prompt-reference /
синтезированный вывод) разведены отдельной таблицей в `LEGAL/README.md`.

### H5. Изолированная проверка коммерческого payload (задача 2)

**Метод.** Temp-каталог `B:\Auraloom-PayloadCheck-2026-12-08\`; вымышленные
файлы (никаких реальных голосовых данных); реальный код
`build_kit.build_payload(..., edition="Commercial")` → `zip_tree(...,
skip_if=packaging_rules.commercial_excluded)`, плюс
`build_installer.materialize_app(commercial=True)`. Движок тоже вымышленный:
все пути `ENGINE_REQUIRED` + decoy-файлы.

**Результат app payload:**

- test app.zip — **40 файлов**, commercial app.zip — **14 файлов**,
  **26 исключены**; `materialize_app` исключил те же 26 (14 скопировано).
- Исключены: 18 `voices/prompts/prompt_*.wav`, `voices/prompts/tts_ref/
  zonos3-mini_reference.wav`, `player/mp3/mx_01.mp3`, `mx_132.mp3`,
  `tools/xtts_clone.py`, `tools/moss_tts_worker.py`, `moss-py/pkg/module.py`,
  `models/MOSS-TTS/runtime.py`, `tools/fixtures/outgoing_ru.wav`.
- Сохранены: `voices/prompts/manifest.json`, `player/index.html`,
  `voices/THIRD-PARTY-NOTICES.md`, `tools/live_translate.py`,
  `tools/release_policy.py`, `tools/tts_backends.py`, `tools/fixtures_public/
  keep.py` (префикс `fixtures/` не задевает чужой каталог), `LICENSES/`.
- В commercial app.zip нет ни одного имени с `prompt_`, `tts_ref`, `mp3/`,
  `xtts`, `moss`, `fixtures/`. Путь `_internal/...` нормализуется
  (`packaging_rules.py:248-251`), поэтому вложенность не обходит правило.
- Runtime allowlist в commercial: Zonos/Qwen разрешены, XTTS и MOSS —
  `False`.

**Косвенные пути (проверено):**

- `player/index.html`: отсутствующий MP3 → `a.play().catch(() => {})`, без
  падения (`player/index.html:100-113`).
- `app_state.playPhrase()` проверяет `os.path.exists` и пишет предупреждение
  (`app/qtapp/app_state.py:1166-1184`).
- `prompt_library.audio_path()` возвращает `None`, если WAV нет; manifest
  при этом читается (`app/prompt_library.py:102-127`).
- `seed_workspace()` копирует только фактически существующие файлы
  (`app/studio_paths.py:205-247`); `tts_ref` создаётся из reference
  пользователя (`tts_backends.prepare_reference`, `:576-614`), не из поставки.
- `release_policy` фильтрует каталог и загрузчик по редакции; профиль
  мигрирует на разрешённый движок (`554832f`, `app/qtapp/app_state.py`).

**Engine-путь:** `build_payload` для `engine.zip` вызывает `zip_tree` **без**
`skip_if` (`build_kit.py:488-495`). Decoy XTTS-веса и MOSS-код попали в
engine.zip. В реальном движке таких артефактов нет: 21 696 поставляемых файлов,
по XTTS/MOSS — только код `Lib/site-packages/TTS/.../xtts/...` (coqui, MPL-2.0,
допустим), весов и MOSS-рантайма нет. Это остаточный риск пути, не текущая
находка.

**Что NOT RUN:** полная сборка комплекта (`build_kit.py main` с Setup.exe) и
Commercial Gate на этом вымышленном payload. Причины: (1) для Setup нужен
PyInstaller и реальный бандл, а сборка комплекта упирается в Commercial Gate по
реальному профилю; (2) профиль требует реальных путей компонентов (Silero и
др.), которых в вымышленном payload нет. Ручной архив вместо кода не
подставлялся: app.zip/engine.zip сделаны фактическими функциями.

### H6. Проверки (задача 4)

Все команды на `554832f` (до коммита этого отчёта), рабочая папка `01-ПРОЕКТ`:

| Проверка | Команда | Результат |
|---|---|---|
| Матрица | `python tools\legal_report.py --engine ..\02-АРХИВ\Auraloom-previous\engine --out <temp>` | **PASS** — 220 строк, побайтово совпадает с committed |
| Notices | `python tools\check_distribution.py --dist ..\03-ТЕСТОВЫЙ-EXE\Auraloom` | **PASS 8/8** (проверяется копия notices в бандле) |
| Packaging tests | `python -m unittest tests.test_packaging_rules tests.test_commercial_profile tests.test_distribution_gate tests.test_build_kit_reuse tests.test_release_gate tests.test_engine_edition_policy tests.test_zonos_revision_pin tests.test_ui_engine_policy -q` | **PASS** — 117 тестов OK, exit 0 |
| Commercial gate (policy) | `python tools\ci_release_gate.py --commercial --policy-only` | **PASS 4/4** |
| Commercial gate (test ONEDIR) | `python tools\ci_release_gate.py --commercial --bundle ..\03-ТЕСТОВЫЙ-EXE\Auraloom` | **FAIL 4/5** — ожидаемо: 418 findings (348 voice resources, 70 binary artifacts); это не коммерческий payload |
| Compileall | `python -m compileall -q app tools tests` | **PASS** (exit 0) |
| Полный набор | `python -m unittest discover -s tests -q` | **PASS** — 973 OK, 1 skip, 59,1 с |

### H7. Остаточные риски

1. Реального commercial payload нет; проверка исключений — изолированная, на
   вымышленных файлах. `PROJECT_STATUS`/ROADMAP это не переквалифицирует.
2. Голосовые ресурсы: права `UNVERIFIED`; test-ONEDIR их содержит; рантайм
   умеет загружать, если они есть. Нужно решение владельца (разрешение,
   замена, окончательное исключение).
3. `voices/THIRD-PARTY-NOTICES.md:58-61` всё ещё утверждает, что 18 WAV входят
   в коммерческий ONEDIR-комплект; файл уезжает в поставку. Он вне ownership
   этого юнита и не изменялся.
4. Notices неполные; копия в бандле старая до новой сборки.
5. Лицензия собственного кода не выбрана (Q-06).
6. Silero upstream-ревизия не закреплена; Zonos использует
   `trust_remote_code` из закреплённого снапшота.
7. Engine.zip не фильтруется `commercial_excluded`; защита — только текущий
   состав движка и отдельный скан.
8. Копия notices в бандле проверяется гейтом, но не сверяется с
   `LEGAL/THIRD_PARTY_NOTICES.md` побайтово.
