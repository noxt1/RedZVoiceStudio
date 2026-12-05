# Sprint 11 — Очистка состава дистрибутива и минимизация Engine

Дата: 2026-12-05. Ветка: `fix/rc54-mt-download-root-cause-2026-12-04`.
Основание: Sprint 9 `c799dfcbef047cc1a3d9a72f8e6bacbcb7fa207e`,
Sprint 10 `9994b0385de37224a27d8c64b7ceb856cc9207e5`,
`Documentation/AUDIT/SPRINT_10_INVENTORY/SPRINT_10_REPORT.md`.

## 1. Исходные проблемы

| # | Проблема (Sprint 10) | Подтверждение |
|---|---|---|
| 1 | `tools/fixtures/outgoing_ru.wav` — выход XTTS-v2 (CPML) — попадал в `app.zip` | spec объявлял `(ROOT/tools, "tools")` в `datas` |
| 2 | `engine.zip` собирался обходом всего каталога движка | 55 558 файлов, из них 9 814 — тестовые данные CPython и site-packages (187 МБ) |
| 3 | В payload оставались необъявленные ресурсы | 311 → 441 замечание Gate, из них 180 аудио и 85 бинарных |
| 4 | Полный SFX-цикл не проверялся | нет свободного места |

## 2. Почему XTTS-фикстура попадала в поставку

`app/auraloom_qa.spec` перечислял каталоги данных целиком:

```python
(os.path.join(ROOT, "player"), "player"),
(os.path.join(ROOT, "voices"), "voices"),
(os.path.join(ROOT, "tools"),  "tools"),   # ← весь каталог
```

Правило «всё из каталога» не различало runtime-модуль и тестовую запись.
`tools/fixtures/outgoing_ru.wav` синтезирован XTTS (CPML) в
`tools/bench_outgoing.py` и нужен только бенчмарку. Вместе с ним в `app.zip`
уезжали 154 файла: бенчмарки, проверочные скрипты, `tools/installer/`,
`tools/archive/` и `fixtures/mt_cases.json`.

## 3. Изменения PyInstaller spec

`app/auraloom_qa.spec` (используется `auraloom_steam.spec` → все текущие
сборки):

```python
sys.path.insert(0, os.path.join(ROOT, "tools"))
from packaging_rules import app_tool_missing, app_tool_files

_missing_tools = app_tool_missing(ROOT)
if _missing_tools:
    raise SystemExit("нет runtime-модулей tools/: " + ", ".join(_missing_tools))
datas += app_tool_files(ROOT)     # только allowlist, 14 файлов
```

Каталог `tools/` больше не копируется: сборка падает, если runtime-модуль
пропал, и не может «случайно» захватить фикстуру. `app/auraloom_legacy.spec`
приведён к тем же правилам (второй список файлов не создаётся —
используется тот же модуль). `app/auraloom_ui_preview_qa.spec` `tools/` не
включал и не менялся.

Allowlist — статическое замыкание импортов трёх точек входа:

* `tools/live_translate.py` — процесс-движок (запускается приложением);
* `tools/release_policy.py` — импортируется из `qtapp/licensing.py`;
* `tools/voice_lang.py` — загружается через `studio_paths.tool_path()`.

Результат замыкания (14 модулей): `audio_post`, `diagnostics_core`, `glossary`,
`live_translate`, `model_discovery`, `model_registry`, `prosody`,
`release_policy`, `tts_backends`, `voice_lang`, `voice_post`, `voice_tone`,
`western_style`, `xtts_clone`.

## 4. Изменения упаковки Engine

Новый модуль `tools/packaging_rules.py` — единственный источник правил:

* `iter_engine_files(root)` — что попадает в поставку;
* `engine_skip_reason(rel, root)` — причина исключения (для отчётов/тестов);
* `check_engine_required(rels)` — обязательные файлы, без которых движок не
  работает.

Подключено в трёх местах, которые раньше копировали всё подряд:

