# Auraloom — итоговый handoff аудита (2026-12-02)

Документ завершает технический и лицензионный аудит, начатый 2026-12-01.
Он отвечает на вопрос «что именно проверено, что исправлено, что осталось и
как это перепроверить самостоятельно» — без пересказа предыдущего отчёта.

- Подробный разбор и доказательства по каждому пункту:
  [`AURALOOM_FULL_AUDIT_HANDOFF_2026-12-01.md`](AURALOOM_FULL_AUDIT_HANDOFF_2026-12-01.md)
- Лицензионное досье (матрица, SBOM, уведомления):
  [`../LEGAL/README.md`](../LEGAL/README.md)

Статусы: `VERIFIED` · `VERIFIED_WITH_OBLIGATIONS` · `BLOCKED` · `UNVERIFIED` ·
`NOT_APPLICABLE`. Всё, что не проверено запуском или первоисточником, помечено
`UNVERIFIED` — даже если выглядит очевидным.

---

## 1. Проверенная ветка и точный SHA

| Что | Значение |
|---|---|
| Ветка | `chore/repo-structure-2026-12-01` |
| Код и документы проверены на коммите | `8490184cd35c9da59d2feae769ed94efd3870cfa` |
| База аудита (RC3-комплект, не менялся) | `be883fb` |
| `main` | `9fc19e4` — не менялся, merge не выполнялся |
| RC3-ветка | `work/auraloom-rc3-owner-feedback-2026-11-30` = `be883fb` — не менялась |
| Этот документ | добавлен следующим коммитом после `8490184` |

Цепочка коммитов аудита (все — от `be883fb`, без merge в `main`/RC3):

```
1cbba47  fix(legal): verify every model licence, drop GPLv3-only Qt modules, pin the cable source
3624f15  merge(audit): verified licence and build fixes into the licensing branch
8cb2b57  docs(legal): canonical licensing dossier
c40a722  merge(docs): licensing dossier into the repository-structure branch
6e80328  docs: audit handoff + repository structure
8490184  fix(legal): ship the licence texts and gate the built distribution
```

---

## 2. Состояние репозитория до и после

**До (`be883fb`, 2026-12-01).** Ветка с RC3-комплектом; `main` на коммите
`9fc19e4`. Каталогов `Documentation/LEGAL/`, `Documentation/AUDIT/`,
`Documentation/ARCHIVE/` не существует. Корневой `README.md` ссылается на
`requirements.txt`, которого в репозитории нет. Лицензий моделей в репозитории
нет вовсе; в коде одна строка `CC-BY-4.0` на все пары opus-mt. `piper-tts`
ставится скриптом `tools/setup_env.ps1`. VB-CABLE качается с
`raw.githubusercontent.com/.../HEAD/...`. Собранный `d9420ed` содержит 118 Qt
DLL, включая GPLv3-only модули, и не содержит ни одного файла лицензий.

**После (`8490184`).** Появились: лицензионное досье (10 файлов + SPDX SBOM),
два handoff-документа, архив устаревших документов, `AGENTS.md`, генерируемое
дерево репозитория, `LICENSES/` с текстами LGPLv3/GPLv3, гейт пакетов движка,
гейт собранного дистрибутива, тесты лицензий. `README.md` описывает реальный
продукт, `requirements-app.txt` / `requirements-engine.txt` фиксируют версии.
`piper-tts` удалён из установочного скрипта, GPLv3-only модули Qt вырезаются
спекой, VB-CABLE качается только с официального URL и сверяется по SHA-256 и
подписи.

Итог по объёму: 39 файлов, +10 954 / −99 строк относительно `be883fb`.

---

## 3. Изменённые файлы

**Новые (ключевые).**

