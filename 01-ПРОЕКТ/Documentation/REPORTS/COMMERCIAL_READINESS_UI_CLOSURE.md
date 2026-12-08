# COMMERCIAL READINESS: UI / LEGAL / PACKAGING CLOSURE

- **Дата:** 2026-12-08
- **Ветка:** `fix/compliance-policy-2026-12-08`
- **HEAD на старте:** `554832f5aebd801b5fd5c7a2d877c8289d17f267`
  («fix(compliance): enforce TTS edition policy in UI and verify Zonos
  revisions»)
- **main:** `9fc19e4` не изменялся; push/merge не выполнялись.
- **Роль юнита:** legal / notices / packaging. Код приложения и
  `release_policy.py` не менялись (владелец — предыдущий юнит).
- Продолжение: `COMPLIANCE_AND_RUNTIME_RECONCILIATION.md` §H (эта стадия
  добавлена туда, разделы A–G не переписаны).

## 1. Начальное состояние

| Факт на `554832f` | Доказательство |
|---|---|
| UI-политика движков уже выведена из `release_policy` (XTTS/MOSS скрыты в commercial) | коммит `554832f`; `tests/test_ui_engine_policy.py` |
| Zonos runtime-ревизия запинена в коде | `tools/tts_backends.py:186` — `e39d30df…` |
| В матрице **нет** Silero VAD, `tts_ref`, MP3, XTTS-fixture | 216 строк `LEGAL/LICENSE_MATRIX.csv`; `DECISIONS.md` D-11; `LEGAL/README.md` блокер 4 |
| В notices нет полного MIT-текста Silero | `LEGAL/THIRD_PARTY_NOTICES.md` (было — только абзац атрибуции) |
| Лицензия собственного кода не выбрана | `O-05` в `DECISIONS.md`; файла `LICENSE` нет |
| Исключения голосовых ресурсов проверены только мини-пробой (4 файла) | `COMPLIANCE_AND_RUNTIME_RECONCILIATION.md` §D4 |
| Commercial Gate последний раз — FAIL 3/4 (18 findings, Sprint 20) | `ROADMAP.md` Stage 7 (до этой правки) |
| Test-ONEDIR содержит голосовые ресурсы | `_internal/voices/prompts/*.wav`, `player/mp3` (132), `tts_ref` |

## 2. Подтверждённые проблемы

1. **Генератор матрицы не включал поставляемые компоненты.** Silero ONNX
   входит в `ENGINE_REQUIRED` (`tools/packaging_rules.py:138`) и APPROVED в
   профиле (`commercial_release_profile.json:152-182`), но строки не было.
   `tts_ref`, MP3 и XTTS-fixture тоже отсутствовали.
2. **Notices неполные:** MIT требует copyright + текст permission notice;
   для Silero был только абзац атрибуции.
3. **Нет проверки полного пути упаковки app payload:** прежняя проба
   вызывала `zip_tree` на четырёх файлах, а не `build_payload`.
4. **Engine-путь не фильтруется `commercial_excluded`:** `build_kit.py:488-495`
   вызывает `zip_tree(..., entries=...)` без `skip_if`.
5. **Полный Commercial Gate на текущем ONEDIR не проходит** (и не должен:
   это не коммерческий payload).

## 3. Изменённые файлы

| Файл | Что сделано |
|---|---|
| `tools/legal_report.py` | `ASSET_COMPONENTS` (Silero, `tts_ref`, MP3, XTTS-fixture); `AUDIT_DATE` 2026-12-08; SBOM name/namespace `rc5-13` |
| `Documentation/LEGAL/LICENSE_MATRIX.csv` / `.json` / `SBOM.spdx.json` | **перегенерированы** (216 → 220 строк); вручную не правились |
| `Documentation/LEGAL/THIRD_PARTY_NOTICES.md` | полный MIT-текст Silero; PyInstaller 6.22 → 6.22.3 |
| `Documentation/LEGAL/README.md` | Silero-строка, блокеры, таблица слоёв прав, HEAD |
| `Documentation/LEGAL/LICENSE_DECISIONS.md` | Q-06 — лицензия собственного кода (решение владельца, не выдумана) |
| `Documentation/PROJECT_STATUS.md` | ветка/HEAD, 973 теста, блокеры |
| `Documentation/ROADMAP.md` | HEAD; Stage 7 — текущий результат и следующий шаг |
| `Documentation/TEST_RESULTS.md` | A10d (973 OK), B12 (payload-проба), B13 (Commercial Gate на test ONEDIR) |
| `Documentation/REPORTS/COMPLIANCE_AND_RUNTIME_RECONCILIATION.md` | добавлен §H |
| `Documentation/REPORTS/COMMERCIAL_READINESS_UI_CLOSURE.md` | этот отчёт |

## 4. Тесты и проверки

Все на `554832f`, рабочая папка `01-ПРОЕКТ`:

| Проверка | Результат |
|---|---|
| `python -m unittest discover -s tests -q` | **PASS** — 973 OK, 1 skip, 59,1 с |
| `python -m compileall -q app tools tests` | **PASS** (exit 0) |
| Packaging/legal subset (8 модулей, см. отчёт §H6) | **PASS** — 117 тестов OK |
| `python tools\check_distribution.py --dist ..\03-ТЕСТОВЫЙ-EXE\Auraloom` | **PASS 8/8** |
| `python tools\ci_release_gate.py --commercial --policy-only` | **PASS 4/4** |
| `python tools\ci_release_gate.py --commercial --bundle ..\03-ТЕСТОВЫЙ-EXE\Auraloom` | **FAIL 4/5** — 418 findings (348 voice resources, 70 binary artifacts); ожидаемо для test-ONEDIR |
| Матрица в temp и сравнение с committed | **PASS** — 220 строк, побайтово идентично |