| Место | Было | Стало |
|---|---|---|
| `build_kit.zip_tree` (engine.zip) | `os.walk` по всему движку | `entries=iter_engine_files(engine)` + проверка обязательных файлов |
| `build_installer.materialize_engine` (SFX) | `os.walk` по всему движку | те же правила + проверка обязательных файлов |
| `build_kit.verify_engine_zip` (reuse) | сверял архив со **всем** каталогом | сверяет с ожидаемым составом по правилам и отвергает архив, собранный старыми правилами |

Последнее важно: старый `engine.zip` из комплекта больше нельзя
«переиспользовать» — сборка остановится с сообщением
`engine.zip собран по старым правилам: …/Lib/test/…`.

## 5. Что исключено и почему

| Категория | Файлов | Объём | Обоснование |
|---|---|---|---|
| `__pycache__` | 13 259 | ~132 МБ | байткод пересоздаётся интерпретатором |
| `tests` (site-packages) | 8 230 | ~50 МБ | тестовые наборы сторонних пакетов |
| `python/Lib/test` | 1 581 | 31 МБ | тесты стандартной библиотеки |
| `python/Doc` | 573 | 54,8 МБ | документация Python |
| `python/include`, `python/libs` | 217 | 1,5 МБ | заголовки C и библиотеки компоновки |
| `Lib/site-packages/joblib/test` | 92 | — | тестовые pickle/npy |
| `sample_data`, `test_data`, `testdata` | 31 | — | демонстрационные данные matplotlib/scipy |
| `onnxruntime/datasets` | 4 | — | тестовые ONNX-модели |
| `.h/.hpp/.c/.cpp/.lib/.exp/.a/.pdb` | ~9 838 | ~96,6 МБ | файлы компиляции и отладочные символы |
| `.whl/.egg` | 2 | 1,7 МБ | архивы пакетов внутри окружения |

Всего **−33 827 файлов / −620 МБ** в `engine.zip`.

Чего **не** исключали и почему:

* `.pyi` — librosa через `lazy_loader` читает `__init__.pyi`; первая версия
  правил исключала стабы, и импорт падал с
  `Cannot load imports from non-existent stub`. Правило убрано, стабы
  сохранены (7,4 МБ), проверка добавлена в тесты и в `ENGINE_REQUIRED`;
* `.pyc` без исходника `.py` — такой пакет поставляется только
  скомпилированным, удаление сломало бы импорт;
* `torch/testing`, `datasets` как пакеты, `include`/`libs` вне `python/` —
  имена слишком общие: правила по именам удалили бы рабочие модули, поэтому
  используются точечные пути;
* DLL (138) и `.pyd` (396) — все сохранены;
* `mpl-data`, `librosa/core`, `sentencepiece/package_data`, `qwen_tts` mel-фильтры,
  `faster_whisper/assets` — runtime-данные библиотек, сохранены.

## 6. Какие runtime-файлы сохранены

Проверяется списком `packaging_rules.ENGINE_REQUIRED` (22 записи) в сборке и в
тестах: `python/python.exe`, `python312.dll`, `DLLs/_ssl.pyd`, `Lib/os.py`,
`Lib/json`, `torch`, `torchaudio`, `transformers`, `tokenizers`,
`sentencepiece`, `onnxruntime`, `faster_whisper/vad.py`,
`faster_whisper/assets/silero_vad_v6.onnx`, `TTS/api.py`,
`qwen_tts/.../mel_filters.npz`, `librosa/core/intervals.msgpack`,
`librosa/__init__.pyi`, `matplotlib/mpl-data/fonts/...`,
`numpy`, `scipy`, `ctranslate2`, `av`.

## 7. Состав app до и после

