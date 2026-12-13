# CHANGELOG — Auraloom

Формат: дата · изменение · подтверждение.

## 2026-12-13 (Testing System 1.0: стандарт, skill, GUI Test Runner, Evidence Collector, R3-регрессия)

- Добавлен `Documentation/TESTING_STANDARD.md` (уровни L0-L5, профили A-E,
  PASS/FAIL/BLOCKED/NOT TESTED, запрещённые методы, правила данных и EXE).
- Добавлен skill `.opencode/skills/auraloom-testing/SKILL.md` и инструменты
  `tools/testing/` (`gui_runner.py`, `render_loop.py`, `win32_tools.py`,
  `engine_probe.py`, `evidence.py`).
- R3-регрессия: `tests/test_render_loop_regression.py` - реальный Qt render
  loop, пассивность наблюдения (`grabWindow` даёт картинку без кадра),
  захваченное R3-доказательство классифицируется как `R3_SIGNATURE`
  (`tests/fixtures/r3_signature`).
- R4 (`CB0243EE...`) и текущая тест-сборка (`BFE721DC...`) прошли Frozen EXE
  профиль: 41 PASS, 3 BLOCKED, 0 FAIL; render loop `RENDERING`, veil штатно,
  7/7 страниц, Engine READY, ASR->MT->TTS на тестовых данных PASS.
  Отчёт: `REPORTS/TESTING_SYSTEM_2026-12-13.md`, аудит:
  `REPORTS/TEST_SUITE_AUDIT_2026-12-13.md`.

## Правило хранения артефактов

Локально разрешены `CURRENT`, `PREVIOUS` и временный `STAGING`; всё старше
одного предыдущего поколения удаляется. См. `BUILD_RETENTION.md`.

> Внимание: записи 2026-11-14…16 сделаны в **незакоммиченной рабочей директории**
> (`main` @ `9fc19e4` + изменения). Ссылки на коммиты появятся после
> коммита; до этого источник подтверждения — указанные тесты, логи и скриншоты.

## 2026-12-13 (P0: frozen EXE показывал только заставку - исправлен реальный механизм)

- Причина (измерена, не предположение): в этом runtime Qt Quick render loop
  не производит кадров сам по себе (`frameSwapped` = 0 за 10+ с; то же на
  минимальном QtQuick-окне, т.е. это не дефект Auraloom). QML-анимации
  привязаны к кадрам, поэтому intro заставки не завершался; сторожевой
  таймер действительно срабатывал и выставлял `done=true`/`visible=false`,
  но после этого не отрисовывался ни один кадр - на экране оставался
  последний показанный кадр заставки (тёмно-синий фон с кругом). Поэтому
  d2831a2 не помог: скрыть item не значит показать кадр.
- `app/qtapp/main.py`: после принудительного скрытия заставки кадр
  запрашивается явно (`win.update()`) и повторно каждый тик сторожа, пока не
  придёт первый кадр с уже скрытой заставкой; `FIRST_MAIN_CONTENT_FRAME` и
  `FIRST_INTERACTIVE_STATE` фиксируются только по реальному кадру.
- `app/qtapp/startup_trace.py`: отдельный `workspace/logs/startup.log` -
  монотонные метки, PID, поток, source/frozen, версии Python/Qt/PySide6,
  пути импорта QML, состояние окна и заставки, результат и исключение.
  События: `PYTHON_ENTRYPOINT_STARTED` … `FIRST_INTERACTIVE_STATE`.
- Диагностика (никогда не включается по умолчанию):
  `AURALOOM_DEBUG_NO_STARTUP_VEIL=1`, `AURALOOM_DEBUG_FORCE_SOURCE_QML=1`
  (+ `AURALOOM_QML_DIR`), `AURALOOM_DEBUG_LOG_STARTUP=1`,
  `AURALOOM_STARTUP_VEIL_TIMEOUT_MS`.
- Проверено в реальном ONEDIR EXE (не только в исходниках): заставка
  скрывается, первый кадр главного UI отрисован, мышь и клавиатура
  переключают разделы.

## 2026-12-13 (Liquid Glass: sharp/frost split, прозрачность без потери материала)

- `GlassBackdropSource`: один общий sharp-захват в полном логическом
  разрешении (`textureScale 1.0`, было 0.5) и вторая frost-ветка из ТОГО ЖЕ
  захвата (downsample + MultiEffect blur, 0.5) - размытие одно на весь UI,
  без blur-прохода на панель.
- `liquidglass.frag`: два sampler-а (`backdrop`, `frostBackdrop`);
  `material = mix(refractedSharp, frosted, frostAmount)` до существующей
  композиции (tint, saturation, sheen, light edge, dark rim, focus, shadow,
  alpha не менялись). SDF-bevel + ограниченное смещение по Снеллиусу,
  дисперсия пропорциональна смещению. Новые независимые параметры:
  `frostAmount`, `refractiveIndex`, `dispersion`, `rimWidth`, `keyLight`,
  `ambientLight`, `saturation`, `bevelWidth`.
- Исправлена ошибка: `backdropOrigin` считался от ShaderEffect с тенью
  (на 28 px больше поверхности), а не от самой поверхности - фон
  сэмплировался со сдвигом 28 px.
- Пресеты Clear / Regular / Frosted (0.03/0.05, 0.14/0.10, 0.32/0.14
  frost/tint) и диагностический фон (линии, сетка, полосы, мелкий текст,
  волна) в lab; A/B «преломление вкл/выкл».
- Подтверждение: `tests/qml_glass_optics_shots.py` PASS (центр 0.0,
  кромка 2.363, снаружи 0.0/0.0); `tests/qml_glass_lab_shots.py` PASS 100/200;
  `tests/qml_glass_perf.py` p50/p95 100/200; полный набор 1623 OK, 7 skip.
  До/после: nav detail 7.51 -> 11.71, topbar 13.40 -> 19.79, popover
  6.73 -> 10.50 при неизменных нет-стеклянных областях.
  Отчёт: `REPORTS/LIQUID_GLASS_OPTICS_2026-12-13.md`.
- Ограничение: точный сдвиг кромки в px и приёмка владельцем - UNVERIFIED;
  материал не раскатан на остальные экраны.

## 2026-12-13 (Liquid Glass Lab: оптический материал на ShaderEffect)

- Новый переиспользуемый материал `GlassSurface` (qml/Auraloom): читает общий
  захват сцены, размывает локально в шейдере только свою площадь, тонирует по
  яркости фона, рисует направленную кромку, тёмный нижний контур, блик, тень и
  умеренное преломление у кромок. `GlassBackdropSource` - один общий захват на
  сцену (live только при движении контента; Balanced 20 Гц; Reduced/Off -
  статичный кадр; `sourceRect` для popover).
- Изолированный демо-экран `qml/lab/LiquidGlassLab.qml` и
  developer-запуск `python app/qtapp/glass_lab.py` (не в пользовательской
  навигации). Три стеклянных элемента над реальной сценой Auraloom:
  навигация, верхняя панель, popover.
- Шейдер материала предкомпилирован в `.qsb`: runtime-сборка ShaderEffect в
  этом окружении молча не работает (проверено на d3d11/d3d12/vulkan/opengl);
  `.qsb` работает. Исходник и команда сборки - `qml/Auraloom/shaders/`.
- Подтверждение: `tests/qml_glass_lab_shots.py` PASS на 100 % и 200 %
  (движущийся контент под неподвижным стеклом 4.20/3.88 внутри против 0.0
  снаружи; детализация в стекле 1.96 против 35.84 у резкого текста).
  Скриншоты: `UI_REFERENCE_2026-12-12/shots/liquid-glass-lab/`.

## 2026-12-12 (Консолидация: один каталог, единый model store, governance)

- Каталог проекта переименован в `C:\Users\cyril\Downloads\123\Auraloom`;
  `redz_mx_soundboard` больше не существует. worktree-ссылки восстановлены
  (`git worktree repair`), затем 13 worktree удалены штатно.
- `integration/ui-final-2026-12-12` - единственная рабочая ветка: 88 локальных
  веток (Wave 1 A-D, GPT-handoff, Liquid Glass review и др.) влиты и удалены,
  `main`=`origin/main`=`9fc19e4` не тронуты, push не выполнялся. Тег
  предрелиза `prerel-stage6.1-2e292a8` на `2e292a8`.
- Единый store моделей `Auraloom\.local\models` (`AURALOOM_MODEL_HOME`):
  резолвер `tools/model_paths.py`, инвентарь/дедуп `tools/model_store.py`,
  Model Manager показывает store/path/revision. 33.54 GiB, по одной копии
  каждой модели; политика - `MODEL_STORAGE_POLICY.md`.
- База знаний = `Documentation` (Obsidian/OpenCode/Git - один физический
  набор): 16 AKB-заметок, архив старого HermesVault-зеркала (байт-в-байт),
  старое зеркало удалено. MCP `auraloom-docs` (@2.4.2, scope Documentation,
  read-write) проверен реальным round-trip.
- Governance: конституция `AGENTS.md`, 4 skills, плагин
  `auraloom-governance` (V1 hooks), `check_project_policy.py`,
  `.githooks/pre-commit` через `core.hooksPath`. Тесты правил 7/7;
  позитивный и негативный тест hook продемонстрированы.
- Cleanup: B: свободно ~153 GiB (было ~42), C: ~104 GiB (было ~99).
  Детали, сохранённое и отклонения - `CLEANUP_REPORT.md`.
- Ограничение честно: полный unittest в engine-venv не даёт чистый PASS
  (нет PySide6; 2 платформенных теста падают и на теге `2e292a8`); в
  полном dev-окружении ранее 1617 OK. Живой аудио-тракт не принят, T7
  `UNVERIFIED`, коммерческий выпуск `BLOCKED`.

## 2026-12-12 (UI-final: интеграция и приёмка ONEDIR)

- Ветка `integration/ui-final-2026-12-12` от `2e292a8`; слиты локально
  `ui/liquid-glass-implementation-2026-12-12` (`ab544f8`),
  `chore/opencode-skills-hooks-2026-12-12` (`c2b6936`) и
  `docs/commercial-compliance-2026-12-12` (`9d84c20`). `main` (`9fc19e4`) не
  тронут, push не выполнялся.
- Конфликты: только `CHANGELOG.md` (дважды) - сохранены обе стороны;
  `THIRD_PARTY_NOTICES.md` слит автоматически, оба вклада на месте.
- Регрессия: `compileall` exit 0; `unittest discover` - 1617 тестов,
  OK (skipped=1), 90,3 с, exit 0. qmllint: 51 файл, 0 ошибок, 824 warnings.
  UI-gate `--full`: PASS (qt_qml_lint WARN 553). Offscreen-матрица
  7×3×4×3 = 252 кадра: PASS на исходном QML и на QML из ONEDIR.
- Исправлен матчер UI-gate (`218993f`): строки-выдержки исходников с
  `Error:` больше не считаются ошибками qmllint.
- Финальный ONEDIR: `B:\Auraloom-UI-Final-ONEDIR-2026-12-12\package\Auraloom`,
  24 902 файла, aggregate SHA-256
  `81835211fdbc9db9b6a682e5d8806d53e5bfdd5d28fbeeb3a6cb05772475ce02`;
  после запуска хэш идентичен. Реальный запуск: окно через 6,1 с,
  responsive, exit 0. Видео не записывалось.
- Отчёт: `REPORTS/FINAL_UI_ONEDIR_ACCEPTANCE.md`. Вердикт: READY WITH
  CONDITIONS (визуальная приёмка человеком, P2-список, физический аудиотракт,
  T7 - UNVERIFIED).

## 2026-12-12 (Liquid Glass: QML-реализация эталонного дизайна)

- Ветка `ui/liquid-glass-implementation-2026-12-12` от `b3d8a7a` (worktree
  `B:\Auraloom-Wave-UI\qml`); `main` не тронут, push/merge не выполнялись.
- `Theme.qml`/`Motion.qml` дополнены токенами из
  `UI_REFERENCE_2026-12-12/ui_design_tokens.json`; старые имена сохранены.
- Перестилизованы общие компоненты (Card, Panel, AppCard, AppButton,
  StatusPill, AppTabs/AppTab, SideNav/SideNavEntry, StatusBar, HeroBanner,
  MicOrb, WaveBars, ModeSegment, ModelPipelineCard, StartupVeil) и семь
  страниц; сайдбар 208 preferred (196–224), пункты 36+4, статус-бар 36.
- Движение: тайминги Motion (hover/button/indicator/cardState/panel/page/
  startup), все анимации от реального состояния; таймеры MicOrb/WaveBars
  останавливаются без сигнала и активности; убраны декоративный пол уровня
  и демо-спарклайн.
- Исправлено: `MouseArea.hovered` → `containsMouse` (hover не работал),
  `StatusPill.state` → `pillState` в LivePage/shot_main.
- Проверки: qmllint 51 файл — 0 errors (exit 0); `tools/run_tests.py ui` —
  515 OK, 2 FAIL из-за отсутствующих аудио-эталонов подсказок; offscreen
  smoke PASS; матрица 126 PNG (3 размера, масштаб 100/125/150/200 %,
  Full/Reduced/Off) PASS. Отчёт:
  `Documentation/UI_REFERENCE_2026-12-12/LIQUID_GLASS_IMPLEMENTATION_REPORT.md`.
## 2026-12-12 (tooling: OpenCode skills, UI guard, quality gate)

- Ветка `chore/opencode-skills-hooks-2026-12-12` от `2e292a8`; `main` не
  тронут, push/merge не выполнялись.
- `.opencode/skills/qt-*`: официальные Qt agentic skills из
  `TheQtCompanyRnD/agent-skills` (commit `6b14b70`), лицензия
  `LicenseRef-Qt-Commercial OR BSD-3-Clause` — используется вариант
  **BSD-3-Clause**, тексты и copyright сохранены. Только для разработки, в
  ONEDIR не входят; Figma-skills не устанавливались. Учтено в
  `Documentation/LEGAL/THIRD_PARTY_NOTICES.md`.
- `.opencode/skills/auraloom-liquid-glass/`: проектный UI-skill и references
  (токены, движение, экраны, лицензии, производительность).
- `.opencode/plugins/auraloom-ui-guard.ts`: hooks фактического API
  `@opencode-ai/plugin` 1.18.31 (`tool.execute.before/after`, `permission.ask`)
  — защита путей, user data, архивов, сборок, `main` и разрушительных команд;
  после правок QML — лёгкая проверка затронутых файлов.
- `.opencode/scripts/cleanup_manifest.py` — allowlist-манифест для одобренной
  очистки; `.opencode/scripts/ui_quality_gate.py` и команда `/ui_quality_gate`.
- Проверки: 24/24 теста хуков на безопасных операциях, 6/6 тестов
  cleanup-манифеста (temp-песочница), `ui_quality_gate --full` — PASS
  (`qmllint`: 51 файл, 0 ошибок; offscreen-render всех 7 разделов PASS).
  Логи: `.opencode/logs/` (gitignored).
## 2026-12-12 (коммерческий комплаенс UI/tooling — документация)

- Ветка `docs/commercial-compliance-2026-12-12` (от `2e292a8`), worktree
  `B:\Auraloom-Wave-UI\compliance`; `main` не тронут, push/merge не было.
- Добавлены `Documentation/LEGAL/UI_SKILLS_LICENSES.md` и
  `UI_ASSETS_LICENSES.md`; обновлены `THIRD_PARTY_NOTICES.md` и
  `LEGAL/README.md`; собран `SBOM-UI.spdx.json`.
- Qt AI Skills (`TheQtCompanyRnD/agent-skills` @ `6b14b705`, plugin 1.9.0) —
  BSD-3-Clause option, dev-only, в ONEDIR не входят (проверено поиском);
  `auraloom-liquid-glass` — own content, лицензия проекта Q-06 не выбрана.
- UI-ассеты: сторонних нет; 30 SVG-иконок генерирует `tools/gen_icons.py`,
  звуки синтезируются в `ui_sound.py`, шрифты системные, эффекты — Qt
  LGPLv3. Новых ассетов от design/tooling-потоков на момент аудита нет
  (`UNVERIFIED`).
- `tools/legal_report.py`: добавлен `UI_COMPONENTS` и опция `--ui-sbom`;
  `LICENSE_MATRIX.*` / `SBOM.spdx.json` не перегенерированы — в локальном
  dev-движке снова `piper_tts` (GPL-3.0-or-later), сначала удалить пакет.

## 2026-12-12 (интеграция Stage 6.1 + UI-Motion — финальная сборка)

- Ветка `integration/stage6-1-ui-motion-final-2026-12-12` от `3270e4f`
  (Stage 6.1); локально слит `6d3e4f4` (UI-Motion), merge-коммит `e247d94`.
  `main` не тронут (`9fc19e4`), push не выполнялся.
- Текстовых конфликтов нет (`ort`); общие файлы `app_state.py`,
  `live_engine.py`, `ModelsPage.qml`, `SettingsPage.qml` изменены в
  непересекающихся местах — проверено, что правки обеих сторон сохранены
  (Stage 6.1: переключение TTS, реестр компонентов, профили, Selected/Active;
  UI-Motion: движение, звуки, ModelPipelineCard).
- Проверки: полный набор **1617 OK, 1 skip** (exit 0); motion/sound 18 OK;
  offscreen QML (7 разделов, режимы движения, 1280×840/1600×960, масштаб
  1.25/1.5/2.0) PASS; запуск ONEDIR `Auraloom.exe` — окно, отзывчивость,
  WM_CLOSE exit 0.
- Финальный ONEDIR:
  `B:\Auraloom-Stage6.1-UI-Motion-Final-ONEDIR-2026-12-12\package\Auraloom`;
  SHA-256 `0e668183ef70746f1995493a7481ca9bc78a29cf04161c82d3917dd3fbebf581`.
  Отчёт: `REPORTS/STAGE6_1_UI_INTEGRATION_REPORT.md`. Предыдущие сборки
  сохранены, очистка хранилища не начата.

## 2026-12-12 (Stage 6.1: ONEDIR remediation — P0-1, P0-2, P1-3)

- Ветка `fix/stage6-1-onedir-remediation-2026-12-12` от приёмочного HEAD
  `4a15734`; `main` не тронут, merge/push не было. Параллельная ветка
  UI-Motion (`B:\Auraloom-UI-Motion`, `ui/liquid-glass-motion-2026-12-12`)
  не перезаписывалась: её незакоммиченные файлы только перечислены.
- **P0-1** (Qwen -> Zonos): корень - пустая строка stdout движка (баннер
  flash-attn при загрузке Qwen) совпадала с маркером EOF в
  `LiveTranslator._read_loop`; GUI выбрасывал процесс, уходил в ERROR и
  оставлял TTS в SELECTED, хотя движок продолжал heartbeat-ы. EOF теперь
  `None`, потоки чтения захватывают свой процесс; добалены повтор выбора
  (D-4), отделение ошибки TTS от состояния движка, правдивый
  `ttsStatusText` (D-3), ограниченный автоперезапуск, сериализация
  `switch_tts` и восстановление прежнего провайдера при сбое цели.
- **P0-2**: GUI обновлял компонент во временном реестре `%TEMP%`. Теперь -
  канонический `%LOCALAPPDATA%\Auraloom\components` (тот же, что читает
  `stream_component_loader`), успех показывается только после проверки
  записанного реестра, добавлен настоящий rollback и сводка состояния.
- **P1-3**: реальные `profiles`/`set_profile` (каталог
  `auraloom_stream.profiles` + `probe_machine`), GUI-селектор
  Auto/Light/Balanced/Quality/Custom с Active только по факту применения;
  ASR Selected/Active и активное MT-направление в интерфейсе.
- Проверено на собранном ONEDIR: полный набор **1596 OK, 1 skip**; GUI -
  Zonos<->Qwen шесть переключений подряд, Full/Prefix, профили, kill-
  восстановление; реестр компонента 1.0.0 ACTIVE после перезапуска,
  ручной откат до 0.9.0, повторное обновление, автоматический откат
  плохого кандидата; файлы приложения не изменились (3201 файл).
