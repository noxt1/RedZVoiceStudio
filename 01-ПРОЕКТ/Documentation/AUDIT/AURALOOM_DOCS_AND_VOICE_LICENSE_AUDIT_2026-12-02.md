# Auraloom — сверка документации с кодом и проверка лицензии `es_MX-claude-high`

**Дата:** 2026-12-02
**Ветка:** `docs/sync-and-voice-license-2026-12-02`
**Коммит с изменениями:** `253854cfef1b91c1adda538979c7193c75b98fa6`
**Область:** только документация и лицензионный статус. Функции приложения,
аудиотракт, RC4 и установщики не менялись.

---

## 1. Ветка и итоговый commit

- Ответвление от опубликованного состояния `chore/repo-structure-2026-12-01`
  (HEAD `76f8b392357d1f3a50e3b5473e9428bb7bb1afb8`, совпадал с `origin`).
- Рабочая ветка: `docs/sync-and-voice-license-2026-12-02`.
- Коммит с изменениями: `253854cfef1b91c1adda538979c7193c75b98fa6`
  (`docs(legal): sync the docs with the ZONOS3 default and hold the voice at UNVERIFIED`).
- Этот файл правился отдельным коммитом `docs(audit): record the audit commit`,
  поэтому HEAD ветки может быть на один документационный коммит впереди;
  фактический HEAD — `git rev-parse HEAD` в ветке
  `docs/sync-and-voice-license-2026-12-02`.
- Merge в `main` и RC3 не выполнялся.

## 2. Состояние репозитория до и после

**До:**

| Параметр | Значение |
|---|---|
| Ветка | `chore/repo-structure-2026-12-01` |
| HEAD | `76f8b39` |
| HEAD == origin | да (`76f8b39…1afb8`) |
| Рабочее дерево | чистое |
| Тесты | 524 OK, 1 skip (по прошлому спринту) |

**После:**

| Параметр | Значение |
|---|---|
| Ветка | `docs/sync-and-voice-license-2026-12-02` |
| Изменены | документы, `voices/prompts/manifest.json`, `tools/legal_report.py` (данные статуса), регенерированные `LICENSE_MATRIX.*` и `SBOM.spdx.json` |
| Исполняемый код приложения | не изменялся |
| Сборочные конфигурации | не изменялись |
| `04-СБОРКИ-ДЛЯ-ТЕСТЕРОВ/`, `05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ/` | не изменялись |

`tools/legal_report.py` — не «код приложения», а таблица данных, из которой
генерируются `LICENSE_MATRIX.csv/json` и `SBOM.spdx.json`. Без правки статуса
там матрица и документация противоречили бы друг другу; `LEGAL/README.md`
прямо требует пересобирать матрицу скриптом, а не руками.

## 3. Найденные противоречия в документации

Источник истины — код: `tools/release_policy.py`, `tools/tts_backends.py`,
`tools/model_registry.py`, `app/qtapp/app_state.py`, `tools/ci_release_gate.py`.

