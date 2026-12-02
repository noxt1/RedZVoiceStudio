# Auraloom — handoff сборки и комплекта тестера (2026-12-02)

Итог спринта «реорганизация → лицензионная очистка → две сборки → комплект
тестера». Документ содержит проверяемые факты: пути, SHA-256, команды и
фактический вывод. Всё, что не проверено запуском, помечено `UNVERIFIED`.

- Предыдущий аудит: [`AURALOOM_FULL_AUDIT_HANDOFF_2026-12-02.md`](AURALOOM_FULL_AUDIT_HANDOFF_2026-12-02.md)
- Лицензионное досье: [`../LEGAL/README.md`](../LEGAL/README.md)
- Документы тестера: [`../TESTING/`](../TESTING/)

---

## 1. Ветка и коммит

| Что | Значение |
|---|---|
| Рабочая ветка | `chore/repo-structure-2026-12-01` |
| База спринта | `093e6fe` (`origin/chore/repo-structure-2026-12-01`) |
| `main` | `9fc19e4` — не менялся |
| RC3-ветка | `work/auraloom-rc3-owner-feedback-2026-11-30` = `be883fb` — не менялась |
| Итоговый коммит | `fbf99df1824e7fe348113bca6e34284b40becd70` — `build(release): ship the rc4 tester kit and close the licence blockers` (этот документ входит в него) |

Merge в `main`/RC3 не выполнялся, force push и destructive-операции не
использовались.

---

## 2. Что завершено в реорганизации репозитория

1. **Один источник правды о сборке.** `app/auraloom.spec` больше не дублирует
   список `datas`/`hiddenimports`, а выполняет `app/auraloom_qa.spec`
   (P-09: прежний spec падал с `ModuleNotFoundError: takes_model`).
   `app/auraloom_steam.spec` добавляет только маркер `steam_release.flag`.
2. **Документация приведена к коду.** Корневой `README.md` описывает rc4,
   тестовый комплект, остаточный блокер XTTS и закрытые пункты. Индекс
   `Documentation/README.md` получил раздел `TESTING/` и ссылки на оба
   handoff 02.12.
3. **Появился каталог `Documentation/TESTING/`** с тремя документами для
   внешнего человека: чек-лист, quick start, форма отчёта.
4. **`installers/README.md`** фиксирует происхождение и SHA-256 пакета
   VB-CABLE; сам бинарник в Git не хранится (`*.zip` в `.gitignore`).
5. **`REPOSITORY_TREE.md`** перегенерирован; `repo_tree.py --check` — «актуален».

Старые документы не удалялись: `Documentation/ARCHIVE/` и исторические
аудиты сохранены.

---

## 3. Что осталось незавершённым по структуре

- `01-ПРОЕКТ/Documentation/AUDIT_2026-11-19.md`, `MANUAL_TEST.md` и
  `MANUAL_RESULTS.md` остаются историческими: они не переписаны под rc4,
  потому что описывают ручные прогоны прошлых сборок. Актуальные инструкции —
  `TESTING/`; в индексе это указано.
- `voices/THIRD-PARTY-NOTICES.md` оставлен как локальная копия уведомлений
  рядом с wav; канонический текст — `Documentation/LEGAL/THIRD_PARTY_NOTICES.md`.
  Дублирование не удалено, чтобы не менять поставку `voices/`.
- Экран «О программе → Third-party notices» в UI не добавлялся: тексты
  уезжают в `_internal/LICENSES/`, но кнопки в интерфейсе нет.

---

## 4. Технические исправления

