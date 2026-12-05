# Sprint 10 — Инвентаризация компонентов и полный цикл сборки

Дата: 2026-12-05. Ветка: `fix/rc54-mt-download-root-cause-2026-12-04`.
Документы: [`COMPONENT_INVENTORY.md`](COMPONENT_INVENTORY.md),
[`COMPONENT_INVENTORY.json`](COMPONENT_INVENTORY.json).

## 1. Состояние Git

| | До | После |
|---|---|---|
| Ветка | `fix/rc54-mt-download-root-cause-2026-12-04` | та же |
| HEAD | `c799dfcbef047cc1a3d9a72f8e6bacbcb7fa207e` (Sprint 9) | коммит Sprint 10 поверх него (6 файлов, +4 842/−2); полный SHA — `git rev-parse HEAD` |
| Remote | не настроен (`git remote -v` пуст) | не настроен |
| `git status` | только untracked `Documentation/AUDIT/DEEP_AUDIT_2026-12-04/` | + изменения Sprint 10 |

`Documentation/AUDIT/DEEP_AUDIT_2026-12-04/` не тронут: ни чтения с записью, ни
удаления, ни добавления в индекс. Reset/clean не выполнялись, push/merge/релиз
не выполнялись.

## 2. Фактическое число компонентов

Инвентарь построен по реальному payload
`05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ/Auraloom-Current/payload` тем же кодом, что использует
Commercial Gate (`tools/archive_inventory.py` + `tools/commercial_profile.py`).

| Показатель | Значение |
|---|---|
| Записей просканировано | 59 105 |
| `app.zip` | 3 291 запись |
| `engine.zip` | 55 546 записей (+105 во вложенных архивах) |
| Контролируемых артефактов | **276** |
| Аудио (`voice_resource`) | **198** |
| Бинарных | **78** |
| Групп | 17 |
| Объём контролируемых | 15 159 182 Б |

Расхождение с исходными 180/85 объясняется двумя причинами и разобрано ниже:
198 = 180 + 18 legacy WAV (они и раньше считались отдельно); 85 → 78 после
исправления классификации `.whl`/`.egg` (8 файлов — архивы дистрибутивов Python,
а не веса) и учёта 3 файлов внутри вложенного `ziptestdata.zip`.

## 3. Классификация аудиоресурсов

| Группа | Файлов | Байт | Контейнер | Статус |
|---|---|---|---|---|
| `player-mp3-phrase-audio` (`player/mp3/mx_*.mp3`) | 132 | 2 899 095 | `app.zip` | UNVERIFIED |
| `voice-prompts-legacy-18wav` (`voices/prompts/prompt_*.wav`) | 18 | 2 546 472 | `app.zip` | UNVERIFIED (статус не менялся) |
| `gradio-demo-assets` | 9 | 2 513 849 | `engine.zip` | UNVERIFIED |
| `scipy-test-data` (WAV) | 22 | 72 226 | `engine.zip` | UNVERIFIED |
| `cpython-test-data` | 14 | 215 922 | `engine.zip` | UNVERIFIED |
| `zonos3-tts-ref-reference` | 1 | 177 644 | `app.zip` | UNVERIFIED |
| `coqui-tts-test-audio` | 1 | 83 812 | `engine.zip` | UNVERIFIED |
| `tools-fixture-outgoing-ru-wav` | 1 | 118 828 | `app.zip` | **BLOCKED** |
| **Итого** | **198** | 8 627 848 | | |

Главные выводы:

* 132 mp3 — не «сторонние аудиоресурсы»: это озвучка реплик звуковой панели
  (33 фразы × 4 языка). Прав на голос/запись в репозитории нет → UNVERIFIED.
  127 уникальных SHA-256: 5 озвучек совпали побайтно.
* 18 legacy WAV остались UNVERIFIED; новых доказательств происхождения не
  появилось, статус не повышался.
* `tools/fixtures/outgoing_ru.wav` — **выход XTTS-v2** (так написано в
  docstring `tools/bench_outgoing.py`: «синтезирована XTTS из prompt_01.wav»).
  CPML запрещает коммерческое распространение → BLOCKED. Файл попал в `app.zip`
  случайно: spec объявляет каталог `tools/` целиком как `datas`.