| Файл | Зачем |
|---|---|
| `01-ПРОЕКТ/LICENSES/{LGPL-3.0.txt,GPL-3.0.txt,README.md}` | тексты лицензий, которые уезжают с продуктом |
| `01-ПРОЕКТ/tools/check_distribution.py` | гейт фактических файлов собранного комплекта |
| `01-ПРОЕКТ/tests/test_distribution_gate.py` | 23 теста: нарушения ловятся, чистый комплект проходит |
| `01-ПРОЕКТ/tools/check_engine_licenses.py` | гейт лицензий пакетов движка |
| `01-ПРОЕКТ/tools/qt_modules.py` | политика Qt: что GPLv3-only, что не используется |
| `01-ПРОЕКТ/tools/legal_report.py` | генерация `LICENSE_MATRIX.*` и `SBOM.spdx.json` из метаданных |
| `01-ПРОЕКТ/tools/mt_licenses.json` | фактические лицензии 52 моделей opus-mt + commit SHA |
| `01-ПРОЕКТ/tools/repo_tree.py` | генерация `REPOSITORY_TREE.md` (`--check`) |
| `01-ПРОЕКТ/requirements-app.txt`, `requirements-engine.txt` | зафиксированные зависимости (141 пакет движка, без `piper-tts`) |
| `01-ПРОЕКТ/Documentation/LEGAL/*` (10 файлов) | каноническое лицензионное досье: решения, модели, ПО, драйвер, уведомления, соответствие, матрица CSV/JSON, SBOM |
| `01-ПРОЕКТ/Documentation/AUDIT/AURALOOM_FULL_AUDIT_HANDOFF_2026-12-01.md` | разбор с доказательствами |
| `01-ПРОЕКТ/Documentation/AUDIT/AURALOOM_FULL_AUDIT_HANDOFF_2026-12-02.md` | этот документ |
| `01-ПРОЕКТ/Documentation/ARCHIVE/*` | три устаревших документа (перенесены `git mv`) |
| `01-ПРОЕКТ/Documentation/REPOSITORY_TREE.md` | дерево, генерируемое скриптом |
| `AGENTS.md` | правила для следующего агента |

**Изменённые.**

| Файл | Что изменено |
|---|---|
| `01-ПРОЕКТ/tools/model_registry.py` | `mt_license()` читает `mt_licenses.json`; неизвестная модель → `UNVERIFIED` |
| `01-ПРОЕКТ/tools/setup_env.ps1` | `piper-tts` не устанавливается |
| `01-ПРОЕКТ/app/cable.py` | `OFFICIAL_URL`, `PINNED_SHA256`, `PINNED_SIZE`, `SIGNER_HINTS`, `ATTRIBUTION`, `verify_package()`, `signature_status()` |
| `01-ПРОЕКТ/app/auraloom_qa.spec`, `app/auraloom.spec` | фильтр Qt (`tools/qt_modules.py`) + `LICENSES/` в `datas` (без них сборка падает) |
| `01-ПРОЕКТ/Documentation/README.md`, `AI_HANDOFF.md` | индекс документации и указатель на аудит |
| `README.md` (корень), `01-ПРОЕКТ/TESTING.md`, `Documentation/AUDIT_2026-11-19.md` | приведены к фактическому состоянию, ссылки поправлены |

---

## 4. Какие проблемы обнаружены

Полные доказательства — в документе от 01.12, таблица P-01…P-10. Здесь
состояние на 02.12 и две новые проблемы, найденные при проверке сборки.

