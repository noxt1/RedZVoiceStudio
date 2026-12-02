# Auraloom — полный технический и лицензионный аудит: handoff

**Дата аудита:** 2026-12-01 (работы завершены 2026-12-02)
**Проект:** Auraloom (RedZ Voice Studio)
**Репозиторий:** `noxt1/RedZVoiceStudio`
**Локальный путь:** `C:\Users\cyril\Downloads\123\redz_mx_soundboard`

Документ нужен, чтобы продолжить работу без повторного исследования
репозитория. Каждый существенный вывод снабжён путём к файлу, ссылкой на
первоисточник и датой проверки. Непроверенное помечено `UNVERIFIED` — это не
синоним «наверное, всё в порядке».

Связанные документы (не дублируются здесь): каталог
[`../LEGAL/`](../LEGAL/README.md) — модели, зависимости, Qt, VB-CABLE, Steam,
SBOM и журнал решений; [`../REPOSITORY_TREE.md`](../REPOSITORY_TREE.md) —
полное дерево репозитория.

---

## Раздел 1. Состояние проекта

### Исходное состояние

| Параметр | Значение |
|---|---|
| Ветка | `work/auraloom-rc3-owner-feedback-2026-11-30` |
| HEAD на начало аудита | `be883fb` (`feat(kit): reuse the verified engine.zip when building the tester kit`) |
| Родительский коммит сборки | `d9420ed` (`fix(incoming): gate history replay by incoming_on and keep flags in sync`) |
| `git status` | чисто |
| Теги | отсутствуют |
| main | `origin/main`, не трогался |

### Что было на диске до аудита (не изменялось)

- `03-ТЕСТОВЫЙ-EXE/Auraloom-d9420ed/` — ONEDIR-сборка: `Auraloom.exe`
  197 620 170 Б (sha256 `221c5484…e727a`), `_internal/`, junction `engine/`.
- `05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ/Auraloom-RC3-d9420ed/` — комплект для тестера
  (`Auraloom-Setup.exe` 50 743 593 Б, `payload/app.zip` 680 036 364 Б,
  `payload/engine.zip` 5 874 220 325 Б, манифест, checksums).
- `05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ/Auraloom-RC3-d9420ed-Setup.zip` — 6 605 012 181 Б.
- RC3 и комплект **не изменялись** аудитом: они прочитаны, но не пересобраны
  и не перезаписаны.

### Ветки, созданные аудитом

Все три созданы от одного и того же коммита `be883fb`, как требовалось; работа
в них идёт последовательно, предыдущая ветка вливается в следующую merge-коммитом
(merge в `main`/RC3 не выполнялся).

| Ветка | Назначение | Состояние |
|---|---|---|
| `audit/technical-findings-2026-12-01` | технические находки и исправления кода | коммит `1cbba47` |
| `docs/licensing-compliance-2026-12-01` | лицензионное досье | коммит `8cb2b57` (+ merge `3624f15`) |
| `chore/repo-structure-2026-12-01` | структура репозитория, README, агентские правила, этот документ | этот коммит (+ merge `c40a722`) |

Удалённые ветки не создавались: аудит шёл локально, push не выполнялся.

### Коммиты

| SHA | Сообщение | Содержание |
|---|---|---|
| `1cbba47` | `fix(legal): verify every model licence, drop GPLv3-only Qt modules, pin the cable source` | `tools/model_registry.py`, `tools/mt_licenses.json`, `tools/qt_modules.py`, `tools/check_engine_licenses.py`, `tools/setup_env.ps1`, `app/cable.py`, `app/auraloom.spec`, `app/auraloom_qa.spec` |
| `3624f15` | merge audit → licensing | — |
| `8cb2b57` | `docs(legal): add the canonical licensing dossier for commercial release` | `Documentation/LEGAL/*` (10 файлов), `tools/legal_report.py` |
| `c40a722` | merge docs → структура | — |
| этот коммит | `docs: add comprehensive Auraloom audit handoff and repository structure` | `README.md`, `AGENTS.md`, `Documentation/README.md`, `Documentation/REPOSITORY_TREE.md`, `Documentation/AUDIT/*`, `Documentation/ARCHIVE/*`, `requirements-*.txt`, `tools/repo_tree.py`, ссылки в `TESTING.md` и `AUDIT_2026-11-19.md` |

### Перемещённые файлы

| Было | Стало |
|---|---|
| `01-ПРОЕКТ/Documentation/HANDOFF_2026-11-18.md` | `01-ПРОЕКТ/Documentation/ARCHIVE/HANDOFF_2026-11-18.md` |
| `01-ПРОЕКТ/Documentation/AUDIT_LEGACY_2026-11-22.md` | `01-ПРОЕКТ/Documentation/ARCHIVE/AUDIT_LEGACY_2026-11-22.md` |
| `01-ПРОЕКТ/Documentation/RC2_BUILD_REPORT.md` | `01-ПРОЕКТ/Documentation/ARCHIVE/RC2_BUILD_REPORT.md` |

История Git сохранена (`git mv`). Выбрано `Documentation/ARCHIVE/`, а не
`02-АРХИВ/`: каталог `02-АРХИВ/` исключён из Git (`.gitignore`, строка
`02-АРХИВ/`) — документы там выпали бы из репозитория.