| № | Документ | Что было написано | Что в коде |
|---|---|---|---|
| 1 | `Documentation/README.md`, «Назначение проекта» | живой перевод = `Whisper → opus-mt → XTTS-v2` | `tts_backends`; дефолт `zonos3-mini` (`release_policy.DEFAULT_ENGINE`) |
| 2 | `Documentation/README.md`, схема архитектуры | `faster-whisper + opus-mt + XTTS-v2` | `faster-whisper + opus-mt + tts_backends` |
| 3 | `Documentation/README.md` | тяжёлый стек = «torch + coqui-tts» | torch + transformers + coqui-tts (+ отдельное окружение MOSS) |
| 4 | `Documentation/README.md`, таблица документов | `TTS_ENGINES.md` = «XTTS-v2 и Qwen3-TTS» | в `ENGINE_SPECS` пять движков |
| 5 | `Documentation/README.md`, карта проекта | `dist/Auraloom.exe` (onefile) | `dist/` содержит только `beta/`; рабочий бандл — ONEDIR в `03-ТЕСТОВЫЙ-EXE/Auraloom` |
| 6 | `ARCHITECTURE.md`, схема | `tts_backends (XTTS / Qwen3)` | пять движков |
| 7 | `ARCHITECTURE.md`, IPC | `load` = «загрузить ASR + перевод + XTTS» | загружается выбранный движок, дефолт — ZONOS3-Mini |
| 8 | `ARCHITECTURE.md`, IPC | `set_tts`: только `xtts`/`qwen…` | также `zonos3-mini`, `moss-tts-realtime` (`release_policy.ALL_ENGINES`) |
| 9 | `ARCHITECTURE.md`, п. 3.3 | два бэкенда (`Xtts`, `Qwen`) | `Zonos3Backend`, `QwenBackend`, `MossBackend`, `XttsBackend` |
| 10 | `ARCHITECTURE.md`, шапка | «Проверено 2026-11-16» | TTS-слой добавлен 2026-11-24, MOSS позже |
| 11 | `AI_HANDOFF.md` | Voice Studio = «клонирование XTTS-v2» | клонирование движком по выбору, дефолт Apache |
| 12 | `AI_HANDOFF.md`, схема | `faster-whisper + opus-mt + XTTS` | `+ tts_backends` |
| 13 | `AI_HANDOFF.md` | «синтез XTTS-v2 с клоном голоса» как факт | синтез через `tts_backends`, XTTS — опция при CPML |
| 14 | `AI_HANDOFF.md`, таблица моделей | нет MOSS-TTS-Realtime | движок есть в каталоге (`moss-tts-realtime`) |
| 15 | `AI_HANDOFF.md`, железо | «основной потребитель — XTTS» | потребитель — выбранный движок; замеры сняты на XTTS |
| 16 | `AI_HANDOFF.md`, аудио-маршрут | `ASR → перевод → XTTS` | `ASR → перевод → TTS` |
| 17 | `AI_HANDOFF.md`, таблица готовности | «TTS: XTTS / Qwen 0.6B / 1.7B» | ZONOS3 — дефолт, плюс MOSS |
| 18 | `AI_HANDOFF.md`, лицензии | PASS «для Qwen» | Apache-движки ZONOS3/Qwen/MOSS; XTTS — CPML |
| 19 | `LEGAL/README.md`, `MODEL_LICENSES.md`, `legal_report.py`, корневой `README.md`, `voices/THIRD-PARTY-NOTICES.md`, `voices/prompts/manifest.json` | голос `es_MX-claude-high` = `VERIFIED_WITH_OBLIGATIONS`, «Apache-2.0» | доказательств для такого статуса нет (раздел 6–8) |
| 20 | `LEGAL/LICENSE_DECISIONS.md`, Q-03 | «открыт» про 4 пакета | закрыт 2026-12-02: лицензии прочитаны из файлов `LICENSE` и внесены как `LICENSE_OVERRIDES` |

Проверено и **не** является противоречием: «31 реплика» в README против
33 записей в `lines.json` — 31 пресет + пользовательские (`PRODUCT_SPECIFICATION.md`,
«Банк 33 фраз (31 пресет + пользовательские)»).

## 4. Какие документы исправлены

| Документ | Что сделано |
|---|---|
| `01-ПРОЕКТ/Documentation/README.md` | цепочка перевода, схема, состав тяжёлого стека, описание `TTS_ENGINES.md`, карта проекта; добавлен раздел **«TTS: что чем является»** с разделением: рабочая конфигурация / тестовая сборка / коммерческий профиль / экспериментальное / отключённое / историческое |
| `01-ПРОЕКТ/Documentation/ARCHITECTURE.md` | шапка (дата сверки TTS), схема, `load`, `set_tts`, п. 3.3 |
| `01-ПРОЕКТ/Documentation/AI_HANDOFF.md` | пункты 11–18 таблицы выше; пометка в заголовке «Состояние на 2026-11-28» |
| `README.md` (корень) | строка лицензий голоса → `UNVERIFIED` |
| `Documentation/LEGAL/README.md` | статус голоса → `UNVERIFIED`; отдельный абзац «Открытый вопрос (P1, не блокер)» |
| `Documentation/LEGAL/MODEL_LICENSES.md` | раздел голоса переписан: три объекта (датасет / веса / производные), таблицы доказательств, обоснование статуса, варианты замены |
| `Documentation/LEGAL/LICENSE_DECISIONS.md` | новое решение D-08, уточнён Q-02, закрыт Q-03 |
| `Documentation/LEGAL/THIRD_PARTY_NOTICES.md` | текст уведомления для поставки: голос больше не заявлен как Apache-2.0 |
| `voices/THIRD-PARTY-NOTICES.md` | то же для ресурсов приложения |
| `voices/prompts/manifest.json` | поле `license` → `UNVERIFIED…`, добавлено `license_checked: 2026-12-02` |
| `tools/legal_report.py` | статус голоса → `UNVERIFIED`, `NOASSERTION` |
| `Documentation/LEGAL/LICENSE_MATRIX.csv/json`, `SBOM.spdx.json` | регенерированы `tools/legal_report.py` |
| `Documentation/REPOSITORY_TREE.md` | регенерирован `tools/repo_tree.py` после добавления этого файла |