| # | Что сделано | Доказательство |
|---|---|---|
| P-01 | `piper_tts 1.8.0` удалён из движка (в embeddable Python нет pip, каталоги `piper/` и `piper_tts-1.8.0.dist-info/` удалены) | `check_engine_licenses.py`: 141 пакет, **0 блокеров**, 0 неизвестных; `import piper` → `ModuleNotFoundError`; в `engine.zip` 55 558 записей, ни одной с `piper` |
| P-07 | Лицензия голоса `es_MX-claude-high` подтверждена первоисточником: MODEL_CARD голоса указывает датасет `HirCoir/Piper-TTS-Spanish`, `License: apache-2.0` | <https://huggingface.co/rhasspy/piper-voices/blob/main/es/es_MX/claude/high/MODEL_CARD>; матрица — `Apache-2.0`, `VERIFIED_WITH_OBLIGATIONS`; атрибуция добавлена в уведомления |
| P-08 | `matplotlib` → `PSF-2.0`, `cycler`/`kiwisolver`/`torchcodec` → `BSD-3-Clause`; проверено по файлам `LICENSE` внутри пакетов | `LICENSE_OVERRIDES` в `tools/legal_report.py` и `LICENSE_FILE_OVERRIDES` в `tools/check_engine_licenses.py`; движок больше не показывает 4 «неизвестных» |
| P-09 | `auraloom.spec` выполняет `auraloom_qa.spec`; сборка больше не падает на `takes_model` | обе ONEDIR-сборки собраны exit 0 |
| P-11 | `LICENSES/` (LGPLv3, GPLv3, уведомления) входит в обе сборки и в `app.zip` | `_internal/LICENSES/` в тестовой и коммерческой сборках; `build_kit.verify_app_zip` падает без них |
| P-12 | `check_distribution.py` встроен в `build_installer.py` и проверяет готовый payload | гейт 8/8 на обеих сборках и на распакованных `app.zip` |
| — | VB-CABLE: официальный пакет 45 скачан с vb-audio.com, SHA-256 и размер совпали с закреплёнными | `1318877` Б, `b950e39f01af…116bfb`; в тестовой сборке — `_internal/installers/`, в коммерческой отсутствует |
| — | `build_kit.version_of` читал `VERSION` вместо `APP_VERSION` и всегда отдавал `2026.11.30-rc3` | исправлено; манифесты обоих комплектов — `2026.12.02-rc4` |

Версия приложения поднята до **`2026.12.02-rc4`** (`app/branding.py`).

---

## 5. Лицензионные вопросы: закрыто и осталось

Закрыто:

- Qt: GPLv3-only модули отсутствуют в обеих сборках (58 Qt DLL, 0 GPLv3-only);
  тексты LGPLv3/GPLv3 и уведомления едут с продуктом.
- `piper_tts` (GPL-3.0-or-later) — удалён из движка и из `engine.zip`.
- `es_MX-claude-high` — Apache-2.0 по MODEL_CARD датасета, нужна атрибуция
  (добавлена).
- `matplotlib`/`cycler`/`kiwisolver`/`torchcodec` — PSF-2.0/BSD-3-Clause.
- VB-CABLE — поставка разрешена при атрибуции и donationware; атрибуция в
  уведомлениях, гейт проверяет её при наличии пакета.

Осталось (`BLOCKED`):

- **XTTS-v2 (CPML)** — некоммерческая лицензия. В коммерческой сборке весов
  нет, движок скрыт до явного принятия CPML (`tools/release_policy.py`), но
  юридического разрешения Coqui нет. Для продажи нужно письменное разрешение
  либо полное удаление XTTS из продукта.

Матрица: 216 компонентов — 151 `VERIFIED`, 63 `VERIFIED_WITH_OBLIGATIONS`,
1 `BLOCKED` (XTTS), 1 `NOT_APPLICABLE`.

---

## 6. Какие сборки созданы

| Сборка | Назначение | Профиль | Путь |
|---|---|---|---|
| Тестовая | для внешних тестеров | standard + VB-CABLE | `04-СБОРКИ-ДЛЯ-ТЕСТЕРОВ/Auraloom-test-2026.12.02/Auraloom` |
| Коммерческая | основная поставочная | `steam_release.flag`, без VB-CABLE | `04-СБОРКИ-ДЛЯ-ТЕСТЕРОВ/Auraloom-commercial-2026.12.02/Auraloom` |
| Комплект тестера | установщик + payload + документы | standard | `05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ/Auraloom-Test-2026.12.02` |
| Коммерческий комплект | установщик + payload | steam | `05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ/Auraloom-Commercial-2026.12.02` |

Старые сборки (`Staging-audit-2026-12-01`, `Staging-audit-2026-12-02`,
`Auraloom-RC3*`, `Auraloom-Setup-Beta.exe`) **не перезаписывались**.