---

## Раздел 2. Архитектура (фактическая, сверено с кодом)

```
app/voice_studio.py                     точка входа; выбирает Qt-интерфейс
  └─ qtapp/main.py                      QQmlApplicationEngine, контекст, история, автозапуск
       ├─ qtapp/app_state.py            состояние UI ↔ ядро (устройства, настройки, фразы)
       ├─ qtapp/live_engine.py          PTT / непрерывный режим, состояние, уровень
       ├─ qtapp/voice_controller.py     запись образца, дубли, сравнение
       ├─ qtapp/models.py               ListModel для QML
       └─ qml/                          main.qml, pages/*.qml, Auraloom/ (дизайн-система), icons/
  ├─ live_client.py                     subprocess + JSON-lines IPC с движком
  ├─ mic_bridge.py                      микрофон + фразы + TTS → одно выходное устройство
  ├─ wasapi_loopback.py                 захват системного звука (собеседники)
  ├─ incoming_tts.py                    озвучка входящего перевода в наушники
  ├─ cable.py                           VB-CABLE: поиск, проверка, установка
  ├─ hotkeys.py                         глобальные хоткеи (RegisterHotKey)
  └─ studio_paths.py                    workspace/engine/профили, single-instance lock

engine/python.exe tools/live_translate.py
  ASR: faster-whisper (CTranslate2)  →  MT: Helsinki-NLP opus-mt  →  TTS: tts_backends
```

- **UI ↔ backend**: QML-свойства и сигналы → объекты `qtapp/*`; тяжёлая работа
  в движке через `live_client.py` (JSON-lines через stdin/stdout).
- **Аудиотракт**: WASAPI (sounddevice/PyAudioWPatch) — выбор устройств,
  микшер, лимитер, ducking, монитор в наушники, вывод в VB-CABLE.
- **Установка моделей**: `tools/model_registry.py` (каталог, лицензии, размеры)
  + `qtapp/models.py` (UI) → скачивание из HF в `HF_HUB_CACHE`/`HF_HOME`.
- **Упаковка**: `app/auraloom_qa.spec` (ONEDIR) → `tools/build_kit.py`
  (Setup + payload + manifest) → `tools/kit_smoke.py` (проверка комплекта).

Модули Qt, которые реально используются: `QtCore`, `QtGui`, `QtWidgets`,
`QtQml`, `QtQuick`, `QtSvg`; в QML — `QtQuick`, `QtQuick.Controls`,
`QtQuick.Effects`, `QtQuick.Window`. Всё остальное — лишнее (см. раздел 5).

---

## Раздел 3. Состав зависимостей

Полный перечень с версиями, лицензиями и статусами — `../LEGAL/LICENSE_MATRIX.csv`
(217 компонентов) и `../LEGAL/SBOM.spdx.json` (SPDX 2.3). Здесь — то, что
нужно знать, не открывая таблицу.

Две среды: **бандл приложения** (~307 МБ после исправлений) и **движок**
(142 пакета, 5,47 ГБ). Обе распространяются вместе с продуктом.

| Компонент | Версия | Лицензия | Назначение | Статус |
|---|---|---|---|---|
| Python | 3.14 (app) / 3.12 (engine) | PSF-2.0 | среда | `VERIFIED` |
| PySide6 / shiboken6 | 6.12.0 | LGPLv3 / GPLv2 / GPLv3 | UI | `VERIFIED_WITH_OBLIGATIONS` |
| PyInstaller | 6.22.3 | GPLv2+ **с исключением** | сборка EXE | `VERIFIED_WITH_OBLIGATIONS` |
| PyAudioWPatch | 0.2.12.9 | Apache-2.0 | WASAPI loopback | `VERIFIED` |
| numpy / soundfile / sounddevice | 2.5.x / 0.14.0 / 0.5.6 | BSD-3 / BSD-3 (+libsndfile LGPL-2.1+) / MIT (+PortAudio MIT) | аудио и числа | `VERIFIED` |
| Pillow | 12.3.0 | MIT-CMU | иконки | `VERIFIED` |
| torch / torchaudio | 2.11.0+cu128 | BSD-3 | инференс | `VERIFIED` |
| CUDA runtime / cuDNN | из torch+cu128 | NVIDIA EULA / cuDNN SLA | GPU | `VERIFIED_WITH_OBLIGATIONS` |
| transformers / tokenizers / safetensors / huggingface_hub | 4.57.3 / 0.22.2 / 0.8.0 / 0.36.2 | Apache-2.0 | загрузка моделей | `VERIFIED` |
| ctranslate2 / faster-whisper | 4.8.5 / 1.2.1 | MIT | ASR | `VERIFIED` |
| coqui_tts | 0.28.0 | MPL-2.0 | XTTS | `VERIFIED_WITH_OBLIGATIONS` |
| qwen_tts | 0.1.1 | Apache-2.0 | Qwen3-TTS | `VERIFIED` |
| speechbrain | 1.1.2 | Apache-2.0 | только инструмент | `NOT_APPLICABLE` |
| lameenc / soxr / num2words | 1.9.0 / 1.1.0 / 0.5.14 | LGPL-3.0+ / LGPL-2.1+ / LGPL | аудио | `VERIFIED_WITH_OBLIGATIONS` |
| matplotlib / cycler / kiwisolver / torchcodec | 3.11.2 / 1.12.1 / 1.5.1 / 0.17.0 | не читается из метаданных | транзитивные | `UNVERIFIED` |
| **piper_tts** | **1.8.0** | **GPL-3.0-or-later** | не используется | **`BLOCKED`** |

