# TTS-движки Auraloom — XTTS-v2, Qwen3-TTS, ZONOS3-Mini и MOSS-TTS-Realtime

Документ описывает единый слой синтеза речи, добавленный 2026-11-24.
Актуален для ветки `docs/audit-2026-11-16` и версии приложения
`2026.11.27`.

## 1. Что изменилось

- **Piper удалён** из продукта: зависимости, импорты, каталог голосов,
  резервные маршруты, спеки сборки, CLI-инструменты и тесты. Причина:
  Piper давал второй, не клонированный голос, требовал отдельные ONNX-веса
  и espeak-данные, но не использовался живым переводом. Исторические записи
  Git и старые отчёты не переписаны.
- **Появился `tools/tts_backends.py`** — единый контракт TTS-движков.
  `tools/live_translate.py` больше не вызывает XTTS напрямую: `Engine.speak`,
  `_speak_stream` и входящая озвучка идут через `_tts_stream()` →
  `TtsBackend.stream()`.
- **Добавлены Qwen3-TTS 0.6B и 1.7B** (Base, клонирование голоса).
- **Добавлены ZONOS3-Mini и MOSS-TTS-Realtime** (веса Apache-2.0): ZONOS3
  грузится обычным `transformers` и отдаёт 44,1 кГц, MOSS работает в
  отдельном процессе со своим окружением и кодеком. Подробности — ниже.
- **Дефолт релиза — Apache-2.0** (`zonos3-mini`). XTTS-v2 остаётся
  опциональным: его CPML — коммерческий блокер, поэтому выбор, скачивание
  и загрузка XTTS заблокированы до отдельного принятия лицензии.
  Steam-профиль (`AURALOOM_RELEASE=steam` / маркер сборки) использует тот
  же Apache-дефолт и не тянет XTTS-веса автоматически.

## 2. Движки

| id | Модель | Репозиторий | Лицензия | Веса можно распространять | Языки синтеза | Потоковый синтез |
|---|---|---|---|---|---|---|
| `xtts` | XTTS-v2 | `tts-hub/XTTS-v2` | Coqui Public Model License (некоммерческая) | **нет** | ru, en, es, de, fr, it, pt, pl, tr, nl, cs, ar, zh, hu, ko, ja, hi | да |
| `qwen3-tts-0.6b` | Qwen3-TTS 12Hz 0.6B Base | `Qwen/Qwen3-TTS-12Hz-0.6B-Base` | Apache-2.0 | да | ru, en, es, de, fr, it, pt, zh, ja, ko | нет (в qwen-tts 0.1.1 потокового API нет) |
| `qwen3-tts-1.7b` | Qwen3-TTS 12Hz 1.7B Base | `Qwen/Qwen3-TTS-12Hz-1.7B-Base` | Apache-2.0 | да | ru, en, es, de, fr, it, pt, zh, ja, ko | нет |
| `zonos3-mini` | ZONOS3-Mini | `Zyphra/ZONOS3-Mini-hf` | Apache-2.0 (веса), MIT (рантайм) | да | 34 языка в каталоге, включая ru/en/es/de/fr/it/pt/pl/tr/uk | нет (фраза целиком, нарезка по 0,5 с) |
| `moss-tts-realtime` | MOSS-TTS-Realtime | `OpenMOSS-Team/MOSS-TTS-Realtime` | Apache-2.0 | да | ru, en, es, de, fr, it, pt, zh, ja, ko, ar, fa, pl, cs, da, sv, el, tr, hu | нет |

Qwen требует отдельный токенизатор `Qwen/Qwen3-TTS-Tokenizer-12Hz`;
он скачивается вместе с моделью (поле `extra_repos` в каталоге).