* Остальные 46 аудио — тестовые данные сторонних пакетов и CPython.

Полные пути и SHA-256 — в `COMPONENT_INVENTORY.json` (`files[]`).

## 4. Классификация бинарных компонентов

| Группа | Файлов | Байт | Статус |
|---|---|---|---|
| `scipy-test-data` | 24 | 4 043 129 | UNVERIFIED |
| `joblib-test-data` | 30 | 11 784 | UNVERIFIED |
| `numpy-test-data` | 8 | 2 568 | UNVERIFIED |
| `matplotlib-sample-data` | 4 | 244 010 | UNVERIFIED |
| `onnxruntime-test-data` | 2 | 800 | UNVERIFIED |
| `sentencepiece-normalization-data` | 4 | 974 344 | UNVERIFIED (нужны в рантайме) |
| `librosa-runtime-data` | 1 | 5 225 | UNVERIFIED (нужен при импорте) |
| `qwen-tts-tokenizer-assets` | 1 | 4 271 | UNVERIFIED |
| `unclassified` (внутри `ziptestdata.zip`) | 3 | 52 | UNVERIFIED |
| `silero-vad-v6` | 1 | 1 245 151 | CONDITIONAL |
| **Итого** | **78** | 6 531 334 | |

Лицензии пакетов указаны как справка; ни один бинарный компонент не получил
APPROVED (лицензия пакета не считается доказательством для весов и данных —
ТЗ §2, §4).

## 5. `silero_vad_v6.onnx`