| # | Уровень | Проблема | Состояние 02.12 |
|---|---|---|---|
| P-01 | P0 | `piper_tts` GPL-3.0-or-later внутри поставляемого `engine.zip` | **исправлено в коде**, готовый движок требует `pip uninstall piper-tts` (владелец) |
| P-02 | P0 | GPLv3-only модули Qt (Charts, DataVisualization, Graphs, VirtualKeyboard, Quick 3D, Quick Timeline) в бандле `d9420ed` | **исправлено**, новый комплект 02.12 их не содержит |
| P-03 | P0 | XTTS-v2 (CPML, некоммерческая) доступен в продуктовой конфигурации | **открыт (юридический)**: нужен письменный ответ Coqui |
| P-04 | P1 | Одна лицензия CC-BY-4.0 на все 52 пары opus-mt | **исправлено**: 49 × Apache-2.0, 3 × CC-BY-4.0, у каждой SHA |
| P-05 | P1 | VB-CABLE с GitHub-зеркал по `HEAD`, без checksum и подписи | **исправлено**: официальный URL, SHA-256, Authenticode |
| P-06 | P1 | Нет манифеста зависимостей | **исправлено**: `requirements-app.txt`, `requirements-engine.txt` |
| P-07 | P2 | Лицензия голоса `es_MX-claude-high` не подтверждена | **открыт** |
| P-08 | P2 | 4 пакета движка с нечитаемой лицензией (`matplotlib`, `cycler`, `kiwisolver`, `torchcodec`) | **открыт** |
| P-09 | P2 | `app/auraloom.spec` не собирается (`ModuleNotFoundError: takes_model`) | **открыт** (сборка для тестеров идёт через `auraloom_qa.spec`) |
| P-10 | P3 | Дрейф документации (`voices/THIRD-PARTY-NOTICES.md`, старый индекс) | **частично**: индекс и LEGAL обновлены, файл в `voices/` требует решения владельца |
| **P-11** | **P0** | В собранном комплекте **нет файлов лицензий вообще**: `LICENSES/` отсутствует, хотя `THIRD_PARTY_NOTICES.md` обещает их пользователю | **исправлено 02.12**: тексты в `LICENSES/`, обе спеки их кладут, сборка без них падает, гейт проверяет |
| **P-12** | **P1** | Нарушения лицензий можно было увидеть только в исходниках: собранный комплект ничем не проверялся | **исправлено 02.12**: `tools/check_distribution.py` + 23 теста |

---

## 5. Какие исправления внесены

1. **Лицензии моделей перевода.** `tools/mt_licenses.json` — 52 записи: репозиторий,
   лицензия, commit SHA, дата проверки. `model_registry.mt_license()` больше не
   наследует лицензию: нет записи → `UNVERIFIED`. Матрица и SBOM генерируются из
   этих данных.
2. **Qt.** `tools/qt_modules.py` делит модули на GPLv3-only / неиспользуемые /
   разрешённые; фильтр применяется в обоих spec-файлах. Сборка 02.12: 58 Qt DLL
   вместо 118, GPLv3-only модулей нет (проверено по файлам, не по spec).
3. **Piper.** Убран из `setup_env.ps1`; гейт `check_engine_licenses.py` даёт
   `exit 1` на существующем движке (1 блокер: `piper_tts 1.8.0 — GPL-3.0-or-later`).
4. **VB-CABLE.** `app/cable.py`: официальный URL пакета 45, `PINNED_SHA256`
   (`b950e39f…116bfb`), `PINNED_SIZE` (1 318 877 Б), проверка подписи
   (`CN=BUREL VINCENT Entrepreneur individuel, C=FR`), текст атрибуции.
5. **Лицензионные тексты в поставке (P-11).** `01-ПРОЕКТ/LICENSES/` (LGPLv3, GPLv3,
   README) + копия уведомлений; обе спеки кладут их в `datas` и падают
   `SystemExit`, если каталога нет.
6. **Гейт дистрибутива (P-12).** `tools/check_distribution.py`: 8 проверок по
   фактическим файлам комплекта — Qt GPLv3-only, piper, веса XTTS, атрибуция
   VB-CABLE, `LICENSES/`, согласованность реестр ↔ `mt_licenses.json` ↔
   `LICENSE_MATRIX.json`, закреплённость URL/версий, контрольные суммы. Каждый
   блокер печатает путь и причину.
7. **Документация и структура.** LEGAL-досье, два handoff, архив устаревшего,
   `AGENTS.md`, генерируемое дерево, актуальный корневой `README.md`,
   зафиксированные `requirements-*.txt`.

---

## 6. Какие проблемы остались

| # | Что | Почему не исправлено сейчас |
|---|---|---|
| P-01 (остаток) | `piper_tts` всё ещё установлен в готовом `engine.zip` | удаление пакета из движка меняет тестовый комплект; нужно решение владельца и пересборка `engine.zip` |
| P-03 | XTTS-v2 CPML | юридический вопрос: только письменный ответ Coqui; технически движок заблокирован по умолчанию (`tools/release_policy.py`) |
| P-07 | лицензия голоса `es_MX-claude-high` | в `rhasspy/piper-voices` у голоса нет поля лицензии; нужен первоисточник датасета |
| P-08 | `matplotlib`, `cycler`, `kiwisolver`, `torchcodec` без валидной лицензии в метаданных | подтверждаются только вручную или удалением из движка |
| P-09 | `app/auraloom.spec` не собирается | правка `pathex` меняет рабочий процесс сборки; вынесено в отдельное решение |
| — | экран «О программе → Third-party notices» | UI-работа; текст уведомлений уже уезжает в `LICENSES/` |
| — | чистая установка на машину без окружения | требует ручного прогона владельца |
| — | железо: микрофон, PTT, VB-CABLE, наушники; клики по QML | `UNVERIFIED`: в этом окружении нет устройств и нет `pyside6-qmllint` |

