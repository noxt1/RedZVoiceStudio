# Auraloom — инвентаризация компонентов дистрибутива (Sprint 10)

Дата: 2026-12-05. Источник — **фактический** payload текущего комплекта
`05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ/Auraloom-Current/payload` (не `.spec`, не manifest,
не список файлов репозитория). Инвентарь получен тем же кодом, которым
работает Commercial Release Gate: `tools/archive_inventory.py` +
`tools/commercial_profile.py`.

Машиночитаемая версия: [`COMPONENT_INVENTORY.json`](COMPONENT_INVENTORY.json)
(276 контролируемых записей, 17 групп, 15 159 182 Б).

## 1. Метод

1. `archive_inventory.inspect(payload)` раскрывает `app.zip` и `engine.zip`
   (включая вложенные архивы) и возвращает 59 105 записей.
2. `commercial_profile.classify()` относит каждую запись к категории
   (`voice_resource`, `model_weights`, `executable`, `unknown_binary`,
   `runtime`, `data`, `build_output`) по расширению **и** сигнатуре.
3. Для всех контролируемых записей считается SHA-256 по фактическому
   содержимому внутри архива.
4. Записи группируются по пакету-источнику и каталогу; группа получает
   назначение, источник и лицензию; статус наследуется от решения по группе.
5. Одинаковые файлы по разным путям сохраняются **отдельно** (важен путь),
   но в таблице указано число уникальных SHA-256.

Команда воспроизведения:

```text
python tools/ci_release_gate.py --commercial --bundle ../05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ/Auraloom-Current/payload
```

## 2. Итог

| Показатель | Значение |
|---|---|
| Записей в `app.zip` | 3 291 |
| Записей в `engine.zip` | 55 546 (+ 105 во вложенных архивах) |
| Контролируемых артефактов | **276** |
| из них аудио (`voice_resource`) | **198** |
| из них бинарных | **78** |
| Групп | 17 |
| Суммарный объём контролируемых | 15,2 МБ |

Распределение по итоговым статусам:

| Статус | Файлов | Группы |
|---|---|---|
| `BLOCKED` | 1 | `tools-fixture-outgoing-ru-wav` |
| `CONDITIONAL` | 1 | `silero-vad-v6` |
| `UNVERIFIED` | 274 | остальные 15 групп |
| `APPROVED` | **0** | — |

`APPROVED` не присвоен ни одному новому компоненту: для этого нет
доказательств прав на голос/музыку и нет записи в уведомлениях.

## 3. Аудиоресурсы (198 файлов)

| Группа | Файлов | Байт | Уник. SHA | Контейнер | Назначение | Источник | Лицензия | Статус |
|---|---|---|---|---|---|---|---|---|
| `player-mp3-phrase-audio` | 132 | 2 899 095 | 127 | `app.zip` | озвученные реплики звуковой панели, 33 фразы × 4 языка (`mx_NN[_en/_it/_ow].mp3`) | репозиторий `player/mp3`, генерируется пайплайном проекта | не задокументирована | `UNVERIFIED` |
| `voice-prompts-legacy-18wav` | 18 | 2 546 472 | 18 | `app.zip` | legacy voice prompts для записи образца | `HirCoir/Piper-TTS-Spanish` + `rhasspy/piper-voices` (голос `es_MX-claude-high`) | веса без LICENSE; происхождение не установлено | `UNVERIFIED` |
| `zonos3-tts-ref-reference` | 1 | 177 644 | 1 | `app.zip` | адаптированный reference ZONOS3-Mini (`tts_ref/`) | репозиторий `voices/prompts/tts_ref`, синтез проекта | права на голос-источник не подтверждены | `UNVERIFIED` |
| `tools-fixture-outgoing-ru-wav` | 1 | 118 828 | 1 | `app.zip` | бенчмарк-фикстура исходящего пути | `tools/bench_outgoing.py`: **синтезирована XTTS** из `prompt_01.wav` | **CPML** (выход XTTS-v2, некоммерческая) | **`BLOCKED`** |
| `gradio-demo-assets` | 9 | 2 513 849 | 9 | `engine.zip` | демо-аудио и тестовые данные gradio | `site-packages/gradio/media_assets`, `test_data` | Apache-2.0 у пакета; происхождение сэмплов не проверялось | `UNVERIFIED` |
| `scipy-test-data` | 22 WAV | 72 226 (аудио) | 22 | `engine.zip` | тестовые WAV научного стека | `site-packages/scipy/io/tests/data` | BSD-3-Clause (пакет), данные не проверялись | `UNVERIFIED` |
| `cpython-test-data` | 14 | 215 922 | 12 | `engine.zip` | тестовые аудиофайлы стандартной библиотеки | `engine/python/Lib/test/{audiodata,sndhdrdata,test_email/data}` | PSF-2.0 | `UNVERIFIED` |
| `coqui-tts-test-audio` | 1 | 83 812 | 1 | `engine.zip` | выход вокодера в тестах coqui-tts | `site-packages/TTS/vocoder/pqmf_output.wav` | MPL-2.0 (пакет) | `UNVERIFIED` |