## 5. Архитектура, подтверждённая исходниками

Проверено чтением кода 2026-12-02.

**TTS-движки** — `tools/tts_backends.py` (`ENGINE_SPECS`), `tools/release_policy.py`:

| id | Модель | Лицензия | Веса распространяемы | По умолчанию |
|---|---|---|---|---|
| `zonos3-mini` | ZONOS3-Mini | Apache-2.0 / MIT (рантайм) | да | **да** (`DEFAULT_ENGINE`) |
| `qwen3-tts-0.6b` | Qwen3-TTS 12Hz 0.6B Base | Apache-2.0 | да | нет |
| `qwen3-tts-1.7b` | Qwen3-TTS 12Hz 1.7B Base | Apache-2.0 | да | нет |
| `moss-tts-realtime` | MOSS-TTS-Realtime | Apache-2.0 | да | нет (экспериментальный) |
| `xtts` | XTTS-v2 | CPML (некоммерческая) | **нет** | нет |

**Порядок выбора и fallback** — `release_policy.py`:

- `available_engines()` фильтрует список по `engine_allowed()`;
- `sanitize_engine()` возвращает разрешённый id либо `DEFAULT_ENGINE`;
  запрещённый XTTS вернуть не может;
- `app/qtapp/app_state.py` при старте читает `tts_engine` из
  `ui_settings.json` и пропускает его через `sanitize_engine()`;
- `blocked_reason()` даёт текст отказа для XTTS без CPML.

**Гейт CPML:** `engine_allowed("xtts")` = наличие `cpml_acceptance.json`
(`license == "Coqui Public Model License 1.0"`, `version >= 1`, `accepted=true`)
в workspace. Файла нет → XTTS не показывается в `ttsEngineItems`, не
скачивается (`tools/live_translate.py`), не загружается.

**Профиль Steam:** `is_steam_release()` — `AURALOOM_RELEASE=steam` /
`AURALOOM_CHANNEL` / `AURALOOM_STEAM` либо `steam_release.flag` рядом с EXE или
в `_MEIPASS`. Профиль меняет только метку релиза и дефолт остаётся Apache.

**Реестр моделей** — `tools/model_registry.py`: TTS-каталог собирается из
`tts_backends.engine_ids()`, поэтому отдельного списка движков нет; Piper в
каталоге отсутствует. Языковые пакеты берут TTS из `DEFAULT_ENGINE`, а не XTTS
(комментарий в `language_pack()`).

**Fallback при отсутствии весов:** `MODEL_MISSING` — ASR и перевод работают,
`speak()` возвращает `tts_error`, движок не падает.

**Piper:** в поставке отсутствует; `check_distribution.py` и
`check_engine_licenses.py` падают, если он появится. `app/voice_prompts.py`
при отсутствии wav возвращает `None`.

## 6. Результат проверки датасета

| Поле | Значение | Источник |
|---|---|---|
| Заявленный URL | `https://huggingface.co/spaces/HirCoir/Piper-TTS-Spanish` | MODEL_CARD голоса |
| Тип объекта | **Space** (SDK `docker`), не dataset | `huggingface.co/api/spaces/HirCoir/Piper-TTS-Spanish`; `api/datasets/...` → 404/401 |
| Автор | `HirCoir` | API Space |
| Revision | `dd9664ff4143af8664c05c56765a2426a851a53a` | API Space (lastModified 2025-11-20) |
| Лицензия в cardData | `apache-2.0` | API Space |
| Описание, атрибуция, ограничения | **отсутствуют**: README — YAML-заголовок + строка-заглушка «Check out the configuration reference…» | `…/spaces/HirCoir/Piper-TTS-Spanish/raw/main/README.md` |
| Сторонние материалы с отдельными условиями | не указаны | там же |
| Ограничения на коммерческое применение | не заявлены | там же |

Вывод по A: лицензия датасета заявлена как Apache-2.0, но сам «датасет» —
demo-Space без описания данных. Это не подтверждает ни происхождение
обучающих данных, ни права на тембр.

## 7. Результат проверки весов голоса