MOSS требует кодек `OpenMOSS-Team/MOSS-Audio-Tokenizer` (~6,8 ГБ) и пакет
`OpenMOSS/MOSS-TTS` из GitHub; путь к пакету задаётся
`AURALOOM_MOSS_TTS_DIR`, а рабочее окружение — отдельный venv
`%LOCALAPPDATA%\Auraloom\moss-py` с `transformers==5.0.0`. Основной движок
запускает `tools/moss_tts_worker.py` отдельным процессом, чтобы не смешивать
версии `transformers`.

Лицензии проверены по официальным источникам 2026-11-24:

- <https://github.com/QwenLM/Qwen3-TTS> — код Apache-2.0;
- <https://huggingface.co/Qwen/Qwen3-TTS-12Hz-0.6B-Base> — веса Apache-2.0;
- <https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-Base> — веса Apache-2.0;
- XTTS-v2 — Coqui Public Model License, коммерческое использование ограничено;
- <https://huggingface.co/Zyphra/ZONOS3-Mini-hf> — веса Apache-2.0;
- <https://huggingface.co/OpenMOSS-Team/MOSS-TTS-Realtime> — веса Apache-2.0;
- <https://huggingface.co/OpenMOSS-Team/MOSS-Audio-Tokenizer> — веса Apache-2.0.

**Лицензия кода не равна лицензии весов.** Apache-2.0 у Qwen покрывает и код,
и веса; у XTTS код Coqui TTS (MPL-2.0), а веса — CPML с ограничениями.

## 3. Контракт `TtsBackend`

```
load(reference, device)      загрузить веса и подготовить голос
unload()                     выгрузить модель, освободить RAM/VRAM
warmup(lang)                 прогреть (первый синтез выбрасывается)
stream(text, lang, params)   итератор numpy float32, 24 кГц
synth(text, lang, params)    тот же синтез одним массивом
set_reference(reference)     сменить голос без перезагрузки весов
supports(lang)               поддерживает ли движок язык
stats()                      load_ms, unload_ms, warmup_ms, first_chunk_ms,
                             audio_seconds, vram_mb, vram_allocated_mb
```

Общие требования, реализованные в слое:

- одновременно загружен **ровно один** TTS-движок;
- смена движка идёт под `_TtsGate` (замок синтеза), старые чанки
  отбрасываются через `Engine.gen`;
- пока состояние `LOADING`/`WARMING`, `speak()` не отправляет текст в модель,
  а возвращает событие `tts_error` и `done`;
- выгрузка вызывает `gc.collect()` + `torch.cuda.empty_cache()`;
- `reference` пользователя не перезаписывается: для Qwen готовится
  `tts_ref/<engine>_reference.wav` (24 кГц, моно, до 20 с, нормализация).

## 4. Reference и клонирование

XTTS принимает `reference.wav` как есть (до 45 с).

Qwen3-TTS:

- нужен образец не короче 1 с чистой речи; рекомендуется 3–20 с;
- если рядом с `reference.wav` лежит `reference.txt` (или
  `<имя>.wav.txt`), используется точный режим клонирования;
- если текста нет, включается `x_vector_only_mode=True` — клонирование
  только по эмбеддингу говорящего, качество ниже;
- оригинальный файл не изменяется.

Адаптер возвращает понятные ошибки: «образец слишком короткий», «в образце
нет звука», «нет файла образца».

## 5. Интерфейс

На экране «Перевод», рядом с языками, появился компактный селектор
`TTS — <состояние>`:

- Apache-2.0: ZONOS3-Mini (дефолт), Qwen3-TTS 0.6B/1.7B, MOSS;
- XTTS-v2 появляется в списке только после принятия CPML;
- выбор сохраняется в `ui_settings.json` (`tts_engine`);
- при запуске движка выбранная модель не грузится сама: только после
  «Запустить движок»; если выбрана не XTTS, приложение отправляет
  `{"cmd":"set_tts"}` после `ready`;
- состояния: `STOPPED`, `LOADING`, `WARMING`, `READY`, `MODEL_MISSING`,
  `ERROR`;