Дубли по содержимому (сохранены как отдельные пути): 5 пар mp3
(`mx_04_en`, `mx_17_en`, `mx_18_en`, `mx_27_en`, `mx_32_en`), 2 пары файлов
CPython (`sndhdr.wav`, `sndhdr.aiff` в `sndhdrdata` и `test_email/data`).
Одинаковые байты не дают основание считать их одним компонентом: важны
место в дистрибутиве и назначение.

Разбивка 132 mp3: 33 реплики × 4 языка (es/en/it/ow) — полный набор, ни одного
лишнего файла; 127 уникальных SHA-256 означает, что 5 озвучек совпали
побайтно между языками.

## 4. Бинарные компоненты (78 файлов)

| Группа | Файлов | Байт | Уник. SHA | Назначение | Источник | Лицензия | Статус |
|---|---|---|---|---|---|---|---|
| `silero-vad-v6` | 1 | 1 245 151 | 1 | ONNX-модель VAD (фильтр тишины в ASR) | колесо `faster-whisper 1.2.1`, upstream `snakers4/silero-vad` | **MIT** (Silero Team) | `CONDITIONAL` |
| `scipy-test-data` | 24 | 4 043 129 | 24 | тестовые `.npz/.npy` | `site-packages/scipy/**/tests` | BSD-3-Clause | `UNVERIFIED` |
| `joblib-test-data` | 30 | 11 784 | 15 | тестовые pickle/npy | `site-packages/joblib/test/data` | BSD-3-Clause | `UNVERIFIED` |
| `numpy-test-data` | 8 | 2 568 | 8 | тестовые `.npy/.npz/.pkl` | `site-packages/numpy/**/tests/data` | BSD-3-Clause | `UNVERIFIED` |
| `matplotlib-sample-data` | 4 | 244 010 | 4 | демонстрационные данные | `site-packages/matplotlib/mpl-data/sample_data` | PSF-based | `UNVERIFIED` |
| `onnxruntime-test-data` | 2 | 800 | 2 | тестовые ONNX-модели | `site-packages/onnxruntime/datasets` | MIT | `UNVERIFIED` |
| `sentencepiece-normalization-data` | 4 | 974 344 | 4 | таблицы NFKC/NMT (нужны в рантайме) | `site-packages/sentencepiece/package_data` | Apache-2.0 (пакет) | `UNVERIFIED` |
| `librosa-runtime-data` | 1 | 5 225 | 1 | таблицы интервалов (нужны при импорте) | `site-packages/librosa/core/intervals.msgpack` | ISC (пакет) | `UNVERIFIED` |
| `qwen-tts-tokenizer-assets` | 1 | 4 271 | 1 | mel-фильтры tokenizer_25hz | `site-packages/qwen_tts/core/tokenizer_25hz/vq/assets` | Apache-2.0 заявлена у пакета | `UNVERIFIED` |
| `unclassified` | 3 | 52 | 2 | содержимое вложенного `ziptestdata.zip` (`binary.file`, `utf-16.file`) | `engine/python/Lib/test/test_importlib/resources` | PSF-2.0 | `UNVERIFIED` |