---

## 7. Лицензионный статус ключевых компонентов

| Компонент | Лицензия | Статус | Обязательства |
|---|---|---|---|
| Whisper (CT2: `mobiuslabsgmbh/…-turbo`, `Systran/faster-whisper-small`) | MIT | `VERIFIED` | уведомление MIT |
| OPUS-MT, 49 пар | Apache-2.0 | `VERIFIED` | уведомление + NOTICE |
| OPUS-MT: `en-de`, `ru-en`, `zh-en` | CC-BY-4.0 | `VERIFIED_WITH_OBLIGATIONS` | атрибуция Helsinki-NLP / OPUS-MT |
| ZONOS3-Mini (дефолт) | Apache-2.0 | `VERIFIED` | уведомление |
| Qwen3-TTS 0.6B / 1.7B / Tokenizer | Apache-2.0 | `VERIFIED` | уведомление |
| MOSS-TTS-Realtime + codec | Apache-2.0 | `VERIFIED` | уведомление |
| XTTS-v2 | CPML | `BLOCKED` (коммерция) | письменное разрешение Coqui |
| Qt 6.12 / PySide6 6.12 | LGPL-3.0 (GPLv3-only модули исключены) | `VERIFIED_WITH_OBLIGATIONS` | тексты лицензий, уведомление, заменяемость DLL, исходники Qt 6.12, без GPLv3-only модулей |
| PyInstaller 6.22.3 | GPL-2.0-or-later + исключение | `VERIFIED_WITH_OBLIGATIONS` | исключение покрывает bootloader |
| PyAudioWPatch 0.2.12.9 | Apache-2.0 | `VERIFIED` | уведомление |
| torch 2.11.0+cu128 | BSD-3-Clause | `VERIFIED` | уведомление NVIDIA EULA для CUDA |
| VB-CABLE (Driver Pack 45) | проприетарная donationware | `VERIFIED_WITH_OBLIGATIONS` | поставка «AS IS», атрибуция `vb-cable.com`, donationware, без изменений пакета; организациям — лицензии VB-Audio |
| `piper-tts` | GPL-3.0-or-later | `BLOCKED` в поставляемом движке | удалить из `engine.zip` |
| Голос `es_MX-claude-high` (18 wav) | не заявлена | `UNVERIFIED` | подтвердить или заменить |

Полная матрица: `01-ПРОЕКТ/Documentation/LEGAL/LICENSE_MATRIX.csv` (218 строк;
147 `VERIFIED`, 62 `VERIFIED_WITH_OBLIGATIONS`, 2 `BLOCKED`, 5 `UNVERIFIED`,
1 `NOT_APPLICABLE`), SBOM: `LEGAL/SBOM.spdx.json` (SPDX 2.3).

---

## 8. Ссылки на первоисточники

| Компонент | Первоисточник |
|---|---|
| Steam и копилефт | <https://partner.steamgames.com/doc/sdk/uploading/distributing_opensource> |
| Qt LGPLv3 | <https://www.qt.io/licensing/open-source-lgpl-obligations>, <https://doc.qt.io/qt-6/lgpl.html> |
| Open-source Qt | <https://www.qt.io/licensing/open-source-lgpl-obligations> |
| Лицензии моделей opus-mt | `https://huggingface.co/api/models/<repo>` → `cardData.license` (52 запроса, SHA в `mt_licenses.json`) |
| XTTS-v2 CPML | <https://coqui.ai/cpml> |
| VB-Audio, условия | <https://vb-audio.com/Services/licensing.htm>, <https://vb-audio.com/Cable/index.htm> |
| VB-CABLE, файл | <https://download.vb-audio.com/Download_CABLE/VBCABLE_Driver_Pack45.zip> |
| PyInstaller, исключение | <https://pyinstaller.org/en/stable/license.html> |
| Whisper (веса) | <https://huggingface.co/Systran/faster-whisper-small> |
| Тексты LGPLv3 / GPLv3 | SPDX `license-list-data`: `text/LGPL-3.0-only.txt`, `text/GPL-3.0-only.txt` |