---

## 7. Пути и SHA-256

### Тестовая сборка / комплект тестера

| Файл | Размер | SHA-256 |
|---|---|---|
| `Auraloom.exe` | 92 314 946 Б | `eabff3372dfa33181666ac4d0b0888a6a6b6c13cd7558ab08c84158235989f9d` |
| `Auraloom-Setup.exe` | 50 744 263 Б | `93f76a626eda883e557adbfb35e8904825d8386e30ecba31e2a96c74f9bcc9e7` |
| `payload/app.zip` | 317 942 259 Б | `2f59dc681fd292f569309ac378da796264ebd53eb48b174e6e988eae1e1f8905` |
| `payload/engine.zip` | 5 827 643 289 Б | `510068033716d6201296830f41557c92b80fef94df56f9d4f0297675b0a62d03` |
| `payload/manifest.json` | — | `3558b386679be378ea6a3bd51fba03822c2a650936602017772fa118bbbbc16d` |

Размер комплекта — 5,8 ГБ. `SHA256SUMS.txt` содержит 8 файлов (включая три
документа тестера).

### Коммерческая сборка / комплект

| Файл | Размер | SHA-256 |
|---|---|---|
| `Auraloom.exe` | 90 999 824 Б | `9c6ef618fe738b3b07941ed45c83fb33a8cbb660c7906f783b5e4e5e18e8d` |
| `Auraloom-Setup.exe` | 50 743 631 Б | `0fb70a84e073609aedd1503addcf34a9f9e71d13c7fa1e240327dff9f3fe5507` |
| `payload/app.zip` | 315 308 628 Б | `97acee1aacf2ee7d138d2bf8ff67408dc178553a13bf57fd6604e536108fc31a` |
| `payload/engine.zip` | 5 827 643 289 Б | `510068033716d6201296830f41557c92b80fef94df56f9d4f0297675b0a62d03` |

Движок в обоих комплектах идентичен по SHA-256: это один и тот же
piper-free `engine.zip`, проверенный пофайлово (55 558 файлов, 5,42 ГБ, CRC32).

---

## 8. Результаты проверок каждой сборки

### 8.1 Тестовая ONEDIR

```
python tools/check_distribution.py --dist "04-СБОРКИ-ДЛЯ-ТЕСТЕРОВ/Auraloom-test-2026.12.02/Auraloom"
GATE: PASS (8/8)   exit 0
```

- Qt DLL: 58; GPLv3-only (Charts/DataVisualization/Graphs/VirtualKeyboard/
  Quick3D/QuickTimeline): 0.
- `piper`: файлов нет. Веса XTTS: нет.
- `_internal/LICENSES/`: `LGPL-3.0.txt`, `GPL-3.0.txt`, `THIRD_PARTY_NOTICES.md`,
  `README.md`.
- `_internal/installers/VBCABLE_Driver_Pack45.zip` присутствует, атрибуция
  `vb-cable.com` + `donationware` проверена гейтом.
- Запуск: `QT_QPA_PLATFORM=offscreen`, отдельный `LOCALAPPDATA`; процесс жил
  30+ секунд, `diagnostics.log` получил запись
  `2026-12-02 09:07:28 {"event": "monitor", "status": "наушники: … поток открыт"}`.
  Процессы завершены по конкретным PID.

### 8.2 Коммерческая ONEDIR

```
GATE: PASS (8/8)   exit 0
```

- Qt DLL: 58; GPLv3-only: 0.
- `_internal/steam_release.flag` присутствует.
- `_internal/installers/`: каталога нет (пакет скачивается приложением).
- Запуск offscreen: `diagnostics.log`, запись
  `2026-12-02 09:12:05 {"event": "monitor", … поток открыт}`; процессы
  остановлены.

### 8.3 Финальные архивы (проверка после распаковки)

- `app.zip` тестовой сборки распакован во временную папку → гейт **PASS 8/8**,
  `_internal/LICENSES` и `_internal/installers` на месте, SHA-256 exe совпал
  с `eabff337…`.