Отдельно: 8 файлов `.whl`/`.egg` (pip, setuptools, wheel, примеры importlib)
после уточнения классификации **не** считаются моделями/весами — это архивы
дистрибутивов Python (`archive` → `data/runtime`). Это была ошибка
классификации Sprint 9, исправленная в `commercial_profile.classify()`.

## 5. `faster_whisper/assets/silero_vad_v6.onnx` — разбор

| Вопрос | Ответ | Доказательство |
|---|---|---|
| Кто поставляет файл | пакет `faster-whisper 1.2.1` (SYSTRAN), файл лежит в колесе: `faster_whisper/assets/silero_vad_v6.onnx` | `site-packages/faster_whisper/assets/`, `dist-info/RECORD`; `vad.py:291` — `os.path.join(get_assets_path(), "silero_vad_v6.onnx")` |
| Что это | предобученная **ONNX-модель** (веса) Voice Activity Detection, не Python-код и не «вспомогательный runtime» | файл 1 245 151 Б, загружается через `onnxruntime.InferenceSession` (`vad.py:310`) |
| Откуда берётся | из колеса PyPI при установке движка; в рантайме **не скачивается** — поставляется внутри дистрибутива | `vad.py:13` — «adapted from https://github.com/snakers4/silero-vad»; каталог `assets` в колесе |
| Лицензия самого файла | **MIT**, Copyright (c) 2020-present Silero Team | `snakers4/silero-vad/blob/master/LICENSE`; ответ мейнтейнера в discussion #817 (2026-10-25): «MIT» для ONNX-модели; PyPI-метаданные `silero-vad` — MIT |
| Коммерческое распространение | разрешено MIT при сохранении copyright и текста лицензии | MIT, условие об уведомлении |
| Как отражать в профиле | компонент `silero-vad-v6` (`type: asr_model`), `sha256 4cbf549b…17d2`, `bundle_paths` для обоих вариантов пути; статус `CONDITIONAL`, пока MIT-уведомление не внесено в `THIRD_PARTY_NOTICES.md` и ревизия модели не закреплена | `tools/commercial_release_profile.json` |

Замечание: лицензия Python-пакета (`faster-whisper` MIT) **не** использовалась
как доказательство для весов — лицензия взята из upstream-репозитория модели и
подтверждена ответом мейнтейнера. Ревизия конкретного файла не установлена
(в колесе нет commit-ссылки), поэтому условие `pin_model_revision` остаётся
невыполненным, а статус — `CONDITIONAL`, а не `APPROVED`.

SHA-256 файла в дистрибутиве: `4cbf549b8326f60f80f2536d9eefeb450a9abe83365a098031c89719f1be17d2`.

## 6. Почему необъявленные компоненты попадают в дистрибутив

| Причина | Механизм | Что попало |
|---|---|---|
| Весь каталог `tools/` объявлен данными приложения | `app/auraloom_qa.spec`: `(ROOT/tools, "tools")` → PyInstaller `datas` → `app.zip` | 154 файла, включая `tools/fixtures/outgoing_ru.wav` (**BLOCKED**) и dev-скрипты |
| Весь каталог `player/` объявлен данными | тот же spec: `(ROOT/player, "player")` | 132 mp3 + `index.html` |
| Весь каталог `voices/` объявлен данными | тот же spec: `(ROOT/voices, "voices")` | 18 prompts + `manifest.json` + `tts_ref/*.wav` |
| `engine.zip` собирается обходом **всего** каталога движка | `build_kit.zip_tree(engine, "engine")` без фильтров; `build_installer.materialize_engine` — тоже без фильтров | CPython `Lib/test`, `site-packages/**/tests`, `tests/data`, `datasets`, `.whl/.egg`, демо-данные gradio |
| Модель входит в сторонний пакет | `faster-whisper` кладёт VAD-модель в своё колесо | `silero_vad_v6.onnx` |
| Runtime-данные пакетов | `sentencepiece` (NFKC-таблицы), `librosa` (интервалы), `qwen_tts` (mel-фильтры) | 6 файлов, нужны для работы движка |