| Поле | Значение | Источник |
|---|---|---|
| Репозиторий | `rhasspy/piper-voices`, `es/es_MX/claude/high/` | API tree |
| Revision репозитория | `42301ec547bc2939386cf0ae9f9050ca05b1d3af` | `api/models/rhasspy/piper-voices` |
| Файлы в каталоге голоса | `MODEL_CARD` (247 Б), `es_MX-claude-high.onnx` (63 122 309 Б), `es_MX-claude-high.onnx.json`, `samples/` | API tree каталога |
| Отдельный `LICENSE` у голоса | **нет** | там же |
| `LICENSE` в корне репозитория | **нет** (только `README.md` 497 Б и `voices.json`) | API tree корня |
| Метаданные весов (`.onnx.json`) | поля лицензии нет; `"dataset": "claude"` | raw `.onnx.json` |
| Заявление MODEL_CARD | `## Dataset` → URL + `License: apache-2.0`. О весах — ничего | raw MODEL_CARD |
| Лицензия карточки репозитория | `license: mit` — единственное поле cardData, без текста лицензии | API models |
| Исходный файл весов в Space | `es_MX-claude-14947-epoch-high.onnx` | API Space (список файлов) |

Вывод по B: **прямого разрешения на распространение весов нет.** Есть только
заявление о лицензии датасета в 247-байтной карточке и общий тег `mit` на
репозиторий-коллекцию. Тег `apache-2.0` на Space описывает репозиторий Space,
а не модель.

## 8. Результат проверки коммерческих прав

| Объект | Что известно о коммерческом использовании |
|---|---|
| Датасет (`HirCoir/Piper-TTS-Spanish`) | Apache-2.0 в cardData Space; текст лицензии не приложен; отдельного заявления о коммерческом использовании нет |
| Веса (`es_MX-claude-high.onnx`) | ничего: ни разрешения, ни запрета |
| Синтезированная речь (18 файлов `voices/prompts/*.wav`) | ничего: условия производных материалов не описаны |
| Передача весов конечному пользователю | не применимо: веса не поставляются |
| Использование в составе платного продукта | не заявлено |

Запрета нет ни в одном первоисточнике, поэтому `BLOCKED` не ставится.

## 9. Источники и URL (все проверены 2026-12-02)

1. MODEL_CARD голоса — `https://huggingface.co/rhasspy/piper-voices/raw/main/es/es_MX/claude/high/MODEL_CARD`
2. Листинг каталога голоса — `https://huggingface.co/api/models/rhasspy/piper-voices/tree/main/es/es_MX/claude/high`
3. Корень репозитория голосов — `https://huggingface.co/api/models/rhasspy/piper-voices/tree/main`
4. Метаданные репозитория (sha, cardData) — `https://huggingface.co/api/models/rhasspy/piper-voices`
5. `.onnx.json` голоса — `https://huggingface.co/rhasspy/piper-voices/raw/main/es/es_MX/claude/high/es_MX-claude-high.onnx.json`
6. Метаданные Space (автор, sha, cardData, список файлов) — `https://huggingface.co/api/spaces/HirCoir/Piper-TTS-Spanish`
7. README Space — `https://huggingface.co/spaces/HirCoir/Piper-TTS-Spanish/raw/main/README.md`
8. Проверка отсутствия dataset-репозитория — `https://huggingface.co/api/datasets/HirCoir/Piper-TTS-Spanish` (401/404)
9. Альтернативный голос `es_MX-ald-medium` — `https://huggingface.co/rhasspy/piper-voices/raw/main/es/es_MX/ald/medium/MODEL_CARD` (датасет `rmcpantoja/Ald_Mexican_Spanish_speech_dataset`, Unlicense)
10. Список голосов es/es_ES — `https://huggingface.co/api/models/rhasspy/piper-voices/tree/main/es/es_ES`

Код, на который опираются выводы раздела 5:
`01-ПРОЕКТ/tools/release_policy.py`, `tools/tts_backends.py`,
`tools/model_registry.py`, `tools/live_translate.py`,
`app/qtapp/app_state.py`, `app/voice_prompts.py`, `tools/ci_release_gate.py`.

## 10. Итоговый статус голоса

**`UNVERIFIED`** (было `VERIFIED_WITH_OBLIGATIONS`).

Обоснование:

- повышение до `VERIFIED`/`VERIFIED_WITH_OBLIGATIONS` опиралось бы только на
  заявление о лицензии **датасета**, что прямо запрещено правилом из
  `LEGAL/README.md` («лицензия одного компонента не переносится на другой»);
- лицензия **весов** не установлена: `LICENSE` нет ни у голоса, ни у
  репозитория, в `.onnx.json` поля нет, MODEL_CARD про веса молчит;
- `BLOCKED` не ставится: запрета на коммерческое использование нет ни в одном
  источнике.

Статус распространён на: `LICENSE_MATRIX.json/csv` (1 компонент `UNVERIFIED`),
`SBOM.spdx.json` (`NOASSERTION`), корневой `README.md`, `LEGAL/README.md`,
`LEGAL/MODEL_LICENSES.md`, `LEGAL/THIRD_PARTY_NOTICES.md`,
`voices/THIRD-PARTY-NOTICES.md`, `voices/prompts/manifest.json`.