---

## 9. Результаты тестов (команды и фактический вывод)

```
cd 01-ПРОЕКТ
python -m compileall -q app tools tests
→ compile=0

PYTHONIOENCODING=utf-8 QT_QPA_PLATFORM=offscreen python -m unittest discover -s tests -q
→ Ran 524 tests in 10.009s
→ OK (skipped=1)
→ tests=0

PYTHONIOENCODING=utf-8 python -m unittest tests.test_distribution_gate
→ Ran 23 tests ... OK

python tools/check_distribution.py --dist ../04-СБОРКИ-ДЛЯ-ТЕСТЕРОВ/Staging-audit-2026-12-02/Auraloom
→ GATE: PASS (8/8)   gate=0

python tools/check_engine_licenses.py --engine "../02-АРХИВ/Auraloom-previous/engine"
→ пакетов: 142 | блокеры: 1 | с обязательствами: 0 | неизвестно: 0
→ БЛОКЕР: piper_tts 1.8.0 — GPL-3.0-or-later
→ gate=1   (ожидаемо: это P-01, требует очистки движка владельцем)

python tools/repo_tree.py --check
→ REPOSITORY_TREE.md актуален
```

Полный вывод гейта дистрибутива на сборке 02.12:

```
[PASS] qt-gpl-only: нет GPLv3-only модулей Qt — GPLv3-only модулей Qt не найдено
[PASS] piper: нет piper/piper_tts в поставке — piper не найден
[PASS] xtts-weights: нет весов XTTS (CPML) — XTTS-весов нет
[PASS] vb-cable-attribution: пакет VB-CABLE не поставляется (качает app/cable.py)
[PASS] notices: _internal/LICENSES: LGPL-3.0.txt, GPL-3.0.txt, THIRD_PARTY_NOTICES.md
[PASS] models-matrix: моделей перевода в реестре: 9, в mt_licenses: 52, в матрице: 52
[PASS] pinned-downloads: VBCABLE_Driver_Pack45.zip; моделей с SHA: 52
[PASS] checksums: VB-CABLE: 1318877 Б, b950e39f01af…; моделей с SHA-1: 52
GATE: PASS (8/8)
```

Тесты не подменяют проверку: 23 новых теста проверяют, что гейт **падает** на
нарушениях (GPLv3-модуль, `piper_tts`, веса XTTS, установщик VB-CABLE без
уведомлений, отсутствующий/усечённый `LICENSES/`, расхождение лицензии модели
с матрицей, незакреплённый URL, битая контрольная сумма) и **проходит** на
чистом комплекте.

---

## 10. Анализ чистой staging-сборки

Сборка заново из коммита `8490184` (не переиспользована старая):

```
python -m PyInstaller --clean --noconfirm \
  --distpath "../04-СБОРКИ-ДЛЯ-ТЕСТЕРОВ/Staging-audit-2026-12-02" \
  --workpath "build/staging_audit_2026-12-02" app/auraloom_qa.spec
→ exit 0
```

| Показатель | Значение |
|---|---|
| Путь | `04-СБОРКИ-ДЛЯ-ТЕСТЕРОВ/Staging-audit-2026-12-02/Auraloom` |
| Размер | 307 МБ (сборка `d9420ed` — 655 МБ) |
| Qt DLL | 58 (было 118) |
| GPLv3-only Qt | 0 файлов |
| `piper_tts` | 0 файлов |
| Веса XTTS | 0 файлов (есть только `tools/*xtts*.py` — исходники, не веса) |
| `_internal/LICENSES/` | `LGPL-3.0.txt`, `GPL-3.0.txt`, `THIRD_PARTY_NOTICES.md`, `README.md` |
| Запуск (offscreen, 30 с) | процесс жил, `%LOCALAPPDATA%\Auraloom\workspace\logs\diagnostics.log` получил запись `2026-12-02 08:27:21 {"event": "monitor", "status": "наушники: … поток открыт"}` — Qt-интерфейс и аудиомонитор инициализировались |
| Процессы после проверки | завершены (`taskkill` по конкретным PID) |