**Воспроизводимость.** До аудита манифеста зависимостей не было вообще:
окружение собиралось командами `pip install` без фиксации версий, а
`tools/setup_env.ps1` ставил «свежие» пакеты. Добавлены снимки:
`01-ПРОЕКТ/requirements-app.txt` (11 строк) и
`01-ПРОЕКТ/requirements-engine.txt` (141 пин, сняты с рабочего движка;
`piper-tts` исключён осознанно). Версии не менялись — это фиксация факта.

---

## Раздел 4. Аудит моделей

Подробно — `../LEGAL/MODEL_LICENSES.md`. Лицензии прочитаны из карточек
моделей HF (`/api/models/<repo>` → `cardData.license`), по одному запросу на
репозиторий, 2026-12-01; для перевода сохранены commit SHA
(`tools/mt_licenses.json`).

| Модель | Репозиторий / sha | Лицензия | Коммерция | Распространение весов | Вывод |
|---|---|---|---|---|---|
| Whisper large-v3-turbo | `mobiuslabsgmbh/faster-whisper-large-v3-turbo` `0a363e9161cb` | MIT | да | да | можно |
| Whisper small | `Systran/faster-whisper-small` `536b0662742c` | MIT | да | да | можно |
| OPUS-MT (49 пар) | `Helsinki-NLP/opus-mt-*` | Apache-2.0 | да | да | можно + уведомление |
| OPUS-MT (3 пары) | `opus-mt-en-de` `6183067f769a`, `ru-en` `fbd6dc73284f`, `zh-en` `cf109095479d` | CC-BY-4.0 | да | да | можно + атрибуция |
| ZONOS3-Mini | `Zyphra/ZONOS3-Mini-hf` `e39d30df5601` | Apache-2.0 | да | да | можно (дефолт) |
| Qwen3-TTS 0.6B / 1.7B / токенизатор | `5d83992436ea` / `fd4b25438912` / `7dd38ad4e9ba` | Apache-2.0 | да | да | можно |
| MOSS-TTS-Realtime + кодек | `42e27c572225` / `3cd226ba2947` | Apache-2.0 | да | да | можно; рантайм `OpenMOSS/MOSS-TTS` — Apache-2.0 (GitHub API) |
| XTTS-v2 | `tts-hub/XTTS-v2` `345b56f6fbe2` | CPML (`other`) | **нет** | нет | **нельзя без разрешения** |
| Голос `es_MX-claude-high` | `rhasspy/piper-voices` | лицензия датасета не заявлена | — | — | `UNVERIFIED` |

Ключевая ошибка, найденная и исправленная: `tools/model_registry.py`
проставлял `CC-BY-4.0` **всем** парам opus-mt. Фактически CC-BY-4.0 только у
трёх; остальные 49 — Apache-2.0. Теперь лицензия берётся из
`tools/mt_licenses.json`, а неизвестная модель возвращает `UNVERIFIED`
(`mt_license()`), а не «наверное, CC-BY».

Про способ попадания моделей к пользователю: весов нет ни в `app.zip`, ни в
`engine.zip` — всё скачивается из HF при первом запуске. Это снимает вопрос
распространения весов, но не отменяет лицензию на использование и атрибуцию.

---

## Раздел 5. Qt / PySide6 — отдельный отчёт

### 5.1 Что фактически используется

`PySide6` 6.12.0 (Essentials + Addons). Импорты в коде: `QtCore`, `QtGui`,
`QtWidgets`, `QtQml`, `QtQuick`, `QtSvg`. QML: `QtQuick`,
`QtQuick.Controls`, `QtQuick.Effects`, `QtQuick.Window`.

### 5.2 Что фактически лежало в бандле `d9420ed`

395 МБ, **118** файлов `Qt6*.dll` — потому что PySide6 ставит все модули, а
хук PyInstaller собирает их целиком. Среди них модули, которые Qt выпускает
**только под GPLv3**:

`Qt6Charts`, `Qt6ChartsQml`, `Qt6DataVisualization(+Qml)`, `Qt6Graphs`,
`Qt6VirtualKeyboard(+Qml, Settings)`, `Qt6Quick3D*` (12 файлов),
`Qt6QuickTimeline(+BlendTrees)` — плюс плагин `qtvirtualkeyboardplugin.dll`.

Первоисточники (проверено 2026-12-01):

- <https://doc.qt.io/qt-6/qtcharts-index.html> — «Qt Charts is available under
  commercial licenses… In addition, it is available under the GNU General
  Public License, version 3.»
- <https://doc.qt.io/qt-6/qtvirtualkeyboard-index.html> — то же для Virtual
  Keyboard; <https://doc.qt.io/qt-6/qtquick3d-index.html> — то же для Quick 3D.