- при `LOADING`/`WARMING` перевод можно продолжать — синтез просто не
  отправляется до `READY`;
- если весов выбранного движка нет на диске, движок всё равно стартует:
  ASR и перевод работают, TTS получает `MODEL_MISSING`, а `speak()`
  возвращает понятное `tts_error` вместо падения. Ошибка самой загрузки
  модели (битые веса, нет VRAM) тоже не валит движок — состояние `ERROR`.

## 6. Замеры (фактические, 2026-11-24)

Условия: RTX 5080 16 ГБ, 31 ГБ RAM, Python 3.12, torch 2.11.0+cu128,
`qwen-tts 0.1.1`, `flash-attn` не установлен; один и тот же образец
(20 с после адаптера), одинаковый текст.

| Конфигурация | Загрузка | Прогрев | Аудио | Синтез | Первый звук | VRAM (резерв) |
|---|---|---|---|---|---|---|
| XTTS-v2 | 9.3 с | 0.2 с | 2.45 с | 2.26 с | **1.15 с** | 2.3 ГБ |
| Qwen3-TTS 0.6B | 3.0 с | 6.1 с | 2.35 с | 4.32 с | 4.3 с (нет потока) | 2.5–3.1 ГБ |
| Qwen3-TTS 1.7B | 7.2 с | — | 2.0 с | 6.08 с | 6.1 с (нет потока) | 4.4 ГБ |

Сквозной IPC-тест (`out/tts_ipc_test.py`):

```
load XTTS               24.4 с (ASR+MT+XTTS)
set_tts qwen3-tts-0.6b  READY 9.4 с (load 3.0 + warmup 6.1)
speak                   chunk 112 640 байт (2.35 с), done 4.32 с
set_tts xtts            READY 9.7 с
speak                   chunk 106 500 байт, done 0.69 с
```

Вывод по замерам: XTTS быстрее всех, но **дефолтом релиза он не является
из-за CPML**. Apache-2.0 ZONOS3-Mini выбран как компромисс по лицензии,
языкам и качеству; Qwen в текущей конфигурации не укладывается в реальное
время (первый звук 4–6 с, RTF 1.8–3.0) и годится для озвучки готового
текста. XTTS остаётся опцией для тех, кто явно принял CPML.

## 7. Совместимость оборудования

| Конфигурация | Статус | Комментарий |
|---|---|---|
| NVIDIA RTX 5080 | PASS | замеры выше |
| NVIDIA среднего уровня (RTX 3080) | UNVERIFIED | нет устройства; 1.7B требует ~4.5 ГБ VRAM |
| CPU без GPU | UNVERIFIED | код поддержан (`device="cpu"`, float32), замер не снимался; ожидаемо медленнее реального времени |
| Интегрированная графика | BLOCKED | нет устройства; CUDA-путь недоступен |
| Мало RAM (<16 ГБ) | UNVERIFIED | 1.7B + ASR + MT требуют ~8–10 ГБ RSS |

Поддержка не считается подтверждённой только потому, что модель
загрузилась: для CPU/iGPU нужен отдельный замер синтеза.

## 8. Установка моделей

- XTTS-v2: страница «Модели» → XTTS-v2 → «Принять CPML». Только после
  этого появляются выбор движка и кнопка загрузки. Веса не входят в
  дистрибутив (CPML), скачиваются из официального кэша HuggingFace.
  Принятие хранится отдельно: `workspace/cpml_acceptance.json`; удаление
  файла или отзыв согласия снова блокирует XTTS.
- Qwen3-TTS 0.6B/1.7B: страница «Модели» → соответствующая карточка.
  Скачиваются модель и токенизатор; HuggingFace проверяет sha256 файлов,
  приложение дополнительно проверяет наличие `config.json` и весов.