`installers/` в этой сборке пуст: каталога в рабочем дереве нет, драйвер
скачивается приложением по закреплённому URL. Если владелец положит пакет
VB-CABLE в `installers/`, гейт потребует атрибуцию в уведомлениях (она есть).

---

## 11. Ограничения проверки и неподтверждённые предположения

`UNVERIFIED` — не проверено, не считать выполненным:

1. **Чистая установка на машину без Python/движка.** Не выполнялась.
2. **Железо:** реальный микрофон, PTT, VB-CABLE, наушники, захват входящего
   звука из игры, живой перевод с собеседником.
3. **QML-валидация:** `pyside6-qmllint` в окружении отсутствует; синтаксис QML
   проверяется только запуском.
4. **Клики по интерфейсу:** ни один экран не прокликан; проверен факт запуска и
   инициализации монитора.
5. **Установка и обнаружение VB-CABLE:** требует прав администратора и перезагрузки.
6. **Голос `es_MX-claude-high`:** лицензия датасета не найдена.
7. **Юридические вопросы:** ответ Coqui по XTTS, ответ VB-Audio по лицензиям для
   организаций — только владелец.
8. **`engine.zip`** в тестовом комплекте — старый (с `piper_tts`); новый не
   собирался, потому что удаление пакета меняет комплект RC3.

Предположения, которые я не проверял и не выдаю за факт: количество «53
модели» из задания — фактически реестр маршрутизирует **9** пар перевода, а
`mt_licenses.json` документирует **52** опубликованные пары; расхождения между
этими числами нет, это разные множества.

---

## 12. Действия до коммерческого релиза

P0 — без этого выпускать нельзя:

1. `engine\python.exe -m pip uninstall -y piper-tts`, пересобрать `engine.zip`,
   прогнать `tools/check_engine_licenses.py` до `exit 0`.
2. Получить письменный ответ Coqui по XTTS-v2 (или оставить XTTS
   необязательной загрузкой с принятием CPML — сейчас так и сделано).
3. Собрать релизный комплект из `8490184` (или более позднего) и прогнать
   `tools/check_distribution.py` до `GATE: PASS`.
4. Закрыть лицензию голоса `es_MX-claude-high` (подтвердить или заменить
   подсказки синтезом Apache-2.0 движка).

P1:

5. Добавить экран «О программе → Third-party notices» (текст готов —
   `LICENSES/THIRD_PARTY_NOTICES.md`).
6. Починить `app/auraloom.spec` (P-09) или удалить его, чтобы не было двух
   источников правды о сборке.
7. Подтвердить лицензии `matplotlib`, `cycler`, `kiwisolver`, `torchcodec`
   (P-08) или убрать их из движка.
8. Прогнать чистую установку на машину без Python и без движка.

P2:

9. Проверить `build_installer.py` / `build_kit.py`: попадают ли `LICENSES/`
   в установщик и в комплект (сейчас проверена ONEDIR-папка).
10. Обновлять `tools/mt_licenses.json` при каждой смене модели (SHA фиксируется
    в файле; гейт ловит расхождение с матрицей).

---

## Приложение. Как перепроверить этот документ

```bash
git log --oneline be883fb..HEAD          # цепочка коммитов аудита
git show --stat 8490184                  # что именно изменено в последнем коммите
cd 01-ПРОЕКТ
python -m unittest discover -s tests -q  # 524 теста
python tools/check_distribution.py --dist <сборка>/Auraloom
python tools/check_engine_licenses.py --engine <движок>
python tools/repo_tree.py --check
```

Читать дальше: `Documentation/LEGAL/README.md` (досье),
`Documentation/LEGAL/LICENSE_DECISIONS.md` (решения),
`Documentation/AUDIT/AURALOOM_FULL_AUDIT_HANDOFF_2026-12-01.md` (доказательства).