| Показатель | До (rc5.7) | После | Δ |
|---|---|---|---|
| Записей в `app.zip` | 3 291 | 3 151 | −140 |
| Файлов `tools/` в бандле | 154 | 14 | −140 |
| `tools/fixtures/*` | 2 файла | 0 | −2 |
| `tools/bench_*`, `tools/check_*` | 60+ | 0 | — |
| `voices/prompts/*.wav` (18 legacy) | 18 | 18 | без изменений |
| `voices/prompts/tts_ref/*.wav` | 1 | 1 | без изменений |
| `player/mp3` | 132 | 132 | без изменений |
| Размер `app.zip` | 315 869 824 Б | 314 587 583 Б | −1 282 241 Б |

18 legacy WAV, `tts_ref` и 132 mp3 остались: это функциональность (подсказки,
reference, реплики) и ресурсы со статусом UNVERIFIED, а не тестовые данные.
Убирать их можно только продуктовым решением с закрытием прав (Sprint 10,
раздел 8).

## 8. Состав engine до и после

| Показатель | До | После | Δ |
|---|---|---|---|
| Файлов | 55 558 | 21 731 | −33 827 (−60,9 %) |
| `tests`/`Lib/test` | 9 814 | 0 | −9 814 |
| `__pycache__` | 13 259 | 0 | −13 259 |
| `.h/.c/.lib/.pdb` | ~9 838 | 0 | — |
| `.pyi` (librosa) | 542 | 542 | 0 |
| DLL / `.pyd` | 138 / 396 | 138 / 396 | 0 |
| Размер `engine.zip` | 5 827 643 289 Б | 5 207 579 860 Б | −620 063 429 Б (−10,6 %) |

Состав `engine.zip` **точно** совпадает с `iter_engine_files()`:
`expected == set(entries)`, лишних и отсутствующих 0, нарушений правил 0.

## 9. Изменение количества файлов и размера

`app.zip`: 3 291 → 3 151 (−140), 301 → 300 МБ.
`engine.zip`: 55 558 → 21 731 (−33 827), 5,43 → 4,85 ГБ.
Payload целиком: 5 999 → 5 385 МБ (−614 МБ). Сокращение достигнуто только за
счёт тестовых данных, кэшей и файлов компиляции — ни один runtime-компонент не
потерян (§6, §11).

## 10. Результаты тестовой сборки

```text
python -m PyInstaller --clean --noconfirm --distpath <temp>/dist --workpath <temp>/build app/auraloom_qa.spec
exit 0   (bundle 306 МБ, _internal/tools: 14 файлов, fixtures: 0)

python tools/build_kit.py --bundle <temp>/dist/Auraloom --ephemeral <temp>/kit
exit 0
  payload/app.zip    3 151 запись, 299 МБ
  payload/engine.zip 21 731 запись, 4,85 ГБ
  Auraloom-Setup.exe 50 743 396 Б
  manifest/checksums записаны
```

Сборка выполнялась во временной директории (`%TEMP%\s11`); рабочий комплект
`05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ/Auraloom-Current` и бандл `03-ТЕСТОВЫЙ-EXE/Auraloom`
не перезаписывались. `engine` подключён к временному бандлу junction-ссылкой на
существующий движок, чтобы не копировать 5,4 ГБ.

## 11. Работоспособность после минимизации

Движок, материализованный **по новым правилам** (жёсткие ссылки, 21 731 файл),
проверен интерпретатором из него самого:

```text
OK numpy, scipy, torch, torchaudio, transformers, tokenizers, sentencepiece,
   onnxruntime, faster_whisper, ctranslate2, av, librosa, matplotlib, sklearn,
   pandas, PIL, soundfile, sounddevice
OK tools.live_translate, tools.tts_backends, tools.model_registry,
   tools.release_policy, tools.voice_lang
FAILURES: []
```

Это доказывает, что исключение тестовых данных не задело импорт ASR/MT/TTS
стека и runtime-модулей движка. Реальный синтез/распознавание с весами моделей
не запускались (весов в этой среде нет — см. §13).

## 12. Результаты Commercial Gate