| Вопрос | Ответ |
|---|---|
| Кто создаёт/поставляет | `faster-whisper 1.2.1` (SYSTRAN): файл лежит внутри колеса, `faster_whisper/assets/silero_vad_v6.onnx`; читается `vad.py` (`get_vad_model`, `InferenceSession`) |
| Что это | предобученная ONNX-модель VAD (веса), не код и не «вспомогательный runtime» |
| Откуда загружается | ниоткуда: поставляется внутри колеса и, значит, внутри `engine.zip`; сетевых загрузок нет |
| Лицензия файла | **MIT**, Copyright (c) 2020-present Silero Team (`snakers4/silero-vad/LICENSE`; подтверждение мейнтейнера в discussion #817) |
| Коммерческое распространение | разрешено MIT с сохранением copyright и текста лицензии |
| Как отражено в профиле | компонент `silero-vad-v6`, `type: asr_model`, `sha256 4cbf549b…1be17d2`, два варианта пути, статус `CONDITIONAL` |

Статус `CONDITIONAL`, а не `APPROVED`, потому что не выполнены два проверяемых
условия: (1) MIT-уведомление Silero отсутствует в
`Documentation/LEGAL/THIRD_PARTY_NOTICES.md`; (2) ревизия модели не закреплена
(в колесе нет commit-ссылки, только версия пакета). Оба условия записаны в
профиле как `pending`, `conditions_verified: false`.

## 6. Причины появления необъявленных компонентов

| Причина | Механизм | Масштаб |
|---|---|---|
| Весь `tools/` объявлен данными приложения | `app/auraloom_qa.spec`: `(ROOT/tools, "tools")` | 154 файла / 1 345 412 Б в `app/_internal/tools`, включая BLOCKED-фикстуру |
| Весь `player/` объявлен данными | тот же spec | 132 mp3 + `index.html` |
| Весь `voices/` объявлен данными | тот же spec | 18 WAV + `manifest.json` + `tts_ref/*.wav` |
| `engine.zip` = обход **всего** каталога движка | `build_kit.zip_tree(engine, "engine")` и `build_installer.materialize_engine` без фильтров | `Lib/test`, `site-packages/**/tests`, `test_data`, `datasets`, `.whl/.egg` — 9 814 файлов / 187 458 624 Б |
| Модель внутри стороннего пакета | колесо `faster-whisper` | 1 файл `silero_vad_v6.onnx` |
| Runtime-данные пакетов | `sentencepiece`, `librosa`, `qwen_tts` | 6 файлов, нужны для работы движка |

Дубли: 5 пар идентичных mp3, 2 пары файлов CPython, 15 уникальных SHA на 30
файлов joblib. Ресурсов, загружаемых динамически и отсутствующих в manifest, не
обнаружено: manifest (`payload/manifest.json`) описывает только архивы и их
SHA-256, состав архивов он не декларирует.

## 7. Что внесено в Commercial Profile

Файл `tools/commercial_release_profile.json`: 10 → 14 компонентов, статусы
существующих не изменялись. Новые записи:

| ID | Тип | Статус | Пути |
|---|---|---|---|
| `silero-vad-v6` | `asr_model` | CONDITIONAL | `faster_whisper/assets/silero_vad_v6.onnx`, `engine/Lib/site-packages/...` |
| `player-mp3-phrase-audio` | `voice_resource` | UNVERIFIED | `player/mp3/*.mp3` |
| `zonos3-tts-ref-reference` | `voice_resource` | UNVERIFIED | `voices/prompts/tts_ref/*.wav` |
| `tools-fixture-outgoing-ru-wav` | `test_fixture` | **BLOCKED** | `tools/fixtures/outgoing_ru.wav` |

Профиль закреплён новым SHA-256
`0ef9b91e2f29b00f06b2609c6a281d7c5c798f0f289fad25d7cbe51c3e2968b7`
(`PRODUCTION_PROFILE_SHA256`). Обязательный SHA-256, fail-closed поведение,
запрет `--profile` для production и wildcard-политика не ослаблены: ни одна
новая запись не APPROVED, широких масок (`**`, `*/*`) нет.

**Исправлена доказанная ошибка классификации** (`tools/commercial_profile.py`):
`.whl`, `.egg`, `.jar`, `.tar`, `.gz`, `.tgz`, `.bz2`, `.xz`, `.rar`, `.cab`
больше не попадают в `model_weights` только из-за ZIP-сигнатуры — это архивы
(`data`/`runtime`). `.dat` с ZIP-сигнатурой по-прежнему модель (обход через
переименование закрыт), это закреплено тестом.

## 8. Какие блокировки остались

| Блокер | Тип | Причина |
|---|---|---|
| `xtts-v2` | BLOCKED | CPML (некоммерческая) |
| `tools-fixture-outgoing-ru-wav` | BLOCKED | выход XTTS (CPML) |
| 18 legacy WAV | UNVERIFIED | происхождение не установлено |
| 132 mp3 реплик | UNVERIFIED | нет документа о правах на озвучку |
| `tts_ref` reference | UNVERIFIED | голос-источник не задокументирован |
| `silero-vad-v6` | CONDITIONAL | нет MIT-уведомления, ревизия не закреплена |
| Тестовые данные `engine.zip` (≈9 800 файлов, 187 МБ) | UNVERIFIED | не должны поставляться; упаковка не фильтруется |
| `sentencepiece`/`librosa`/`qwen_tts` данные | UNVERIFIED | нужны, но лицензия данных не зафиксирована |

Инструкция «что нельзя удалять на глаз» — раздел 9 `COMPONENT_INVENTORY.md`.

## 9. Research/Test сборка

```
python tools/build_kit.py --bundle "../03-ТЕСТОВЫЙ-EXE/Auraloom" \
    --ephemeral C:/Users/cyril/AppData/Local/Temp/s10/kit \
    --reuse-engine ../05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ/Auraloom-Current
exit code 0
```

* `app.zip` — 3 291 запись, 315 869 824 Б;
* `engine.zip` — reuse-путь: 55 558 записей сверены по CRC32 с живым движком,
  5,43 ГБ, скопирован из комплекта;
* `Auraloom-Setup.exe` — 50 745 444 Б (PyInstaller onefile, GUI-установщик);
* `payload/manifest.json`, `payload/checksums.sha256`, `SHA256SUMS.txt` (8
  записей).
* Функциональность не терялась: это тот же состав, что в рабочем комплекте —
  `app.zip` (`33d76409ccda59b6…`) и `engine.zip` (`510068033716d620…`) побайтно
  совпали с `05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ/Auraloom-Current/payload`. Ничего не
  удалялось «ради профиля».

Сборка выполнялась только в системном temp, рабочий комплект не перезаписан.

## 10. Результаты полного цикла упаковки

| Шаг | Результат |
|---|---|
| app (PyInstaller onedir) | уже собран в `03-ТЕСТОВЫЙ-EXE/Auraloom`; переиспользован, не пересобирался |
| engine | переиспользован с полной CRC32-сверкой 55 558 записей |
| `app.zip` | собран заново, совпал побайтно с комплектом |
| `engine.zip` | скопирован, SHA-256 совпал |
| payload | `manifest.json` + `checksums.sha256` созданы |
| `Auraloom-Setup.exe` | собран PyInstaller (exit 0) |
| Commercial Gate по payload | FAIL 441 (см. §12) — ожидаемо |
| соответствие установщика payload | 7-Zip SFX-цикл **SKIP** (см. §13), для kit-модели проверено иначе (см. §11) |

## 11. Проверка Setup.exe и соответствия payload

1. `python tools/ci_release_gate.py --commercial --installer <Setup.exe>` дал
   FAIL с 58 866 замечаниями «в установщике лишний файл: _internal/…».
   **Это не расхождение сборки, а несовпадение моделей установщика**: проверка
   `commercial_profile.check_installer` рассчитана на 7-Zip SFX, который несёт
   внутри себя весь payload (`app/…`, `engine/…`). Kit-установщик — PyInstaller
   onefile GUI-инсталлятор (219 записей TOC, 50 МБ), payload лежит рядом
   каталогом `payload/`. Тот же FAIL воспроизводится на **рабочем**
   `05-…/Auraloom-Current/Auraloom-Setup.exe` (те же 58 866 замечаний), то есть
   дефект проверки существовал до Спринта 10 и не связан с изменениями профиля.
   Исправление вынесено в отдельное ТЗ: правка проверки установщика — изменение
   fail-closed логики, которое нельзя делать в рамках инвентаризации.
2. Для kit-модели соответствие установщика payload проверено по существу:
   TOC установщика не содержит ни одного файла payload (только bootstrap
   PyInstaller и Qt), поэтому установщик не может разойтись с содержимым
   `payload/`; `payload/app.zip` и `payload/engine.zip` побайтно равны файлам,
   которые проверял Gate (один и тот же каталог), а их SHA-256 совпали с
   `checksums.sha256` и `manifest.json`.
3. Проверить SFX-цикл (`build_installer.build_sfx` + `gate_installer`) не
   удалось: `require_tools()` требует 25 ГБ свободных, на диске 17 ГБ (см. §13).

## 12. Результаты тестов

| Команда | Exit | Результат |
|---|---|---|
| `python -m compileall -q app tools tests` | 0 | без ошибок |
| `python -m unittest discover -s tests -p test_gate_adversarial.py` | 0 | Ran 48, OK |
| `python -m unittest discover -s tests -p test_commercial_profile.py` | 0 | Ran 21, OK |
| `python -m unittest discover -s tests -p test_distribution_gate.py` | 0 | Ran 21, OK |
| `python tools/run_tests.py core` | 0 | Ran 412, OK (skipped=1) |
| `python tools/run_tests.py ui` | 0 | Ran 304, OK |
| `python tools/run_tests.py models` | 0 | Ran 0, OK (skipped=1) — моделей в этой среде нет |
| `python -m unittest discover -s tests` | 0 | Ran 716, OK (skipped=1) |
| `python tools/ci_release_gate.py --commercial --policy-only` | 0 | GATE: PASS (3/3) |
| `ci_release_gate.py --commercial --bundle <свежий kit>/payload` | 1 | FAIL 441 — ожидаемо, см. ниже |
| `ci_release_gate.py --commercial --installer <свежий Setup.exe>` | 1 | FAIL (дефект проверки, §11) |

**Adversarial tests** (7 новых в `InventorySprint10Tests`): `.whl/.egg/.tar.gz` не
веса; `.dat` с ZIP-сигнатурой — веса; профиль связывает silero по двум путям и
хранит 64-символьный хеш при статусе CONDITIONAL; XTTS-фикстура блокирует
bundle; одинаковые байты по двум путям проверяются по отдельности; подмена
`manifest.json` не даёт APPROVED; копирование/переименование не обходит профиль
(существующие тесты Sprint 9).

Состав замечаний Gate на свежем kit (441, как и на рабочем комплекте — значит,
детерминированно и не зависит от пересборки):

| Категория | Замечаний |
|---|---|
| `player-mp3-phrase-audio` (132 статус + 132 отсутствие SHA + 1 декларация) | 265 |
| неизвестные веса (тестовые данные пакетов) | 74 |
| неизвестное аудио (тестовые данные пакетов) | 46 |
| `voice-prompts-legacy-18wav` (18+18+1) | 37 |
| `zonos3-tts-ref-reference` | 3 |
| неизвестные бинарные внутри `ziptestdata.zip` | 3 |
| `silero-vad-v6` (статус + декларация) | 2 |
| `tools-fixture-outgoing-ru-wav` | 2 |
| прочие декларации и условия (XTTS, Piper, ZONOS, Qwen) | 9 |

Число замечаний выросло с 311 до 441 не потому, что стало хуже, а потому что
135 ранее «неизвестных» файлов теперь опознаны и блокируются **поимённо** двумя
понятными причинами («статус UNVERIFIED» + «нет SHA-256»).

## 13. Ограничения и непроверенные области

* **SKIP: 7-Zip SFX-цикл** (`build_installer` с 7-Zip SFX, проверка
  `gate_installer`, install-test). Причина: `require_tools()` требует 25 ГБ
  свободных, на диске 17 ГБ (после сборки kit). Не запускалось.
* **SKIP: запуск `Auraloom-Setup.exe`** и чистая установка/удаление — не
  выполнялись: установка меняет систему пользователя.
* **Не проверено:** работа движка с реальными моделями (весов в среде нет —
  `run_tests.py models` = 0 тестов).
* **Не изменялось (осознанно):** `THIRD_PARTY_NOTICES.md` (MIT-уведомление
  Silero), фильтрация `engine.zip`/spec `datas` — это меняет состав поставки и
  юридические документы; предложено отдельным ТЗ.
* **Дефект проверки установщика** (§11) не исправлялся: правка ослабляет или
  меняет смысл fail-closed проверки, нужен отдельный разбор.
* Инвентарь отражает конкретный payload от 2026-12-04 (rc5.7); для другой
  сборки его нужно перегенерировать тем же способом.

## 14. Итоговый вердикт

* Все 198 аудиоресурсов и 78 бинарных компонентов классифицированы; ни один не
  получил APPROVED без доказательств.
* Происхождение `silero_vad_v6.onnx` установлено: MIT, поставляется колесом
  `faster-whisper 1.2.1`, атрибуции в проекте нет → CONDITIONAL.
* Причины появления необъявленных компонентов найдены и локализованы: spec
  `datas` для `tools/`, `player/`, `voices/` и нефильтрованная упаковка движка.
* Обнаружен и задокументирован реальный лицензионный блокер: XTTS-фикстура в
  `app.zip` (CPML).
* Commercial Profile расширен только обоснованными записями, закреплён новым
  SHA-256; Gate остаётся fail-closed.
* Тестовый цикл упаковки прошёл (exit 0) и воспроизвёл рабочий комплект
  побайтно; коммерческий Gate на нём — FAIL, как и должно быть.

Коммит Sprint 10 — единственный новый коммит ветки (6 файлов, +4 842/−2); его
полный SHA: `git rev-parse HEAD` в ветке
`fix/rc54-mt-download-root-cause-2026-12-04`.
В коммит не попал `Documentation/AUDIT/DEEP_AUDIT_2026-12-04/`.

**Статус: Research/Test — работоспособен. Commercial — BLOCKED (ожидаемо).**
Коммерческая сборка не публиковалась, релиз не создавался, push/merge не
выполнялись.
