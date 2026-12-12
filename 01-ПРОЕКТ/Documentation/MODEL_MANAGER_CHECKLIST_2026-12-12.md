# Model Manager checklist - 2026-12-12 (O6)

Owner-facing checklist for the Model Manager. Nothing was downloaded for this check:
the catalog and download events were injected in a QML test, the command channel was
stubbed, and the real model store was read only.

- **UI:** `01-ПРОЕКТ/app/qtapp/qml/pages/ModelsPage.qml`
- **Engine side:** `tools/live_translate.py` (`catalog()`), `tools/model_registry.py`,
  `tools/model_paths.py`
- **Automated evidence:** `tests/test_qml_interactions.py`, classes
  `ModelManagerChecklistCase` (4 OK) and `ModelStorePathCase` (2 OK)
- **Commit:** `ce17769` (UI), earlier store resolver `62792ae`

| # | Item | Result | Evidence | What the owner should check |
|---|---|---|---|---|
| 1 | Catalog display | PASS (automated) | Catalog rows for ASR/MT/TTS/packs; empty state says why ("Загружаю каталог…" / error text) | Open **Модели** and switch the four segments - each row shows name, size, RAM/VRAM, licence |
| 2 | Actually available installed models | PASS | `installed()` counts a model only when a non-empty, non-`.incomplete` weight file exists; `disk_mb` from the real snapshot | Installed models say "На диске: да"; no empty/partial snapshot is counted |
| 3 | Single Model Store | PASS | `model_paths.hf_hub_dir()` is the only resolver; registry and engine return the same hub; each installed card now shows `Store: <path>` | The Store line on every installed model must be the same path (`...\.local\models\hub` in the source tree) |
| 4 | Revision | PASS | `local_revision(repo)` shown next to the Store path; real-store test requires a non-empty revision inside the store | The revision under each installed model should be a commit hash, not `main` |
| 5 | Selected vs active model | PASS | Separate `выбрано` / `активно` summary and per-card "Выбрана / Работает"; they are different facts | A selected model may be not loaded - the two labels may differ |
| 6 | Install state | PASS | "На диске / Выбрана / Работает" plus the download state word (Подключение, Загрузка, Установка, Проверка, Регистрация, Готово, Ошибка, Отменено) | State text must match the buttons on the card |
| 7 | Progress events | PASS | Percent, MB, speed and ETA are shown only when the engine sent them; otherwise "общий размер уточняется" | During a download the numbers must move monotonically; cancel shows "Отменено" |
| 8 | Cancel and retry | PASS (fixed) | Buttons are bound to the real state: Cancel/Pause only while active, Resume only when paused, Retry after error/cancel. Test clicks them with a stubbed channel | Start a download, press **Отменить** - the card says Отменено; press **Скачать снова** - it goes to Подключение |
| 9 | Network error / incomplete | PASS | ERROR keeps its message and the Retry button; an interrupted snapshot is not "installed" (`*.incomplete` excluded) | Disconnect the network during a download: the error text must stay visible |
| 10 | No re-download of existing weights | PASS | Download button hidden for installed models; HF `snapshot_download` reuses the cache; `installed()` guards the downloader | An installed model must not offer "Скачать" again |

## Manual steps for the owner

1. Open **Модели**; check each installed card: same Store path, a revision, and no "Скачать".
2. Pick a model you do not need and start its download only if you accept the traffic;
   check progress, **Отменить**, then **Скачать снова** (this is the only step that uses the network).
3. On **Голос** (or the profile selector on **Главная**), select a profile, then re-select
   the same one: the page must not jump or reset.
4. Report any card where the state text and the buttons disagree - that is a defect.

## Not verified

- A real download/retry over the network in this session (no extra models were downloaded).
- The owner's visual check of Models page after the glass restyle.
- Very large catalogs (hundreds of rows) - scrolling is a Flickable + Column, no virtualisation.