| Проверка | Команда | Exit | Результат |
|---|---|---|---|
| Политика | `ci_release_gate.py --commercial --policy-only` | 0 | PASS (3/3), профиль `0ef9b91e…` |
| Свежий payload | `ci_release_gate.py --commercial --bundle <temp>/kit/payload` | 1 | FAIL, 332 замечания |

Состав 332 замечаний (было 441):

| Причина | Замечаний |
|---|---|
| 132 mp3 реплик: статус UNVERIFIED + отсутствие SHA-256 + декларация | 265 |
| 18 legacy WAV: статус + SHA-256 + декларация | 37 |
| Неподтверждённые runtime-данные библиотек (gradio 7, TTS 1, sentencepiece 4, librosa 1, qwen 1, scipy sobol 1) | 15 |
| `silero-vad-v6` (CONDITIONAL) | 2 |
| `zonos3-tts-ref-reference` (UNVERIFIED) | 3 |
| Условия ZONOS/Qwen/XTTS/Piper (без изменений с Sprint 9) | 10 |

Замечания Gate уменьшились **не** из-за ослабления проверок: исчезли ровно те
позиции, чьи файлы больше не поставляются (74 неизвестных бинарных и 46
аудио из тестовых данных, 3 файла внутри `ziptestdata.zip`, XTTS-фикстура).
Профиль не менялся, новых APPROVED нет, wildcard-разрешений нет. Каждый
оставшийся пункт — реальный неподтверждённый компонент.

## 13. Непроверенные области

* **SKIP: SFX-цикл `build_installer`** (7-Zip SFX + `gate_installer` +
  install-test). Причина: `require_tools()` требует 25 ГБ свободных, на диске
  23 ГБ до сборки и ~17 ГБ после двух сборок kit; SFX к тому же пишет в
  репозиторий `04-СБОРКИ-ДЛЯ-ТЕСТЕРОВ`. Не запускался.
* **SKIP: запуск `Auraloom-Setup.exe`** и чистая установка/удаление — меняют
  систему пользователя.
* **Не проверено:** фактический ASR/MT/TTS с весами моделей (весов в среде нет,
  `run_tests.py models` = 0 тестов); GUI-запуск собранного `Auraloom.exe`.
* **Не исправлено (вне scope):** проверка `ci_release_gate.py --installer`
  структурно не подходит к PyInstaller-установщику kit (Sprint 10, §11).
* Инвентарь Sprint 10 не перегенерирован в репозиторий: сравнение состава
  выполнено по фактическим архивам (§7, §8).

## 14. Полный список изменённых файлов

| Файл | Что |
|---|---|
| `tools/packaging_rules.py` | **новый**: allowlist `tools/`, правила engine, обязательные файлы |
| `app/auraloom_qa.spec` | `tools/` по allowlist + падение при пропаже runtime-модуля |
| `app/auraloom_legacy.spec` | те же правила (единый список) |
| `tools/build_kit.py` | `zip_tree(entries=…)`, проверка обязательных, сверка reuse с правилами |
| `tools/build_installer.py` | `materialize_engine` по правилам + проверка обязательных |
| `tests/test_packaging_rules.py` | **новый**: 16 тестов правил и состава архивов |
| `tests/test_build_kit_reuse.py` | фикстура движка создаёт обязательные файлы |
| `Documentation/AUDIT/SPRINT_11_PACKAGING_CLEANUP/SPRINT_11_REPORT.md` | этот отчёт |

## 15. Вердикт

**PASS** для Research/Test: дистрибутив собирается, из него удалены XTTS-фикстура
и тестовые данные сторонних пакетов, runtime сохранён и проверен импортами,
Commercial Gate остаётся fail-closed и блокирует неподтверждённые компоненты.

**Commercial — по-прежнему BLOCKED** (ожидаемо): XTTS, 18 legacy WAV, 132 mp3,
`tts_ref`, silero без уведомления и runtime-данные библиотек. Коммерческая
сборка не публиковалась, релиз не создавался, push/merge не выполнялись.