Не запускалось: живой GUI/аудио, реальная commercial-сборка, установка,
PyInstaller-сборка Setup.exe, ручной чек-лист железа.

## 5. Результат payload-проверки

Изолированная упаковка **вымышленных** файлов на `B:` реальным кодом
(`build_kit.build_payload` + `packaging_rules.commercial_excluded` +
`build_installer.materialize_app`), без реальных голосовых данных:

- test app.zip: **40** файлов; commercial app.zip: **14**;
  **исключено 26**; `materialize_app(commercial=True)` исключил те же 26.
- Исключены: 18 WAV prompts, `tts_ref`, 2 MP3 (из 2), XTTS-fixture,
  `xtts_clone.py`, MOSS worker, `moss-py/`, `models/MOSS-TTS/`.
- В commercial app.zip нет имён с `prompt_`, `tts_ref`, `mp3/`, `xtts`,
  `moss`, `fixtures/`; вложенный `_internal/` нормализуется.
- Runtime allowlist (commercial): Zonos/Qwen — да, XTTS/MOSS — нет.
- Engine.zip: decoy XTTS-веса и MOSS-код **попали** (нет фильтра на engine
  пути). В реальном движке их нет: 21 696 файлов, XTTS — только код coqui
  (MPL-2.0); весов и MOSS-рантайма нет.

Списки сохранены: `B:\Auraloom-PayloadCheck-2026-12-08\included_commercial.txt`,
`excluded_commercial.txt`, `result.json`.

Приложение A. Included (fictitious, 14):

```
Auraloom.exe
_internal/LICENSES/GPL-3.0.txt
_internal/LICENSES/LGPL-3.0.txt
_internal/LICENSES/THIRD_PARTY_NOTICES.md
_internal/app/main.py
_internal/extra/deep/keep.txt
_internal/player/index.html
_internal/sounds/keep.ogg
_internal/tools/fixtures_public/keep.py
_internal/tools/live_translate.py
_internal/tools/release_policy.py
_internal/tools/tts_backends.py
_internal/voices/THIRD-PARTY-NOTICES.md
_internal/voices/prompts/manifest.json
```

Приложение B. Excluded (fictitious, 26):

```
_internal/models/MOSS-TTS/runtime.py
_internal/moss-py/pkg/module.py
_internal/player/mp3/mx_01.mp3
_internal/player/mp3/mx_132.mp3
_internal/tools/fixtures/outgoing_ru.wav
_internal/tools/moss_tts_worker.py
_internal/tools/xtts_clone.py
_internal/voices/prompts/prompt_01.wav … prompt_18.wav
_internal/voices/prompts/tts_ref/zonos3-mini_reference.wav
```

## 6. Zonos: ревизии

| Что | Значение | Где |
|---|---|---|
| Исполняемая runtime-ревизия HF-сборки | `e39d30df560125d9c434acd5cb0e83e4c2d64e0d` | `tools/tts_backends.py:186`; профиль `:11` |
| Upstream GitHub-ревизия | `2921b8821772b0bd10a04456863d21abf9d2f283` | профиль `:40` (provenance, не исполняется) |

Загрузчик не подменяет одну ревизию другой: с ревизией берётся только точный
снапшот, без `refs/main`, сеть запрещена (`local_files_only=True`); покрыто
`tests/test_zonos_revision_pin.py`. Лицензия: веса HF — Apache-2.0, HF-код —
Apache-2.0, upstream GitHub — MIT; `trust_remote_code` остаётся риском.

## 7. Юридические блокеры

1. **Права на голосовые ресурсы** (18 WAV, `tts_ref`, 132 MP3,
   XTTS-fixture) — `UNVERIFIED`/`BLOCKED`; commercial payload их исключает,
   но test-бандл содержит, а рантайм загружает, если они есть. Нужен ответ
   правообладателя, замена или окончательное исключение.
2. **Notices неполные:** Zonos Apache NOTICE, Unicode/SentencePiece,
   Joe & Kuo (SciPy), ISC librosa. MIT Silero добавлен.
3. **Лицензия собственного кода Auraloom не выбрана** (Q-06) — решение
   владельца.
4. **XTTS-v2:** веса CPML некоммерческие; в commercial движок запрещён
   безусловно. Правового разрешения нет.
5. **Silero upstream-ревизия** не закреплена.
6. **Реального commercial payload нет** — все проверки исключений
   изолированные.

## 8. Остаточные риски

- Копия notices в test-ONEDIR старая: обновится только новой сборкой.
- `voices/THIRD-PARTY-NOTICES.md:58-61` утверждает, что 18 WAV входят в
  коммерческий ONEDIR; файл вне ownership юнита и не менялся.
- Engine.zip не фильтруется `commercial_excluded` (защита — фактический
  состав движка и скан).
- `trust_remote_code` Zonos из закреплённого снапшота.
- Commercial Gate на реальном payload ни разу не проходил.
- Матрица не заменяет юридическую консультацию.

## 9. Commercial readiness

**NOT READY / BLOCKED.** Технически очередь и гейты согласованы
(policy gate PASS, distribution gate PASS на test-комплекте, изолированная
упаковка PASS), но коммерческий выпуск блокируют права на голосовые
ресурсы, неполные notices и невыбранная лицензия собственного кода.
Commercial Gate на текущем ONEDIR: **FAIL 4/5**; на реальном commercial
payload не прогонялся, потому что его нет.