Масштаб «случайных» данных: в `engine.zip` **9 814 файлов / 187,5 МБ** лежат в
каталогах `tests`, `Lib/test`, `test_data`. Это не модели и не код, который
Auraloom вызывает, а тестовые наборы сторонних пакетов и CPython.

Дубли: 5 пар идентичных mp3, 2 пары файлов CPython, 15 уникальных SHA на 30
файлов joblib (одни и те же массивы в разных pickle-версиях).

## 7. Что внесено в Commercial Profile

Добавлены 4 компонента (статусы существующих **не менялись**):

| ID | Тип | Статус | Пути | Обоснование |
|---|---|---|---|---|
| `silero-vad-v6` | `asr_model` | `CONDITIONAL` | `faster_whisper/assets/silero_vad_v6.onnx`, `engine/Lib/site-packages/...` | MIT подтверждён; условия: уведомление в `THIRD_PARTY_NOTICES.md`, закрепление ревизии |
| `player-mp3-phrase-audio` | `voice_resource` | `UNVERIFIED` | `player/mp3/*.mp3` | права на голос/запись не задокументированы |
| `zonos3-tts-ref-reference` | `voice_resource` | `UNVERIFIED` | `voices/prompts/tts_ref/*.wav` | голос-источник не задокументирован |
| `tools-fixture-outgoing-ru-wav` | `test_fixture` | **`BLOCKED`** | `tools/fixtures/outgoing_ru.wav` | выход XTTS-v2 (CPML) |

Не добавлялись записи для тестовых данных сторонних пакетов: это не
компоненты продукта, а случайное содержимое. Их наличие обязано блокировать
коммерческий выпуск, пока упаковка не исправлена.

Профиль закреплён новым SHA-256:
`0ef9b91e2f29b00f06b2609c6a281d7c5c798f0f289fad25d7cbe51c3e2968b7`.

## 8. Что остаётся заблокированным

| Блокер | Причина |
|---|---|
| `xtts-v2` (`BLOCKED`) | CPML, некоммерческая лицензия |
| `voice-prompts-legacy-18wav` (`UNVERIFIED`) | происхождение 18 WAV не установлено |
| `player-mp3-phrase-audio` (132) | нет документа о правах на озвучку реплик |
| `zonos3-tts-ref-reference` | нет документа о правах на reference-голос |
| `tools-fixture-outgoing-ru-wav` | выход XTTS (CPML) |
| `silero-vad-v6` | нет MIT-уведомления в `THIRD_PARTY_NOTICES.md`, ревизия не закреплена |
| Тестовые данные `engine.zip` (≈9 800 файлов, 187 МБ) | не должны поставляться; упаковка не фильтруется |
| `sentencepiece`/`librosa`/`qwen_tts` runtime-данные | нужны, но лицензия данных не зафиксирована в профиле |

## 9. Что нельзя удалять «на глаз»

- `sentencepiece/package_data/*.bin`, `librosa/core/intervals.msgpack` — нужны
  при импорте; удаление сломает движок.
- `qwen_tts/.../mel_filters.npz` — часть токенизатора Qwen3-TTS.
- `player/mp3`, `voices/prompts` — функциональность приложения (реплики,
  подсказки при записи). Удаление — продуктовое решение, а не чистка.
- `Lib/test` и `site-packages/**/tests` не нужны в рантайме, но их исключение
  меняет состав `engine.zip` и требует прогона движка с моделями (в этой среде
  недоступно) — вынесено в рекомендации, а не выполнено.