- `app.zip` коммерческой сборки распакован → гейт **PASS 8/8**, маркер Steam
  на месте, `installers` отсутствует, SHA-256 exe `9c6ef618…`.
- `engine.zip`: 55 558 записей, `engine/python/python.exe` есть, `torch` есть,
  ни одной записи с `piper`; SHA-256 совпадает с манифестом; при сборке
  коммерческого комплекта архив прошёл пофайловую сверку CRC32 с живым
  движком.

### 8.4 Установщик (фактическая установка и удаление)

```
Auraloom-Setup.exe --silent --target <temp> --no-shortcuts
→ {"version": "2026.12.02-rc4", "action": "install", "ok": true}
→ app/Auraloom.exe = eabff337…, engine/python/python.exe на месте

Auraloom-Setup.exe --silent --target <temp> --uninstall
→ {"action": "uninstall", "user_data_removed": false, "ok": true}
→ app/Auraloom.exe удалён
```

### 8.5 Репозиторий

```
python -m compileall -q app tools tests          → exit 0
python -m unittest discover -s tests -q          → Ran 524 tests, OK (skipped=1), exit 0
python tools/check_engine_licenses.py --engine …/engine
                                                  → 141 пакет, 0 блокеров, exit 0
python tools/repo_tree.py --check                → «актуален», exit 0
```

---

## 9. Чек-лист и инструкция тестера

| Документ | Путь | В комплекте |
|---|---|---|
| Чек-лист (13 разделов) | `01-ПРОЕКТ/Documentation/TESTING/AURALOOM_EXTERNAL_TESTING_CHECKLIST.md` | `ЧЕК-ЛИСТ-ТЕСТИРОВАНИЯ.md` |
| Quick Start | `01-ПРОЕКТ/Documentation/TESTING/AURALOOM_TESTER_QUICK_START.md` | `README-ТЕСТЕРУ.md` |
| Форма отчёта | `01-ПРОЕКТ/Documentation/TESTING/AURALOOM_TEST_REPORT_TEMPLATE.md` | `ФОРМА-ОТЧЁТА-ОБ-ОШИБКЕ.md` |

Чек-лист составлен по фактической реализации: 7 разделов интерфейса
(Главная, Перевод, Голоса, Модели, Фразы, История, Настройки), мастер первого
запуска из 5 шагов, реальные языковые направления (ru→es/en/it/ow;
es/en/it→ru; остальные языки собеседника — через Whisper→EN→RU), PTT и
непрерывный режим, полный тракт с VB-CABLE, игры, 30/60-минутные прогоны.
Функций, которых в приложении нет, в чек-листе нет.

---

## 10. Какие функции реально проверены

Проверено запуском:

- приложение стартует в обеих сборках (Qt-интерфейс инициализируется);
- аудиомонитор открывает поток наушников (запись в `diagnostics.log`);
- установщик устанавливает и удаляет приложение, SHA exe совпадает;
- лицензионный состав фактических файлов и архивов (гейт 8/8);
- отсутствие piper/XTTS/GPLv3-only Qt в поставке.

**Не проверялось** (см. раздел 11): реальное распознавание, перевод, синтез,
PTT, VB-CABLE, входящий захват, клики по UI.

---

## 11. Какие проверки не удалось выполнить

| Проверка | Причина | Статус |
|---|---|---|
| Реальный аудиотракт: микрофон → ASR → MT → TTS → VB-CABLE → игра | в среде сборки нет микрофона/наушников/игры; модели не скачивались | `UNVERIFIED` |
| PTT и глобальные хоткеи на железе | нет физической клавиатуры/фокуса игры | `UNVERIFIED` |
| Входящий захват WASAPI loopback | нет источника речи собеседника | `UNVERIFIED` |
| Клики по всем экранам QML | проверялся запуск, не сценарии | `UNVERIFIED` |
| `pyside6-qmllint` | инструмент отсутствует в окружении | `UNVERIFIED` |
| Установка на «голую» Windows без VC++ Runtime | нет чистой машины | `UNVERIFIED` |
| VB-CABLE: установка драйвера и перезагрузка | требуются права администратора и перезагрузка | `UNVERIFIED` |
| Ответ Coqui по XTTS | юридический вопрос владельца | `BLOCKED` |