- ZONOS3-Mini: страница «Модели» → ZONOS3-Mini, один safetensors (~2,3 ГБ).
- MOSS-TTS-Realtime: страница «Модели» → MOSS; дополнительно нужен кодек и
  пакет из GitHub. Без них карточка показывает причину, а не молчаливую ошибку.
- Автоматической загрузки при старте нет.

## 9. Релизные профили и CPML

- Стандартная сборка: Apache-2.0 движки доступны сразу, XTTS — опция
  после принятия CPML.
- Steam-сборка: `pyinstaller --clean --noconfirm --distpath ../03-ТЕСТОВЫЙ-EXE app/auraloom_steam.spec`.
  Spec кладёт в бандл `steam_release.flag`; runtime-политика видит его и
  использует Apache-дефолт. XTTS не входит в дистрибутив и не скачивается
  при старте.
- Единый источник правил — `tools/release_policy.py`: дефолтный движок,
  разрешённые движки, путь и проверка `cpml_acceptance.json`.
- `COQUI_TOS_AGREED` больше не выставляется при запуске приложения. Он
  появляется только после проверки принятия CPML — это технический флаг
  библиотеки Coqui, а не согласие пользователя.

## 10. Ограничения

- Qwen не поддерживает польский, турецкий, нидерландский, чешский,
  арабский, хинди — при выборе такого языка синтез вернёт понятную ошибку.
- Потокового API в `qwen-tts 0.1.1` нет: аудио отдаётся кусками по 0,5 с
  уже после полной генерации.
- Тон/живость XTTS (`temperature`, `speed`, `top_k`) частично переносятся
  на Qwen (`temperature`, `top_p`, `top_k`, `repetition_penalty`);
  `speed` у Qwen отсутствует.
- Голосовые профили общие: сравнение профилей не зависит от движка,
  `reference.wav` активного профиля используется всеми движками.
- ZONOS3 отдаёт 44,1 кГц; слой ресемплит в общие 24 кГц через torchaudio
  (линейный fallback — только если torchaudio недоступен).
- MOSS: ~11 ГБ VRAM и ~14 ГБ RAM, отдельный процесс; на 8–12 ГБ GPU
  работает только при выгрузке остальных моделей. Это ограничение
  оборудования, а не ошибка интеграции.
- `TtsBackend.unload()` теперь вызывает `_free()` (gc + `empty_cache`),
  иначе после ZONOS3/MOSS следующая модель не влезает в VRAM.

## 11. CI-гейт релиза

`tools/ci_release_gate.py` проверяет релизную схему до публикации:

- **apache-default** — `DEFAULT_ENGINE` входит в `APACHE_ENGINES`, у всех
  Apache-движков лицензия Apache-2.0 и `weights_redistributable=True`;
- **xtts-gate** — без `cpml_acceptance.json` политика не пускает XTTS,
  `sanitize_engine` откатывает на дефолт, `create("xtts")` бросает
  `PermissionError`; после принятия CPML движок создаётся, после отзыва —
  снова блокируется (проверка идёт во временном workspace);
- **steam-marker** — в бандле есть `steam_release.flag` (в корне или в
  `_internal/`) с содержимым `steam`, а `AURALOOM_RELEASE=steam` даёт
  профиль `steam`;
- **no-xtts-weights** — в бандле нет кэша `models--tts-hub--XTTS-v2` и
  файлов весов с `xtts` в пути; исходники `tools/*xtts*.py` допустимы.

Запуск:

```
python tools/ci_release_gate.py                     # бандл ../03-ТЕСТОВЫЙ-EXE/Auraloom
python tools/ci_release_gate.py --policy-only       # без сборки
python tools/ci_release_gate.py --bundle <папка> --json
```

Код возврата 0 — всё прошло, 1 — есть провал, 2 — ошибка запуска. Гейт
включён в `.github/workflows/release-gate.yml`: политические проверки и
тесты — на каждый push/PR, проверка собранного Steam-бандла — по
`workflow_dispatch`.