- <https://www.qt.io/licensing/open-source-lgpl-obligations> — «some parts of
  Qt are only provided under GPL for open source users, not under LGPL. Using
  these GPL licensed framework libraries requires your application or device to
  be licensed under GPL, as well.»

**Вывод:** бандл `d9420ed` в текущем виде нельзя распространять как закрытый
продукт — наличие GPLv3-only модулей означает требование GPLv3 на всё
приложение, а Valve такие компоненты в Steam-сборке прямо запрещает.

### 5.3 Что исправлено

`01-ПРОЕКТ/tools/qt_modules.py` — единая политика: GPLv3-only модули
вырезаются всегда, неиспользуемые LGPL-модули (WebEngine, Multimedia, 3D,
Positioning, Location, Sensors, Sql, Pdf, TextToSpeech, RemoteObjects, Scxml,
StateMachine, Test, QuickTest) — тоже. Фильтр применяется в
`app/auraloom_qa.spec` и `app/auraloom.spec` к `a.binaries` и `a.datas`.

Результат staging-сборки (`04-СБОРКИ-ДЛЯ-ТЕСТЕРОВ/Staging-audit-2026-12-01/`):

| Параметр | До | После |
|---|---|---|
| Размер бандла | 655 МБ | **307 МБ** |
| Qt6 DLL | 118 | **58** |
| GPLv3-only модули | есть | **нет** |
| Обязательные модули (Core, Gui, Widgets, Qml, Quick, QuickControls2, QuickTemplates2, QuickLayouts, QuickEffects, QuickShapes, Svg, Network, OpenGL, ShaderTools, Concurrent) | на месте | **на месте** |

### 5.4 Проверка LGPLv3 на реальной сборке

| Требование | Состояние |
|---|---|
| Динамическая линковка | выполнено: ONEDIR, отдельные DLL в `_internal/PySide6/` |
| Возможность заменить Qt | выполнено: файлы отдельные, проверки целостности DLL нет |
| Нет GPLv3-only модулей | выполнено в коде; **нужен новый комплект** (в `d9420ed` они есть) |
| Текст LGPLv3 + GPLv3 в поставке | **не выполнено**: нет каталога `LICENSES/` |
| Заметное уведомление об использовании Qt | **не выполнено**: нужен экран «О программе» |
| Исходники Qt (или письменное предложение) | **не выполнено**: нужен пункт в уведомлениях + адрес для запроса |
| EULA не ограничивает права LGPL | проверить при подготовке Steam EULA |
| Совместимость с PyInstaller/обновлениями | выполнено (ONEDIR, обновление файлами) |

### 5.5 Сценарии

**A — PySide6 + LGPLv3 (рекомендуется).** Стоимость 0. Нужны: `LICENSES/` с
текстами LGPLv3/GPLv3 и уведомлениями, экран уведомлений со ссылкой на
`download.qt.io/official_releases/qt/6.12/`, отсутствие запрета на
реверс-инжиниринг LGPL-части в EULA. Нельзя переходить на `--onefile`.