---

## 12. Известные ограничения и блокирующие проблемы

1. **XTTS-v2 (CPML)** — единственный оставшийся коммерческий блокер. Веса не
   поставляются и не скачиваются без принятия CPML, но для продажи нужно
   разрешение Coqui или удаление движка.
2. **Модели не входят в комплект.** Первый перевод требует интернета и
   скачивания 0,4–11 ГБ. Без модели TTS работает только ASR/MT.
3. **Old West — не отдельный язык**, а английский со стилизацией; итальянский
   идёт цепочкой ru→es→it и медленнее.
4. **Входящий перевод** для языков вне es/en/it идёт через Whisper→EN→RU:
   качество и задержка хуже.
5. **Тестовая сборка содержит VB-CABLE** (по условиям VB-Audio, с атрибуцией);
   коммерческая — нет.
6. **Движок один на обе сборки** (piper-free). Если владелец обновит движок,
   `engine.zip` и SHA в этом документе перестанут совпадать — их нужно
   пересобрать и обновить.
7. Артефакты сборки (04/05) в Git не коммитятся (`.gitignore`), в репозиторий
   попадают только исходники, тесты, документы и правила сборки.

---

## 13. Какую сборку передавать тестерам

Передавать **целиком папку** (или её архив):

```
05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ/Auraloom-Test-2026.12.02/
├── Auraloom-Setup.exe
├── payload/app.zip
├── payload/engine.zip
├── payload/manifest.json
├── payload/checksums.sha256
├── SHA256SUMS.txt
├── README-ТЕСТЕРУ.md
├── ЧЕК-ЛИСТ-ТЕСТИРОВАНИЯ.md
└── ФОРМА-ОТЧЁТА-ОБ-ОШИБКЕ.md
```

Порядок:

1. Сверить `SHA256SUMS.txt` (`.exe` — `93f76a62…`, `app.zip` — `2f59dc68…`,
   `engine.zip` — `51006803…`).
2. Распаковать в путь без кириллицы, запустить `Auraloom-Setup.exe`.
3. Тестер открывает `README-ТЕСТЕРУ.md` и идёт по
   `ЧЕК-ЛИСТ-ТЕСТИРОВАНИЯ.md`.

**Не передавать** `Auraloom-Commercial-2026.12.02`: это внутренний
коммерческий профиль без VB-CABLE, он не предназначен для внешнего теста.
`Auraloom-Setup-Beta.exe` и комплекты RC3 — устаревшие, не использовать.

---

## Приложение. Команды перепроверки

```bash
cd 01-ПРОЕКТ
python -m unittest discover -s tests -q
python tools/check_distribution.py --dist "../04-СБОРКИ-ДЛЯ-ТЕСТЕРОВ/Auraloom-test-2026.12.02/Auraloom"
python tools/check_distribution.py --dist "../04-СБОРКИ-ДЛЯ-ТЕСТЕРОВ/Auraloom-commercial-2026.12.02/Auraloom"
python tools/check_engine_licenses.py --engine "../02-АРХИВ/Auraloom-previous/engine"
python tools/repo_tree.py --check
cd "../05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ/Auraloom-Test-2026.12.02"
sha256sum -c <(grep -v '^#' SHA256SUMS.txt)
```

Сборка комплекта:

```bash
cd 01-ПРОЕКТ
AURALOOM_INCLUDE_CABLE=1 python -m PyInstaller --clean --noconfirm \
  --distpath "../04-СБОРКИ-ДЛЯ-ТЕСТЕРОВ/Auraloom-test-2026.12.02" \
  --workpath "build/test_2026.12.02" app/auraloom_qa.spec
python tools/build_kit.py \
  --bundle "../04-СБОРКИ-ДЛЯ-ТЕСТЕРОВ/Auraloom-test-2026.12.02/Auraloom" \
  --out "../05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ/Auraloom-Test-2026.12.02"
```

Для движка в бандле нужен junction (кириллица в пути):

```powershell
New-Item -ItemType Junction -Path "<bundle>\engine" `
  -Target "02-АРХИВ\Auraloom-previous\engine"
```