- Артефакт: `B:\Auraloom-Stage6.1-ONEDIR-Remediation-2026-12-12\`
  (ONEDIR 24 898 файлов, aggregate SHA-256
  `5bd23064f55c936d5a3ff5d7de196a79e609a612f4eb5823229d83fe67d30ea0`).
  Предыдущий ONEDIR сохранён. Отчёт:
  `Documentation/REPORTS/STAGE6_1_ACCEPTANCE_REMEDIATION_REPORT.md`.
- Вердикт: **READY WITH CONDITIONS** (нет второго ASR для проверки
  переключения, MOSS, физический аудиотракт и T7 - `UNVERIFIED`).

## 2026-12-12 (Stage 6: ONEDIR-приёмка — полная сборка и установленный GUI)

- Ветка `verify/stage6-onedir-acceptance-2026-12-12` от проверенного HEAD
  `e1e1741`; `main` не тронут, merge/push не было.
- ONEDIR собирался по `app/auraloom_steam.spec` (PyInstaller 6.22.3, Python
  3.14.7) + движок из `02-АРХИВ/Auraloom-previous/engine` по
  `packaging_rules.iter_engine_files` + seed-артефакт `engine.streaming`.
- Исправлены упаковочные дефекты Stage 6: в ONEDIR не попадали
  `streaming_host.py`, `stream_component_loader.py`,
  `streaming_engine_integration.py`, `streaming_engine_smoke.py`,
  `tools/zonos_prefix/` и `auraloom_stream`; `_internal` в `sys.path` движка
  подхватывал `_socket.pyd` приложения (Python 3.14) и ломал движок 3.12.
  Модуль теперь лежит в `stream_pkg/`; добавлены регрессионные тесты.
- Исправлен разбор JSON в карточке компонентов GUI (`app_state.py`): вывод
  интегратора с отступами разбирался построчно. Карточка теперь завершает
  update (все стадии PASS), но пишет во временный реестр - дефект зафиксирован.
- Проверено: release-gate 5/5, distribution gate, полный набор **1582 OK,
  1 skip**, IPC v3 (11/11), потоковый набор (14 PASS, 1 UNVERIFIED -
  счётчики маршрутизации), Component Lifecycle update/rollback/failure на
  установленном комплекте с побайтовым сохранением пользовательских данных,
  кэша моделей и файлов приложения.
- Артефакты: `B:\Auraloom-Stage6-ONEDIR-Acceptance-2026-12-12\` (ONEDIR,
  поставка, логи, хэши). Отчёт:
  `Documentation/REPORTS/STAGE6_ONEDIR_ACCEPTANCE_REPORT.md`.
- Вердикт: **READY WITH CONDITIONS**; открыты дефекты возврата TTS
  Qwen -> Zonos без восстановления, временного реестра в GUI-карточке и др.

## 2026-12-12 (Stage 6: интеграция Streaming Engine и мультимодельный runtime)

- Ветка `integration/stage6-engine-integration-2026-12-12` от `a401459`
  (`asr-memory-attribution-2026-12-11`, содержит Stage 5.3 `e5f5073`,
  Streaming Engine `479c944`, memory follow-up `be76ef6`, Listening Tool 2.0
  `206a2e2`); `main` `9fc19e4` не тронут, merge/push не было.
- Streaming Engine интегрирован в движок (`tools/streaming_host.py`) за
  флагом `AURALOOM_STREAMING_ENGINE`: две независимые сессии
  (outgoing/incoming), собственные очереди/отмена/телеметрия, маршрутизация в
  существующие IPC-эмиттеры (GUI остаётся владельцем воспроизведения), fallback
  на старый движок. `engine.streaming` 1.0.0 (API 1.0.0) обновляется и
  откатывается независимо через существующий Component Lifecycle.
- Провайдеры ASR/MT/TTS развязаны (`auraloom_stream/providers.py`), профили
  Auto/Light/Balanced/Quality/Custom с источниками значений (`profiles.py`),
  hot-swap с восстановлением предыдущего провайдера (`switching.py`).
- Zonos: Full Synthesis (проверенный fallback) и Prefix Streaming (реальный
  префиксный декод на HF-порте, `tools/zonos_prefix/`). GPU-прогон: full
  first chunk 987/860 мс, prefix 643/547 мс; VRAM reserved 2720 МБ. T7
  `UNVERIFIED`; Human Listening Gate остаётся `INCONCLUSIVE` (D-36).
- Полный набор: **1577 OK, 1 skip** (92 с). 12 сценариев аддендума:
  **12/12** на реальных механизмах (component/runtime/providers/model-cache).
  Отчёт: `Documentation/REPORTS/STAGE6_ENGINE_INTEGRATION_2026-12-12.md`.
- Тестовый комплект: `B:\Auraloom-Stage6-Work\delivery\Auraloom-Stage6-Streaming-Integration-20261212-110941.zip`,
  SHA-256 `f08112d0…b7e2d06`.

## 2026-12-11 (Streaming Engine: атрибуция памяти 60-мин прогона)

- Ветка `fix/streaming-memory-attribution-2026-12-11` от `be76ef6`
  (`fix/streaming-soak-memory-2026-12-11`); `main` `9fc19e4` не тронут,
  push/merge не было. Продуктовый код не менялся: новый эксперимент
  `experiments/streaming_engine_memory_attribution_2026-12-11/` и документация.
- 60-мин прогон нового движка на реальных моделях (40 мин нагрузки, 4 мин
  дренажа очередей, 16 мин простоя/освобождения; tracemalloc): private bytes
  9630→9854 МБ к концу нагрузки, медианы 5-мин окон 9791→9853; «дно» пилы
  9624,5→9690,1 МБ (+1,88 МБ/мин, без затухания - плато НЕ достигнуто), пик
  9920,9→9953,1. После дренажа 9710 МБ, в простое плоско (0,01 МБ/мин). RSS
  сначала 3430→3470, затем Windows срезал рабочее множество до ~2340/1714 МБ
  при неизменном private. VRAM 3252→3260 МБ, потоки 78-80/6 Python стабильны.
- Пила +157/−157 МБ (120 подъёмов / 121 спад), медиана спада 157,4 МБ,
  период ~20 с. Обрезка рабочего множества: RSS 1554→4,1 МБ при неизменном
  private 9716 МБ; после выгрузки моделей private 9716→8925 МБ.
- Изоляция стадий (5 мин нагрузки на стадию): только Zonos - 0 спадов;
  ASR+MT - 8 спадов (медиана 129,9 МБ); только ASR - 18 спадов ровно по
  129,7 МБ; только MT - 0. Источник повторяющегося блока - стадия ASR
  (faster-whisper/CTranslate2), не Zonos, не MT и не Streaming Engine.
- Python-объекты ограничены: tracemalloc 0,38→5,58 МБ, крупнейшие сайты -
  сам harness и ограниченные кэши движка; `RequestMetrics` на границе
  512/513, `_retired` 397 ≤ 512, metrics live 0 в конце.
  `torch.cuda.host_memory_stats()` на этой сборке возвращает `{}` - pinned
  host память **UNVERIFIED**.
- Старый движок (12 мин, реальный процесс): RSS-медианы
  3505,6→3526,7→3539,1, private 9821,3→9845,0→9857,3 (+3,6 МБ/мин) - дрейф
  есть и там, не меньше.
- Отмена в обе стороны в середине генерации Zonos: 6/6 проб попали в
  `model.generate` (активен 1), все завершились (active 0, очередь 0),
  задержка 0,5-8,84 с (медиана 1,67), 32 сегмента отброшено, 0 чанков после
  отмены. Отчёт: `REPORTS/STREAMING_MEMORY_ATTRIBUTION_2026-12-11.md`.

## 2026-12-11 (Streaming Engine: изоляция дрейфа памяти soak)

- Ветка `fix/streaming-soak-memory-2026-12-11` от проверенного `d50b88b`
  (`test/streaming-engine-real-models-2026-12-11`); `main` `9fc19e4` не
  тронут, push/merge не было. Продуктовый код не менялся: только новый
  эксперимент `experiments/streaming_engine_soak_memory_2026-12-11/` и
  документация.
- 12-мин инструментированный прогон на реальных моделях (tracemalloc,
  gc-census, пробы состояния буферов): рабочее множество 3415,6→3451,5 МБ
  (медианы окон 3430,0 / 3441,3 / 3447,9 - +11,3 и +6,6 МБ/5 мин,
  затухание), private committed по медианам 9783,1→9805,4, VRAM
  3250→3252 МБ, потоки 6→6, 0 ошибок.
- Пила private bytes повторяется: +156 МБ и −156 МБ каждые 50-80 с; после
  `SetProcessWorkingSetSize(-1)` рабочее множество падает 3312,6→5,8 МБ при
  неизменном private 8868,6→8886,7 МБ (в пределах шума) - рост resident-страниц,
  а не удержание объектов.
- Старый движок (реальный процесс `live_translate.py`, тот же корпус):
  RSS-медианы 3503→3525 МБ, private 9813→9830, пила ~95 МБ, пол
  9662→9738. Прототип без моделей (fake adapters, 2122 запроса): +5 МБ и
  плато (0,1-0,16 МБ/мин).
- Все ограниченные контейнеры ниже границ: LRU `_retired` 133 ≤ 512,
  метрики 263 ≤ 512, отмена ≤ 256, очереди 32. `_retired` может временно
  превысить 512 (read() не чистит ради аудио-колбэка; следующий producer-op
  возвращает к 512) - задокументировано, не исправлялось.
- Вердикт: утечки в новом Streaming Engine нет; рост хост-памяти - поведение
  аллокатора/модельного стека (в старом движке не меньше). Плато в пределах
  30 мин не достигнуто (**UNVERIFIED**), насыщение оценено ~1 ч
  (`ESTIMATED`). VRAM стабилен; underrun-ы появились только в
  инструментированном прогоне (tracemalloc замедляет TTS), в чистом
  30-мин прогоне 0. Отчёт:
  `REPORTS/STREAMING_ENGINE_SOAK_MEMORY_2026-12-11.md`.

## 2026-12-11 (Streaming Engine: real-model validation)

- Ветка `test/streaming-engine-real-models-2026-12-11` создана от `6fc6d45`
  (`feat/streaming-engine-owner-acceptance-2026-12-11`); `main` `9fc19e4` не
  тронут, push/merge не было. Флаг `AURALOOM_STREAMING_ENGINE` включён только в
  тестовом процессе; старый движок остаётся продакшен-дефолтом.
- Новый движок проверен на реальных весах (Zonos TTS + faster-whisper
  large-v3-turbo + opus-mt) в обе стороны с независимыми сессиями: 8 RU→ES и
  8 ES→RU, 0 ошибок. WER-медианы старый/новый 0,0/0,0 в обе стороны; старый
  движок потерял ASR одной фразы (ru_m3), новый - ни одной.
- Латентность при одинаковом порядке: новый ≈ старый (TTS первый чанк 1187
  против 1202 мс исходящий, 1297,5 против 1341,5 мс входящий). При
  одновременной двусторонней нагрузке новый медленнее на стадию (TTS первый
  чанк 2202,5 мс) из-за одного TTS/ASR в памяти (SR-10) - измеренный
  компромисс, не улучшение.
- Маршрутизация: 0 нарушений (русский микрофон не попадает в игровой кабель во
  время активного перевода; входящий перевод не возвращается в исходящий
  поток). Буферы: `pushed = played`, 0 underrun, 0 dropped/discarded.
- Отмена: постановка в очередь и отмена после ASR - PASS; отмена посреди
  клаузы Zonos не прерывает генерацию (UNVERIFIED как прерываемая),
  предложение зафиксировано в отчёте.
- Soak 30 мин с реальными моделями: VRAM ровно (3244→3248 МБ), потоки 6→6,
  учёт отмены точный (1276 = 1116 + 160), 0 ошибок; рабочий набор растёт
  линейно ~2,8 МБ/мин (warm span 122,9 МБ > 64) - **FAIL по критерию плато**,
  источник не изолирован.
- Исправлены дефекты прототипа: двойная декрементация pending в `read()`,
  метки T2/T3/T5, учёт discarded в снапшоте, неограниченное per-request
  состояние (LRU 512). +5 тестов; потоковый набор 186 OK; полный набор 1533 OK,
  1 skip; `compileall` exit 0.
- Слепой пакет: `B:\Auraloom-Streaming-RealModels-2026-12-11\blind_pack`
  (15 пар, скрытые метки в `key.json`); прослушивание владельцем - UNVERIFIED.
  Отчёт: `Documentation/REPORTS/STREAMING_ENGINE_REAL_MODELS_2026-12-11.md`.

## 2026-12-11 (сборки: B: как диск сборок, журналы и поставки)

- `tools/build_env.py`: корень рабочих данных сборки - `AURALOOM_BUILD_DIR`,
  иначе `B:\Auraloom-BuildWork`, иначе локальный `build/`; stdout/stderr
  каждой сборки дублируются в журнал.
- `tools/build_delivery.py`: одна поставка с уникальным именем, единственный
  ZIP (временный `.zip.tmp` проверяется testzip и только потом
  переименовывается), `MANIFEST.json`, `SHA256SUMS.txt`, `build.log`;
  проверка полноты ONEDIR; удаление staging только после успешной проверки;
  печать точных путей.
- `build_kit.py`/`build_installer.py`: рабочая сборка PyInstaller и
  beta-stage на B:, журнал каждой сборки, `RESULT:` с точными путями.
- Тесты: `tests/test_build_delivery.py` (15 OK).

## 2026-12-11 (Streaming Engine: owner diagnostics, Model Manager path, two-session prototype)

- Ветка `feat/streaming-engine-owner-acceptance-2026-12-11` от `e5f5073`
  (`fix/stage5-3-owner-findings-2026-12-11`); `main` `9fc19e4` не тронут,
  push/merge не было.
- **Последний owner ZIP** `Auraloom-Diagnostic-20261211-150056.zip` разобран
  (выбран по времени изменения). Подтверждено логом: 9 входящих фраз с пустым
  ASR, ложный детект `ru` на испанском, поочерёдная общая TTS-очередь,
  `underrun` хвоста monitor после каждой входящей фразы. Точность входящего
  канала по тексту не проверяема: в ZIP нет аудио и текстов (редакция).
  Входящий ASR теперь пишет `[asr:in]` с RMS/пиком/шумом/клипом/языком.
- **Микрофон**: сырой уровень подтверждён как низкий/непостоянный (пик
  −14,1 dBFS на длинном сегменте, отдельный сегмент −1,4 dBFS; строка `[asr]`
  печатает RMS уже после нормализации). AGC/шумоподавление не добавлены:
  причина точности не доказана.
- **Model Manager**: причина ошибки пути - `download_model.py` не входил в
  `APP_TOOL_FILES`, а путь строился от `__file__` внутри бандла. Файл добавлен
  в поставку, `_download_script()` проверяет реальные раскладки и дедуплицирует
  их, при отсутствии выдаётся конкретная ошибка без запуска дочернего процесса.
  Тесты: `tests/test_model_download.py` (24 OK).
- **Streaming Engine**: архитектурный аудит + прототип на действующих
  контрактах `auraloom_stream`: две независимые сессии (`out-1`/`in-1`) со
  своими очередями, состояниями, seq, отменой, MT-контекстом, статистикой;
  входящее никогда не идёт в кабель, микрофон заглушён на кабеле во время
  перевода. 19 новых L2-тестов; весь streaming-набор 181 OK; полный набор
  **1503 OK, 1 skip**. Сравнение со старым последовательным control plane на
  одинаковых фейковых стадиях: стена 2,151 → 1,636 с, максимум задержки
  входящего 2,151 → 1,535 с. Soak 10 000 сегментов/направление: working set
  32,6 → 38,9 МБ (плато), потоки 3 → 3, отмена учтена точно, PASS. VRAM не
  измерялся (прототип без CUDA). Финальный полный набор: **1513 OK, 1 skip**.
- Отчёты: `REPORTS/OWNER_DIAGNOSTICS_2026-12-11.md`,
  `REPORTS/STREAMING_ENGINE_ARCHITECTURE_AUDIT_2026-12-11.md`,
  `REPORTS/STREAMING_ENGINE_PROTOTYPE_2026-12-11.md`.

## 2026-12-11 (Stage 5.2: R-03 - причина найдена и исправлена; утечка памяти TTS)

- **R-03** (native `0xC0000005` в Qt6Core 6.12): причина доказана полным
  minidump (cdb, `CONTEXT` падающего потока) и аудитом GC. Диспетчер доставлял
  `QTimerEvent` (30 мс, `timerId=0x2400000e`) в уже освобождённый `QTimer`.
  Generation-1 сборка мусора в рабочем потоке «emitter» собрала
  Python-owned `AppState`, у которого после `shutdown()` оставался живым
  `_ptt_timer` (30 мс): `shutdown()` останавливал poll/status/vram, но не PTT
  и не mic. При уничтожении QObject в чужом потоке Qt не снимает таймер с
  диспетчера главного потока, и следующее `WM_TIMER` приходит в освобождённый
  объект.
- Исправление: `AppState.shutdown()` останавливает `_ptt_timer` и
  `_mic_timer`; тесты, создающие `AppState` (`test_tts_selection`,
  `test_hotkeys_pref`, `test_component_update_env`, `test_ui_engine_policy`),
  регистрируют `shutdown()` через `addCleanup`.
- Регрессия: `tests/test_stage5_2_r03_timers.py` (падает без исправления:
  `QTimers still active after shutdown(): [(30, 2)]`).
- Обычный (без guarded runner, автоматический GC включён) полный набор:
  **5/5 прогонов OK, 1 skip**, 1433 теста, ~70-73 с; каждый лог сохранён
  отдельно (`B:\Auraloom-Stage5.2-2026-12-11\r03_plain_run_post_fix_0N.log`).
- **Память TTS**: утечка VRAM доказана. `functools.cache` на
  `MECTFbankSpeakerEmbedding._get_resampler` (ключ - `self`) держал каждую
  speaker-encoder модель с CUDA-весами навсегда: +43,6 МБ allocated за цикл,
  ~1255 тензоров за цикл (20 циклов: allocated 63,1 -> 891,6 МБ, reserved
  488 -> 1726 МБ). После `cache_clear()` остаётся 1 тензор / 0 МБ.
  `tools/tts_memory.py::release_speaker_encoder_caches()` вызывается из
  `TtsBackend._free()`; файл добавлен в `APP_TOOL_FILES`.
- После исправления (100 циклов): allocated **18,2 МБ**, reserved **388 МБ**,
  VRAM процесса **721,5 МБ** - плато, роста от цикла к циклу нет; RSS после
  первого цикла не растёт (финал ниже первого), после выхода процесса VRAM
  возвращается драйверу.

## 2026-12-11 (Stage 5: полный конвейер и физическая аудио-валидация)

- Ветка `integration/stage5-full-pipeline-validation-2026-12-11` от
  проверенного Stage 4 `01a6a3f`; `main` не тронут, push/merge нет.
- Реальные ASR/MT восстановлены без скачивания и без второй копии: кэш
  `~/.cache/huggingface` сегодня полный (симлинки в общий blob-store;
  SHA-256 совпадает с резервным кэшем B:). faster-whisper large-v3-turbo
  (CUDA fp16) + opus-mt-ru-es: 11 стимулов x 3 повтора, WER/CER 0,
  ASR+MT P50 360,7 мс.
- VAD endpoint измерен на реальном колбэке продукта: P50 670 мс после конца
  речи (`SILENCE_END=0,6 с` + блоки 50 мс) - один этот член превышает цель
  500 мс. Сквозной бюджет T0-T6: 1,2-1,6 с P50 (скомпонован из измеренных
  стадий в разных интерпретаторах, не single-process E2E).
- Pre-roll A/B на реальном устройстве: 0 мс - 65 underrun, 100/150 мс -
  5/9, 250 мс - 0, 500 мс - 0 (лишние +258 мс). Потерь/дублей чанков 0.
- R-03: найдены и исправлены две утечки потоков `LiveEngine`
  (`auraloom-segment`, `auraloom-incoming-drain`: weakref + join,
  регрессионные тесты 3/3). Остаточный нативный crash `0xC0000005` в
  Qt6Core.dll 6.12 воспроизводится (~50% полных прогонов) и остаётся
  `BLOCKED` до анализа minidump (предложение в пакете).
- Пакет: `experiments/stage5_full_pipeline_validation/` (README,
  EXECUTIVE_SUMMARY, ASR_MT_E2E, PHYSICAL_T7_VALIDATION,
  VAD_LATENCY_ANALYSIS, AUDIO_PREROLL_UNDERRUN, R03_ROOT_CAUSE,
  LATENCY_BUDGET, MEMORY_STABILITY, TEST_RESULTS, READINESS_DECISION,
  results/). Сырые артефакты - `B:\Auraloom-Stage5-Runtime-2026-12-11`.
- Вердикт: `READY WITH CONDITIONS`; T7 `UNVERIFIED`, полный suite -
  `BLOCKED` (R-03), тесты: 2 OK / 3 crash из 5 попыток, целенаправленные
  24 + 3 + 57 OK. Ни один тест не отключён.

## 2026-12-10 (Wave 2: выравнивание контрактов - I-01 capabilities, Fake по B, кэш, отмена)

- Ветка `fix/wave2-contract-alignment-2026-12-10` от локального review HEAD
  `9317d49` (не `main`). Привнесены только нужные модули из веток Wave 1
  (`git checkout <branch> -- <path>`), без merge.
- Один `I-01`: `BackendCapabilities` расширены необязательными полями
  (`auraloom.caps/1`), `I-07` отдельно не создаётся. `FakeTTSBackend` привязан
  к B `I-01`/`I-02`: `AudioChunk`, `BackendCapabilities`, `ConditioningArtifact`,
  `BackendStats`, отмена только через `CancelToken`. Conditioning-кэш:
  контракт и in-memory double; 512 MB **не утверждён**. Закрыты
  документационные пробелы A.
- Проверки: 64 B contract OK; 162 streaming OK; compileall OK; полный suite
  - один чистый прогон (1412 тестов), один crash `0xC0000005` (R-03, вне Wave 2),
  `test_rc53_regressions` 5/5 изолированно; `test_voice_navigation` - 2
  предсуществующих падения. L3-L5 не запускались.
- Отчёты: `REPORTS/WAVE2_*` и `REPORTS/VOICE_ENGINE_PRINCIPLES_AND_UNKNOWNS.md`.
  Push/merge нет; исходные ветки и worktree не удалялись.


- Ветка `research/stage3-1-human-listening-results-2026-12-10` @ `1bd96ed`
  (локально = `origin`). Владелец прошёл слепое A/B 12/12 пар: Prefix **2**,
  Baseline **0**, ничьи **10**; знаковый тест двусторонний **p = 0,5**;
  заполнено **1/120** шкал; **один слушатель**; условия прослушивания
  **не записаны**. Human Listening Gate — **`INCONCLUSIVE`**; производственная
  интеграция Prefix на этом основании не разрешена. Это не доказанный
  проигрыш: Prefix не объявляется неработающим, но и преимущество не доказано.
  Технические результаты (TTFA, реальный T7, отмена, soak, объективные прокси)
  отдельны от субъективной оценки. Данные и анализ:
  `experiments/zonos_prefix_streaming/stage3_1_human_gate/`
  (`HUMAN_LISTENING_REPORT.md`, `human_gate_summary.json`).
- Подготовлены `REPORTS/AGENT_PARALLEL_WORK_PLAN.md` и 4 пакета
  `REPORTS/agent_work_packages/{A_VOICE_GENERATION,B_STREAMING_ENGINE,
  C_PREFIX_RESEARCH,D_TESTING_INFRASTRUCTURE}.md`. Это **план, а не запуск**:
  агентских веток, worktree и GPU-прогонов нет.
- Обновлены `ROADMAP.md`, `PROJECT_STATUS.md`, `TEST_RESULTS.md`,
  `RESEARCH_INDEX.md`, `DECISIONS.md` (D-36, D-37). `main` не тронут,
  push/merge нет.

## 2026-12-10 (Stage 3: изолированный прототип Zonos prefix streaming - A/B, отмена, качество, soak)

- Ветка `research/stage3-zonos-prefix-prototype-2026-12-10` от `6ed3ec0`
  (M1.1); `main` `9fc19e4` не тронут, push/merge нет. Новый отчёт
  `REPORTS/STAGE_3_ZONOS_PREFIX_PROTOTYPE_RESEARCH.md` (16 разделов).
  Production-код не менялся.
- Новый исследовательский контур `experiments/zonos_prefix_streaming/stage3/`:
  T0–T9 + T5b с монотонными часами и уникальным `run_id`, отдельный
  экспериментальный consumer с независимой телеметрией (adaptive pre-roll
  1,5×P90 gap, bounded-буфер, явный overflow), отмена через `CancelToken`,
  парный A/B-бенчмарк, 8 сценариев отмены, quality pack, 30-мин soak,
  акустический T7-зонд. Всё отключается `AURALOOM_ZONOS_PREFIX_EXPERIMENT=0`,
  продукт эксперимент не импортирует.
- A/B (30 прогонов на bucket на режим; одинаковые фразы/seed/модель/ревизия/
  reference/параметры): TTFA P50/P90/P95 prefix **307,19/314,25/314,62**
  (short), **305,98/314,14/316,38** (medium), **315,66/330,45/335,05** (long) мс
  против baseline **985,74/1319,42/1365,60**, **1743,60/2368,94/2392,16**,
  **3464,94/3714,19/3757,13**. First PCM Ready prefix 326–358 мс. T6−T5b
  17–46 мс. **0 underrun, 0 dropped, 0 ошибок** на 210 прогонах. Cold:
  TTFA 318 против 1634 мс, load ~6,1 с у обоих. Фоновая нагрузка: prefix
  +35–45 мс, baseline +160–430 мс.
- Отмена: **8/8 PASS** (до генерации, LM, ожидание prefix, декод, hand-off,
  после старта, замена фразы, рестарт). ack 0,001–0,002 мс; ack→compute stop
  0,01–0,02 мс на границе и 9,41–24,14 мс при in-flight единице (измерено, не
  скрыто); residual PCM 0–143,4 мс учтён; decoder collected, VRAM delta 0,0 МБ;
  playback остановлен; следующий синтез 8/8.
- Качество: SNR 46,74–53,25 дБ против whole decode, **0** подозрительных
  стыков на 12, duration ratio 1,0; ASR round-trip WER stream-vs-full **0,0 на
  12/12**. Слепое человеческое прослушивание **UNVERIFIED** (пак и протокол
  подготовлены, `LISTENING_PROTOCOL.md`).
- T7 (слышимый старт): **UNVERIFIED** — акустический маршрут (наушники →
  микрофон) не зарегистрировал сигнал; T6 никогда не выдаётся за T7.
- 30-мин soak: 518 прогонов, **0 underrun, 0 dropped**, VRAM drift 0,0 МБ,
  CUDA release 2290,3 МБ, 25/25 инъецированных ошибок восстановлены, RAM
  +106,5 МБ (attribution `UNVERIFIED`). Отдельный 3-мин fault run: явный
  `BufferOverflow` + recovery.
- Вердикт отчёта: **NEEDS WORK** — все измеренные критерии пройдены, но нужны
  прослушивание владельца, T7 и интеграционные фазы (рекомендация, не решение).
- `0xC0000005`: воспроизводится на `6ed3ec0` 2/3 прогонов полного набора
  (pre-existing, M1.1 §12.4); с прототипом не связано, здесь не исправлялось.

## 2026-12-10 (Stage 3, M1.1: streaming readiness - R-06, M3, F-2, F-1, MicBridge)

- Ветка `fix/stage3-m1-streaming-readiness-2026-12-10` от `715c92c` (M1);
  `main` `9fc19e4` не тронут, push/merge нет.
- Новый отчёт `REPORTS/STAGE_3_M1_1_STREAMING_READINESS.md`.
- **R-06**: `_incoming_q` и fallback `_play_queue` - ограниченные
  `BoundedPcmQueue` (60 с по частоте потока, 4096 элементов, 120 с возраст,
  watermark 75/50 %). Политики: захваченный звук - вытеснение с учётом в
  ledger; TTS - backpressure вне колбэка и ЯВНАЯ ошибка вместо потери;
  CONTROL - busy. Аудио-колбэк не ждёт. `app/audio_queue.py` (D-32).
- **M3**: синтез (`translate`, `speak`) - в одном постоянном рабочем потоке
  (`tools/synth_scheduler.py`); IPC-цикл обрабатывает ping/ack/cancel/stop/
  shutdown/health/status независимо; доступ к Engine сериализован
  `engine_lock`; отмена - `CancelToken`, освобождает ожидающих; `cmd_done`
  от рабочего с раздельными arrival/accepted/started/cancel/completed.
  Замер: 240 управляющих запросов за 5-секундный синтез, ping P95 0,32 мс,
  P99 0,40 мс, cancel-receipt P95 1,58 мс (D-31, закрывает D-30; уточняет
  D-27).
- **F-2**: реестр курсоров ACK согласован с ledger (256 = 256, +1024 seen):
  активные не вытесняются, вытесненные не регистрируются заново, при
  переполнении - явный overflow. Warm: `registered` 100 вместо churn
  (D-33).
- **F-1**: ACK несёт `event_ts` (время факта), `ack_emit_ts` (отправка),
  `callback_ts`, `last_take_ts`; приёмник хранит `ack_receive_ts`. `timestamp`
  остаётся временем отправки. Кросс-процессные разности - только при общей
  базе часов (Windows QPC) (D-34).
- **MicBridge**: явный жизненный цикл NEW/STARTING/RUNNING/STOPPING/STOPPED/
  FAILED и полный откат `start()` на любом шаге: потоки остановлены и
  закрыты, состояние FAILED, исходное исключение сохранено, ошибки очистки -
  отдельно; stop/close вне `_lock` (R-04) (D-35).
- Полный набор: **1186 OK, 1 skip** (база 1135; +53 теста, 2 переписаны),
  `compileall` exit 0. Stress/soak и hardware - в отчёте.

## 2026-12-09 (Stage 3, M1: ACK-контракт и проверка гонок)

- Ветка `feat/stage3-m1-playback-ack-2026-12-09` от локального `b22a67b`
  (ревью Stage 3, потомок `5369f03`); `main` `9fc19e4` не тронут, push/merge
  нет.
- Новый отчёт `REPORTS/STAGE_3_M1_PLAYBACK_ACK_RUNTIME_VERIFICATION.md`
  (16 разделов). ACK-контракт заморожен до изменения кода (D-26): три события
  `registered`/`buffered`/`consumed`; `epoch` - эпоха sink'а, `seq` - номер
  ACK; только `consumed` увеличивает `played_ms`.
- ACK доставляются аддитивно по существующему JSON-lines IPC (D-27):
  коалесинг в GUI-потоке, запись только при незанятом движке, приёмник
  `_AckInbox` O(1) в главном цикле; старый движок ACK не получает
  (`boot.ack`). Нового транспорта, потока и playback-очереди нет.
- **R-04 доказан и исправлен** (D-28): `MicBridge._open_monitor` держал
  `MicBridge._lock` вокруг `stream.stop()`, callback `_mix_mon` ждал тот же
  замок; воспроизведено fake-потоком со стеками, stop/close вынесены из замка.
- **R-05 доказан и исправлен** (D-29): `_ensure_playback` стартовал поток до
  публикации очереди/частоты; callback сразу после `start()` учитывал
  source-rate сэмплы по чужой частоте (`played_ms` 100 мс вместо 50 мс).
  Теперь публикация под замком до `start()`, запуск вне замка, откат при
  ошибке.
- **IPC-блокировка подтверждена** (D-30): inline-синтез в главном цикле
  задерживает ping/ack/следующие команды до своего завершения (замерено на
  реальном `main()` с fake Engine); исправление - M3, в M1 не делалось.
- Полный набор: **1135 OK, 1 skip** (база 1078; +57 тестов), `compileall`
  exit 0. Реальное аудиоустройство не проверялось - `UNVERIFIED`. Stage 3
  остаётся `IN PROGRESS`.

## 2026-12-09 (Stage 3: архитектурно-интеграционное ревью)

- Ветка `docs/stage3-architecture-integration-review-2026-12-09` от
  проверенного `5369f03` (`fix/stage3-incoming-playback-correctness`); `main`
  `9fc19e4` не тронут, push/merge нет. Только документация.
- Новый отчёт `REPORTS/STAGE_3_ARCHITECTURE_INTEGRATION_REVIEW.md` (15
  разделов): карта потоков/владельцев, absorption contract, provenance
  `played_ms`/`buffered_ms`, cancel-before-switch FSM, Scheduler, Adaptive
  Buffer, Playback Owner, аддитивный IPC, связь со Stage 1, миграция, тесты,
  риски. **Вердикт: APPROVE WITH CONDITIONS** (5 P0, 10 P1, 6 P2).
- Зафиксированы риски без объявления дефектами: порядок замков в
  `MicBridge._open_monitor` (аналогия с доказанным P0-1 входящего пути, не
  воспроизведён), start-before-publish в fallback `_ensure_playback`,
  неограниченная `_incoming_q`. Каждый требует детерминированного repro.
- Реальные underrun не скрываются: единственный 2400-кадровый underrun
  30-мин soak шага 5 сохранён в отчёте как факт.
- Тесты в этом юните **не запускались** (документация). Последний полный
  прогон остаётся 1078 OK, 1 skip на `5369f03`. Stage 3 остаётся
  `IN PROGRESS`; Stage 1 `IN PROGRESS`, Stage 2 `REVIEW`.

## 2026-12-09 (Stage 3, шаг 5: корректность входящего воспроизведения и дедлок)

- Ветка `fix/stage3-incoming-playback-correctness` от проверенного HEAD шага 4
  `909bf28` (local = origin); код шага 3 `5c11893`; между ними production-код
  не менялся (diff `app`/`tools` пуст).
- **P0-1 доказан и исправлен**: `_open_incoming_stream` держал
  `_incoming_lock` вокруг `stream.stop()`; PortAudio stop ждёт колбэк, а
  колбэк берёт тот же замок. Воспроизведено со стеками на старом коде.
  Теперь поток создаётся, под замком ресемплится и публикуется очередь и
  фактическая частота, и только потом поток запускается; stop/close всегда
  вне замка; `_clear_incoming` забирает ссылку под замком; колбэк читает
  частоту под замком. 13 unit-тестов (до 100 повторов) + 200 циклов на
  реальном Nari WASAPI: 0 таймаутов; 20/20 повторных прогонов.
- **D-RT-4 исправлен**: `SinkLedger.rescale()` пересчитывает
  `total_samples_pushed` записи и `totals["pushed"]` на ту же дельту, что
  pending/buffered; `consumed` не пересчитывается, `played_ms` остаётся
  верной длительностью. G на реальном устройстве: **20/20 PASS**, gap 0,
  totals сбалансированы, 0 unattributed, 0 metadata mismatches. A-F без
  регрессии (A-G PASS).
- Underrun: терминальный хвост завершённого запроса отделён от реального
  недобора (`tail_callbacks`/`tail_frames`, `partial_underruns`); старый
  контракт шага 1 сохранён (9 новых тестов).
- T6/T7 на железе: cable/monitor/incoming **10/10 каждый**; incoming
  T7−T6 P50 52,29 мс (шаг 4: 55,67), 0 underrun (было 41), 0 missing.
- 30-мин входящий soak: **PASS** - 1801 с, 476 запросов, 32 132 колбэка
  (tap 0 late / 0 missed, без status flags), 1 реальный underrun
  (2400 кадров), 413 терминальных хвостов, 0 partial, totals
  81 525 066 = 72 589 664 consumed + 0 dropped + 8 935 402 discarded +
  0 pending, 530 completed / 76 cancelled / 0 failed, записей max 113
  (active max 2), 0 unattributed, 0 metadata mismatches, RSS 66,6 → 72,7 МБ
  без тренда роста, CPU 42-55 % / GPU 36-41 %.
- Полный набор: **1078 OK, 1 skip**, `compileall` exit 0 (+36 тестов:
  13 locking, 14 ledger/rescale, 9 underrun; база 1042 OK, 1 skip).
- Отчёт: `REPORTS/STAGE_3_STEP_5_INCOMING_PLAYBACK_CORRECTNESS.md`.

## 2026-12-09 (Stage 3, шаг 4: post-fix runtime-верификация после шага 3)

- Ветка `test/stage3-postfix-runtime-verification` от
  `fix/stage3-playback-defects` @ `5c11893` (проверено против origin, база не
  сдвинулась). Production-код **не менялся**; добавлен только harness
  `tests/runtime/stage3_step4.py` и документация.
- Новый 30-мин soak под нагрузкой (CPU 13,5-59,1 %, GPU 36-50 %) со смешанными
  запросами, 68 контролируемыми cancel и 58 overflow: **0 underrun, 0
  unattributed, 0 metadata mismatches, pending 0**, баланс записей и агрегатов
  сходится, ledger ограничен (max 80/159 записей на sink; 203 в конце), RSS
  54,2 → 106,6 МБ (harness-записи доминируют).
- Monitor reopen (10 сценариев): production-путь отбрасывает очередь до смены
  частоты ledger и никогда не считает старые сэмплы по новой. Принудительная
  смена 48 → 44,1 кГц: played_ms завышен на **8,84 %** (`PARTIAL`,
  диагностическая манипуляция).
- Seq reuse (10 сценариев): контракт «одна запись на id, счётчики
  накопительные, terminal сбрасывается при push, история перезаписывается»
  задокументирован; prune удаляет историю id.
- T6/T7 на железе (10 прогонов): cable **PASS** (corr 1,0; T7−T6 P50 108,0 мс),
  monitor **PASS** (corr 0,942-0,952; P50 24,1 мс), incoming **PARTIAL** 9/10
  (corr 0,942-0,952; P50 55,7 мс). Слышимый старт `UNVERIFIED` (нет
  независимого акустического замера).
- Входящий ресемплинг 24 → 48 кГц, A-F PASS (10 повторов каждый): счётчики
  равны идеальному непрерывному, граничная корреляция ≥ 0,999999, loopback
  0,963-0,996, cancel/completion/reopen сбалансированы. **G FAIL**: найден
  **D-RT-4** — `rescale()` не обновляет `total_samples_pushed`/totals, первый
  входящий запрос за процесс: pushed 6000, consumed 12000 (gap −6000).
- Второй найденный риск: порядок замков в `_open_incoming_stream` (держит
  `_incoming_lock` вокруг `stream.stop()`); механизм `UNVERIFIED`, наблюдались
  подвисания incres до изменения harness.
- Load/recovery 8/8 PASS: 0 underrun под CPU/GPU, recovery 0,04 с (reopen),
  0,042 с (после снятия exclusive lock), 0,02 с (error recovery).
- Полный набор: **1042 OK, 1 skip**, 72,169 с; `compileall` exit 0.
- Отчёт: `REPORTS/STAGE_3_STEP_4_POSTFIX_RUNTIME_VERIFICATION.md`. Stage 3
  остаётся `IN PROGRESS` (scheduler, adaptive buffer и единый playback owner не
  начаты); Stage 1 `IN PROGRESS`, Stage 2 `REVIEW`.

## 2026-12-09 (Stage 3, шаг 3: исправление D-RT-1/2/3 после runtime-валидации)

- **D-RT-1** (`5fb66b4`): входящий fallback-выход больше не открывается жёстко
  на 24 кГц. Источник PCM остаётся 24 кГц, поток открывается на реально
  поддерживаемой устройством частоте (проверка формата + фактическое
  открытие), очередь ресемплится с переносом фазы, `played_ms` считается по
  фактической частоте. Ошибка открытия диагностируется, очередь не теряется,
  устройство переоткрывается при смене/смерти, но не на каждый чанк.
- **D-RT-2** (`908f5ea`): `MicBridge.stop()` сначала останавливает потоки
  (PortAudio ждёт активный колбэк), потом отменяет остаток и чистит очереди;
  новые push запрещены. Монитор при переоткрытии отменяет старую очередь, а
  fallback-плеер учитывает обрезку через `note_drop`. Итог: `unattributed_samples
  = 0`, баланс сходится.
- **D-RT-3** (`9ffdac2`): запись с выброшенным хвостом завершается после drop;
  терминальные записи хранятся ограниченно (256 / 300 с, настраивается в
  одном месте), активные и связанные с pending не удаляются, агрегаты
  сохраняются; переиспользованный seq открывает новый жизненный цикл.
- Тесты: +36 (`test_incoming_playback_rates` 10, `test_playback_teardown` 11,
  `test_playback_retention` 15). На базе `f526832` новые тесты: Ran 36,
  FAILED (failures=11, errors=19); после исправлений: **1042 OK, 1 skip**;
  `compileall` exit 0.
- Реальное железо: входящий выход на Nari открылся на 48000 (источник 24000);
  loopback 3/3 прогона, корреляция 0,949–0,951 (целиком) и 0,993–0,995
  (первые 50 мс), 0 underrun. Stop под нагрузкой: 5 циклов, 0 unattributed,
  баланс OK. Ledger: 257 записей / 0,14 МБ (bounded) против 20001 / 9,66 МБ
  (unbounded); harness-снимки отдельно 18,8–21,9 МБ.
- Отчёт: `REPORTS/STAGE_3_STEP_3_PLAYBACK_DEFECT_REMEDIATION.md`. Stage 3
  остаётся `IN PROGRESS` (scheduler, adaptive buffer и единый playback owner не
  начинались); Stage 1 `IN PROGRESS`, Stage 2 `REVIEW`.

## 2026-12-09 (Stage 3, шаг 1: инструментация воспроизведения — только диагностика)

- Добавлен `app/playback_metrics.py`: per-request played offsets, underrun и
  таймлайн для четырёх sink'ов (`cable_out`, `monitor_out` в `MicBridge`;
  `playback_out`, `incoming_out` в `LiveEngine`). played_ms берётся ТОЛЬКО из
  аудио-колбэка устройства, который реально забрал сэмплы; постановка в
  очередь его не увеличивает; при нескольких запросах в одном колбэке
  атрибуция идёт по диапазонам сэмплов.
- `MicBridge` и `LiveEngine` получили аддитивные счётчики и отмену с учётом
  уже проигранного; сводки уходят в существующую диагностику (`AUDIO_OUTPUT`)
  из GUI-потока. Очереди, размеры буферов, playback owner, IPC, TTS backend и
  аудиоалгоритмы не менялись.
- Тесты: новый `tests/test_playback_metrics.py` (33). Baseline `6cf31a6`:
  **973 OK, 1 skip**; после изменения `2922efa`: **1006 OK, 1 skip**;
  `compileall` exit 0 в обоих прогонах.
- Отчёт: `REPORTS/STAGE_3_STEP_1_INSTRUMENTATION.md`. Реальный underrun на
  устройстве, T7 и слышимый старт **не проверялись** (`UNVERIFIED`).
- Stage 1 остаётся `IN PROGRESS`, Stage 2 — `REVIEW`, Stage 3 полностью не
  реализован (сделана только инструментация шага 1).

## 2026-12-09 (Stage 2: архитектурное ревью clean-room спеки голосового движка — только документация)

- Добавлено ревью `REPORTS/STAGE_2_ARCHITECTURE_REVIEW.md`: 12 разделов,
  проверка M-01…M-28 (28 модулей; 2 PROBLEM — M-09, M-10), P-01…P-28,
  U-01…U-22 (22 неизвестных; 3 P0), IPC/data-flow, T0–T9, качество/кэши,
  RAM/VRAM, LC-01…LC-10; план готовности Stage 1 Integration (10 шагов) и
  подготовка Stage 4 (без расчёта).
- Вердикт ревью: **APPROVE WITH CONDITIONS** (3 P0: absorption contract,
  `played_ms` provenance, cancel-before-switch). Реализации нет.
- Обновлены `ROADMAP.md` (Stage 2 остаётся `REVIEW`; ссылка на ревью),
  `PROJECT_STATUS.md`, `RESEARCH_INDEX.md`.
- `TEST_RESULTS.md` не менялся: новых тестов/замеров нет. `DECISIONS.md` не
  менялся: нового решения владельца ревью не требует.
- Тесты в этом юните не запускались. Последний полный прогон: 973 OK, 1 skip
  на `554832f` (2026-12-08).

## 2026-12-07 (спринт задержки: диагностика полного пути и оптимизация TTS)

- **Полный путь измерен целиком**: отпускание PTT → обработка сегмента →
  IPC → ASR → MT → TTS первый чанк → опрос GUI → мост → первый сэмпл в
  CABLE Output. Раньше бенчмарки доходили только до границы IPC.
  Отчёт: `AUDIT/LATENCY_DIAGNOSIS_RC513_2026-12-07.md`.
- **Zonos MoE векторизован** (`_zonos_fast_moe`): слой 1,83 → 0,56 мс,
  выход побитово тот же; время синтеза клаузы −30…−33 % (парный замер).
  Переключатель `AURALOOM_ZONOS_MOE_FAST=0`.
- **Ведущая тишина первого чанка TTS обрезается** — до 0,5 с меньше до
  первого слышимого звука.
- **ASR без меток времени** (`without_timestamps=True`): 184 → 153 мс,
  текст тот же.
- **Адаптивный опрос GUI**: 15 мс во время операции вместо 100 мс.
- Полный путь под нагрузкой игры: 5071 → 3548 мс (медиана), 500 мс с
  Zonos недостижимы (нет потокового декода).
- Тесты: 933 OK, 1 skip; `compileall` OK.

## 2026-12-07 (продолжение спринта задержки: стратегии TTS до 150–250 мс)

- **MOSS-TTS-Realtime стриминг замерен по этапам**: первый кадр (warm)
  3395/3313 мс, 331–430 мс на кадр 80 мс (RTF 4,1–5,4) под игрой; полный
  стек (модель 4,4 ГБ + кодек 6,9 ГБ) рядом с RedM не помещается в 16 ГБ
  (OOM в логе 26.11, access violation сегодня). Не решение для 150–250 мс.
- **Qwen3-TTS 0.1.1 не стримит**: `stream=True` молча игнорируется,
  возвращается готовый tuple; не-потоковый первый звук 25,7/30,6 с под
  нагрузкой. BLOCKED до upstream-API.
- **Zonos: короткая первая клауза не помогает**: медиана первого чанка
  3278 мс уже на 2 словах (2/4/6/8 слов → 3278/3708/4482/5306 мс).
- **Перекрытие MT/TTS**: детерминированный выигрыш = хвост MT 538 мс на
  текущем дефолте (fp32 ~96, CUDA ~27 мс).
- **MT на CUDA**: 210 мс против 908 мс CPU fp16 и 301 мс CPU fp32 на той
  же фразе; текст идентичен, дефолты не менялись.
- Отчёт: `AUDIT/LATENCY_DIAGNOSIS_RC513_2026-12-07.md` §16. Проверки:
  `compileall` OK; полный набор тестов не перезапускался (изменены только
  документы).

## 2026-12-04 (RC5.3 hardening: allow-list, IPC-ping, обязательная политика)

- **Строгий allow-list диагностики.** `sanitize_event()` больше не
  «очищает» произвольные строки: неизвестные поля и вложенные структуры
  отбрасываются, `error`/`traceback` сохраняются только длиной, тексты
  фраз — только количеством символов. Окружение и конфигурация тоже
  проходят отдельный allow-list. Тесты собирают реальный ZIP и ищут
  маркеры в каждом файле.
- **Мониторинг основного IPC-цикла.** Движок отвечает `pong` на ping
  именно из главного цикла и сообщает `cmd_start`/`cmd_done`; GUI различает
  «процесс жив» (heartbeat), «цикл не отвечает» (`ipc_loop_hung`),
  «операция молчит» (`operation_stalled`) и долгую загрузку моделей
  (`model_load_stalled`). Процесс не убивается.
- **Политика хранения обязательна.** `build_kit.py` больше не принимает
  `--out`, `--no-rotate` и `--staging`: штатная сборка всегда идёт в
  `.Auraloom-staging`, проверяется и ротируется. `--ephemeral` разрешён
  только внутри системного temp.
- Тесты: 616 OK, 1 skip.

## 2026-12-04 (RC5.3: PTT, экспорт, приватность, мониторинг)

- **Ошибка фразы ≠ ошибка движка.** `Engine.process_outgoing()` ловит
  исключение операции и шлёт `operation_error`, а не `error`; IPC-цикл
  продолжает работать, GUI остаётся READY, повторный PTT не требует
  перезапуска. Раньше одна неудачная фраза переводила UI в ERROR/STOPPED,
  хотя процесс был жив.
- **op_id с нажатия PTT.** GUI создаёт операцию до открытия микрофона и
  передаёт её в `translate`; в неё входят открытие входа, первый кадр,
  завершение захвата, ASR/MT/TTS. Причины: `ptt_press`,
  `audio_input_open`, `first_audio_frame`, `audio_capture_ok`,
  `audio_input_open_failed`, `audio_capture_no_data`, `audio_capture_empty`,
  `mic_not_selected`, `outgoing_disabled`, `continuous_on`,
  `engine_not_ready`.
- **Захват аудио в отчёте:** sr, кадры, длительность, RMS, peak; PCM и речь
  не сохраняются.
- **Экспорт не роняет приложение.** Сборка ZIP идёт в рабочем потоке, а
  результат возвращается сигналом в GUI-поток (раньше фоновый поток писал
  QML-свойства напрямую). Ошибки пути/прав/архива показываются в статусе,
  приложение остаётся живым; запись атомарная (`.part` → `os.replace`).
- **Приватность:** ZIP больше не содержит сырых `live_engine.log` /
  `diagnostics.log` и `settings.json`; `diagnostics.log` в архиве — это
  отрендеренные уже очищенные события. Старый `reports.collect()` переведён
  на тот же безопасный сборщик. Тесты проверяют готовый ZIP на маркеры фраз,
  переводов, токенов, путей, имени пользователя и аудиоустройства.
- **Мониторинг:** heartbeat движка каждые 5 с, код завершения процесса,
  `process_exit`/`engine_hung`, снимок `process` в отчёте. «Жив» и
  «работоспособен» различаются; зависание не объявляется по длительности
  перевода без heartbeat.
- **Вердикт отчёта:** `verdict` (PASS/FAIL/INCOMPLETE/INDETERMINATE),
  `reason_code`, `process_state`, `process_exit_code`, `last_heartbeat`,
  `failed_stage`, `not_reached`, `confidence`, `evidence`;
  `report_schema_version = 2`.
- **AUDIO_OUTPUT:** успех только после реального старта OutputStream/роста
  `played_frames` в мосту, а не после приёма в очередь.
- **Входящий канал:** op_id создаётся на захвате loopback и передаётся
  через `peer_text` в асинхронный `incoming_speak`.
- **Служебная проверка поставки:** `Auraloom.exe --selftest-report=<путь>`
  собирает тот же диагностический ZIP без GUI и выходит — позволяет
  проверить экспорт в собранном EXE, где кнопку нельзя нажать
  автоматически. Обычный запуск не меняется.
- Тесты: 597 OK, 1 skip (новые `tests/test_rc53_regressions.py`).
- Реальный микрофон/VB-CABLE и нажатие кнопки мышью в собранном EXE — не
  проверялись на этой машине; путь экспорта в EXE проверен через
  `--selftest-report` (см. отчёт RC5.3).

## 2026-12-04 (RC5.2: единый диагностический отчёт)

- **Коррелированная трассивка.** У каждой фразы один `op_id` через IPC и все
  этапы: AUDIO_CAPTURE, ASR, MT_LOAD, MT_VALIDATION, MT_INFERENCE, TTS_LOAD,
  TTS_WARMUP, TTS_SYNTHESIS, AUDIO_OUTPUT, IPC; статусы RUNNING/SUCCESS/
  FAILED/SKIPPED/NOT_REACHED/UNKNOWN, длительности, попытки, коды причин.
- **Снимок MT при ошибке.** Ключ цепочки, наличие в кэше, тип, типы и
  наличие model/tokenizer, размеры словарей, `_chain_ok/_chain_problem`,
  попытки загрузки/очистки, traceback — без содержимого объектов.
- **Один ZIP.** `report.json`, `pipeline-events.jsonl`, `environment.json`,
  `diagnostics.log`, `redaction-summary.json`, `README.txt`; кнопка
  «Сформировать диагностический отчёт» в «Настройки → Диагностика».
- **Кольцевой буфер** на 5 минут (4000 событий / 8 МБ), потокобезопасный,
  с счётчиком отброшенных; запись в diagnostics.log вне аудиотракта.
- **Приватность:** тексты только длиной, пути/секреты вырезаются, имена
  устройств обезличены по умолчанию (галочка включает их).
- Тесты: `tests/test_diagnostics.py` (21) — 10 искусственных отказов,
  приватность, буфер, устойчивость; всего **582 OK, 1 skip**.

## 2026-12-03 (CR5.1: гонка переключения TTS и строгий прогрев)

- **Устаревшая загрузка TTS больше не объявляет READY.** В
  `_load_tts_backend()` поколение `_tts_seq` теперь проверяется не только
  после `backend.load()`, но и после `_warmup_tts()`, непосредственно перед
  `READY`/`tts_ready`; дополнительно сверяются выбранный движок и
  принадлежность установленного backend. Устаревший backend выгружается, а
  ссылки новой попытки (`tts_backend`, `tts`, `gpt_latent`, `spk_emb`) не
  затираются. Покрыто 8 сценариями в `tests/test_cr5_regressions.py`.
- **Контракт `warmup()` строгий.** Базовый `TtsBackend.warmup()` бросает
  `NotImplementedError` вместо `True`; `_warmup_tts()` принимает только
  настоящий `bool`, `None`/строка/исключение — провал с причиной в
  `warmup_error`. READY без подтверждённого синтеза невозможен.
- **Тест восстановления MT-кэша стал достоверным.** Loader читает реальный
  `eng._mt_cache`: без удаления записи тест падает. Проверяются два вызова
  loader, удаление старой цепочки, сохранение новой и очистка `mt`/`mt_tok`
  только для удаляемой модели.
- Версия `2026.12.03-rc5.1`; комплект пересобран, отчёт —
  `AUDIT/AURALOOM_CR5_RELEASE_HANDOFF_2026-12-03.md`.
- Тесты: **561 OK, 1 skip**; `compileall` exit 0; release gate — по отчёту.

## 2026-12-03 (политика хранения сборок и финальная очистка)

- **`tools/build_retention.py`** — единая политика `BUILD → STAGING →
  VERIFY → ROTATE → CURRENT`: одна текущая версия, одна предыдущая,
  временный staging; всё старше удаляется. Проверка идёт до любых
  перемещений, ошибка откатывает каталоги. `tools/build_kit.py --staging`
  ротирует комплект после проверки; `tools/build_installer.py` заменяет
  ONEDIR-бандл без второй копии.
- Тесты: `tests/test_build_retention.py` (8) — успешная ротация, сбой
  проверки, откат после ошибки перемещения, заморозка, неучтённые версии,
  замена бандла. Вместе с `test_build_kit_reuse.py`: **14 OK**.
- Удалено 8,37 ГБ лишних копий: коммерческий комплект RC4 (юридически не
  готов, воспроизводим), два бандла в `04-`, `Auraloom-d9420ed`, RC3-приложение
  в `02-АРХИВ`. Проект: 21,09 → **12,72 ГБ**. Движок не изменён
  (5 815 351 057 Б, 55 558 файлов), junction проверен.
- Документация: `BUILD_RETENTION.md`,
  `AUDIT/AURALOOM_BUILD_RETENTION_2026-12-03.md`, обновлены `AI_HANDOFF.md`,
  `ROADMAP.md`, `BETA_INSTALLER.md`.

## 2026-12-01 (RC3: комплект для тестера без повторной упаковки движка)

Комплект `Auraloom-RC3-d9420ed` собран из EXE `d9420ed`
(`221c5484…e727a`), движок взят из предыдущего комплекта.

- **`tools/build_kit.py --reuse-engine KIT`.** Повторная упаковка 5,8 ГБ
  заменена копированием уже проверенного `engine.zip`. Идентичность
  доказывается, а не предполагается: SHA-256 архива сверяется с
  `manifest.json` источника, каждый файл — с движком бандла по пути,
  размеру и CRC32 (56 031 файл), число файлов на диске и в архиве
  совпадает, подпись движка та же. Любое расхождение (подменённый файл,
  лишний/пропавший файл, посторонний путь в ZIP, чужой SHA) — остановка
  сборки. `app.zip` и `exe_sha256` всегда берутся из `--bundle`, поэтому
  старый EXE в комплект попасть не может.
- Тесты: `tests/test_build_kit_reuse.py` (6) — совпадение переиспользуется,
  подмена содержимого, лишний и пропавший файл, чужой SHA в манифесте,
  посторонний путь в архиве — все отклоняются. Полный suite: **503 OK**
  (skip 1).
- Документация: `BETA_INSTALLER.md` — как собирать комплект с
  `--reuse-engine` и что именно проверяется.

## 2026-12-01 (RC3: `incoming_on: false` и русский `incoming_speak`)

Расхождение из диагностического ZIP объяснено кодом: при выключенном
входящем переводе команды `incoming_speak` всё равно уходили в движок.

- **Повтор из истории не подчинялся тумблеру (первопричина).** Кнопка ▶
  в «Истории» вызывает `LiveEngine.replay()`, а тот отправлял текст через
  тот же канал, что входящий перевод (`incoming_speak` → наушники), **без
  проверки `incoming_on`**. Для исходящих строк в `replay` уходил `row.ru`
  — русский оригинал, поэтому в журнале появлялся русский текст при
  `incoming_on: false`. Теперь повтор сверяется с настройкой и при
  выключенном входящем не озвучивается (внятное сообщение в UI), а
  исходящая строка отдаёт перевод (`row.es`), не оригинал.
- **Флаг движка больше не отстаёт от настройки.** `LiveEngine` брал
  `incoming_on` копией при `attach()`; добавлен `_incoming_enabled()` —
  перед каждым звуком флаг сверяется с `AppState`, поэтому выключение
  входящего на лету не оставляет озвучку.
- **Настройка и движок не расходятся.** Если движок не принял переключение,
  `AppState.setIncoming` возвращает прежнее значение, не пишет его в
  `ui_settings.json` и показывает ошибку (раньше настройка сохранялась,
  а движок продолжал работать по-старому).
- **Диагностика.** Повтор пишется в журнал отдельной строкой
  «повтор из истории: …», отказ — «повтор из истории отклонён: входящий
  перевод выключен»: следующие отчёты отличают повтор от живого входящего.
- Тесты: `tests/test_incoming_flag_rc3.py` (13) — повтор при выключенном и
  включённом входящем, устаревший флаг, ON→OFF→ON без дублей захвата,
  перезапуск с `incoming_on: false`, отказ движка без расхождения настроек.
  Полный suite: **497 OK** (skip 1).

## 2026-12-01 (RC3: разбор диагностического ZIP тестера)

Диагностический архив `auraloom-report-20261130-180845.zip` получен и
разобран (`report.txt`, `logs/live_engine.log`, `logs/diagnostics.log`,
`logs/gui_crash.log`, `logs/tools_update.log`, `settings.json`).

- **`TypeError: 'bool' object is not callable` (подтверждено логом).**
  Возникало на каждом исходящем переводе (`перевод, шаг 0, строки 0–0`),
  перевод возвращал пустую строку за 0–9 мс. Стековые кадры в отчёте
  отсутствуют, а тот же код с теми же моделями (engine Python 3.12.9,
  transformers 4.57.3, torch 2.11.0+cu128, загруженные ASR+TTS)
  воспроизвести сбой в среде разработки не удалось. Добавлено:
  `_chain_ok()`/`_checked_chain()` — проверка пары (токенизатор, модель)
  до вызова, перезагрузка из кэша при повреждении; первый сбой даёт полную
  трассировку в `live_engine.log`; сбой одного сегмента не теряет соседние.
- **Русская озвучка во входящем канале (подтверждено логом).** В
  `incoming_speak` уходил русский текст собственной речи, попавшей в захват
  (loopback). Новая проверка `_peer_echo_reason()` отсекает: совпадение
  языка, кириллический текст при target=ru (неверно определённый язык) и
  текст, который ASR только что распознал из микрофона (`own_speech`).
- **PTT / `Invalid sample rate (-9997)`.** Трассировка в `gui_crash.log`
  относится к сборке EXE 16:03 (до перебора частот); текущий перебор
  проверен регрессионным тестом с fake PortAudio: 44,1 кГц → 48 кГц без
  исключения, при полном провале поток закрыт, PTT не зависает.
- Тесты: `tests/test_audio_pipeline_rc3.py` (12), всего **484 OK** (skip 1).

## 2026-12-01 (RC3: аудио, устройства, GUI Setup с обновлением)

- **Перевод RU→ES.** Маршрут `ASR → MT → TTS` больше не озвучивает
  исходный русский текст при неудачном переводе: при пустом результате TTS
  не запускается, ошибка отдаётся в UI (`text.error`), исходный текст
  сохраняется. Диагностический отчёт `auraloom-report-20261130-180845.zip`
  в рабочей среде отсутствовал — первопричина `TypeError: 'bool' object is
  not callable` по коду не подтверждена (см. «Остаточные проблемы»).
- **Входящий канал.** Фраза, распознанная на языке вывода, больше не уходит
  в `incoming_speak` (русский «входящий» при target=ru): такой перехват
  пропускается с причиной `same_lang`.
- **PTT / sample rate.** `_open_input` перебирает рабочие частоты устройства
  (44,1 кГц → лучшее из `audiodev` → родная → 48/32/22,05/16 кГц), а не
  падает с `Invalid sample rate (-9997)`; после провала — понятная ошибка,
  закрытый поток и повторный PTT. Захваченная частота передаётся в ASR.
- **Устройства.** Список без дублей host API, с очисткой имён (никаких
  `Object V4 Reference Object`); refresh сохраняет валидный выбор.
- **Setup.** Новый GUI-мастер (`tools/installer/`) в стиле Auraloom:
  Welcome → обнаружение → компоненты → путь → прогресс → готово;
  Update/Reinstall/Uninstall; транзакционная замена `app/` с backup и
  откатом; движок не переписывается при совпадении подписи; удаление по
  умолчанию сохраняет данные.
- **Формат пакета.** Один 6,5-ГБ PE32 SFX заменён на x64 Setup + `app.zip`
  + `engine.zip` + manifest/checksums (ZIP64, без PE-обёртки payload).
- Тесты: **459 OK (skip 1)**, включая 10 новых по Setup и устройствам.

## 2026-11-30 (RC3: быстрые клавиши, безопасная сборка установщика)

- **Хоткей PTT больше не путает выбор с фактом.** `_hotkeys_pref` хранится
  отдельным ключом `hotkeys_pref`, явное выключение сохраняется (раньше
  `toggleHotkeys` при выключении вообще не писал настройки), а неудачная
  регистрация больше не выглядит как «пользователь выключил»: предпочтение
  остаётся `true`, состояние — `error`. Миграция старых `ui_settings.json`
  без `hotkeys_pref` включает хоткеи автоматически (новая установка — тоже).
- **Настройки.** `hotkeyStatus` (`on`/`off`/`error`) и StatusPill:
  зелёный «БЫСТРЫЕ КЛАВИШИ АКТИВНЫ», серый «ВЫКЛЮЧЕНЫ», красный «НЕ УДАЛОСЬ
  ВКЛЮЧИТЬ»; кнопка включения стала акцентной, выключения — нейтральной.
  Смена сочетания при выключенных хоткеях их не включает.
- **Безопасная сборка.** `tools/build_installer.py` собирает ONEDIR в
  staging, подключает движок junction'ом, но в payload кладёт реальные файлы
  (`56 031`) через hardlink, собирает SFX в `*.tmp` и подменяет
  `Auraloom-Setup-Beta.exe` только после списка, SHA и установки/удаления.
- Сборка `052ffe0`: EXE `294d6fbf…`, установщик `dc4791ac…`; 449 тестов.

## 2026-11-29 (Model Manager без инференса, Development CI, диагностика задержки)

## 2026-11-30 (RC2: загрузка моделей, TTS, Voice Studio, сборка 2026.11.30-rc2)

- **Загрузка моделей (P0).** Причина: `_download_one` запускал дочерний
  процесс с `stdout/stderr=PIPE`, но читал оба только после выхода. Полосы
  tqdm заполняли буфер stderr (64 КБ), ребёнок блокировался на записи, а
  движок вечно ждал — «скачивание не начинается». Плюс `download_run` не
  входил в список событий `live_client`, поэтому UI не видел ни старта, ни
  конца. Теперь загрузчик печатает JSON-строки прогресса, движок читает оба
  потока параллельно, показывает CONNECTING → DOWNLOADING → INSTALLING →
  READY, отменяет весь дочерний процесс и не выдаёт отмену за ошибку.
  Сквозная проверка через настоящий процесс движка показала, что при
  запуске движка с pipe-овым stdin/stdout вывод ребёнка в pipe не доходил
  вовсе, поэтому обмен переведён на временные файлы с чтением по позиции.
  Проверено реальной загрузкой 4,5 МБ модели в изолированный кэш и
  10 тестами на настоящем дочернем процессе; гейт 4/4.
- **TTS (P1).** Выбор движка и работающий движок были одним полем: события
  `catalog/models/tts_state` перезаписывали выбор, «Выбрана» не обновлялась.
  Теперь выбор (`ttsEngine`) и активный движок (`ttsActiveEngine`) разные,
  выбор сохраняется в `ui_settings.json`, при остановленном движке
  состояние «выбрана», ошибка загрузки не оставляет READY.
- **Voice Studio (P1).** QML вызывал `currentPromptRu()`/`currentPromptText()`
  как методы — привязка не пересчитывалась после «Далее». Сделаны Qt-свойства
  с `notify=promptChanged`; проверены все 18 подсказок, границы и перевод.
  Добавлена кнопка «Прослушать эталон» (`previewPrompt`) с остановкой и
  сообщением об отсутствующем файле.
- **Записи голоса (P2).** Вместо фиксированных `take_NN.wav` — сессии
  `voice_samples/YYYY-MM-DD/session-HH-MM-SS/prompt_NN_take_MM.wav` и
  `manifest.json` (дата, время, номер подсказки, текст, длительность).
  Старые файлы не перемещаются и остаются в списке; копирование в профиль
  не затирает одноимённые дубли.
- **Сборка RC2.** ONEDIR `03-ТЕСТОВЫЙ-EXE/Auraloom`: EXE 197 546 531 Б,
  SHA-256 `57eee801f82bde2874f2ce45c9bc817015fa24e4449e171e48fa7a5084b45666`,
  версия `2026.11.30-rc2` прочитана из PYZ. SFX не пересобирался.
- Тесты: 399 OK (skip 1), `compileall` OK, `test_launch.py` QML OK,
  `ci_release_gate --bundle` PASS 4/4, в бандле 18 эталонных WAV, нет
  XTTS-весов, логов, пользовательских записей и секретов. Сборка
  (`app/auraloom.spec`) теперь не кладёт в бандл `tools/logs` и `*.log`:
  журнал движка один раз уже уехал туда с путями машины.
- Не проверено: визуальный осмотр на экране (запуск offscreen), живой
  микрофон, Discord/RedM/FiveM, реальная загрузка ZONOS3 (2,3 ГБ).

## 2026-11-29 (Beta Release Candidate 1 — сборка 2026.11.29-rc1)

- `APP_VERSION` поднят до `2026.11.29-rc1`: версия читается из PYZ
  собранного EXE и попадает в отчёт поддержки.
- `tools/build_installer.py` не кладёт в payload логи (`*.log`, папки
  `logs`): раньше `voices/prompts/logs` с путями машины разработчика
  попадали в установщик.
- Установщик RC1: 6 561 573 098 Б, SHA-256 `99f23803…`; exe
  `07508418…`; гейт 4/4, `--check` PASS, установка/удаление в temp PASS.
- Комплект тестеров: `01-ПРОЕКТ/dist/beta/Auraloom-Beta-RC/`
  (README, CHANGELOG, план тестирования, SHA256SUMS).

Ветка `work/auraloom-model-manager-ci-diagnostics-2026-11-29`.

- **Model Manager работает без запущенных AI-моделей.** Раньше любая
  команда (каталог, пакеты, загрузка, выбор) требовала живого движка, а
  движок не стартовал без установленной ASR-модели — замкнутый круг.
  Теперь GUI для этих команд поднимает процесс без `load`
  (`LiveTranslator.start(load=False)`), а `Engine.load()` сначала отвечает
  `models_missing` со списком недостающего, не загружая веса.
- **Выбор ≠ загрузка.** Выбранная ASR/TTS сохраняется в настройках и
  применяется при следующем `load`; состояния «на диске», «выбрана»,
  «работает» показаны раздельно. На главной — конкретные названия моделей.
- **Development CI** (`development-ci.yml`) на push/PR: core + UI/QML тесты
  и лицензионная политика без сборок. `release-gate.yml` — только ручной
  `workflow_dispatch`.
- **Тесты Model Manager** больше не зависят от моделей на машине: кэш HF
  подменяется временным каталогом (установлена/нет/повреждена/частичный и
  полный пакет/общая зависимость).
- **`ci_release_gate.py`** принудительно печатает в UTF-8: первый запуск
  GitHub Actions падал `UnicodeEncodeError` (cp1252) на кириллице.
- Замер задержки (ZONOS3-Mini, прогрев + 3 прогона): `to_text` 187–198 мс,
  первый звук 2207–2265 мс — синтез не потоковый (`generate` целиком).
  MT на 8 фразах и многофразовом тексте совпал с базой `685a5a94` 8/8.
- Документация: актуальные размер и SHA-256 `app/Auraloom.exe`
  (197 473 501 Б, `e7fb7d47…`).

## 2026-11-29 (релизная готовность: сводка, инструкция тестеру, финальные проверки)

Ветка `work/auraloom-reliability-2026-11-29`. Спецификация —
`specs/008-release-readiness`.

- Установщик пересобран с обновлённой инструкцией тестеру и проверен
  (`--check`, `--install-test`): 6 561 455 596 Б,
  SHA-256 `55d5c4e248db8ad735f33db827c2749b3f3286993e852a98bb975bbb207a01b5`.
- `README_BETA.txt`: как прогнать preflight вручную и что
  `preflight.json` уже лежит в отчёте поддержки.
- `MANUAL_RESULTS.md`: сводка 29.11 с разделением «проверено автоматически» и
  «ждёт человека»; ручные сценарии остаются BLOCKED.
- `RELIABILITY_2026-11-29.md`: итоговая таблица восьми этапов со статусами и
  коммитами.
- Финальный прогон: 342 теста OK (skip 1), `live_path_check` 5/5,
  `first_run_smoke` PASS, preflight WARN (только «не из бандла»),
  релизный гейт 4/4, `--check` PASS, QML OK, `compileall` exit 0.

## 2026-11-29 (preflight и отчёт с проверкой окружения)

Ветка `work/auraloom-reliability-2026-11-29`. Спецификация —
`specs/007-preflight-diagnostics`.

- `app/preflight.py` + CLI `tools/preflight.py`: движок, импорт torch,
  запись в workspace, место на диске, виртуальный кабель, устройства ввода,
  другие экземпляры приложения. Статусы `PASS/WARN/FAIL/SKIP`, `--json`,
  `--no-engine`, код возврата 1 при `FAIL`.
- `FAIL` только там, где работать нельзя; отсутствие кабеля или микрофона —
  `WARN` с объяснением, что именно перестанет работать.
- Движок распознаётся в двух раскладках: `engine/python` (бандл) и
  `engine/Scripts` (venv в исходниках) — иначе preflight врал на машине
  разработчика.
- Отчёт поддержки теперь содержит `preflight.json` (без импорта torch).

## 2026-11-29 (первый запуск на чистом профиле)

Ветка `work/auraloom-reliability-2026-11-29`. Спецификация —
`specs/006-clean-profile`.

- `tools/first_run_smoke.py` проверяет запуск с пустым `LOCALAPPDATA` из пути
  с пробелами и кириллицей: процесс жив, нет трейсбеков, `workspace` создан,
  повторный запуск тоже проходит.
- Первый запуск раскладывает 119 инструментов, повторный — 0.
- Находка: `Auraloom.exe` порождает дочерний процесс, поэтому
  `terminate()` оставлял сироту; проверка снимает дерево через
  `taskkill /PID … /T /F`.

## 2026-11-29 (установщик: одна команда и доказанная свежесть)

Ветка `work/auraloom-reliability-2026-11-29`. Спецификация —
`specs/005-reproducible-tester-installer`.

- `tools/build_installer.py` собирает установщик одной командой: exe, движок,
  `setup.exe`, payload без второй копии 5,5 ГБ, `checksums.json`, SFX.
  Ошибка на любом шаге оставляет прежний SFX нетронутым.
- Свежесть доказывается: `app/Auraloom.exe` извлекается из готового SFX и его
  SHA-256 сверяется с собранным. `--check` на старом артефакте падал:
  `7696c91b…` вместо `bb670a40…` (SFX от 24.11).
- `--install-test` ставит в temp, сверяет SHA установленного exe и проверяет,
  что `Uninstall.exe` удаляет программу и сохраняет `workspace`.
- **Найден и исправлен дефект установщика:** `setup_beta.py` падал с
  `UnicodeEncodeError` на консоли cp1251 при печати «→» (после копирования
  движка, код 1). Стрелки заменены на `->`, stdout/stderr переведены в
  `errors="replace"`; то же в `uninstall.py`.

## 2026-11-29 (аудиотракт: жизненный цикл захвата и потолок лимитера)

Ветка `work/auraloom-reliability-2026-11-29`. Спецификация —
`specs/004-audio-capture-reliability`.

**Что было неисправно**

- `set_capture_device()` падал с `AttributeError`, если захват ещё не создан.
- `_refresh_capture_devices()` делал `current(0)` — выбранное устройство
  сбрасывалось при каждом обновлении списка.
- `get_capture_devices(mode)` вызывал `capture_mode.set(mode)`: чтение списка
  меняло активный режим.
- `stop_capture()` не останавливал поток, если флаг уже снят.
- `_soft_limit` имел асимптоту ровно 1.0: float32 округлялся к 1.0, int16
  клиповал (1584 отсчёта на `outgoing_ru.wav ×4`).

**Что сделано**

- Список устройств строится чистой `_capture_entries(mode)`; чтение не меняет
  режим. Выбор сохраняется по имени и восстанавливается после перезапуска
  (`workspace/last_capture.json`); пропавшее устройство не подменяется молча.
- `set_capture_device` возвращает `(ok, message)` и не падает без захвата.
- `stop_capture` останавливает поток и при снятом флаге.
- Потолок лимитера `LIMIT_CEILING = 0.98`: при ×4 и ×8 ноль клипованных
  отсчётов int16, тихая часть сигнала не меняется.

**Проверка:** 29 тестов `test_incoming_capture`, 5 тестов
`test_audio_limiter`, `live_path_check.py` 5/5, полный набор 327 тестов
`OK (skipped=1)`. Живой Discord/игра — BLOCKED.

## 2026-11-29 (образец голоса: только пригодные записи, атомарный reference)

Ветка `work/auraloom-reliability-2026-11-29`. Спецификация —
`specs/003-voice-sample-recording`.

**Что было неисправно**

- `build_reference` добавлял в образец ЛЮБЫЕ файлы, включая записи короче
  секунды («чтобы хоть что-то было»). Так в reference могли попасть обрывки
  на 0.09–0.16 с, с которыми движок отказывается работать.
- Reference писался сразу поверх активного файла: неудачная сборка портила
  рабочий образец.
- `_build_reference_job` читал ключ `seconds`, а `build_reference` отдаёт
  `duration` — отчёт всегда показывал «reference готов (0.0 c)».

**Что сделано**

- Непригодные записи (короче 1 с, тишина, тихо) отклоняются с причиной;
  `rejected` в результате; если пригодных нет — `ok=False`.
- Сборка идёт во временный файл рядом с целевым, проверяется по кадрам,
  частоте и каналам, затем атомарно подменяет reference (`os.replace`).
- Минимальная длина собранного образца — 1 с; иначе отказ без подмены.
- Отчёт о сборке показывает фактическую длительность.

**Проверка** (`tests/test_voice_recording.py`, 17 тестов): запись 5 с через
детерминированный поток даёт ровно 5 с WAV; 0.093 и 0.157 с отклоняются;
reference из двух по 2 с — 4.35 с PCM_16 44.1 кГц моно; при негодных записях
старый файл не изменён и временных файлов не остаётся. Полный набор — 321
тест, `OK (skipped=1)`. Ручная запись живым микрофоном — BLOCKED.

## 2026-11-29 (тестовая база: пять устаревших тестов, группы, CI)

**Что было неисправно.** Набор из 278 тестов заканчивался 4 FAIL + 1 ERROR,
а CI запускал только `test_tts_backends` и `test_release_gate` — красный набор
не замечался.

**Причины по traceback, а не по старому отчёту**

- `test_protocol_report`: тайминги фразы ключуются полем `translation`
  (его несёт `_peer_loop`), тест клал `ru`.
- `test_phrase_context`: очередь входящей озвучки стала 4-кортежем с языком,
  а заглушки принимали три аргумента — воркер падал в потоке.
- `test_realtime_pipeline`: поток зовёт `_translate_peer(text, lang, target …)`
  и `route_available(src, dst)`; тесты мокали устаревшие обёртки.

**Что сделано**

- Заглушки приведены к актуальным сигнатурам; утверждения не ослаблены.
  В `test_backlog_merges_instead_of_dropping` очередь читается, пока воркер
  заблокирован, — иначе проверка была гонкой.
- `tools/run_tests.py`: группы `core` (без PySide6), `ui` (PySide6),
  `models` (torch + веса, запускается Python движка), `all`.
- CI запускает `core` и `ui` целиком; model-backed пропуск виден в выводе и
  не выдаётся за проверку модели.

**Результат**

| Группа | Тестов | Итог |
|---|---|---|
| core | 204 | OK (1 skip — model-backed без torch) |
| ui | 100 | OK |
| models (Python движка) | 1 (10 записей фикстуры внутри) | OK, 10,2 с |

Полный `discover`: 304 теста, `OK (skipped=1)`.

## 2026-11-29 (целостность перевода: батчи 6+5, честный partial, единый кэш)

Ветка `work/auraloom-reliability-2026-11-29`. Спецификация —
`specs/002-translation-integrity`. Закрывает остаток дефекта из 001: длинная
реплика больше не склеивает хвост после шести предложений.

**Что было неисправно**

- `split_sentences` склеивал хвост после 6 частей — для 11 предложений модель
  снова получала строку с несколькими предложениями.
- `join_translations` выбрасывал соседние одинаковые переводы: «Стой! Стой!»
  терялось.
- `partial` не имел индексов и причины, а старый флаг мог переехать на
  следующую реплику.
- Кэш перевода и кэш пометки были разными LRU — при вытеснении рассинхрон.
- Длина `batch_decode` не проверялась: `zip()` молча обрезал результат.

**Что сделано**

- `MAX_BATCH_SIZE = 6` ограничивает вызов модели, а не реплику: 11 предложений
  идут батчами 6+5, 20 — 6+6+6+2.
- `_generate_batch` проверяет `len(batch_decode) == len(input)`; сбой батча
  помечает только свои сегменты, соседние не сдвигаются.
- Нарезка: латинские сокращения (`Mr.`, `Dr.`), инициалы, десятичные числа и
  текст внутри парных кавычек не режутся.
- `partial` теперь описывает потерю: `translated/total`, `failed_indices`,
  `reason`; UI показывает «переведено N из M».
- Кэш — одна запись `(текст, метаданные)`; частичный перевод кэшируется как
  частичный.
- Загрузка модели: третья попытка без `low_cpu_mem_usage` для окружений, где
  transformers 4.57 + torch 2.11 оставляют веса на meta-устройстве.

**Замер** (прогретая модель, кэш очищен, 10 прогонов)

| Направление | Реплика | Медиана | p95 |
|---|---|---|---|
| RU→ES | 3 фразы | 87,4 мс | 89,1 мс |
| RU→EN | 3 фразы | 94,4 мс | 97,4 мс |
| RU→ES | 11 фраз | 348,8 мс | 353,6 мс |
| RU→EN | 11 фраз | 344,8 мс | 351,9 мс |

Бюджет SC-003 (238 мс) — для обычной реплики соблюдён. Базовый WAV в окружении
движка: ASR 661 мс, MT 125 мс, 3/3 сегмента, `partial=False`. Model-backed
набор: 10/10 записей ≥ 90 % на реальных opus-mt (тест больше не пропускается).
Полный набор: 304 теста, прежние 4 FAIL + 1 ERROR (этап 2), новых падений нет.

## 2026-11-28 (полнота перевода: нарезка реплики на предложения)

Ветка `docs/audit-2026-11-16`. Спецификация — `specs/001-translation-completeness`.

**Проблема.** Три предложения на входе — одно на выходе: `translate_text`
отдавал модели всю реплику одной строкой, и после первой точки модель выдавала
EOS. Увеличение `max_new_tokens` не помогало.

**Что сделано**

- `split_sentences(text)`: границы `. ! ? …`, сокращения («т.е.», «др.») не
  режутся, частей не больше шести. Короткие предложения НЕ клеятся к соседям:
  замер показал, что склейка возвращает потерю (5 записей из 10).
- `_run_chain` принимает список фрагментов и переводит их одним батчем
  (`padding=True`), порядок сохраняется.
- `translate_text`: глоссарий защищает термины до нарезки, восстанавливает после
  склейки; кэш ключуется исходной репликой, а не фрагментами.
- `join_translations`: склейка без соседних повторов (одна и та же фраза после
  паузы не звучит дважды).
- Неполный перевод помечается: поле `partial` в событии `text`, в интерфейсе —
  строка «перевод частичный — часть фразы не переведена» (`LivePage.qml`).
- Контрольный набор `tools/fixtures/mt_cases.json` (10 записей, 29 предложений —
  пересчитано 29.11: фактическая сумма 28, см. запись выше)
  и тест `tests/test_translation_completeness.py`.

**Замер** (фикстура `outgoing_ru.wav`, 3.71 с, движок из `03-ТЕСТОВЫЙ-EXE`)

| | До | После |
|---|---|---|
| Предложений на выходе | 1 из 3 | 3 из 3 |
| MT | 88 мс | 119 мс |
| ASR | 941 мс | 640 мс |
| Повторный прогон | MT 0 мс (кэш) | MT 0 мс (кэш) |

Бюджет SC-003 — не больше +150 мс к MT, то есть 238 мс; 119 мс укладывается.
Тесты: `test_translation_completeness` + `test_mt_quality` +
`test_mt_cache_glossary` — 24/24 OK, набор 10/10 записей с полнотой ≥ 90%.

**Сборка под тестеров**

- `Auraloom.exe` пересобран (`app/auraloom_steam.spec`): 197 460 112 Б,
  `_internal/tools/live_translate.py` содержит новую нарезку.
- `steam_package.py`: движок 56 031 файл / 5.46 ГБ, `torch 2.11.0+cu128 True`.
- `ci_release_gate.py`: PASS 4/4 (59 461 файл, XTTS-весов нет).
- Проверка тем же кодом из бандла: READY 26.5 с, ASR 966 мс, MT 151 мс,
  3 предложения из 3, `partial=False`.
- SFX-установщик в `04-СБОРКИ-ДЛЯ-ТЕСТЕРОВ` не пересобирался — это отдельный
  ручной шаг (рецепт в `BETA_INSTALLER.md`).

## 2026-11-28 (сквозной прогон бандла, установки и движка)

Ветка `docs/audit-2026-11-16`, коммит `ee416be` (раскладка на четыре папки).
Прогон на машине разработчика, HF-кэш тёплый (4.7 ГБ).

**Что прогнано**

| Проверка | Результат |
|---|---|
| `python -m unittest discover -s tests` | 263 теста: 4 падения, 2 ошибки (разбор ниже) |
| `app/qtapp/test_launch.py` (offscreen) | окно и QML загружаются |
| `tools/live_path_check.py` | 5/5 PASS |
| Движок из `03-ТЕСТОВЫЙ-EXE`: `load` | READY за 19.1 с (ASR 5.6 с) |
| Там же: `translate` на `tools/fixtures/outgoing_ru.wav` | ASR 964 мс, MT 66 мс |
| TTS Zonos3-mini с `voices/prompts/prompt_03.wav` | ES 5 чанков / 105 КБ, EN 5 чанков / 108 КБ, первый чанк ~2 с, VRAM 2.59 ГБ |
| `beta_installer/setup_beta.py` на текущем бандле | 234 с, 81 348 файлов, 10.91 ГБ, torch из установки работает |
| Установленная копия → READY | 37.2 с |

**Найдено и не исправлено**

- Перевод теряет предложения: ASR «Как круто! Все отлично! У меня тут все
  хорошо!» → MT «¡Estoy bien!». Надо смотреть `Engine.translate_text`.
- `reference.wav` в корне проекта — 0.16 с; движок отказывает («образец
  слишком короткий, нужно не меньше 1 с»). Со встроенными промптами
  (2.2–4.0 с) синтез работает, значит проблема в записи, а не в TTS.
- Шесть тестов разъехались с кодом: `test_phrase_context` (2) и
  `test_realtime_pipeline` (2) зовут фейк `_synthesize_incoming(text, seq, prof)`
  без `lang` и распаковывают очередь как 3-кортеж; `test_protocol_report`
  кладёт `{"ru": …}`, а код сравнивает по `"translation"`; `test_mt_quality`
  требует torch в системном Python.
- `04-СБОРКИ-ДЛЯ-ТЕСТЕРОВ/Auraloom-Setup-Beta.exe` (6 ГБ, 56 099 файлов)
  содержит `app\Auraloom.exe` от 24.11 (199 371 974 Б) против текущего
  197 341 897 Б. Скрипта сборки SFX в репозитории нет — собирается руками.

**Не проверено**

- Живой микрофон → VB-Cable → Discord → RedM (нет ни игры, ни второго
  участника); SFX-установщик не запускался (нет гарантии, что `--target`
  дойдёт до `setup.exe`, иначе ставится в `%LOCALAPPDATA%\Auraloom`).
- Загрузка моделей на машине без HF-кэша и интерфейс «глазами» (только
  headless-запуск).

## 2026-11-28 (релизная готовность: лицензии, MODEL_MISSING, мастер первого запуска)

Ветка `docs/audit-2026-11-16`. Пользовательские профили, `workspace` и
собранные артефакты этой работой не менялись.

**Политика релиза и лицензии**

- Единый модуль `tools/release_policy.py`: Apache-2.0 движки по умолчанию
  (`zonos3-mini`), XTTS — только после явного принятия CPML
  (`workspace/cpml_acceptance.json`); Steam-профиль — `AURALOOM_RELEASE=steam`
  или `app/steam_release.flag`.
- Гейт применяется в `tools/tts_backends.create()`, в каталоге моделей и в UI
  («Модели»): без принятия CPML XTTS нельзя ни выбрать, ни скачать, ни загрузить.
- CI-гейт `tools/ci_release_gate.py` (apache-default, xtts-gate, steam-marker,
  no-xtts-weights; `--policy-only`, `--json`) + `.github/workflows/release-gate.yml`.
- Проверено: `tests/test_release_gate.py` и `tests/test_tts_backends.py` — OK;
  на реальном бандле PASS 4/4 (3425 файлов), на сломанных сборках exit 1.

**Отсутствие TTS-модели — состояние, а не падение**

- `MODEL_MISSING` в `_start_tts()`: распознавание и перевод работают, озвучка
  честно помечена; UI подсвечивает предупреждением (`Theme.warning`).
- Проверено на кэше без TTS-весов: `ready`, `load_ms 7922`, MT вернул перевод.

**Мастер первого запуска**

- `app/qtapp/qml/pages/SetupWizard.qml` — 5 шагов: микрофон, кабель/наушники,
  GPU/VRAM, выбор и загрузка Apache-модели, проверка READY. Показывается один
  раз (`setup_done` в `ui_settings.json`); `AURALOOM_SKIP_SETUP=1` отключает.
- Мастер ремонтный: «Настройки → Кабель и движок → Пройти мастер настройки
  заново» (`AppState.reopenSetup`), настройки при этом не сбрасываются.
- Шаг 1 — живой уровнемер с вердиктом. Один `InputStream`, пик читает
  `QTimer` главного потока: опрос из фонового потока давал дедлок PortAudio и
  морозил UI (воспроизведено и исправлено). `AURALOOM_NO_MIC_METER=1` — выкл.
- Шаг 2 — тестовый сигнал 440 Гц в кабель и в наушники.
- Шаг 3 — VRAM и свободное место на диске (порог 15 ГБ).
- Шаг 4 — прогресс в процентах, «Отменить», «Повторить», текст ошибки;
  автоподбор модели по VRAM (< 6 ГБ → Qwen3-TTS 0.6B), ручной выбор важнее.
- Шаг 5 — READY либо явная причина, включая «движок не установлен».
- Движок стартует без `reference.wav`: TTS до записи голоса выключен, ASR/MT живы.

**Загрузка моделей**

- `cancelSetupDownload`, `downloadPercent` / `downloadText` / `downloadError`;
  отмена и повтор не оставляют «залипшего» состояния мастера.
- Движок сообщает начало и конец загрузки (`download_run`): процент считается
  по всем моделям прогона и больше не падает в ноль при переходе к следующей.
- Кнопка мастера опирается на `downloadBusy`, а не на факт нажатия: после
  ошибки, отмены или успеха «Повторить» / «Скачать модели» снова доступна
  без ручных действий. Проверено сценарием «ошибка → повтор → отмена»,
  где переходы инициирует движок.
- Уровнемер не открывает микрофон, пока работает движок или мост
  микрофон→кабель (второй поток мешает захвату), и шаг 1 говорит об этом
  прямо вместо ложного «Тишина». Тестовый сигнал играет отдельным
  одноразовым потоком и с движком не делит состояние.

**Логи**

- `AURALOOM_LOG_DIR` из GUI → `workspace/logs`; в движке приоритет: env →
  папка reference → папка движка. Пустой reference больше не уводит
  `live_engine.log` в `cwd` процесса.

**Проверки**

- `py_compile` затронутых модулей — 0; `qmllint` мастера и настроек — 0.
- `test_launch.py` на чистом профиле: окно и QML без ошибок, мастер активен.
- Все 5 шагов отрендерены offscreen и просмотрены; исправлен выезд кнопки
  «Пропустить» за карточку и разъезд сегментов прогресса.
- Инъекция поломок: битый `ui_settings.json`, ошибка и отмена загрузки,
  трёхкратный повторный вход в мастер, отсутствие движка — без падений.
- Полный `unittest discover` по-прежнему не зелёный: часть тестов требует
  `torch` в системном Python (не регрессия этой работы).

**Движок доезжает до пользователя (Steam)**

- `tools/steam_package.py`: кладёт движок рядом с `Auraloom.exe` (`engine/`),
  проверяет `import torch` и CUDA, есть `--link` для быстрой сборки на том же
  томе и `--verify` для приемки. Коды выхода: 2 — нет источника, 3 — нет
  бандла, 5 — проверка не прошла.
- venv разработчика переносится в портативный вид: интерпретатор в
  `engine/python`, пакеты в `engine/Lib/site-packages`. Голый venv на чужой
  машине не запускается (в `pyvenv.cfg` абсолютный путь к Python312) — это
  была скрытая половина блокера.
- `ci_release_gate.py` больше не ругается на демо-ноутбуки пакета Coqui TTS:
  весами считаются только `models--*xtts*` и файлы весов, а не любой путь
  со словом xtts.
- Первый запуск без `reference.wav` теперь MODEL_MISSING с понятным текстом
  («озвучка включится после записи голоса»), а не ERROR с трейсбеком.

**Проверено на бандле**

- `steam_package.py --verify`: 56 031 файлов, 5.46 ГБ, `torch 2.11.0+cu128`,
  `cuda True`.
- Чистый профиль (`LOCALAPPDATA` во временной папке, `app_dir` = бандл):
  `engineInstalled` = «да», состояние READY за 15.7 с, ASR
  `faster-whisper-large-v3-turbo`, TTS MODEL_MISSING без голоса.
- `ci_release_gate.py --bundle ../03-ТЕСТОВЫЙ-EXE/Auraloom`: PASS 4/4
  (проверено 59 459 файлов).

**Не проверено**

- Живой голос в микрофон на слух и реальная загрузка 4.7 ГБ кнопкой мастера
  до READY (в прогоне READY использовался уже заполненный HF-кэш).
- Steam-клиент и депот-аплоад: проверена только раскладка папки и запуск
  движка из неё, без загрузки в Steamworks.

## 2026-11-24 (TTS: удаление Piper, Qwen3-TTS 0.6B/1.7B, единый слой)

Контролируемое расширение: ASR, OPUS-MT, MicBridge, IPC и аудиомаршрутизация
не переписывались, XTTS-v2 остаётся движком по умолчанию.

- **Piper удалён полностью.** Из рабочего кода убраны импорты, резервные
  маршруты, `PIPER_VOICES`, сидинг ONNX-голосов, `piper_all`, синтез
  подсказок, `piper_voice`. Удалены CLI-инструменты, завязанные на Piper
  (`build_prompt_audio.py`, `debug_prompt_audio.py`, `fix_shorts.py`,
  `optimize_tempo.py`) и ONNX-файлы голосов. Спеки больше не тянут
  `piper`/`piper_phonemize`. Причина: Piper не участвовал в живом переводе,
  давал второй (не клонированный) голос и требовал отдельных весов и
  espeak-данных. Исторические записи Git и старые отчёты не изменялись.
- **Новый слой `tools/tts_backends.py`.** Единый контракт `TtsBackend`:
  load/unload, stream/synth, reference, warmup, `supports(lang)`, метрики
  загрузки/синтеза/VRAM. XTTS-v2 и Qwen3-TTS работают через него;
  `live_translate.Engine` больше не вызывает `inference_stream` напрямую.
- **Qwen3-TTS 0.6B и 1.7B.** Каталог моделей, `set_tts`, события
  `tts_state`/`tts_ready`/`tts_error`, выгрузка предыдущей модели при
  переключении, отказ от синтеза в состоянии LOADING/WARMING.
  Лицензии: Apache-2.0 (код и веса) по официальным карточкам HF.
- **Reference-адаптер.** Qwen получает отдельный `tts_ref/*_reference.wav`
  (24 кГц, моно, ≤20 с, нормализация); оригинал не перезаписывается.
  При наличии `reference.txt` используется точный режим клонирования,
  иначе `x_vector_only_mode`.
- **UI.** Селектор TTS на экране «Перевод» рядом с языками; выбор
  сохраняется в `ui_settings.json`; модели по-прежнему не грузятся
  автоматически при старте.
- **Проверено:** 249 unit-тестов OK; `compileall` OK; реальный IPC-прогон:
  XTTS → Qwen 0.6B (READY 9.4 с, синтез 2.35 с аудио за 4.32 с) → XTTS
  (READY 9.7 с, синтез 0.69 с). Отдельно: Qwen 1.7B — загрузка 7.2 с,
  синтез 2.0 с аудио за 6.08 с, VRAM 4.4 ГБ.
- **Ограничение:** Qwen в текущей конфигурации (без flash-attn, без
  потокового API в qwen-tts 0.1.1) не укладывается в реальное время,
  первый звук 4–6 с. Для живого перевода рекомендуется XTTS-v2.
  Подробности и таблица — `Documentation/TTS_ENGINES.md`.
- **Сборка:** `dist/Auraloom.exe` пересобран; бета-установщик —
  `dist/Auraloom-Setup-Beta.exe` (состав и SHA-256 — в TTS_ENGINES/QA).

## 2026-11-24 (ребрендинг: Auraloom — единственное имя продукта)

Полное переименование продукта. Заменялся бренд **продукта**; внешние имена
(RedM, FiveM, RP-сообщество RedZ) и идентификаторы, от которых зависит чужая
установка, не тронуты.

- **Имя и данные.** `app/branding.py` — единый источник: `BRAND_NAME`,
  `DATA_DIR="Auraloom"`, `APP_VERSION="2026.11.24"`. Старая папка данных
  `%LOCALAPPDATA%\RedZVoiceStudio` переименовывается в `Auraloom` при первом
  запуске (`studio_paths._migrate_data_dir`, `os.replace`); при занятых файлах
  приложение продолжает работать в старой папке, ничего не удаляя.
- **QML-модуль.** `app/qtapp/qml/RedZ` → `app/qtapp/qml/Auraloom`,
  `module RedZ` → `module Auraloom`, 43 файла `import RedZ 1.0` →
  `import Auraloom 1.0`.
- **Сборка.** `app/redz_voice_studio*.spec` → `app/auraloom.spec`,
  `auraloom_qa.spec`, `auraloom_legacy.spec`, `auraloom_ui_preview_qa.spec`;
  имя EXE `Auraloom`, артефакт `dist/Auraloom.exe`. Прототип
  `prototypes/Auraloom_UI_Prototype.zip`.
- **Код и интерфейс.** `APP_NAME` в `cable.py`, класс окна оверлея
  `AuraloomOverlayWin`, ttk-стили `Auraloom.*`, заголовки окон, сплэш,
  тексты Legacy Tk, подсказки установщика.
- **Переменные окружения.** `REDZ_*` → `AURALOOM_*`
  (`AURALOOM_ASR_MODEL`, `AURALOOM_MT_DEVICE`, `AURALOOM_STREAM_CHUNK`,
  `AURALOOM_OVERLAY_*` и остальные). Старый префикс больше не читается.
- **Документация.** README, `Documentation/*`, `AUDIT.md`, `TESTING.md`,
  `prototypes/README.md`, `tools/README.md` переведены на Auraloom; личные
  абсолютные пути заменены на `<папка проекта>`. Исторические результаты
  тестов не переписаны — добавлены только пояснения о переименовании.
- **Новый документ.** `Documentation/AI_HANDOFF.md` — точка входа для
  внешнего AI: состояние, архитектура, реализовано/проверено/нет, модели,
  задержки, маршруты аудио, долг, планы, готовность к релизу, миграция бренда.
- **Проверено:** `python -m unittest discover -s tests -q` — 236 тестов OK;
  `python -m compileall app tools tests` — exit 0;
  `python -m PyInstaller --clean --noconfirm app/auraloom.spec` — сборка
  `dist/Auraloom.exe`; повторный скан репозитория на старый бренд.
- **Оставлено намеренно:** `LEGACY_DATA_DIRS=("RedZVoiceStudio",)` (миграция
  данных), имя папки-ресурса `redz_mx_soundboard` (имя в `server.cfg` у тех,
  кто уже установил ресурс), путь хранилища Obsidian и упоминания RP-сообщества
  RedZ. Причины — в `AI_HANDOFF.md`, раздел P.

## 2026-11-22 (десятый отчёт: автоматика Discord удалена, вместо неё — инструкция)

Решение владельца: автоматическое переключение Discord (RPC, PKCE, keepalive
каждые 5 секунд, переключение микрофона, отключение шумодава) ни разу не
сработало на живом клиенте и не было причиной тишины — звук починился
переключением «изоляции голоса» на «Студию» в самом Discord.

- **Удалено:** `app/discord_voice.py`, `tests/test_discord_voice.py`, свойства
  и слоты `discordVoice*`, `saveDiscordCredentials`, `shutdownDiscord`,
  `bindLiveEngine`, таймер опроса 5 с, блок «Discord» в «Настройках».
- **Добавлено:** карточка «Discord» на Главной со ссылкой «что переключить →».
  Она открывает отдельное окно `pages/DiscordHelpWindow.qml`: микрофон
  «CABLE Output», «Изоляция голоса» → «Студия», шумодав/эхо/автогромкость
  выключить, проверка микрофона. Discord приложение не настраивает.
- **Настройки:** ключи `discord_voice_auto*` больше не пишутся в
  `ui_settings.json`; старые значения в файле безвредны и игнорируются.
- **Проверено:** тесты `unittest discover` (см. ниже), загрузка
  `SettingsPage.qml`, `HomePage.qml` и открытие/закрытие окна инструкции
  (`out/check_discord_help.py`, offscreen).

## 2026-11-22 (девятый отчёт: вход в Discord без Client Secret, PKCE)

Жалоба владельца: настройки в Discord не применяются, а для подключения
требуются Application ID и Client Secret — «сделай, чтобы приложение получало
их само».

- **Почему не применялись.** Application ID не был задан вообще: в журнале
  `%LOCALAPPDATA%\Auraloom\workspace\discord_voice.log` на каждый запуск
  записано `ошибка: не настроено: нет Application ID`, то есть ни одного
  RPC-подключения не было. Проверено, что сам канал жив: `discord-ipc-0`
  существует (331 именованный канал, Discord — 6 процессов), handshake
  с выдуманным id возвращает `{"code":4000,"message":"Invalid Client ID"}`.
  Значит нужен только настоящий Application ID.
- **Client Secret больше не нужен.** Discord поддерживает PKCE (RFC 7636)
  и в RPC-`AUTHORIZE` (`code_challenge` + `code_challenge_method: S256`),
  и при обмене кода на токен (`code_verifier` вместо `client_secret`).
  Авторизация переписана на PKCE: `pkce_pair()`, `code_challenge()`,
  `authorize_any_scope()`, `exchange_code(code, verifier)`,
  `refresh_access()`. Секрет остался запасным путём для старых приложений и
  в интерфейсе помечен «необязательно».
  *Подтверждение:* тест на эталонный вектор RFC 7636 (приложение B):
  verifier `dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk` →
  challenge `E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM`.
- **Права.** `AUTHORIZE` просит сначала `rpc`; если Discord отвечает
  `invalid_scope` — пару `rpc.voice.read`/`rpc.voice.write`. Оба ответа
  пишутся в журнал, поэтому видно, что именно выдал Discord.
- **Токен.** `access_token` и `refresh_token` сохраняются в
  `discord_rpc.json`; при следующем запуске сначала `AUTHENTICATE`, затем
  продление токена, и только потом окно согласия. Один клик «Authorize»
  на установку.
- **Заготовка на будущее.** В `discord_voice.py` появилась константа
  `DEFAULT_CLIENT_ID`: если вписать в неё ID приложения, созданного
  владельцем, новые установки вообще не спрашивают ID.
- **Интерфейс.** В свёрнутом описании Discord: шаги переписаны под PKCE,
  поле секрета — «необязательно», добавлена кнопка «Открыть Discord
  Developers». Вид проверен снимком `out/settings_discord_open.png`.
- **Тесты:** 7 новых (вектор RFC 7636, параметры `AUTHORIZE`, откат прав,
  обмен кода по PKCE без секрета, встроенный ID), всего **275 OK**.
- **Чего не проверено.** Живая авторизация: нужен Application ID из
  аккаунта владельца (в браузере Discord Developer Portal не залогинен,
  создать приложение за него нельзя). До ввода ID статус остаётся
  «не подключён» — это ожидаемо.

## 2026-11-22 (восьмой отчёт: Discord при уже запущенном клиенте, VRAM, компактный блок)

Жалобы владельца: автопереключение не срабатывает, если Discord уже
запущен; статус в настройках не менялся — «не подключён»; модель занимает
6 ГБ видеопамяти; кнопки крупные, описание не сворачивается.

- **Почему статус был «не подключён».** Файла
  `%LOCALAPPDATA%\Auraloom\workspace\discord_rpc.json` на машине не было
  вовсе — RPC-подключение отклонялось ещё до обращения к Discord.
  Теперь Application ID и Client Secret вводятся в самом блоке (секрет
  скрыт), файл создаёт приложение. Дополнительно ключи читаются из
  `%APPDATA%\Auraloom\workspace`, `~/.auraloom`, из полей
  `application_id`/`secret` и из переменных `AURALOOM_DISCORD_CLIENT_ID`
  и `AURALOOM_DISCORD_CLIENT_SECRET`; BOM в файле больше не мешает.
- **Автопереключение при уже запущенном Discord.** Раньше попытка была
  одна — при старте приложения, а Discord возвращает свои настройки,
  когда контроллер отключается. Добавлен `keepalive()` раз в 5 секунд:
  проверяет канал `discord-ipc-*`, переподключается (в том числе если
  Discord запустили позже или перезапустили), заново ставит микрофон
  «CABLE Output» и выключает обработку, если Discord её вернул. Статус
  теперь отражает фактические настройки Discord, а не намерение.
- **6 ГБ VRAM измерены** (`out/probe_vram_models.py`, RTX 5080):
  система до старта ~2,5 ГБ, XTTS ~2,3 ГБ, распознавание int8 1,2 ГБ
  (float16 — 2,2 ГБ). Режим Quality переведён на `int8_float16`:
  минус 1,0 ГБ при том же тексте (`research/bench_int8_quality.py`).
  Занятая память XTTS пишется в `live_engine.log`.
- **Интерфейс.** Блок Discord: компактные кнопки 2×2 по 30 px, короткий
  статус-пилюля, расшифровка отдельной строкой, сворачиваемое описание
  «Что это и как подключить» с полями ключей и путём файла. Вид проверен
  снимками `out/settings_discord.png` и `out/settings_discord_open.png`.
- **Тесты:** 10 новых в `tests/test_discord_voice.py` (поиск ключей,
  повторное применение после сброса Discord, удержание соединения),
  всего 268 OK.

## 2026-11-22 (седьмой отчёт: ревизия Legacy и управление помехами Discord)

- **Ревизия Legacy.** Движок (`tools/live_translate.py`) и аудиомост
  (`app/mic_bridge.py`) у старого и нового интерфейса одни и те же:
  файлы движка в репозитории и в workspace идентичны (`diff` = 0,
  2950 строк). Различия только в значениях: Legacy подавал перевод в
  кабель с `phrase_gain=1.0` и отдельным `out_gain`, сейчас —
  `voice_volume/100` (у владельца 75 → 0,75), и по-другому выбиралось
  устройство наушников. Подробная таблица —
  `Documentation/AUDIT_LEGACY_2026-11-22.md`.
- **Замер уровня вывода** (`out/probe_out_level.py`, тот же путь синтеза,
  что в Quality): XTTS пик −0,2 дБ / RMS −17,1 дБ; в кабель при ползунке
  75 — пик −2,7 дБ / RMS −19,6 дБ; живой голос владельца по логу
  −21,8 дБ. Перевод **громче** голоса на 2,2 дБ, то есть «тихо в кабеле»
  причиной быть не может; «качество не на высоте» объясняется пиками
  у 0 dBFS и клипом в int16 в `_emit_chunk`.
- **Проверено на живом Discord** (`out/probe_discord_rpc.py`): канал
  `\.\pipe\discord-ipc-0` существует, handshake с вымышленным
  `client_id` получает `{"code": 4000, "message": "Invalid Client ID"}` —
  управлять настройками голоса можно только со своим Application ID.
- **Новый модуль** `app/discord_voice.py`: снимок настроек голоса Discord
  и возврат «как было» через локальный RPC (`noise_suppression`,
  `echo_cancellation`, `automatic_gain_control`, режим ввода, порог).
  Снимок пишется в `workspace\discord_voice_backup.json`,
  `restore_pending()` возвращает настройки после аварийного завершения.
- **Два режима в интерфейсе** («Настройки» → «Помехи в Discord»):
  автоматически на кнопке «говорить» (по умолчанию) и вручную двумя
  кнопками «Убрать помехи» / «Вернуть как было»; рядом — статус с
  расшифровкой (шумодав/эхо/автогромкость/режим). RPC-вызовы идут в
  фоновом потоке; при обрыве прошлого сеанса настройки возвращаются
  из снимка при следующем запуске.
- **Микрофон Discord ставится на кабель сам.** Кнопка «Переключить Discord
  на кабель» (и переключатель «При запуске ставить микрофоном кабель»,
  по умолчанию включён) выбирает в Discord «CABLE Output», запомнив прежний
  микрофон; «Вернуть микрофон» возвращает его. В блоке видно, какой
  микрофон стоит сейчас.
- **При закрытии приложения** (`aboutToQuit`) возвращаются и микрофон, и
  настройки помех; если приложение упало — снимки лежат на диске и
  возвращаются при следующем запуске.
- **Тесты:** 22 в `tests/test_discord_voice.py`; всего 258 OK.
  `out/check_settings_page.py` и `app/qtapp/test_launch.py` подтверждают,
  что QML загружается.

## 2026-11-21 (шестой отчёт: «собеседник слышит пару фраз и тишина»)

Жалоба владельца: «Собеседник слышит пару фраз в дискорде и всё, и
прерывается, даже на длинном монологе».

- **Нарезка монолога была слишком крупной.** Исходящая речь режется на
  сегменты по паузам, а если паузы нет — принудительно по `MAX_SEG`,
  и только потом уходит в ASR → перевод → синтез. При `MAX_SEG = 25 с`
  непрерывный монолог давал **3 фразы за минуту, причём первая звучала
  только на 25-й секунде**, а между кусками в кабель ничего не шло.
  Собеседник слышал ровно «пару фраз».
- **Замер** (`out/probe_monologue_segments.py`, синтетический 60-секундный
  монолог через настоящий `_cont_callback`/`_flush_segment`):

  | MAX_SEG | фраз за 60 с | первая фраза | длительности | провал между фразами |
  |---|---|---|---|---|
  | 25 с (было) | 3 | на 25-й секунде | 25,0 / 25,0 / 9,9 с | ~5 с + синтез |
  | **10 с (стало)** | **6** | **на 10-й секунде** | по 10,0 с | ~0 с + синтез |
  | 6 с | 10 | на 6-й секунде | по 6,0 с | ~0 с + синтез |

  Взято 10 с, а не 6: при 6 с ASR чаще режет слово на стыке, выигрыша
  по провалу уже нет.
- **Длину текста как причину проверил и отбросил.** У XTTS есть лимит
  символов на язык (es 239), и он предупреждает о возможной обрезке;
  замер `out/probe_long_tts.py` на реальной модели: текст 285 символов
  целиком дал 21,49 с звука против 21,21 с по частям (разница 0,28 с,
  хвост не теряется). Резать текст на части не нужно.
- Очередь моста (`STREAM_MAX_SEC = 30 с`) по-прежнему больше сегмента —
  обрезки на входе кабеля нет; обновлён только комментарий.
- Тест: `tests/test_segment_length.py` (3 проверки: `MAX_SEG ≤ 12 с`,
  за 60 с монолога ≥ 5 фраз без потери звука, первая фраза не ждёт
  25 секунд). Прогон: **236 тестов OK**.
- На слух в живой сессии с собеседником не проверено: испанского
  собеседника на этой машине нет; проверено замером нарезки.

## 2026-11-21 (пятый отчёт: «слышно, что голос синтезированный»)

Жалоба владельца: «когда слышат люди испанский, слышится, чувствуется
нейронность перевода». На уточняющий вопрос — что именно режет ухо —
ответ: **голос, интонация ровная, слышно синтез (XTTS)**.

- **Текст перевода ни при чём.** Перепроверено на 12 живых репликах:
  `opus-mt-es-ru` против NLLB-200-600M — тот же уровень (chrF 0,399 у
  обоих, NLLB вдвое-втрое медленнее на CPU), fp32/fp16 и CPU/GPU дают
  посимвольно одинаковую выдачу, строчных букв в начале и фраз без
  конечной пунктуации — 0 из 16. Менять модель нечем.
- **Причина — входящая озвучка шла мимо тона.** Исходящая речь
  синтезируется через `_tone_params` (тон по тексту + уровень «живости»)
  и `apply_punctuation`/`add_pauses`, а `_synthesize_incoming` вызывал
  XTTS с ЖЁСТКО ЗАДАННЫМИ `temperature=0.78, top_p=0.87, top_k=52,
  speed=0.97` и без пунктуации по тону. Ползунок «живость» на входящий
  перевод не влиял вообще, а злая реплика читалась ровно так же, как
  нейтральная.
- **Замер** (`out/probe_in_tts2.py`, реальный XTTS + голос из workspace,
  по 5 сидов на конфиг, размах F0 по 5–95 перцентилям):

  | фраза | было | живость 0 | живость 3 |
  |---|---|---|---|
  | «Ты меня достал!» (злая) | 126 Гц, WER 0,00 | 126 Гц, WER 0,00 | **209 Гц**, WER 0,07 |
  | «Я сейчас вернусь!» | 184 Гц, WER 0,00 | 198 Гц, WER 0,13 | 144 Гц, WER 0,00 |
  | «Привет, рад тебя видеть!» | 116 Гц, WER 0,00 | 118 Гц, WER 0,00 | **147 Гц**, WER 0,00 |

  На дефолтной живости 2 параметры почти совпадают с прежними
  (0,79 против 0,78), поэтому регресса нет; выше 2 размах интонации
  растёт, но на уровне 3 разборчивость местами падает (WER до 0,33 на
  одной из пяти попыток) — это свойство XTTS, а не правки.

Исправлено (`tools/live_translate.py`, `_synthesize_incoming`):

- тон и параметры берутся из `_tone_params(text, "", self.liveliness)` —
  тот же путь, что у исходящей речи; `temperature/top_p/top_k/speed`
  больше не зашиты;
- текст перед синтезом проходит `voice_tone.apply_punctuation` и
  `voice_post.add_pauses` (злая/дружелюбная реплика получает «!»);
- seed считается от озвученного текста, в `last_spoken` пишется он же
  (защита от аудиопетли сверяется с тем, что реально сказано);
- тесты: `tests/test_incoming_prosody.py` (живость доходит до XTTS,
  нейтральная фраза получает параметры тона). Итог: **233 OK** (было 231).

Не проверено: на слух в живой сессии — испанского собеседника на этой
машине нет. Разборчивость мерил распознаванием, а не ушами.

## 2026-11-21 (четвёртый отчёт: короткие циклы Whisper — «Look, look…», «Apres…»)

Жалоба владельца: очередные галлюцинации во время обратного перевода:

> «Look, look, look, look, look, look.» -> «Смотри, смотри, смотри…»;
> «Apres, apres, apres…» -> «Апрес, апрес…»; «Watch out, watch out,
> watch out, watch out.» -> осталось по-английски; «Mm-mm.» -> «Угу»;
> «We'll see you next time.» -> «Увидимся в следующий раз.».

- **Причина — пороги старого фильтра.** `_repeated_ngram` требовал не
  меньше 10 слов, повтор n-граммы длиной 3–4 слова и чтобы повтор занимал
  не больше 60 % текста. Присланные случаи короче (4–6 слов) или это
  повтор одного-двух слов, поэтому фильтр их не видел. Замер на присланных
  строках (прежний файл из `HEAD` против нового): было отброшено **0 из
  6**, стало **6 из 6**.
- **Живая речь не страдает.** 8 контрольных фраз (включая «Vete a la
  mierda» x3, «Пошёл нахуй» x3, «Боже мой» x3, «Gracias.») — **0 из 8**
  отброшено и до, и после правки.
- **Сквозной прогон реальной моделью** (`out/probe_peer_noise.py`, тот же,
  что в третьем отчёте): белый шум и тишина — `skip='no_speech'`, розовый
  шум — «Gracias.» (одно слово, остаётся), «двое говорят» — тот же текст,
  что и до правки. Регресса нет.

Исправлено:

- `_pure_repetition`: если ВЕСЬ короткий текст (не больше 8 слов) — один и
  тот же повтор 4+ раза, это цикл декодера, а не речь. Живой повтор 2–3
  раза («Vete a la mierda» x3) по-прежнему проходит.
- `_is_filler`: «Mm-mm», «Mmm», «Hmm, hmm» — мычание, в переводе «Угу».
- `_BOILERPLATE`: «we'll see you next time», «thanks for watching», «like
  and subscribe» — только если весь текст короче 6 слов, чтобы не выбросить
  живую фразу с этими словами.
- `_PUNCT` дополнен «…», «—», «–»: тире и многоточие больше не прячут
  повтор.
- Тесты: `test_short_pure_repeat_is_dropped`,
  `test_filler_and_outro_are_dropped`; «Боже мой» в тесте живой речи
  оставлено трижды (4 повтора теперь считаются циклом). Итог: **231 OK**
  (было 229).

Не проверено: живых записей из той сессии нет, поэтому «до/после»
измерено на присланных строках и на шумовом прогоне, а не на реальном
фоновом разговоре.

## 2026-11-21 (третий отчёт: бред из фона — имена из подсказки Whisper)

Жалоба владельца: в фоновом разговоре (кто-то говорит сзади) движок
«улавливает» фразы и озвучивает бред:

> «…and Linde, Valentine, and Linde, Winter, Dicey» -> «…и Линд,
> Валентина, и Линда, Винтер, Диси»;
> «…the Linde, Arthur Morgan, Saint Denis, Blackwater, Valentine, and the
> Linde» -> то же по-русски; «of the Wind» -> «Ветер»;
> «Yeah, Valentine» -> «Да, Валентин».

- **Причина — `hotwords` из предыдущей правки, а не перевод.** Строка
  подсказки, которую движок отдавал Whisper: `Marshall, Arthur Morgan,
  Dutch van der Linde, Blackwater, Saint Denis, Valentine`. Ровно эти имена
  и появились в «переводе».
- **Замер** (`out/probe_hw_halluc.py`, реальные модель и голос): 6
  испанских фраз без имён в условиях «чисто», «тихо + шум комнаты»
  (RMS 0.006/0.004), «сзади говорит второй человек», плюс белый шум,
  розовый шум и цифровая тишина. На речи подсказка имён не выдумывала
  (0 совпадений в 18 прогонах). На не-речи: с подсказкой **3 из 3**
  прогонов дали «de Linde, Blackwater, Saint Denis, Valentine…»; без
  подсказки — **0 из 3** (вместо этого «Gracias por ver el video»).
- **Замер альтернатив не дал выигрыша**: VAD-обрезка (порог 0.5, пауза
  500 мс, padding 200 мс) и отказ от пиковой нормализации на 72 прогонах
  (6 фраз × «чисто/1.22× скорость/тихо + шум») — 0.903…0.924 средней
  похожести против 0.918 у текущего режима; чистая речь 0.987 во всех
  вариантах. Настройки ASR не менялись: улучшения нет, менять нечего.

Исправлено:

- `transcribe_peer` больше не передаёт `hotwords`; метод `_asr_hotwords`
  удалён. Имена в шуме теперь не подсказываются.
- «Mars al»/«Marsal» правится точечно в готовом тексте
  (`fix_asr_names`): замена требует точного совпадения слов, поэтому
  выдумать имя в фоне не может. «Марса» из прошлой жалобы остаётся
  исправленной.
- в фильтр галлюцинаций добавлена испанская заготовка «gracias por ver»
  (в замере появлялась на розовом шуме и тишине и уходила в озвучку).
- детектор повторов больше не различает слова по знакам препинания:
  «caballo?» и «caballo» — один повтор. Сквозная проверка
  `out/probe_peer_noise.py` (белый/розовый шум, тишина, двое говорящих
  одновременно): шум и тишина отбрасываются, наложенная речь даёт
  повторяющийся текст, цикл теперь ловится.

Тесты: `226 -> 229 OK` (класс `AsrHotwordsTest` заменён на
`AsrNameFixTest`, включая проверку, что `hotwords` в ASR не передаётся).

## 2026-11-21 (второй отчёт: «Mars al» -> «Марса» и «с осёл»)

Пара из `workspace/history.jsonl` (повтор с живой сессии):

> «Esta mañana salí a la calle y me sorprendió ver a **Mars al** tener sexo
> con un burro» -> «Сегодня утром я вышел на улицу и удивился, когда увидел
> Марса, занимавшегося сексом **с осёл**».

- **«Марса» — распознавание, не перевод.** Whisper в испанской речи пишет
  имя так, как слышит: «Marshall» стал «Mars al», и opus-mt честно сделал
  из него «Марса». На синтезе XTTS голосом владельца (3 фразы × 4 сэмпла,
  плюс варианты «8 кГц» и «шум 10 дБ») Whisper слышит «Marshall» во всех
  12 случаях — живую ошибку воспроизвести не удалось, она приходит из
  живого звука (микрофон/сжатие), а не из модели.
- **«с осёл» — вина глоссария, не переводчика.** `burro` заменялся меткой
  `ZQX0QZ`, opus-mt не может просклонять метку и пишет «с ZQX0QZ», а
  `restore` вставляет «осёл» в именительном. Замер (es->ru, beam 4):
  с защитой — «…сексом с осёл», без неё — «…сексом с ослом»; так же
  «увидел Артур Морган» -> «увидел Артура Моргана».

Исправлено:

- обратный перевод (`translate_to_ru` и запасной путь через английский)
  больше не применяет глоссарий: `_run_chain(..., use_glossary=False)` —
  MT сам ставит падеж. Прямой перевод не изменился.
- распознавание чужой речи получает `hotwords` с именами собственными из
  глоссария (`_asr_hotwords`, faster-whisper 1.2.1). Замер на тех же 12
  фразах: в одном промахе («Ayer hervía a Marshall en la calle») подсказка
  вернула «Ayer vi a Marshall», остальные 11 не изменились. «Mars al»
  подсказка не лечит: она смещает декодирование, а не правит готовый текст.
- в глоссарий добавлено имя «Marshall» (ru «Маршал») — оно попадает в
  подсказку распознавания.

Тесты: 226 OK (новые: обратный перевод без глоссария, состав `hotwords`).

Сборка для теста: EXE 316 685 510 Б sha `3d67e489ff26…`; `payload.7z`
10 956 193 387 Б sha `5413dcfe9959…`; setup 10 820 345 Б sha `5968d2b616dc…`.
`dist/installer_test/` обновлён; `tools\live_translate.py` в бандле
149 530 Б побайтово равен диску, EXE внутри `payload.7z` совпадает с
`dist/Auraloom.exe` по sha.

## 2026-11-21 (обратный перевод: откуда «Марс с грибом» и «не тот текст»)

Разбор двух пар из `workspace/history.jsonl` (те же фразы, что в отчёте):

- **«Марс… с грибом» — ошибка не перевода, а распознавания.** В истории
  сохранён исходник, который получил переводчик:
  «Esta mañana salí a la calle y me sorprendió ver a **Mars al** tener sexo
  con **hongo**». opus-mt перевёл его дословно и верно. Проверка на чистом
  синтезе XTTS (тот же голос, та же фраза): Whisper слышит «Marshall tener
  sexo **como un burro**», а es→ru даёт «…удивился, что Маршалл занимается
  сексом, как осёл». То есть модель читает фразу правильно, когда звук не
  измят: испортил её путь звука (воспроизведение/захват), а не перевод.
- **«Со слов» вместо «с ослом» в прямой речи** — та же природа: [с‿аслóм]
  и [с‿аслóф] на быстрой речи почти совпадают, и Whisper выбирает более
  частотное «со слов» («…занимается сексом со слов» -> «con palabras» в
  истории). На синтезе в вашем голосе та же фраза распознаётся верно при
  beam 1 и beam 5, так что дело не в beam: помогает только чёткое
  произношение (или отдельное слово перед «с ослом»).
- **«Значит, я пойду к тебе…» — галлюцинация Whisper на шуме/обрывке.**
  В историю попал источник: «So I'm going to see you soon, but I'm going
  to see you all the seasons and you're all the seasons and you're all the
  seasons again» — зацикленный английский текст, которого никто не
  говорил. Он ушёл в перевод и в озвучку.

Исправлено:

- `is_hallucination` ловит зацикливание: если n-грамма (3–4 слова)
  повторяется 3+ раза и занимает не больше 60 % длинной (10+ слов)
  фразы — это галлюцинация. Короткие живые повторы («Боже мой, Боже мой,
  Боже мой!», «Vete a la mierda» три раза) остаются: проверено на всех
  122 парах истории — отброшена ровно одна, та самая мусорная.
- В обратном канале появилась та же проверка структуры, что и в прямой
  речи: ровный шум/тишина не проходят в Whisper (раньше пиковая
  нормализация делала из шума «речь»). Порог — отношение громких кадров к
  тихим 2,0; на 42 живых записях минимум 2,6, на 18 синтезированных
  испанских — 118.
- Тесты: `tests/test_realtime_pipeline.py` +4 (зацикливание, живые
  повторы, шум не уходит в ASR), `tests/test_peer_lang_policy.py` —
  тестовый сигнал больше не ровный шум. Весь набор — **224 OK**.

Пересобрано: EXE 316 684 501 Б, SHA-256 `abab4de9…` (`tools\live_translate.py`
в бандле 147 080 Б — побайтово совпадает с диском); `payload.7z`
10 956 191 173 Б, SHA-256 `f00002a1…`, извлечённый из него EXE совпадает;
установщик 10 823 094 Б, SHA-256 `7cd107a0…`; `dist/installer_test/`
обновлён (все три файла).

## 2026-11-21 (обратный перевод: фразы больше не теряются из-за языка)

Разбор живой сессии (логи `diagnostics.log`, 12 фраз за 4 минуты):

- **8 фраз из 12 не дошли до перевода** — `skipped: lang` («язык не
  подтверждён»). В auto определение языка колеблется на коротких/шумных
  фразах, и `transcribe_peer` возвращал пустой текст — собеседник слышал
  тишину. Это и есть «обрывается».
- **2 фразы ушли как `lang: ru` с `mt_ms=0`** — Whisper «услышал» русский
  в испанской речи, текст ушёл в озвучку без перевода. Это «совсем не в то
  озеро».
- Плюс отставание: `wait_ms` до 2,3 с, `total_ms` до 6,3 с (очередь
  упирается в медленный XTTS) — фразы копятся и склеиваются.

Исправлено:

- Неподтверждённый язык больше не съедает фразу: переводим уже
  подтверждённым языком (`_fallback_peer_lang`), а определение остаётся
  только для смены языка. Если ничего не подтверждено — берём
  определённый язык, для которого есть модель.
- «Русский» без кириллицы — ошибка определения: такой текст переводится
  как речь собеседника (недавно определённый язык с маршрутом, иначе es),
  а не озвучивается как русский; `peer_lang_confirmed` при этом не
  залипает на «ru».
- В отчёт добавлены последние 10 пар «услышано -> перевод» — по ним видно,
  где потерялся смысл. В движке те же пары пишутся в лог строками `[mt]`,
  если включить `AURALOOM_LOG_MT_TEXT=1` (по умолчанию выключено: это
  содержимое разговора).
- Тесты: `tests/test_peer_lang_policy.py` +7 сценариев (фраза не теряется,
  ru-ошибка не уходит в озвучку, настоящий русский остаётся русским);
  `tests/test_protocol_report.py` +2 (пары в отчёте, лимит 10).
  Весь набор — **220 OK**.

Проверка моделей на тех же фразах:

- Прямой RU→ES на вашем примере переводит верно: «…Маршалл там занимался
  сексом с ослом» → «…porque Marshall estaba teniendo sexo con un burro».
  NLLB на сленге местами лучше («día hermoso para tu asno»), местами хуже
  («tu asiento» вместо «осёл») — менять не стал.
- Обратный ES→RU: opus-mt beam 4 — chrF 0,399 / 239 мс (CPU);
  NLLB-200-600M на GPU — 0,380 / 169 мс (beam 1) и 0,399 / 210 мс
  (beam 4), на CPU 0,38 / ~1,1 с. Выигрыша в качестве нет, поэтому
  маршрут не меняем.

Пересобрано: EXE `--clean` 316 682 912 Б, SHA-256 `bad5a547…`
(`tools\live_translate.py` в бандле 144 494 Б — совпадает с диском,
`_fallback_peer_lang` на месте); движок на старте отдаёт `boot`/protocol 3;
`payload.7z` 10 956 538 951 Б, SHA-256 `e3e8e61a…`, извлечённый EXE
побайтово совпадает; установщик с инструкцией (пункт 9) — 10 822 615 Б,
SHA-256 `8e6da0be…`.

## 2026-11-21 (замер: beam 1 / 2 / 4 для обратного перевода ES→RU)

Вопрос: стоит ли платить за `beam=4` в `translate_to_ru`. Один и тот же
текст распознавания (18 фраз, WER 0,063) переводился тремя beam на одной
машине, синтез переиспользован из `out/reverse_es` (`--reuse-audio`):

| beam | chrF (ru) | MT мс/фразу |
|---|---|---|
| 1 (greedy) | 0,345 | 120 |
| 2 | **0,373** | 209 |
| 4 (в продукте) | 0,359 | 361 |

- beam 4 против greedy: chrF **+0,014**, время **+241 мс**; разница внутри
  шума (парный t≈0,6, лучше 10 из 18 фраз, хуже 4).
- beam 4 против beam 2: chrF **−0,014** при **+152 мс**; лучше лишь 1 из 18
  фраз. На q01/q15/q17 выдача beam 2 и beam 4 совпадает символ в символ:
  beam 2 получает весь выигрыш beam 4 вдвое дешевле (q17 — greedy
  зацикливается «иди, иди, иди», beam 2 даёт «иди другой. Твоя очередь»;
  q15 — greedy тащит бессмыслицу «у меня хлопот на ноге», beam 2 её
  отбрасывает — chrF как раз поэтому ниже, эталон содержит «ноге»).
- Абсолютные миллисекунды плавают от загрузки машины (в первом прогоне с
  загруженной XTTS было 475 мс у beam 4 и ASR 155 мс, здесь — 361 и 209 мс);
  устойчиво другое: beam 4 — втрое дороже greedy, beam 2 — вдвое.
- Вывод: **платить за beam 4 нечем**. Приоритет задержки → greedy
  (редкие повторы/обрывы); баланс → beam 2 (рекомендуется).
  Текущий дефолт `AURALOOM_MT_BEAMS_REVERSE=4` оставлен без изменений — это
  отдельное решение (одна строка в `tools/live_translate.py`).
- Инструмент: `tools/check_reverse_quality.py --mt-beams 1,2,4 [--reuse-audio]`;
  JSON — `out/reverse_quality.json` (`by_beam`), лог — `out/reverse_beams.log`.

## 2026-11-20 (пакет подтверждения: протокол, счётчики отказов, тайминги)

Живого подтверждения у последних правок не было, а один класс дефектов
уже стоил итерации: GUI слал `last: false`, движок его игнорировал, и
склейка фраз не работала без единой ошибки в логах. Пакет делает такие
расхождения видимыми:

- **Версия протокола.** `PROTOCOL_VERSION = 3` в движке и в
  `app/live_client.py`; `boot` отдаёт её вместе с pid. GUI сравнивает
  версии: при расхождении (или если `protocol` нет вовсе — старый движок)
  пишет в лог и показывает ошибку «движок от другой сборки… остановите и
  запустите движок заново». Раньше старый процесс движка после обновления
  EXE выглядел как «фикс не сработал».
- **Счётчики «фраза была — перевода нет»** (`SKIP_REASONS`): тишина/шум,
  пустое распознавание, фильтр галлюцинаций, язык не подтверждён, нет
  модели перевода, пустой перевод, эхо своего голоса, повтор фразы.
  Движок пишет `[engine] фраза без перевода: причина (детали; всего N)`
  и событие `peer_skip`; `stats` отдаёт `skipped`, GUI показывает сводку
  в «Собрать отчёт».
- **Одна строка таймингов на фразу:** `[phrase] dir=in|out seq=… lang=…
  wait_ms=… asr_ms=… mt_ms=… gate_ms=… first_ms=… tts_ms=… total_ms=…`.
  `wait_ms` — ожидание в очереди до ASR, `gate_ms` — сколько фраза ждала
  замок XTTS (проверка приоритета своей речи), `first_ms` — первый чанк,
  `total_ms` — от прихода последнего куска речи до последнего чанка.
  Строки идут в `live_engine.log`, `diagnostics.log` и в снимок отчёта.
- Тесты: `tests/test_protocol_report.py` (13) — совпадение версий, старое
  `boot` без поля, предупреждение при расхождении, счётчики, строка
  таймингов и то, что она не стирается другими метриками;
  весь набор — **210 OK**. Проверено живьём: движок (engine venv)
  на старте отдаёт `{"event": "boot", "protocol": 3, "pid": …}`.
- Пересобрано: EXE `--clean` 316 681 210 Б, SHA-256 `de600138…`
  (в бандле `tools\live_translate.py` 139 462 Б — совпадает с файлом на
  диске); `payload.7z` 10 956 536 183 Б, SHA-256 `0b0007a8…`,
  извлечённый EXE побайтово совпадает с `dist/`; `Auraloom-Setup-Test.exe`
  10 822 418 Б, SHA-256 `0e966327…`, инструкция 17 218 Б (пункт 8).

## 2026-11-20 (первый замер обратного перевода ES→RU)

Цифр для направления «собеседник → русский» не было ни одной: замер
`check_phrase_split.py` был только RU→ES. Сделан первый — тем же кодом
движка: 18 испанских подсказок (`studio_core.PROMPTS_ES`) синтезированы
XTTS голосом пользователя (`workspace/reference.wav`) и прогнаны
настоящим путём `Engine.transcribe_peer` (ASR + определение языка) →
`Engine._translate_peer_to_ru` (opus-mt es→ru, beam=4).

| Метрика | Значение |
|---|---|
| WER распознавания (es) | 0,050 |
| chrF перевода (ru) | 0,355 (медиана 0,289, разброс 0,108–0,828) |
| автоопределение языка приняло | 18 из 18 |
| осталось без перевода | 0 из 18 |
| ASR / MT | 155 / 475 мс на фразу |

Оговорки: эталон — ИСХОДНАЯ русская подсказка, а испанская — её вольный
перевод, поэтому chrF занижен пересказом (это нижняя оценка смысловой
сохранности); вход — синтез XTTS, а не живая речь. Слабые места — сленг
и имена: «¿Qué pedo hay?» → «Что за пердеж?» (chrF 0,11), «no manches»
услышано как «en Manches» → «в Манчесе» (0,17). Нейтральные фразы
переводятся хорошо: «Dispara primero. Me rindo…» → chrF 0,83.

Артефакты: `out/reverse_quality.json`, `out/reverse_quality.log`,
`out/reverse_es/*.wav`; инструмент — `tools/check_reverse_quality.py`
(Python движка, в EXE попадёт со следующей сборкой).

## 2026-11-20 (окно паузы собеседника: 1,3 → 1,0 с, настраивается)

Повторный замер `tools/check_phrase_split.py` (18 своих записей, RU→ES)
подтвердил прежние цифры: цельная фраза даёт +0,012 chrF (0,435 → 0,447,
WER 0,170 → 0,154), а окно 1,3 с добавляет эту задержку КАЖДОЙ фразе.
Поэтому окно уменьшено до 1,0 с и стало настраиваемым:

- `PEER_JOIN_END` по умолчанию 1,0 с, значение читается из
  `AURALOOM_PEER_JOIN_END` (зажимается в 0,4–3,0) — меняется без
  пересборки; на лету — `LiveEngine.set_peer_join_end()`.
- Новый замер `tools/check_join_window.py` — настоящая сегментация
  `LiveEngine._on_loopback_pcm` на 18 записях, пауза на запятой
  вставляется между обрезанными по энергии половинами:
  при окне 1,0 с пауза 0,9 с рвёт реплику в 1 случае из 18, при 1,3 с —
  ни в одном; пауза 1,15 с — 3 из 18 против 1 из 18; на записях без
  вставки 1,0 с даёт 1 разрыв из 18, 1,3 с — 0. Цена разрыва — те же
  −0,012 chrF, зато каждая фраза отдаётся на 0,3 с раньше.
- Тесты обновлены под окно 1,0 с, добавлена проверка настраиваемости;
  весь набор — **198 OK**.
- Пересобрано: EXE `--clean` 316 672 640 Б, SHA-256 `1bdcd08c…`
  (в бандле `tools\live_translate.py` 132 728 Б и
  `tools\check_join_window.py` 8 818 Б — совпадают с файлами на диске);
  `payload.7z` 10 956 528 675 Б, SHA-256 `acda938e…`, извлечённый EXE
  побайтово совпадает с `dist/`; `Auraloom-Setup-Test.exe` 10 821 646 Б,
  SHA-256 `9841c1e3…`, инструкция 16 604 Б (окно 1,0 с и
  `AURALOOM_PEER_JOIN_END`).

## 2026-11-20 (своя речь не ждёт очередь входящих фраз)

- Замок XTTS заменён на приоритетный (`_TtsGate`): исходящий перевод
  (PTT) и пересборка голоса — высокий приоритет, входящая русская
  озвучка — низкий. Входящая фраза не захватывает замок, пока ждёт хоть
  один исходящий, поэтому своя речь ждёт только остаток уже
  синтезируемой фразы, а не всю очередь из нескольких.
- Потокобезопасность не ослаблена: XTTS по-прежнему вызывается строго под
  замком, просто с приоритетом у ожидающих.
- Тест `TtsPriorityTests`: три потока (входящая фраза, вторая входящая
  в очереди, затем исходящая) — порядок захвата `in1 → out → in2`.
  Весь набор — **197 OK**.
- Пересобрано: EXE `--clean` 316 669 346 Б, SHA-256 `a6b5ba0f…`
  (в бандле `tools\live_translate.py` 132 728 Б — совпадает с файлом на
  диске); `payload.7z` 10 956 525 278 Б, SHA-256 `487a3722…`, извлечённый
  EXE побайтово совпадает с `dist/`; `Auraloom-Setup-Test.exe`
  10 822 474 Б, SHA-256 `3f3d9cc9…` с инструкцией 16 387 Б (пометка в I5).

## 2026-11-20 (куски реплики не склеиваются с чужой фразой)

- **Недосклеенные куски больше не копятся без ограничения.** Если
  последний кусок реплики потерялся (переполнение очереди, обрыв записи в
  stdin), следующий фрагмент приклеивался к старому, и две разные фразы
  уходили в распознавание как одна. Теперь GUI нумерует каждую реплику
  (`phrase`), движок сравнивает номер и выбрасывает остаток предыдущей
  фразы (`Engine._reset_peer_parts`); без номера работают таймаут
  `PEER_PARTS_TTL` = 8 с и лимит объёма `PEER_PARTS_MAX_BYTES` = 2 МБ
  (около 60 с звука).
- **Связанный дефект в IPC:** обработчик команды `peer` не читал поля
  `last`/`phrase` и передавал в `push_peer_pcm` только `partial` — куски
  уходили в распознавание как отдельные реплики, хотя GUI помечал их
  `last: false`. Теперь `last` и `phrase` доходят до движка.
- Тесты: `tests/test_phrase_context.py` +8 (номер фразы, таймаут,
  ограничение буфера, номер реплики из GUI), весь набор — **196 OK**.
- Пересобрано с исправлением: EXE `--clean` 316 668 314 Б, SHA-256
  `cdb15059…` (в бандле `tools\live_translate.py` 129 248 Б — совпадает
  с файлом на диске); `payload.7z` 10 956 524 438 Б, SHA-256 `e77139bd…`,
  извлечённый из него EXE побайтово совпадает с `dist/`;
  `Auraloom-Setup-Test.exe` 10 822 894 Б, SHA-256 `8fae27b5…` — внутри
  обновлённая инструкция (16 128 Б, пункт I7).

## 2026-11-20 (тест-сборка с исправлением обратного перевода)

- EXE пересобран `--clean`: `dist/Auraloom.exe`, 316 666 925 Б,
  SHA-256 `09dc113a…`. Внутри — новые `app/qtapp/live_engine.py`,
  `app/live_client.py` и скрипт движка `tools/live_translate.py`
  (`archive_viewer`: `tools\\live_translate.py`, 125 891 Б в бандле),
  `qtapp.audio_diag` есть в `Analysis-00.toc`.
- `payload.7z` обновлён (`7z u`, 10 956 523 231 Б, SHA-256 `d2dcdb40…`);
  извлечённый из архива `app\\Auraloom.exe` побайтово совпадает
  с `dist/` (SHA-256 `09dc113a…`).
- `Auraloom-Setup-Test.exe` пересобран (10 823 096 Б, SHA-256 `fe29f75f…`),
  внутри — обновлённая инструкция (15 556 Б) с разделом «ОБРАТНЫЙ ПЕРЕВОД».
- Тесты: **188 OK** перед сборкой.

## 2026-11-20 (обратный перевод: реплика больше не рвётся на куски)

Почему при быстрой речи собеседника перевод шёл кусками, часть фраз
появлялась только в истории, а при медленной — «переводит первую, вторую,
третью часть» и смысл терялся. Найдено три независимые причины:

1. **Длинная реплика уходила в движок частями по 5 с** (`PEER_SEND_CHUNK`),
   и каждая часть распознавалась и переводилась как ОТДЕЛЬНАЯ фраза — без
   контекста. Теперь куски помечаются `last: false` и склеиваются в движке
   (`Engine._join_peer_parts`) до распознавания: ASR и MT видят фразу целиком.
2. **Каждая новая фраза отменяла звук предыдущей.** Номер чанка сравнивался
   на равенство с последней запрошенной фразой, поэтому как только
   начиналась следующая, остаток предыдущей выбрасывался — текст в истории
   есть, озвучки нет. Теперь отбрасывается только звук, отменённый
   остановкой/выключением (`_incoming_floor`), а повтор из истории получил
   общий счётчик (раньше его чанки тоже считались «устаревшими»).
3. **Синтез шёл параллельными потоками в одну модель XTTS.** Входящая
   озвучка запускалась отдельным потоком на каждую фразу, исходящая шла без
   блокировки: часть фраз оставалась без звука или звучала битым звуком.
   Входящие фразы теперь озвучиваются строго по очереди (`_incoming_worker`,
   при отставании больше трёх — склеиваются), а XTTS вызывается под `self.lock`.

Дополнительно: пауза 0,8 с внутри предложения больше не считается концом
фразы (`PEER_JOIN_END = 1,3 с`: придаточные на границе запятой остаются в
одной реплике), лимит длины перевода считается от длины входа (128 токенов
обрезали склеенную фразу).

Замер (`tools/check_phrase_split.py`, 18 своих записей, RU→ES): перевод
половинками против цельной фразы — WER 0,170 → 0,154, chrF 0,435 → 0,447;
по фразам разброс большой (6 из 18 хуже, до −0,14; 8 лучше, до +0,28), на
коротких записях в 3–4 с средний эффект мал. Звук трёх механизмов проверен
тестами: `tests/test_phrase_context.py` (12 тестов), весь набор — **188 OK**.

## 2026-11-20 (сборка с исправлением захвата)

- **Тест-сборка пересобрана с нуля** с исправлением порогов захвата:
  EXE `--clean` (316 660 485 Б, SHA-256 `fe6e7a84…`), внедрён в
  `payload.7z` (`7z u`, 10 956 515 984 Б, SHA-256 `e5abc90c…`). Извлечённый
  из архива `app\Auraloom.exe` побайтово совпадает с `dist/`.
  `Auraloom-Setup-Test.exe` пересобран (10 820 429 Б, SHA-256 `c69ab7f5…`).
- **Диагностика уровней теперь входит в EXE.** Первая сборка показала в
  `warn-auraloom.txt` «missing module named audio_diag»: модуль не
  попадал в архив, и `AURALOOM_AUDIO_DIAG=1` молча ничего бы не писал.
  Импорт переведён на пакетный (`from qtapp import audio_diag`) с запасным
  вариантом, `qtapp.audio_diag` добавлен в `hiddenimports`. Проверка: имя
  есть в `Analysis-00.toc`.
- Тесты: **176 OK** перед сборкой.

## 2026-11-20 (тихая речь: порог захвата больше не зависит от громкости)

Почему при обычной громкости фразы иногда «не слышались», а при громкой
речи распознавание становилось лучше. Причина — не Whisper и не перевод:
тихие фразы **не доходили до движка**, их отбрасывали абсолютные пороги
VAD и обрезки тишины в `live_engine`.

- Найдено и исправлено пять причин (подробный отчёт с замерами —
  `Documentation/INVESTIGATIONS/MICROPHONE_INPUT_QUALITY.md`):
  1. порог речи `max(floor*3, 0.006)` — абсолютные −44 dBFS, тихая речь его
     не превышала никогда;
  2. `strong < 3` при `rms > thr*1.5` (= 0.009) — короткие тихие фразы
     отбрасывались целиком;
  3. `seg_rms < floor*2.2` перед отправкой и такое же условие в движке —
     второй абсолютный фильтр;
  4. шум комнаты считался 20-м процентилем по 12 с: на плотной речи
     процентиль попадал внутрь речи и порог уезжал выше неё (p07: floor
     0,0137 → порог 0,041, фраза выброшена при нормальной громкости);
  5. `_denoise` (`thr = max(floor*1.4, 0.002)`) и `_trim_silence`
     (`max(peak*0.06, 0.0015)`) резали тихие согласные и окончания.
- Теперь порог — от шума комнаты (10-й процентиль 30 с), с гистерезисом
  0,45 для пауз внутри фразы; «речь или шум» решает структура внутри
  сегмента (20-й/90-й процентиль кадров), без абсолютных уровней.
- Замер (`tools/check_mic_gain.py`, 18 реальных записей, WER и число
  дошедших до ASR фраз). Одна и та же запись в четырёх уровнях:

  | вариант | до: фраз / WER | после: фраз / WER |
  |---|---|---|
  | как записано | 16/18 · 0,231 | **18/18 · 0,154** |
  | громче (пик 0,94) | 17/18 · 0,231 | 18/18 · 0,154 |
  | тише на 18 дБ, SNR тот же | 9/18 · 0,668 | **18/18 · 0,154** |
  | тише на 18 дБ + шум комнаты | 7/18 · 0,781 | 17/18 · 0,217 |

  Ключевое: ослабленная запись (тот же сигнал, SNR не менялся) теперь
  распознаётся **точно так же**, как громкая, — тракт инвариантен к уровню.
- Новые проверки: `tests/test_mic_level.py` (11 тестов: уровни −20/−40/−52
  dBFS, тихое окончание, короткая и длинная паузы, длины сегментов, шум,
  клиппинг, ресемплинг; плюс PTT без вводной тишины). Всего в наборе
  **176 тестов, OK**.
- Диагностика уровней: `AURALOOM_AUDIO_DIAG=1` пишет `logs/audio_diag.log`
  (RMS, пик, клиппинг, шум, SNR, длительности, срезанное) на этапах
  захват → обрезка → шумоподавление; движок пишет `[asr]`-строку с тем,
  что реально получил Whisper. В обычной работе лог не ведётся.
- Ограничение: при SNR около 10 дБ (тихая речь в шумной комнате) одна
  фраза из 18 всё ещё теряется — это физика, а не порог; замер не заменяет
  проверку живым микрофоном.

## 2026-11-20 (разбор точности перевода: где теряется качество)

Жалоба «слышит, но переводит неправильно» разобрана замерами, а не на слух.
Новый инструмент: `tools/check_accuracy_ru.py` — прогоняет записи подсказок
через тот же код, что в продукте, и считает WER (слова) и chrF (перевод).

- **Распознавание не виновато.** В логах движка (`live_engine_stderr.log`,
  225 фраз) расшифровки точные. На 18 записях подсказок: WER 0,154 и он
  **не меняется** ни от beam (1 или 5), ни от `int8_float16`/`float16`,
  ни от `_denoise` (live/raw), ни от шума 12 и 6 дБ (0,154…0,164).
  Остаток «ошибок» — это «всё» против «все» и пунктуация.
- **Ограничение — модель перевода.** Прямая `opus-mt-ru-es` лучше всех
  проверенных вариантов: round-trip chrF 0,476 (медиана 77 мс) против
  0,443 у цепочки ru→en→es (140 мс). beam 4 дал 0,477 против 0,465 —
  в пределах шума, а на подсказках хуже (0,426 против 0,457), поэтому beam 1
  остаётся. `NLLB-200-distilled-600M` на CPU даёт 0,6–1,8 с на фразу
  (сейчас 90–170 мс) и на сленге не точнее — для живого режима не годится.
- Типичная ошибка модели — выброшенное слово: «Здравствуйте! Сегодня ваш
  осёл прекрасен» → «Hola, hoy es su burro» (потеряно «прекрасен»).
- **Исправлен баг шумоподавления** (`live_engine._denoise`): огибающая
  строилась на `count*win` сэмплов, и при длине, не кратной окну, умножение
  падало с `ValueError` (фраза терялась целиком). В приложении не
  воспроизводился только потому, что `_trim_silence` всегда даёт длину,
  кратную 882 сэмплам; инструмент замера на этом и упал. Теперь огибающая
  считается на всю длину (`np.interp`), добавлен `tests/test_denoise.py`.

## 2026-11-20 (проверяемость: аудиопуть, бенчмарк, стриминг, отчёт, сборка)

- **Сквозная проверка аудиопути без микрофона и Discord**
  (`tools/live_path_check.py` + `tests/test_live_path.py`): длинный перевод
  пачкой доходит целиком (480 000 из 480 000 сэмплов, потерь 0), заглушка
  держит русский и возвращает его, `clear_stream()` чистит обе шины, предел
  очереди работает. Прогон: **5/5 PASS**.
- **Бенчмарк и soak** (`tools/bench_live.py`): микшер кабеля 9,3 мкс на блок
  при бюджете 21 333 мкс (**2285× быстрее реального времени**), наушники
  3,1 мкс (**6839×**), приём куска 147 мкс, ресемплинг 134 мкс. Soak
  30 минут звука: 450 пачек, очередь ≤ 2,98 с, потеряно 0,00 с, RSS
  30,4 → 33,7 МБ — PASS.
- **Стриминг коротких фраз в Fast/Balanced**: раньше фраза ≤6 слов
  синтезировалась целиком, проверялась распознаванием и только потом
  отдавалась. Замер живого движка (`tools/measure_tts.py`, 3 прогона):
  первый звук **1111 → 477 мс** (медиана, −57%); длинные фразы не изменились
  (481 → 486 мс). В Quality/Manual проверка сохранена (`stream_short: false`).
- **Диагностика и «Собрать отчёт»**: в Настройках живой снимок состояния
  (движок, устройства, мост, потери, метрики) и кнопка отчёта — zip в
  `workspace/reports` с логами, `ui_settings.json`, версией и SHA-256 EXE;
  история переводов, образцы голоса и профили в отчёт не попадают.
- **Версия сборки** `branding.APP_VERSION = 2026.11.20` — попадёт в отчёт.
- **Тест-сборка пересобрана с нуля**: EXE `--clean` из текущих исходников
  (316 649 924 Б, SHA-256 `022e4161…`), внедрён в `payload.7z` (`7z u`,
  10 956 505 578 Б). Архив проверен: извлечённый
  `app\Auraloom.exe` побитово совпадает с `dist/`.
  `Auraloom-Setup-Test.exe` пересобран (10 821 600 Б,
  SHA-256 `df527c89…`), инструкция дополнена разделом «Что нового»
  и кнопкой отчёта.
- Тесты: **161 OK** (новые `test_live_path`, `test_report`, `test_streaming`);
  `compileall` OK; `qmllint` — только прежние `Unqualified access`.

## 2026-11-19 (обрезка перевода в кабеле, заглушка русского на PTT)

- **Перевод в Discord больше не обрывается.** Движок отдаёт фразу целиком
  пачкой (куски по ~0,5 с), а `MicBridge` держал очередь из 8 кусков —
  всё длиннее ~4 с терялось на входе (`stream_dropped`). Теперь предел
  очереди — 30 с звука (`STREAM_MAX_SEC`): движок режет речь сегментами
  до 25 с, поэтому меньший буфер снова обрезал бы длинные фразы. Кабель
  и наушники микшируются по сэмплам без провалов между кусками; при
  настоящем переполнении в лог пишется число кусков и секунды
  (`stream_dropped_sec`).
- **Фильтр русского на PTT.** Пока зажата кнопка захвата, русский заглушён
  в кабеле всё время, а не только пока идёт синтез/воспроизведение: раньше
  собеседник слышал русский до первого слова перевода и между фразами.
  Затухание при заглушении быстрое, возврат плавный. Заодно исправлено
  залипание: `_check_hold` останавливал свой таймер при отпускании, поэтому
  флаг `_hold_wait_play` не снимался; добавлена страховка `HOLD_MAX_WAIT`.
- Тесты: **155 OK** (`test_long_burst_not_truncated`, обновлён
  `test_bridge_queue_budget`); `compileall` OK.
- Упрощение после ревью: укладка в шину наушников вынесена в
  `_push_monitor()`, расчёт «перевод ещё в мосту» — в `_bridge_pending()`,
  `start()`/`clear_stream()` чистят обе очереди, удалены мёртвые
  `_mon_was_pushed` и `_hold_vk`, таймер PTT запускается в одном месте.
- EXE: `dist/Auraloom.exe` (316 623 996 Б, собрано 20.11 00:34),
  SHA-256 `e67652750a8b99f39c6a9e4340e853752206f892df73f48f34db0f9981a563dc`.

## 2026-11-19 (сводный аудит и коммит рабочей директории)

- Закоммичено всё, что накопилось в рабочем дереве с 16.11: движок и
  аудиомост (частоты воспроизведения, громкости, сшивание чанков, ducking),
  Qt/QML (адаптив, Canvas-анимации `MicOrb`/`WaveBars`, страницы «Перевод»
  и «История»), история переводов (свежие сверху, хранение 3 дня
  с автоочисткой файла), перевод (снова greedy), глоссарий, голосовые
  профили, документация, 154 теста и инструменты диагностики.
- Сверка с GitHub: ветка `docs/audit-2026-11-16` была впереди
  `origin/docs/audit-2026-11-16` на 22 коммита и не отставала ни на один;
  `origin/main` — предок ветки, слияние fast-forward. Push не выполнялся.
- Проверки: `compileall` OK, `unittest` — 154 OK, `qmllint` — 0 ошибок.
- Сводник: `Documentation/AUDIT_2026-11-19.md`.
- EXE: `dist/Auraloom.exe`, SHA-256 `6d60f82…` (запуск не проверялся:
  single-instance при открытом приложении владельца).

## 2026-11-18 (аудит: безопасный старт, кабель, reference)

- **Аудит аудио-путей**: микрофон по умолчанию заглушён (`MicBridge.ducked=True`);
  сквозной проход включается только если вывод — подтверждённый виртуальный
  кабель. Убрана возможность уйти в наушники/динамики при отсутствии кабеля.
- **Кабель при старте**: автопоиск кабеля выполняется всегда, мост поднимается
  сам; можно говорить сразу после запуска.
- **Reference**: `saveProfile()` и `attach()` теперь синхронизируют активный
  profile в движок; `Engine.set_reference()` сравнивает подпись файла (mtime),
  поэтому пересобранный образец применяется сразу.
- **Русский в кабеле**: проходит по умолчанию, плавно приглушается на время
  перевода (без резкого «обрыва»).
- Тесты: **152 OK**; `qmllint` — 0 ошибок.
- EXE: `dist/Auraloom.exe`, размер и SHA-256 — в `HANDOFF_2026-11-18.md`.

## 2026-11-18 (кэш переводов, глоссарий, история на диске, экспорт)

- **Кэш переводов (4.5)**: движок держит LRU на 512 готовых пар
  `(направление, язык, текст)`. Замер на живой модели: первый перевод 311 мс,
  повтор — 0,0 мс; счётчики `cache_hits/cache_misses` для диагностики.
- **Глоссарий терминов (4.6–4.7)**: новый `tools/glossary.py`; имена и термины
  прячутся за метками `ZQX0QZ` до перевода и возвращаются после. Работает
  после живой проверки: «Meet me in Blackwater at noon.» → «Встретимся
  в Блэкуотер в полдень.», «... Arthur Morgan.» → «... Артур Морган.».
  Файл `glossary.json` создаётся рядом с движком (8 терминов по умолчанию).
  **Найдено по ходу**: исходная метка `⟦G0⟧` не переживает opus-mt
  (превращалась в «ЕЦГ0З»), поэтому метка латинская, а разметка ищется
  регулярным выражением на случай пробелов и смены регистра.
- **История на диске (8.3–8.4)**: `history.jsonl` в рабочей папке, запись при
  каждой реплике, чтение при старте, хранение 30 дней.
- **Экспорт истории (8.8)**: кнопки «Экспорт JSON» и «Экспорт TXT» в правой
  колонке «Истории», файлы в `workspace\exports\`, путь показывается в карточке.
- Тесты: всего 152 — OK.
- **EXE пересобран** с этими изменениями: `dist/Auraloom.exe`,
  301 МБ, SHA-256 `906d906719e6a904…fb43cf`; запускается, окно `Auraloom`,
  новый UI рендерится (`shots/exe_launch.png`), `tools/glossary.py` доезжает
  до рабочей папки при старте.

## 2026-11-18 (закрытие хвостов: «Голос», история, IT→RU, EXE)

- **«Голос» на 1280 px**: ряд инструментов разбит на два — кнопка
  «Создать профиль» и поле имени профиля больше не обрезаются; «Собрать из
  всех» растягивается по ширине карточки.
- **История проверена с записями** (не только пустым состоянием):
  `tools/history_shot.py` наполняет модель четырьмя репликами,
  скриншоты `shots/history_filled_1280x840.png`,
  `shots/history_filled_1920x1080.png` — карточки, направления и
  действия на месте.
- **IT→RU заработал**: докачан `Helsinki-NLP/opus-mt-it-en` (660 МБ),
  маршрут идёт через английский (`it-en` + уже стоявший `en-ru`). Проверено
  тремя фразами в движковом окружении: «Non toccare niente, per favore!» →
  «Ничего не трогай, пожалуйста!», «Non ho tempo, devo andare.» → «У меня нет
  времени, мне нужно идти.»
- **EXE пересобран после ребрендинга**: `dist/Auraloom.exe`,
  301 МБ, SHA-256 `8b6a882ddbb750e2…fd7100`; запускается, окно называется
  `Auraloom`, QML-интерфейс рендерится (`shots/exe_launch.png`).
- Бренд-хвосты (имя EXE `Auraloom`, `APP_NAME` в `app/cable.py`)
  оставлены как есть: переименование ломает совместимость с уже
  установленным аудиомостом и сторонними скриптами — решается владельцем.

## 2026-11-18 (полировка: клавиатура, слайдер, два разрешения)

- **Клавиатурная навигация**: `Tab` заходит в пункты сайдбара, ↑/↓ ходят по
  ним, `Enter`/`Space` открывают раздел; фокус рисуется такой же неоновой
  рамкой, как активный пункт (`main.qml`). Проверено QTest-сценарием
  `tools/nav_key_check.py`: home → voices → live, PASS.
- **`AppSlider`**: метка больше не обрезается в узкой колонке («Громкость в
  наушниках» на странице «Перевод» при 1280 px) — она получает нужную ширину,
  пока под дорожку остаётся минимум 30 px.
- Все семь экранов сняты в 1280×840 и 1920×1080: `shots/*_1280x840.png`,
  `shots/*_1920x1080.png`.
- `qmllint` — 0 ошибок, `compileall` OK, 134 теста OK, `test_launch.py` OK.

## 2026-11-18 (экраны «Настройки», «История», «Фразы» по референсу)

- **Новые композиции** по общему каркасу (шапка с плиткой-иконкой → контент
  в две колонки):
  - `SettingsPage.qml` — секции «Общие», «Перевод и модели», «Управление»,
    «Диагностика» слева; «Устройства» и «Кабель и движок» справа. Левая
    колонка в `Flickable`: на 1280×840 настройки больше не обрезаются.
  - `HistoryPage.qml` — список реплик карточками (направление, текст, время,
    ▶ / копировать / удалить) и колонка «Сводка» + «Подсказка».
  - `PhrasesPage.qml` — банк фраз карточками (выбор подсветкой, ▶ и
    копирование), форма добавления пары «фраза / перевод» и панель действий.
- Все привязки к `appState`/`liveEngine` сохранены (устройства, кабель, хоткей,
  режим, диагностика, replay/clear истории, `phraseBank`, `playPhrase`).
- Проверено скриншотами 1280×840 и 1920×1080: `shots/settings_1280x840.png`,
  `shots/settings_1920x1080.png`, `shots/history_1280x840.png`,
  `shots/history_1920x1080.png`, `shots/phrases_1280x840.png`,
  `shots/phrases_1920x1080.png`; `qmllint` — 0 ошибок, 134 теста OK.

## 2026-11-18 (экран «Модели и языки» по референсу)

- **Новая композиция** `ModelsPage.qml`: шапка с поиском, четыре сегмента
  (ASR / Перевод / TTS / Языки), карточки моделей слева и колонка состояния
  справа — как на референсе «Models & Languages».
- В карточке: иконка типа, название, статус, описание, чипы языков, лицензия,
  размер к скачиванию и на диске, RAM/VRAM, кнопки действий.
- Справа: «Состояние моделей», «Быстрые действия» (проверить все, скачать
  недостающие, обновить каталог) и карточка движка с VRAM.
- **Найден и исправан баг**: страница запрашивала каталог до готовности
  движка и оставалась пустой. Теперь запрос повторяется по `READY`, а списки
  пересчитываются по `catalogChanged` (счётчик `revision`).
- Пустой список честно показывает «Каталог загружается…», пока движок не готов.
- Проверено скриншотами 1280×840 и 1920×1080: `shots/models_1280x840.png`,
  `shots/models_1920x1080.png`.

## 2026-11-18 (анимации и вёрстка в двух разрешениях)

- **Переходы страниц**: смена раздела теперь с плавным появлением
  (fade + сдвиг 10 px, 180–280 мс) — `main.qml`, `enterPage()`.
- **Орб**: иконка пульсирует при активности, свечение реагирует на уровень
  (`Behavior on opacity`), без предупреждений QML.
- **Волна**: в тишине «дышит» (медленная синусоида 70 мс), при речи — по
  уровню микрофона.
- **Слайдеры**: метка и значение больше не наезжают друг на друга на 1280 px —
  дорожка занимает остаток ширины (`AppSlider`).
- **Карточка «Быстрые действия»**: высота плиток подстраивается под карточку,
  при 1280×840 больше не режется.
- **Плашка статуса в герое**: ширина по `implicitWidth` — больше не вылезает
  за край баннера.
- **Статистика в «Голосе»**: спарклайн и подпись скрываются на низком окне.

- Проверено скриншотами: `shots/ui_1280x840.png`, `shots/ui_1920x1080.png`,
  `shots/voices_1280x840.png`.

## 2026-11-18 (неоновый интерфейс по новым референсам)

Референсы: `Downloads\123\референс интерфейса` (брендборд + 9 экранов).

- **Новая палитра `Theme.qml`**: глубокий синий фон, стеклянные поверхности,
  фирменный градиент «фиолетовый → циан» вместо золота. Все страницы берут
  цвета из `Theme`, поэтому тема сменилась целиком без правки разметки.
- **Фирменный знак** `Auraloom/LogoMark.qml`: градиентная «A» с волной внутри в
  стеклянной плитке; используется в сайдбаре и на главной.
- **Неоновые волны** `Auraloom/NeonWave.qml` (Canvas, рисуются один раз): фон
  контента и нижняя часть сайдбара.
- **Сайдбар**: знак + `Auraloom` гротеском + `Hear · Translate · Connect`,
  активный пункт — неоновая пилюля с мягким свечением вместо золотой полоски.
- Тёплые плитки-иконки и градиенты кнопок заменены токенами темы
  (`Theme.accentTile`, `Theme.gradAccent`, `Theme.successTile`, `Theme.dangerTile`).
- Палитра проверена скриншотом `shots/neon_home2.png`; `qmllint` — 0 ошибок.

Осталось (следующий проход): крупная микрофон-орб на главной, отдельные
экраны по референсам «Models & Languages» и «Live Translation».

## 2026-11-18 (качество перевода и синтеза)

Замеры — `tools/quality_sweep.py` (реальные пары ru/es из `lines.json`).

- **Обратный перевод теперь с beam-поиском.** chrF (12 фраз):
  es→ru — greedy 30,7 → **beam4 36,9** (+6,2); прямой ru→es наоборот
  лучше без beam: greedy 41,6 против 37,8, поэтому прямой перевод остаётся
  greedy. Цена: ~250 мс вместо ~100 мс на фразу — при общей задержке
  1–2 с терпимо. Отключается `AURALOOM_MT_BEAMS_REVERSE=1`.
- **Прогрев XTTS после загрузки.** Первый синтез после загрузки модели
  выдавал неразборчивую фразу (WER 0,86), последующие — 0,14–0,2; первый
  чанк ждал 5 с вместо ~1 с. Теперь после загрузки делается один выброшенный
  синтез: первая реальная фраза — WER 0,14 и нормальное время до звука.
  Плата — ~5 с к загрузке модели (один раз).
- **Варианты параметров XTTS (замер WER):** temperature 0,85 — 0,128;
  спокойнее (0,65) — 0,128; текущие 0,75 — 0,342 (из-за первого холодного
  синтеза); speed 1,06 — 0,383 (тараторит). Выходит, что темп выше 1,0
  вредит разборчивости — подтверждает текущий потолок speed≤1,0.
- Новые тесты: `tests/test_mt_quality.py` (3) — обратный перевод с beam,
  прямой без, пустые/тот же язык не трогаются.

## 2026-11-18 (продолжение)

### «Голос»: свои записи, сборка образа и новые профили

- В списке записей появились галочки, длительность и кнопка прослушивания
  каждой записи (раньше можно было слушать только итоговый reference).
- «Собрать образец» больше не требует ничего кроме записей: если ничего не
  отмечено — берёт все записи; если отмечено — только выбранные. Проверено
  программно: 2 отмеченных записи → `reference.wav` на месте.
- «Создать профиль»: сохраняет текущий образец отдельным клоном в
  `voice_profiles/<имя>/reference.wav` — можно делать несколько голосов и
  переключаться между ними.

### Обратный перевод: короткие фразы больше не теряются

- Если язык собеседника уже подтверждён, реплика принимается без проверок
  «длительность/слова/уверенность»: раньше вторая короткая фраза («Sí, claro»)
  отбрасывалась с «мало слов», и диалог обрывался.
- Пороги остались только для смены языка: 4 новых теста
  (`tests/test_peer_lang_policy.py`).

### Переключение языка перевода без перезагрузки модели

- Найдена причина задержки: кэш моделей сравнивался с кодом языка, а не с
  ключом `chain:<язык>`, поэтому любая смена языка выгружала модель и
  заново грузила её. Измерено на движке: было ~2,4–2,8 с, стало **0,5 с**;
  возврат на прежний язык — 0,5 с вместо повторной загрузки.
- Кэш держит до двух цепочек (настраивается `AURALOOM_MT_CACHE_CHAINS`, 1 экономит
  ~600 МБ RAM ценой перезагрузки модели).

### Ребрендинг: Auraloom → Auraloom

- Название вынесено в `app/branding.py`: заголовок окна, имя приложения,
  надпись в боковом меню, карточка на главной.
- Папка данных `%LOCALAPPDATA%\Auraloom` переименована в
  `%LOCALAPPDATA%\Auraloom` (`LEGACY_DATA_DIRS`): workspace, движок и модели
  остались на месте, проверено — движок находится, reference и профиль
  «кирилл» на месте.
- Если Windows держит файлы (запущен движок), приложение продолжает работать
  в старой папке — данные не теряются и пустой workspace не создаётся.

## 2026-11-18

### Горячие клавиши, стартовые настройки и тихий движок

- Глобальная клавиша **Alt+CapsLock** — теперь push-to-talk: нажатие
  `pressToTalk()`, отпускание `releaseToTalk()` (опрос `GetAsyncKeyState`).
  Непрерывный режим остался отдельной кнопкой. Значение хранится в
  `ui_settings.json` (`hotkey`) и переживает перезапуск.
- Хоткеи включаются сразу при старте; для старых конфигураций сделана
  миграция `defaults_v=2`.
- Стартовое состояние: маршрут на виртуальный кабель выбирается
  автоматически **всегда, если кабель есть**, мост запускается сразу.
- **Модели НЕ загружаются сами**: старый `auto_start_engine=true` не
  действует без явного `auto_start_explicit=true` (пользователь решает сам).
- Микрофон в кабель **проходит по умолчанию** (`cable_mic`, миграция
  `cable_mic_v=1`), но глохнет на время перевода; переключатель в
  «Настройках» позволяет полностью убрать русский из кабеля.
- Движок запускается **без окна консоли** (`CREATE_NO_WINDOW` в
  `live_client.start`).
- «Голос»: убраны дублирующиеся горячие клавиши, выбор голосового движка
  заменён пометкой «выбирается автоматически» (ручной выбор ни на что не влиял).

## 2026-11-17 (ночь)

### Стабильность и релизная сборка

- Короткий нагрузочный прогон (6 минут, 70 сцен): 0 ошибок Engine,
  очередь 0, `dropped`/`cancelled` 0, RSS 5,1–5,4 ГБ, VRAM ≈1,9 ГБ;
  остановка и повторный запуск движка в середине прогона — успешно.
- Промежуточное распознавание: 3 среза + финал на 8 фразах — перевод
  только по финалу, повторной озвучки нет.
- Собран EXE `dist/Auraloom.exe` (316 482 741 байт, SHA-256
  `b17eaa8c…c0ba0`); проверены экран «Модели», остановка моделей
  (RSS 1678 МБ) и повторный запуск движка (RTX 5080, 5,7/16 ГБ VRAM).
- Не проверено: живой микрофон/VB-CABLE, звук в игре, все экраны внутри
  самого EXE (сверены в QML через `test_launch.py`).

### Режимы работы и Real-Time Pipeline 2.0

- **Режимы Fast / Balanced / Quality / Manual** (`{"cmd":"mode"}`):
  меняют compute ASR (`int8_float16`/`float16`), beam (1/3), размер чанка XTTS
  (20/30/40) и число проверок синтеза. Ничего не скачивается; при одном
  варианте модели `mode_info` так и говорит (`asr_alternatives = 1`).
  Manual — ручной выбор ASR/направления; режим его не переопределяет.
- **Промежуточное распознавание**: во время речи раз в ~0.9 с в движок уходит
  срез, возвращается текст `peer_partial` — только для показа, без перевода.
  Это не потоковое декодирование faster-whisper, а инкрементальные срезы;
  финальный текст даёт фраза после VAD-паузы.
- **Дедупликация**: одна и та же фраза не переводится повторно;
  **generation guards**: смена языка/режима/модели обрывает устаревшие
  результаты (`Engine.gen`, проверка `seq` для входящих чанков).
- **Bounded queues**: очередь собеседника 8 (сначала теряются промежуточные
  срезы), исходящая — 3 фразы; счётчики `dropped`/`cancelled`.
- **Метрики**: `metrics` (asr_ms, mt_ms, tts_first_ms, queue, dropped,
  cancelled) и `stats` (RSS, VRAM, очередь) → `logs/diagnostics.log` и блок
  «Диагностика» в Настройках. Runtime: ASR 159–165 мс, MT 2.1 с (включая
  ленивую загрузку модели), первый звук 451–1323 мс.
- **Исправлен перезапуск движка**: EOF старого процесса больше не
  опрокидывает новый в `ERROR` (строки тегируются поколением процесса).
  Также исправлен `proc.pid` → `self.proc.pid` при понижении приоритета.
- **Проверка на реальном движке**: режимы, 94 partial-события, ES→RU,
  EN→RU после подтверждённой смены языка, одновременные каналы (входящий
  поток и исходящий перевод), нагрузка 5 итераций: очередь 0–2,
  RSS 4258–5485 МБ, VRAM 1932 МБ, STOPPED → READY после перезапуска.

### Фазы 2–5: Model Manager, языковые пакеты, автоопределение и автозагрузка

- **Новый модуль `tools/model_registry.py`** — единый каталог моделей и
  языковых пакетов: 2 ASR, 20+ MT (только реально опубликованные пары
  Helsinki-NLP) и XTTS. Маршрут перевода строится как прямая пара, иначе
  через английский (`route()`), с явным `pivot`/`none`.
- **Model Manager**: страница «Модели» (`ModelsPage.qml`) с карточками
  (тип, разработчик, источник, языки, направления, размер загрузки и на диске,
  лицензия, RAM/VRAM, CUDA/CPU, состояние) и действиями скачать / установить /
  удалить / проверить / выбрать / загрузить / остановить. Один вариант модели —
  без фиктивного переключателя.
- **Движок**: команды `catalog`, `model_download`, `model_cancel`,
  `model_remove`, `model_verify`, `model_select`, `models_load`,
  `models_unload`, `packs`, `pack_install`, `pack_remove`, `pack_verify`;
  события `catalog`, `download`, `verify`, `model_selected`, `model_removed`,
  `packs`, `pack`, `pack_verify`.
- **Загрузка в отдельном процессе** (`tools/download_model.py`): прогресс по
  объёму blobs, отмена через terminate, повторное использование кэша HF.
  «Установлено» теперь требует наличия файла весов — отменённая загрузка не
  считается установленной моделью.
- **Языковые пакеты**: 10 языков; три характеристики разделены (ASR / MT /
  TTS); пакет — это только недостающие MT-модели, общие ASR и TTS не
  дублируются. Пакеты без маршрута (`pt`, `ja` в сторону с русского) честно
  показываются как `UNSUPPORTED`.
- **Автоопределение языка (фаза 4)**: порог уверенности 0.60, минимум 1.1 с и
  2 слова, смена языка — только после второй совпавшей фразы в течение 2 мин,
  ручной выбор приоритетнее и не перезаписывается.
- **Автозагрузка (фаза 5)** — реальный прогон: английская речь → пакет
  `en->ru` отсутствует → скачано ~594 МБ → пакет установлен → **та же фраза**
  переведена («Oh no. Oh no. Oh no.» → «О нет, нет, нет.») и озвучена в наушники.
- **Антипетля**: память о своей озвучке ограничена 8 секундами — раньше
  повтор собеседником той же фразы считался своим голосом и терялся.
- **`speak`** принимает `lang` — можно озвучить текст на любом языке XTTS без
  модели перевода (предпрослушивание голоса).

### Направление ES→RU и автоопределение языка

- **Установлен пакет `Helsinki-NLP/opus-mt-es-ru`** в локальный кэш
  HuggingFace (596 МБ вместе с tf-весами из снапшота). Проверка целостности:
  обязательные файлы на месте, модель загружается, три фразы переведены верно
  («Hola, ¿qué tal?» → «Привет, как дела?»).
- **Сквозной ES→RU работает.** Испанская речь через loopback → ASR →
  `opus-mt-es-ru` → XTTS(ru) → чанки в наушники. Runtime: `peer_text`
  `lang=es`, «Hola, ¿cómo estás?» → «Привет, как дела?», 2 чанка озвучки.
- **Порог уверенности автоопределения.** `PEER_LANG_MIN_CONF` (0.60):
  при низкой уверенности Whisper фраза не переводится и не озвучивается —
  раньше короткий испанский клип «опознался» как японский и дал ложную
  ошибку `ja->ru`.
- **Автоскачивание пакетов — пользовательская настройка, по умолчанию
  выключена.** `set_auto_download` → `Engine.download_package` +
  события `package` (downloading/installed/error); после установки
  пакета та же фраза переводится без потери. Тумблер в настройках с
  пояснением «может скачивать модели из интернета».
  *Подтверждение:* runtime — `auto_default=false`, после включения `true`,
  состояние сохраняется. Реальная загрузка по ветке не прогонялась: пакет
  `es->ru` уже был установлен.

### Фаза 1: независимые направления и язык пользователя

- **Исходящий канал можно выключить отдельно.** `LiveEngine.setOutgoing`
  блокирует PTT и непрерывный режим с понятным сообщением, не трогая
  входящий перевод; состояние сохраняется (`outgoing_on`).
- **Язык пользователя стал параметром движка.** `{"cmd":"src_lang"}` →
  `Engine.src_lang`, ASR транскрибирует с этого языка; список источников
  считается по установленным весам (`src_languages`). Сейчас доступен
  только `ru` — остальные требуют пакета `X→ru`; неподдержанный код
  отклоняется, а не подменяется молча.
- **Оригинал и перевод видны взаимно.** На странице «Перевод» блок
  «Последняя реплика» показывает речь пользователя и собеседника с
  переводом; история ведётся в обе стороны.
  *Подтверждение:* runtime — `peer_text` и `text` в одном прогоне,
  `last_out`/`last_in` заполнены; скриншот `shots/live_phase1.png`.
- Фаза 0: сверка состояния и документации выполнена, результаты предыдущих
  исправлений движка перепроверены (78→82 теста, QML, launch).

### Спринт: обратный перевод и выбор установленных моделей

- **Звук собеседника теперь доходит до движка.** `LiveTranslator.send_peer_pcm`
  принимал только ndarray, а `wasapi_loopback` отдаёт bytes: исключение
  глушилось, и перехват речи никогда не работал. Теперь принимаются оба
  формата, ошибка отправки пишется в лог.
  *Подтверждение:* 22.5 с файла → 7 отправок → `peer_text` «Уже хочу есть.».
- **Нарезка речи собеседника на фразы.** `LiveEngine._on_loopback_pcm` копит
  звук и отправляет фразу по паузам (VAD, пауза 0.8 с, максимум 18 с,
  куски по 5 с); раньше в ASR уходил каждый 50-мс блок.
- **Входящий перевод в наушники.** `peer_text` → `incoming_speak` →
  `incoming_chunk` → отдельная очередь и поток наушников; в кабель входящий
  звук не попадает. Тумблер, язык собеседника и громкость — на странице
  «Перевод».
- **Защита от аудиопетли.** Пока играет русская озвучка, захват не
  отправляет фразы (`_incoming_gate_closed` + `loopback.set_speaking`),
  сторожевой таймер 30 с снимает блокировку при сбое движка.
- **Выбор моделей.** Движок отвечает на `models` (установленные ASR/TTS/MT),
  `set_asr` переключает модель распознавания. В настройках показываются
  только реально установленные модели; выбор сохраняется в `ui_settings.json`.
- **Честный отказ без весов.** Если для направления нет модели перевода,
  движок присылает `peer_text` с `missing_mt`, а UI показывает
  «нет модели перевода es->ru…» вместо английского текста в озвучке.
- **Страница «Перевод».** Добавлена в навигацию; раскладка переведена на
  рабочие `Card`-контейнеры (была собрана на `Panel`, который не принимает
  содержимое, и отображалась пустой). Исправлен `LangCombo` —
  `Popup.opened` только для чтения и неверный `modelData.index`.
- **Сохранение языков.** `target_lang`, `peer_lang`, `incoming_on`,
  `incoming_volume`, `asr_model` в `ui_settings.json`.

#### Подтверждение

- `python -m compileall -q app` — OK.
- `python -m unittest discover -s tests -q` — 78 тестов OK (+16 новых).
- `pyside6-qmllint` — 0 ошибок.
- runtime: движок `READY`, входящий канал, озвучка, петля, модели, хоткей,
  мост, настройки; скриншоты `shots/live_sprint2.png`,
  `shots/settings_sprint2.png`.
- Не проверено: реальный звук игры через loopback и реальный голос в
  микрофон; перевод `es/en/it→ru` — нет локальных весов.

### Интеграция Qt-интерфейса с движком (исправления)

- **Состояние движка доходит до UI.** `LiveEngine.attach` подписывает
  `stateChanged`/`errorMessage` на `AppState.syncEngineState/syncEngineError`.
  До этого `appState.engineState` всегда был `STOPPED`, из-за чего «Остановить
  модель» была неактивна, а статус не менялся.
  *Подтверждение:* lifecycle-тест — `LOADING` 0.2 с → `READY` 20.4 с → `STOPPED`.
- **Сигналы без аргументов.** `engineStateChanged` и `engineErrorChanged` были
  объявлены как `Signal(str)`, но эмитились без аргумента → `TypeError` в
  `gui_crash.log` (2026-11-16 11:18:58). Исправлено на `Signal()`.
- **Индикатор уровня микрофона.** Уровень теперь считается в колбэке живого
  входа по логарифмической шкале (−55…0 дБ); раньше читался `recorder.level`,
  который в живом режиме не обновлялся.
  *Подтверждение:* 0.62 → 16 сегментов; синтетика: тишина 0 %, речь 45 %.
- **PTT/непрерывный режим без загруженных моделей.** Микрофон открывается
  всегда (уровень и запись работают), перевод подключается после `READY`,
  в тост пишется предупреждение. Раньше кнопка молча ничего не делала.
- **«Выберите микрофон», хотя микрофон выбран.** `LiveEngine` не получал
  устройство из `AppState`: выбор синхронизируется при `attach` и по
  `devicesChanged`, `AppState.setInDevice/setOutDevice` сразу пушат в движок.
  *Подтверждение:* `live._mic_idx == state.inDevice`, ошибки PTT пусты.
- **Перезапуск после падения движка.** `start()` распознаёт мёртвый процесс
  (`proc.poll()`), EOF stdout очищает `proc`, поэтому повторный старт работает.
  *Подтверждение:* kill процесса → `ERROR` «движок остановился» → `READY` за 22 с.
- **Честная остановка.** `stop()` отправляет `unload` и `quit` до завершения
  процесса (раньше `proc` обнулялся заранее и команды не уходили), затем
  `terminate`/`kill`.
- **Микрофон по умолчанию.** «Переназначение звуковых устр.» / Sound Mapper и
  виртуальные кабели пропускаются при выборе входа — на маппере уровень был
  нулевым. Выбирается реальный микрофон (fifine).
  *Подтверждение:* `inDevice = 1 → «Микрофон (2- fifine Microphone)»`.
- **Громкость голоса** теперь масштабирует синтез (`LiveEngine.setVolume`),
  а не только `mic_gain` моста.
- **История переводов** пополняется из `main.py` по `textReady`/`peerTextReady`
  (раньше это делала неиспользуемая страница `LivePage`).
- **Банк фраз** грузится в конструкторе `AppState` (был пуст до
  `refreshPhrases`); **«Обновить движок»** реально проверяет установку;
  строки лога движка показываются тостами.
- **Состояние `STOPPING`** добавлено в жизненный цикл.

### Документация

- Создан каталог `Documentation/`: README, PRODUCT_SPECIFICATION, ARCHITECTURE,
  FEATURE_PARITY, ROADMAP, TEST_PLAN, CHANGELOG.
- Проведён аудит: Legacy-функции, 74 обращения QML→Python, арность сигналов,
  Git/GitHub, Obsidian (read-only).

### Сборка

- EXE пересобран с исправлениями: `dist/Auraloom.exe` (~316 МБ).
  *Подтверждение:* запуск, окно отвечает, `Qt6Quick.dll` загружен.

## 2026-11-15

- Новый Qt-интерфейс: экраны Главная / Голос / Настройки / История / Фразы,
  дизайн-система (`Card`, `Glow`, `AppButton`, `AppCombo`, `AppSwitch`,
  `AppField`, `AppSlider`, `StatusPill`, `PageTitle`, `Toast`), сайдбар,
  свечение кнопок, тема «тёмное золото».
- Сборка впервые включает PySide6 + QML (`app/auraloom.spec`),
  Qt-интерфейс стал режимом по умолчанию (`--ui-old` — старый Tk).
  *Подтверждение:* `dist/Auraloom.exe`, модули Qt в процессе.

## 2026-11-13

- Языки перевода: ES / EN / OW (олдвест) / IT; перехват речи других игроков
  (loopback), оверлей субтитров отдельным процессом (Win32/GDI) — по заметкам
  Obsidian (`02-РЕШЕНИЯ`, `03-ПОДВОДНЫЕ-КАМНИ`).
- Коммит `bd1691c` «chore: add standalone UI prototype reference».

## 2026-11-12

- Локальный перевод RU→ES через `Helsinki-NLP/opus-mt-ru-es` вместо Google
  endpoint (1768 мс → ~118 мс).
- Хоткеи: VK-код вместо имени, очередь вместо `root.after`, устранена гонка
  первой регистрации.
- Экономия VRAM: `int8_float16` для Whisper; живость интонации 0–3.
- Ветка памяти: `04-МЕТРИКИ` — ECAPA +0.401 для клона, WER 31/31 у Piper.

## 2026-11-11

- Первый рабочий релиз: 31 реплика, озвучка XTTS-v2, серверный ресурс RedM,
  локальный плеер, защита от двух экземпляров, диагностика в EXE.
- Коммит `3c9620a` «chore: исключить installers/ из отслеживания».

## 2026-11-30 (RC3: обратная связь владельца, аудиотракт, Voice Studio)

- **Русский микрофон в непрерывном режиме (P0).** Причина: `_update_duck()`
  не проверял `_cont_on`. Пока движок синтезировал следующую фразу, очередь
  моста пустела и `_busy` был False — на паузе между фразами русский
  возвращался в кабель. Теперь причина заглушки — список `_duck_reasons()`
  (continuous / ptt / ptt_tail / engine_busy / playback / bridge_pending),
  переходы пишутся в `workspace/logs/diagnostics.log`. Тесты: 12.
- **Мониторинг исходящего перевода (P0).** Найдено: при неоткрывшемся
  потоке наушников чанки складывались в `_mon_q`, который никто не читал;
  ошибка не показывалась, а `_pick_monitor_device()` мог молча вернуть None.
  Теперь неудача видна в UI и логе (`monitorStatus`, `monitorStatusText`),
  потерянные чанки считаются (`monitor_dropped`), поток переоткрывается
  раз в 3 с, при отсутствии устройства выводится предупреждение.
- **Профили Voice Studio (P0).** Одна операция `buildProfile(name)`: имя
  создаёт профиль, пустое поле обновляет выбранный. Сборка в фоне, во
  временный файл, с атомарной заменой; при ошибке старый reference цел.
  Конфликт чужого имени не перезаписывает профиль. Поле имени больше не
  игнорируется; без отмеченных записей операция не подменяется «из всех».
- **Список дублей (P1).** Новый `takes_model.TakesModel` (QAbstractListModel):
  отметка меняет роль `selected` одной строки, файловая система не
  пересканируется, список не пересобирается, прокрутка не сбрасывается.
  Метрики длительности кэшируются.
- **Группы по датам (P1).** Заголовок даты показывает количество дублей,
  сворачивает/разворачивает только свою группу; выбранность сохраняется,
  счётчик учитывает скрытые строки.
- **Навигация подсказок (P1).** Добавлены `promptNumber/promptTotal/
  promptCounter`; проверка теперь не только unit-тест, но и offscreen
  QML-проба `tests/qml_rc3_shots.py`, которая читает тексты из отрисованного
  окна и снимает скриншоты 1→2→3, 17→18.
- **Прогресс языкового пакета (P1).** Причина: `pack_install` отправлял
  только START/READY, прогресс моделей в карточку не попадал. Добавлен
  хук прогресса в загрузчике, агрегация по пакету (МБ, %, скорость,
  текущая модель) и карточка с полосой, отменой и повтором.
- **Русский микрофон на Главной (P1).** Переключатель `cableMicOn` рядом с
  PTT и громкостями; применяется сразу на живом мосту, не выключает
  перевод; при выводе не в кабель русский не пускается (защита от петли).
- **Оформление (P2).** Тёмный трек прокрутки Voice Studio задан через
  `ScrollBar.background`; светлый ползунок сохранён.
- **Шумоподавление (исследование).** `Documentation/INVESTIGATIONS/
  NOISE_SUPPRESSION_RC3.md`, стенд `tools/denoise_bench.py` (bypass +
  опциональные RNNoise/DeepFilterNet). В аудиотракт RC3 не включено.
- Проверки: 435 тестов OK (skip 1), compileall, qmllint трёх страниц,
  QML-проба с скриншотами, Release Gate.

### Контрольный аудит RC3 (2026-11-30)

- **Профиль с пробелом в имени.** `buildProfile()` сохранял активным
  введённое имя («1 2 3 4»), а папка называется `1_2_3_4`
  (`studio_paths._safe_name`). После перезапуска комбобокс не находил
  профиль по имени. Теперь активным пишется реальное имя папки; тест
  `test_name_with_spaces_stores_real_folder_name`.
- **Отмена загрузки пакета.** `live_translate.pack_install()` при отмене
  получал `ok=False` и отправлял `pack ERROR`, поэтому карточка после
  «Отменить» показывала ошибку и предлагала повтор. Теперь отмена
  отличается от сбоя (`pack CANCELLED`); тесты
  `PackCancelEvent.test_cancel_reports_cancelled` и
  `test_failure_without_cancel_is_error`.
- **Аудит маршрутов монитора.** Добавлены 3 теста: микрофон не попадает в
  наушники, очередь наушников ограничена, громкость «в наушниках» меняет
  копию перевода, но не уровень в кабеле. Всего в наборе RC3 — 441 тест.

## 2026-12-04 (RC5.4: экспорт, MT, сборка)

- **Экспорт диагностики без Qt Widgets.** `collectReport()` больше не вызывает `QApplication`/`QFileDialog`; отчёт сохраняется в `<workspace>/reports`, результат и путь показываются в GUI, кнопка «Открыть папку» доступна. Ошибки каталога/архива показываются как `export_failed` и не закрывают приложение.
- **MT-цепочка.** Токенизатор и модель проверяются до публикации; публикация атомарна под замком; очистка не оставляет устаревшие ссылки; язык фиксируется на всю операцию. Добавлены безопасные скалярные диагностические поля типа объектов цепочки.
- **Реальный RU->ES проверен:** `Привет, друг` -> `Hola, amigo.`, `Как дела?` -> `¿Cómo estás?`, `Сегодня хорошая погода` -> `Hoy es un buen tiempo.`, `Мне нужно идти домой` -> `Tengo que irme a casa.`
- **Сборка RC5.4:** BUILD -> STAGING -> VERIFY -> ROTATE, `CURRENT`=rc5.4, `PREVIOUS`=rc5.3. Передаточный ZIP: `Auraloom-Test-2026.12.04-RC5.4.zip`, SHA-256 `0b626bb625134f74bf294e009f2b7287d56da28a10cdc2fba5b6b17d96d6deed`.
- Тесты: 629 OK, 1 skip; kit smoke PASS.

## 2026-12-04 (RC5.5: SentencePiece Unicode path, model integrity)

- **D1 SentencePiece и не-ASCII путь.** `model_registry.spm_loadable_path()`
  переводит путь snapshot в ASCII: сначала 8.3-имя через `GetShortPathNameW`,
  затем безопасный staging в `%PUBLIC%\Auraloom\spm_cache`. Токенизаторы
  Marian/mBART/NLLB загружаются через этот путь. Добавлены диагностические
  reason_code: `spm_path_non_ascii`, `spm_path_short_path_unavailable`,
  `spm_file_not_found`, `spm_load_failed`.
- **D2 Проверка целостности.** `disk_size_mb()` учитывает реальные файлы
  snapshot с разрешением симлинков и не считает один физический blob дважды.
- **D4 safetensors.** `REQUIRED_FILES["mt"]` больше не требует
  `pytorch_model.bin`; проверяется любой файл весов `.bin/.safetensors`.
- **D3 Восстановление кэша.** `download_model.py` поддерживает `--force`;
  движок запускает принудительную загрузку при повреждённом snapshot.
- **D5 IPC UTF-8.** Потоки stdin/stdout/stderr переводятся в UTF-8.
- **D6 Прогресс.** Прогресс загрузки считает файлы snapshot, а не только blobs.
- Тесты: `tests/test_spm_unicode_path.py`.