**B — Qt Commercial.** Подписка на именованного разработчика (1 или 3 года,
автопродление) + лицензия на распространение для устройств; отчислений с
проданных копий приложений нет, но право на распространение обусловлено
действующей подпиской (<https://www.qt.io/development/qt-framework/commercial-qt>,
<https://www.qt.io/faq/qt-commercial-licensing>). Нужна только если
понадобится статическая линковка или GPLv3-only модули.

**C — смена фреймворка (не рекомендуется).** wxPython (wxWindows Licence),
Tkinter (PSF), Kivy (MIT): все требуют переписать 9 страниц и 38 QML-компонентов
с нуля, теряют нативный вид и анимации. Проблему не решают — LGPLv3 уже
выполним. Подробнее — `../LEGAL/DISTRIBUTION_COMPLIANCE.md`.

### 5.6 Вердикт

**`COMPLIANT AFTER FIXES`.** Код приведён в соответствие (фильтр Qt), но
продукт станет compliant после упаковочных шагов 5.4 (тексты лицензий, экран
уведомлений, ссылка на исходники) и пересборки комплекта. Переписывать UI не
нужно.

---

## Раздел 6. VB-CABLE

Подробно — `../LEGAL/AUDIO_DRIVER_LICENSES.md`.

| Параметр | Значение (проверено 2026-12-01) |
|---|---|
| Официальная ссылка | `https://download.vb-audio.com/Download_CABLE/VBCABLE_Driver_Pack45.zip` |
| Размер / записей | 1 318 877 Б / 34, `testzip()` = None |
| SHA-256 | `b950e39f01af1d04ea623c8f6d8eb9b6ea5c477c637295fabf20631c85116bfb` |
| Подпись `VBCABLE_Setup_x64.exe` | `Valid`, издатель `CN=BUREL VINCENT Entrepreneur individuel, …, C=FR, SERIALNUMBER=423 734 177` |
| Условия | «We allow the distribution of the VB-CABLE package AS IS together with your application (freeware or commercial software).» + требование атрибуции `www.vb-cable.com` и donationware (<https://vb-audio.com/Services/licensing.htm>) |

**Что было:** `app/cable.py` качал пакет с двух GitHub-зеркал по
`raw.githubusercontent.com/.../HEAD/...`, проверял только размер (>50 000 Б),
не проверял подпись и не показывал атрибуцию.

**Что сделано:** единственный официальный источник, сверка SHA-256, при
несовпадении — приём только с валидной подписью VB-Audio, иначе отказ с
объяснением; интерактивная установка (UAC), атрибуция `cable.ATTRIBUTION` в
сообщениях и уведомлениях.

**Статус:** `VERIFIED_WITH_OBLIGATIONS`. Открытый вопрос: лицензии VB-Audio
при продаже организациям (обязанность распространителя).

---

## Раздел 7. Другие зависимости и ресурсы

- **Иконки** (`app/qtapp/qml/icons/*.svg`, 31 файл) и `app/studio.ico` —
  нарисованы для проекта, сторонних лицензий нет (проверено по отсутствию
  атрибуции в репозитории; `UNVERIFIED` в смысле «нет письменного
  подтверждения авторства»).
- **Шрифты** — только системные (Segoe UI), файлы шрифтов не распространяются.
- **Голосовые подсказки** `voices/prompts/*.wav` (18 файлов) + `manifest.json`:
  заявлено «Apache-2.0 (es_MX-claude-high) + MIT (piper)», но в метаданных
  голоса поля лицензии нет → `UNVERIFIED`, см. раздел 4.
- **`voices/THIRD-PARTY-NOTICES.md`** — устарел и частично неверен (утверждает,
  что Piper полностью удалён, хотя `piper_tts` был в движке; проставляет
  CC-BY-4.0 всем opus-mt). Каноническая замена —
  `../LEGAL/THIRD_PARTY_NOTICES.md`; файл в `voices/` стоит либо обновить
  ссылкой, либо удалить (решение владельца, чтобы не менять бандл ресурсов).
- **Ресурсы RedM** (`lines.json`, `client.lua`, `config.lua`, `fxmanifest.lua`,
  `server.lua`, `keybinds.lua`, `html/`, `player/`, `sounds/`) — код проекта;
  `sounds/` содержит пользовательские записи, права на них нужно подтвердить
  у владельца (в репозитории нет явного указания авторства).

---

## Раздел 8. Лицензионная матрица

Полная таблица — `../LEGAL/LICENSE_MATRIX.csv`. Сводка по 217 компонентам:
`VERIFIED` — 147, `VERIFIED_WITH_OBLIGATIONS` — 62, `BLOCKED` — 2
(`piper_tts`, XTTS-v2), `UNVERIFIED` — 5, `NOT_APPLICABLE` — 1.

| Компонент | Лицензия | Коммерция | Распространение | Статус | Что требуется |
|---|---|---|---|---|---|
| Qt / PySide6 6.12 | LGPLv3 (GPLv2/GPLv3 альтернативы) | да | да | `VERIFIED_WITH_OBLIGATIONS` | тексты LGPLv3+GPLv3, уведомление, исходники Qt, заменяемые DLL |
| GPLv3-only модули Qt | GPLv3 | только под GPL | нет | **исключены** | не поставлять (сделано) |
| Whisper CT2 (2) | MIT | да | да | `VERIFIED` | уведомление |
| OPUS-MT (49) | Apache-2.0 | да | да | `VERIFIED_WITH_OBLIGATIONS` | уведомление |
| OPUS-MT (3) | CC-BY-4.0 | да | да | `VERIFIED_WITH_OBLIGATIONS` | атрибуция Helsinki-NLP |
| ZONOS3-Mini | Apache-2.0 | да | да | `VERIFIED` | уведомление + NOTICE |
| Qwen3-TTS (3 репо) | Apache-2.0 | да | да | `VERIFIED` | уведомление |
| MOSS-TTS + кодек + рантайм | Apache-2.0 | да | да | `VERIFIED` | уведомление |
| XTTS-v2 | CPML | **нет** | нет | **`BLOCKED`** | письменное разрешение Coqui или исключить |
| `piper_tts` | GPL-3.0-or-later | нет | нет | **`BLOCKED`** | удалить из движка |
| Coqui TTS (код) | MPL-2.0 | да | да | `VERIFIED_WITH_OBLIGATIONS` | уведомление + исходники пакета |
| PyTorch / torchaudio | BSD-3 | да | да | `VERIFIED` | уведомление |
| CUDA / cuDNN | NVIDIA EULA | да | да | `VERIFIED_WITH_OBLIGATIONS` | текст EULA, товарные знаки NVIDIA |
| PyInstaller | GPLv2+ с исключением | да | да | `VERIFIED_WITH_OBLIGATIONS` | текст исключения |
| VB-CABLE | VB-Audio donationware | да | да | `VERIFIED_WITH_OBLIGATIONS` | `www.vb-cable.com` + donationware |
| `es_MX-claude-high` | не заявлена | — | — | `UNVERIFIED` | заменить подсказки или подтвердить |

---

## Раздел 9. Проблемы

| ID | Критичность | Проблема | Файл | Доказательство | Влияние | Решение | Статус |
|---|---|---|---|---|---|---|---|
| P-01 | P0 | `piper_tts` (GPL-3.0-or-later) внутри распространяемого `engine.zip` | `tools/setup_env.ps1` (строка `pip install piper-tts`) | `METADATA` пакета: `License: GPL-3.0-or-later`; GitHub `OHF-Voice/piper1-gpl` → `GPL-3.0`; `tools/check_engine_licenses.py` → exit 1 | коммерческая поставка невозможна, Steam запрещает GPL-код | убрано из `setup_env.ps1`; добавлен гейт; из готового движка нужно `pip uninstall piper-tts` | **исправлено в коде, движок требует очистки** |
| P-02 | P0 | GPLv3-only модули Qt в бандле `d9420ed` (Charts, DataVisualization, Graphs, VirtualKeyboard, Quick 3D, Quick Timeline) | `app/auraloom_qa.spec` | список DLL; doc.qt.io/qt-6/qtcharts-index.html и др. | требует GPLv3 на всё приложение | `tools/qt_modules.py` + фильтр в spec; проверено staging-сборкой | **исправлено, нужен новый комплект** |
| P-03 | P0 | XTTS-v2 (CPML, некоммерческая) предлагается в платном продукте | `tools/release_policy.py`, `tools/tts_backends.py` | `cardData.license: other / coqui-public-model-license` | запрет коммерческого использования | не включать в коммерческую/Steam-конфигурацию до письменного разрешения | **открыт (юр.)** |
| P-04 | P1 | Всем 52 моделям opus-mt проставлена лицензия CC-BY-4.0 | `tools/model_registry.py` | 49 × `apache-2.0`, 3 × `cc-by-4.0` по HF API | неверные обязательства, нет различия «проверено/не проверено» | лицензии из `tools/mt_licenses.json`, `UNVERIFIED` для неизвестных | исправлено |
| P-05 | P1 | VB-CABLE с GitHub-зеркал по `HEAD`, без checksum/подписи/атрибуции | `app/cable.py` | два `raw.githubusercontent.com/.../HEAD/...` | подмена драйвера ядра, нарушение условий VB-Audio | официальный URL + SHA-256 + Authenticode + атрибуция | исправлено |
| P-06 | P1 | Нет манифеста зависимостей и фиксации версий | `01-ПРОЕКТ/requirements-*.txt` (отсутствовали) | `git ls-files` без requirements | сборка невоспроизводима | `requirements-app.txt`, `requirements-engine.txt` | исправлено |
| P-07 | P2 | Лицензия голоса `es_MX-claude-high` не подтверждена | `voices/prompts/manifest.json` | в метаданных голоса нет поля лицензии | неясные права на 18 wav | подтвердить или заменить подсказки синтезом Apache-2.0 движка | открыт |
| P-08 | P2 | 4 пакета движка с нечитаемой лицензией (`matplotlib`, `cycler`, `kiwisolver`, `torchcodec`) | движок | `METADATA` без валидного `License` | риск невыполненных уведомлений | подтвердить или удалить (они не нужны приложению) | открыт |
| P-09 | P2 | `app/auraloom.spec` не собирается: `ModuleNotFoundError: takes_model` | `app/auraloom.spec` | `gui_crash.log` от 2026-12-01 09:53 | устаревшая точка сборки вводит в заблуждение | удалить spec или добавить `app/qtapp` в `pathex` (как в `auraloom_qa.spec`) | открыт |
| P-10 | P3 | Дрейф документации: `voices/THIRD-PARTY-NOTICES.md` неверен, `Documentation/README.md` устарел на 24.11 | `voices/…`, `Documentation/README.md` | сверка с кодом | агенты и владелец читают неверное | `THIRD_PARTY_NOTICES` в LEGAL (сделано), индекс обновлён (сделано); файл в `voices/` требует решения | частично |

---

## Раздел 10. Структура репозитория

Полное дерево — `../REPOSITORY_TREE.md` (генерируется
`tools/repo_tree.py`, проверка свежести — `--check`).

Что сделано:

- Корневой `README.md` переписан: что за продукт, возможности, архитектура,
  требования, установка, сборка, тестирование, структура, ссылки на
  документацию, таблица лицензионных ограничений. Убраны ссылки на
  несуществующие каталоги (`installers/`, `requirements-dev.txt`).
- `Documentation/README.md` — индекс обновлён: добавлены `LEGAL/`, `AUDIT/`,
  `REPOSITORY_TREE.md`, `AGENTS.md`, архив; убраны ссылки на перемещённые
  документы; исправлены факты (503 теста вместо 127, ONEDIR вместо onefile).
- `Documentation/ARCHIVE/` — три устаревших документа с пояснением.
- `AGENTS.md` в корне — правила для людей и агентов (что читать, что нельзя
  трогать, как проверять, что фиксировать).
- `Documentation/REPOSITORY_TREE.md` — новое, генерируемое дерево.
- Ничего из рабочего кода, ресурсов, тестов и сборок не удалено. Перенос
  только `git mv` (история сохранена). `02-АРХИВ/` не тронут.

---

## Раздел 11. Проверки

| Что | Команда | Результат |
|---|---|---|
| Компиляция | `python -m compileall -q app tools tests` | OK (exit 0) |
| Тесты | `python -m unittest discover -s tests -q` (`QT_QPA_PLATFORM=offscreen`) | **503 теста OK, 1 skipped**, 11,2 с |
| Лицензионный гейт движка | `python tools/check_engine_licenses.py --engine <движок>` | **exit 1**: 142 пакета, 1 блокер (`piper_tts`), 7 с обязательствами, 4 проверить |
| Фильтр Qt (unit) | `python -c "import qt_modules; …"` | GPLv3-only → DROP; Core/Quick/QuickControls2/Svg/Effects/ShaderTools/OpenGL → KEEP |
| Staging-сборка | `python -m PyInstaller --clean --noconfirm --distpath ../04-СБОРКИ-ДЛЯ-ТЕСТЕРОВ/Staging-audit-2026-12-01 --workpath build/staging_audit_2026-12-01 app/auraloom_qa.spec` | успешно; 307 МБ, 58 DLL, 155 файлов убрано фильтром |
| Запуск staging-сборки | `QT_QPA_PLATFORM=offscreen ./Auraloom.exe` | процесс жил 25 с; в `logs/diagnostics.log` события 07:07:07 — монитор наушников открыт, ducking-проверка прошла → Qt-интерфейс и аудиотракт загрузились |
| Генерация матрицы/SBOM | `python tools/legal_report.py --engine <движок>` | 217 компонентов; SPDX 2.3, 217 пакетов, 0 висячих связей, 0 пустых лицензий |
| Дерево репозитория | `python tools/repo_tree.py --check` | актуально |

**Что не проверено (важно):**

- **Чистая установка** и **bundled-модели** на новой машине — `UNVERIFIED`
  (в комплекте моделей нет, скачивание не проверялось аудитом).
- **Железо**: микрофон, наушники, Razer Seiren Mini, PTT, реальный VB-CABLE —
  `UNVERIFIED` (нет доступа к ручному прогону).
- **GUI-клики** в новой сборке — не выполнялись (проверен только запуск и
  загрузка аудиотракта).
- `pyside6-qmllint` в окружении отсутствует — QML-валидация `UNVERIFIED`.
- Steam-деплой не выполнялся (не запрашивался).

---

## Раздел 12. Юридические вопросы владельцу

### С кем нужно связаться

| Кому | Вопрос | Почему опубликованной лицензии недостаточно |
|---|---|---|
| **Coqui** (правопреемник прав на XTTS-v2) | коммерческое использование XTTS-v2 в платном приложении, когда веса скачивает сам пользователь | CPML прямо запрещает коммерческое использование; клик пользователя по лицензии — согласие пользователя, а не разрешение Auraloom |
| **VB-Audio** | нужны ли лицензии при продаже организациям/корпоративным клиентам | условия требуют покупки лицензий там, где конечный пользователь не может поддержать проект |
| **NVIDIA** (или юрист) | достаточно ли текста CUDA EULA в уведомлениях при продаже через Steam | EULA разрешает распространение, но требует включения условий и упоминания товарных знаков |
| **Юрист** | формулировки EULA и политики возвратов, совместимость с LGPLv3 | LGPLv3 запрещает ограничивать права получателя; типовые EULA Steam это иногда нарушают |

Не требуется обращаться: Helsinki-NLP (CC-BY-4.0 закрывается атрибуцией),
Qwen/Zyphra/OpenMOSS/OpenAI (Apache-2.0/MIT), The Qt Company (LGPLv3
достаточно при выполнении требований).

### Шаблон письма 1 — Coqui (XTTS-v2)

```
Subject: Commercial licensing question — XTTS-v2 (CPML) in a paid Windows desktop application

Hello,

My name is <owner>, I develop Auraloom, a Windows desktop application for
role-play servers (RedM/FiveM). Auraloom performs real-time speech translation
locally on the user's machine: speech recognition, machine translation and
text-to-speech with the user's own voice (voice cloning).

I would like to offer XTTS-v2 as one of the optional TTS engines:

- The application is distributed for a fee (planned: Steam, Windows x64).
- XTTS-v2 weights are NOT bundled. The user downloads them from the official
  Hugging Face repository (tts-hub/XTTS-v2) after explicitly accepting the
  Coqui Public Model License inside the application.
- Synthesis runs entirely locally on the user's hardware. We do not provide a
  hosted service and do not resell inference.
- The model is used only to synthesise speech from text using a voice sample
  the user provides for their own use.

Could you please confirm whether this use is permitted under a commercial
licence, and if so, what terms and fees would apply? If commercial use is not
permitted, we will remove the engine from the commercial build.

Thank you for your time.

<owner>, Auraloom
<contact>
```

### Шаблон письма 2 — VB-Audio (лицензии при продаже)

```
Subject: VB-CABLE distribution with a commercial desktop application — licence check

Hello,

I develop Auraloom, a paid Windows desktop application. For audio routing we
recommend VB-CABLE to our users: the application offers to download the
official package from download.vb-audio.com and run your signed installer
interactively. We verify the package SHA-256 and the Authenticode signature
before running it, and we credit www.vb-cable.com as donationware in the
application and in the documentation.

I have read https://vb-audio.com/Services/licensing.htm and understand that
distribution of the standard VB-CABLE package together with commercial
software is allowed while the donationware model remains applicable.

My question: if our customers include companies or organizations whose
employees cannot individually support the project, do we (the distributor) need
to purchase VB-CABLE licences, and how should we account for that? We would
like to keep our distribution compliant.

Thank you.

<owner>, Auraloom
<contact>
```

**Письма не отправлены** — это делает владелец.

### Решения, которые должен принять владелец

1. Оставлять ли XTTS-v2 в продукте (до ответа Coqui — нет).
2. Нужны ли GPLv3-only модули Qt (если да — Qt Commercial, иначе они не
   возвращаются в бандл).
3. Что делать с голосовыми подсказками `es_MX-claude-high` (подтвердить или
   перезаписать).
4. Удалять ли `piper-tts` из существующего движка и пересобирать комплект
   (по-хорошему — да, до передачи тестеру коммерческой версии).
5. Под какой лицензией распространяется сам код Auraloom (сейчас не оформлено).

---

## Раздел 13. Итоговая готовность

**Можно использовать в коммерческой версии:** Whisper CT2 (обе модели),
ZONOS3-Mini, Qwen3-TTS 0.6B/1.7B + токенизатор, MOSS-TTS-Realtime + кодек,
49 моделей OPUS-MT (Apache-2.0), PyTorch/torchaudio, CUDA runtime, PySide6 под
LGPLv3 (при выполнении упаковочных требований), VB-CABLE, PyInstaller.

**Можно после выполнения условий:** 3 модели OPUS-MT (CC-BY-4.0 → атрибуция);
Qt (тексты лицензий, экран уведомлений, ссылка на исходники, новый комплект
без GPLv3-модулей); Coqui TTS как код (MPL-2.0 → исходники пакета); CUDA
(текст EULA); VB-CABLE (атрибуция + donationware); профессиональное
развёртывание VB-CABLE (лицензии).

**Нельзя без отдельного разрешения:** XTTS-v2 (CPML).

**Пока не подтверждено:** лицензия голоса `es_MX-claude-high`; лицензии
`matplotlib`/`cycler`/`kiwisolver`/`torchcodec`; юридическая трактовка
donationware в стране продажи.

**Требуется исключить:** `piper_tts` из движка; GPLv3-only модули Qt из
бандла (уже исключены кодом, но нужен новый комплект).

---

## Раздел 14. Следующие действия

### P0 — блокирует коммерческий выпуск

1. Удалить `piper-tts` из рабочего движка
   (`<engine>\python.exe -m pip uninstall -y piper-tts`), прогнать
   `tools/check_engine_licenses.py` до `exit 0`, пересобрать `engine.zip`.
2. Пересобрать бандл и комплект из текущей ветки (Qt-фильтр уже в коде),
   прогнать `tools/kit_smoke.py`, проверить, что GPLv3-модулей нет.
3. Получить ответ Coqui по XTTS или выключить движок в коммерческой сборке.
4. Добавить в поставку `LICENSES/` (LGPLv3, GPLv3, `THIRD_PARTY_NOTICES.md`) и
   экран «О программе → Third-party notices».

### P1 — до релиза

5. Ссылка на исходники Qt 6.12 + адрес для запроса в уведомлениях.
6. Проверить EULA/Steam-договор на отсутствие запрета реверс-инжиниринга
   LGPL-части.
7. Решить судьбу `voices/prompts` (подтвердить лицензию или заменить).
8. Убрать 4 пакета с нечитаемой лицензией из движка (или подтвердить).
9. Обновить `voices/THIRD-PARTY-NOTICES.md` ссылкой на канонический документ
   или удалить дубль.

### P2 — желательно

10. Починить или удалить `app/auraloom.spec` (P-09).
11. Добавить в CI `tools/repo_tree.py --check` и
    `tools/check_engine_licenses.py`, чтобы дрейф ловился автоматически.
12. Проверить, что `pyaudiowpatch` попадает в бандл (в spec он есть, в движке
    его нет — WASAPI loopback может не работать в сборке; `UNVERIFIED`).

### P3 — документация

13. Прогнать `MANUAL_TEST.md`: часть шагов устарела (хоткей, стартовые
    настройки, срок хранения истории).
14. Записать в `CHANGELOG.md` ссылку на архивные пути для трёх перемещённых
    документов.

---

## Приложение. Команды для воспроизведения аудита

```bat
cd 01-ПРОЕКТ

:: лицензии моделей перевода (сеть, один запрос на модель)
python tools\legal_report.py --engine ..\02-АРХИВ\Auraloom-previous\engine

:: лицензии пакетов движка (код возврата 1 = блокер)
python tools\check_engine_licenses.py --engine ..\02-АРХИВ\Auraloom-previous\engine

:: тесты
python -m compileall -q app tools tests
set QT_QPA_PLATFORM=offscreen
python -m unittest discover -s tests -q

:: staging-сборка (не перезаписывает готовые сборки)
python -m PyInstaller --clean --noconfirm ^
  --distpath ..\04-СБОРКИ-ДЛЯ-ТЕСТЕРОВ\Staging-audit-2026-12-01 ^
  --workpath build\staging_audit_2026-12-01 app\auraloom_qa.spec

:: дерево репозитория
python tools\repo_tree.py --check
```

Проверка лицензий конкретной модели вручную:

```
https://huggingface.co/api/models/<owner>/<repo>   -> cardData.license, sha
```