**Что реально распространяется:** 18 файлов `voices/prompts/prompt_01..18.wav`
(заранее синтезированная речь). Веса модели в поставку не входят.

## 11. Что нужно сделать, если статус остался `UNVERIFIED`

Один из вариантов закрывает вопрос:

1. **Письменное подтверждение правообладателя.** Запрос владельцу Space
   `HirCoir`: распространяются ли веса `es_MX-claude-high` под Apache-2.0 и
   допускается ли их коммерческое использование (в том числе синтезированной
   речи). Ответ приложить к `MODEL_LICENSES.md` со ссылкой и датой.
2. **Файл лицензии в первоисточнике.** Появление `LICENSE` или явного поля
   `license` в каталоге `es/es_MX/claude/high` либо публикация датасета как
   dataset-репозитория с лицензией и атрибуцией.
3. **Исключение из коммерческой поставки.** Удалить/заменить
   `voices/prompts/*.wav` и поправить `manifest.json`.

Техническая возможность исключения (проверено по коду, **не выполнялось**):

- `app/voice_prompts.py::synthesize_prompt` возвращает `None`, если файла нет —
  подсказка просто не звучит, падений нет;
- голос не участвует в рантайме: живой перевод и панель работают голосом
  пользователя через `tts_backends`;
- правок Python-кода и сборочных конфигураций не требуется — только файлы
  подсказок и `manifest.json`;
- альтернатива в том же языке: `es_MX-ald-medium` (датасет под Unlicense,
  обучен от `es_ES-davefx`). Пересборка wav потребует вернуть
  `tools/build_prompt_audio.py`, удалённый вместе с Piper, — это отдельная
  задача вне текущего спринта.

Рекомендуемый следующий шаг: отправить запрос `HirCoir` (вариант 1) и
параллельно оценить замену подсказок на `es_MX-ald-medium` (вариант 3) как
безопасный путь для коммерческого профиля.

## 12. Результаты проверок

| Проверка | Команда | Результат |
|---|---|---|
| Тесты | `python -m unittest discover -s tests -q` | `Ran 524 tests` — `OK (skipped=1)`, exit 0 |
| Компиляция | `python -m compileall -q app tools tests` | exit 0, ошибок нет |
| Матрица и SBOM | `python tools/legal_report.py --engine <движок> --out Documentation/LEGAL` | 216 компонентов: 151 `VERIFIED`, 62 `VERIFIED_WITH_OBLIGATIONS`, 1 `UNVERIFIED` (голос), 1 `BLOCKED` (XTTS), 1 `N/A` |
| Дерево репозитория | `python tools/repo_tree.py` затем `--check` | перестроено, затем `REPOSITORY_TREE.md актуален`, exit 0 |
| Гейт движка | `python tools/check_engine_licenses.py --engine <движок>` | 141 пакет, 0 блокеров, 7 обязательств, 0 неизвестных, exit 0 |
| Устаревшие упоминания XTTS в актуальных документах | `grep -n "XTTS\|Coqui" Documentation/{README,ARCHITECTURE,AI_HANDOFF,TTS_ENGINES}.md` | все совпадения — либо в контексте «опция по CPML / замеры / гейт», либо в датированных исторических записях (заголовок коммита `18d20de`, лог тестов 2026-11-24). Утверждений «XTTS — действующий движок» не осталось |
| Ссылки и пути в документации | скрипт-проверка всех относительных markdown-ссылок в 6 документах | `broken: 0` |
| Diff без случайных изменений | `git status --short`, `git diff --stat` | только файлы из раздела 4; просмотр `git diff` не выявил правок вне области спринта |

## 13. Подтверждение неизменности RC4, `main` и RC3

- `main` не трогался: все коммиты в `docs/sync-and-voice-license-2026-12-02`.
- RC3 не трогался.
- Тестовая сборка RC4 не пересобиралась: `04-СБОРКИ-ДЛЯ-ТЕСТЕРОВ/`,
  `05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ/`, `03-ТЕСТОВЫЙ-EXE/` не изменялись и не
  пересобирались, SHA установщиков и `app.zip` остались прежними.
- Веса и пользовательские модели не изменялись.
- Голос не заменялся: `voices/prompts/*.wav` остались на месте, изменён только
  `manifest.json` (лицензионное поле).
- Destructive-команды (`reset --hard`, `clean -fd`, `push --force`) не
  выполнялись.
