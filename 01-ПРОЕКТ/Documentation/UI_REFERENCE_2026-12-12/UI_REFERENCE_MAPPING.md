# UI reference mapping

Reference element → target QML component/page for the seven Auraloom tabs.
Documentation only; no QML was edited in this stream.

- Worktree: `B:\Auraloom-Wave-UI\design`, branch `ui/design-system-2026-12-12`, base `2e292a8`
- Tokens: [`ui_design_tokens.json`](ui_design_tokens.json)
- Implementation guide: [`UI_REFERENCE_IMPLEMENTATION_GUIDE.md`](UI_REFERENCE_IMPLEMENTATION_GUIDE.md)

## 1. Mandatory reference sources

1. `C:\Users\cyril\Downloads\a_sleek_dark_modern_ui_mockup_of_the_auraloom_de.png`
2. `C:\Users\cyril\Downloads\a_dark_glossy_modern_app_ui_mockup_collage_for.png`
3. `C:\Users\cyril\Downloads\a_sleek_dark_futuristic_desktop_app_ui_montage_for.png`

All three are 1536x1024 3:2 mockup boards with Russian UI text (confirmed by
Windows OCR, `ru` engine). They are collages of several screens, so individual
coordinates are approximate even where measured. The originals stay where they
are; paths and SHA-256 are recorded in the token metadata.

## 2. Reference navigation vs the app's seven sections

OCR of the references finds these sidebar labels: Главная, Перевод, Модели,
Голос, Аудио, Диагностика, Настройки, and О приложении in secondary navigation.
The app has seven sections in `main.qml`: home, live, voices, models, settings,
history, phrases. Reconciliation:

| Reference label | App section | Note |
|---|---|---|
| Главная | `home` | direct |
| Перевод | `live` | direct |
| Модели | `models` | direct |
| Голос | `voices` | direct |
| Аудио | `settings` (devices/audio section) | no separate tab today |
| Диагностика | `settings` (diagnostics section) | no separate tab today |
| Настройки | `settings` | direct |
| О приложении | `settings` (about/version area) | version also in `StatusBar` |
| История (cards in boards) | `history` | reference shows history blocks, not always a nav item |
| Фразы / банк фраз (cards in boards) | `phrases` | same |

Decision for the QML Engineer: keep seven tabs unless the owner asks for
Audio/Diagnostics/About to become separate sections. Map them to
`SettingsPage` sections meanwhile.

## 3. Global shell

| Reference element (evidence) | Target QML | Action | Confidence |
|---|---|---|---|
| Left nav rail with logo + labels (OCR: Главная/Перевод/Модели/Голос/Аудио/Диагностика/Настройки at x≈4.4-4.8 % width) | `main.qml` sidebar + inline nav Repeater; reusable `Auraloom/SideNav.qml`, `SideNavEntry.qml` | Keep structure; set sidebar 208 px preferred; 36 px items; consolidate on SideNav or document the inline nav as canonical | HIGH |
| Active nav pill with blue gradient/glow | `main.qml` `navIndicator` + `Theme.gradNavActive` | Recolour to blue ramp; keep 180 ms indicator motion | HIGH |
| Engine card at rail bottom (OCR: Stage6, v…, engine host) | `Auraloom/EngineBadge.qml` | Keep; align to new surface ladder | HIGH |
| Bottom status line (OCR: «Все системы в порядке», version, 12:…, CPU) | `Auraloom/StatusBar.qml` | Keep 36-38 px; mono version; centered state; right audio route | HIGH |
| Startup/branding veil with logo and status rows | `Auraloom/StartupVeil.qml` | Keep; use `appBackground` + halo 0.14-0.35 | HIGH |
| Page transition fade + slide | `main.qml` `enterPage()` + `Auraloom/MotionReveal.qml` | Keep; durations from `Motion` | HIGH |
| Toasts/errors | `Toast.qml` | Keep | HIGH |
| Glass cards with 1 px border and top highlight | `Auraloom/Card.qml`, `Panel.qml`, `AppCard.qml` | Use `card` gradient + `borderGlass` top edge | HIGH |

## 4. Home (`pages/HomePage.qml`, section `home`)

| Reference element (evidence) | Target QML | Action | Confidence |
|---|---|---|---|
| Hero banner: logo, Auraloom, tagline, waves, «Готов к работе» pill (OCR h=24-28 px) | `Auraloom/HeroBanner.qml` + `StatusPill.qml` | Keep 96/80 px height; title on one line; status pill right | HIGH |
| Live-translation card with big orb, level, state, primary action | `HomePage` live card + `MicOrb.qml`, `WaveBars.qml`, `LevelMeter.qml` | Keep; orb cyan→mint; no decorative level floor | HIGH |
| Quality mode segmented control (OCR: Balanced) | `Auraloom/ModeSegment.qml` | Keep; compact variant in header | HIGH |
| Translation direction (from/to language) | `HomePage` + `LangCombo.qml` / `AppCombo.qml` | Keep compact labels (ES/EN/IT), full names in the popup | HIGH |
| Active model line (OCR: «Активная модель», «Zonos3-Mini • Prefix Streaming», «Переключить») | `HomePage` model status block + `StatusPill` | Keep; one-line ASR·MT·TTS status with dots | HIGH |
| Latency / memory / stream metrics (OCR: «Задержка», «Память (…МБ)», «Поток», 32 мс, 2.1 ГБ, 60 FPS) | `Auraloom/StatSpark.qml` inside HomePage/LivePage | Keep three compact stat tiles | MEDIUM |
| Recent activity / history (OCR: «Свежие переводы», timestamps) | `HomePage` history block + `historyModel`; deep link to `HistoryPage` | Keep; card rows with time + text + clear | HIGH |
| Quick actions (OCR: «Быстрые действия», «Настройки», «История»…) | `HomePage` quick-action tiles → `page.navigate(key)` | Keep four tiles: models/languages/settings/diagnostics | HIGH |
| System status card (OCR: Engine, IPC3, «Модули», «Подключен») | `EngineBadge` in the rail and/or `SettingsPage` diagnostics | Do not duplicate: rail badge is the compact view | MEDIUM |
| Footer brand block (OCR: 38 px «Auraloom», tagline) | `StatusBar`/brand mark; no new footer needed | Treat as branding board element, not an app widget | LOW |

## 5. Live translation (`pages/LivePage.qml`, section `live`)

| Reference element (evidence) | Target QML | Action | Confidence |
|---|---|---|---|
| Two-way conversation panel with outgoing/incoming lines | `LivePage` transcript + `LevelMeter` | Keep; use `incoming` cyan and `outgoing` purple tokens | HIGH |
| Mic level and peer level | `Auraloom/WaveBars.qml`, `WaveformVisualizer.qml` | Keep real-signal-only rule | HIGH |
| TTS mode pill (Full/Prefix) | `LivePage` + `StatusPill` | Keep; state from the engine, not decoration | HIGH |
| Language direction + swap | `LangCombo` / direction control | Keep | HIGH |
| Session metrics (latency, queue, chunks) | `LivePage` metric rows + `StatSpark` | Keep compact mono numbers | MEDIUM |
| «Начать перевод» primary button | `Auraloom/AppButton.qml` | Blue fill, glow only in Full motion | HIGH |
| Engine caption/status line | `StatusPill` + `StatusBar` | Keep | HIGH |

## 6. Voice Studio (`pages/VoicesPage.qml`, section `voices`)

| Reference element (evidence) | Target QML | Action | Confidence |
|---|---|---|---|
| Two orbs (microphone + translated voice) with exchange arrows | `VoicesPage` + `MicOrb.qml` (second instance) | Keep two-orb composition; no decorative levels | HIGH |
| Wave strips under the orbs | `WaveBars.qml` / `WaveformVisualizer.qml` | Keep | HIGH |
| Mode list with description (OCR: Expressive/Natural) | `VoicesPage` mode panel + `AppCombo` | Keep; selected row uses surface3 | HIGH |
| Active models tiles | `VoicesPage` model tiles + `StatusPill` | Keep ASR/MT/TTS tiles | HIGH |
| Statistics: latency to sound, RAM, VRAM, sparkline | `VoicesPage` stats + `StatSpark` | Keep; mono numbers | HIGH |
| Voice profile / sample cards (OCR: «Голосовой профиль», names) | `VoicesPage` profile list + `AppButton` | Keep; card per profile with select/compare | HIGH |
| Record / build-reference controls | `VoicesPage` + `AppButton`, `AppSwitch` | Keep; recording state uses danger/red dot | HIGH |
| Prompt navigation (18 prompts) | `VoicesPage` prompt list | Keep compact rows (measured dense row pitch) | HIGH |

## 7. Models (`pages/ModelsPage.qml`, section `models`)

| Reference element (evidence) | Target QML | Action | Confidence |
|---|---|---|---|
| Tabs ASR / MT / TTS / language packs (OCR: ASR, MT, TTS, «Высококачественный TTS…») | `Auraloom/AppTabs.qml` + `AppTab.qml` | Keep four tabs; height 44 | HIGH |
| Model cards with name/version/size/hash/status | `ModelsPage` model cards + `StatusPill` | Keep metadata rows in mono; title in body/h2 | HIGH |
| Install/verify pipeline stages (OCR: «Подготовка к закачке», «Скачивание», «Проверка SHA-256», «Распаковка», «Установка», «Инициализация») | `Auraloom/ModelPipelineCard.qml` + `StepProgress.qml` | Keep 10 stages and honest unknown states | HIGH |
| Progress bars and percentages | `ModelPipelineCard` + `Theme.gradAccent` | Use accent gradient; indeterminate only when the engine gave no size | HIGH |
| Right column: model status, active model, memory | `ModelsPage` right column + `Panel.qml` | Keep | HIGH |
| Quick actions: check, download, clear cache | `ModelsPage` + `AppButton` | Keep | HIGH |
| Language-pack rows with flags/status | `ModelsPage` packs tab + `StatusPill` | Keep | HIGH |
| «Добавить модель» / «Детали» actions | `AppButton` / `AppIconButton` | Keep | HIGH |
| Downloads counter (OCR: «Загрузки (1)», «Активна») | `ModelsPage` download queue + `ModelPipelineCard` | Keep queue summary | HIGH |

## 8. Settings (`pages/SettingsPage.qml`, section `settings`)

| Reference element (evidence) | Target QML | Action | Confidence |
|---|---|---|---|
| Settings overview with section cards (OCR: «Общие настройки», «Автозапуск», «Проверять обновления», «Язык интерфейса», «Тема оформления») | `SettingsPage` general section + `AppSwitch`, `AppCombo` | Keep; group into cards with section titles | HIGH |
| Audio section (OCR: «Устройства и звук», «Устройство входа/выхода», «Шумоподавление», «Эхоподавление», «Автоматическая регулировка») | `SettingsPage` devices/audio section + `AppCombo` | Keep; this is where the reference «Аудио» tab maps | HIGH |
| Voice/engine parameters (OCR: «Параметры голоса», «Скорость», «Тестировать голос») | `SettingsPage` voice section + `AppSlider`, `AppButton` | Keep | HIGH |
| Diagnostics (OCR: «Диагностика», «Мониторинг», «Журнал событий», «Проверить снова», engine/IPC/modules rows) | `SettingsPage` diagnostics section + `Panel` | Keep; compact mono rows; log list bounded | HIGH |
| Motion controls (Full Motion/Balanced/Reduced, speed) | `SettingsPage` + `Auraloom/Motion.qml` | Keep existing settings contract | HIGH |
| UI sounds volume/mute | `SettingsPage` + `ui_sound` | Keep | HIGH |
| Language of interface / theme | `SettingsPage` + `AppCombo` | Keep | HIGH |
| Right column: devices, cable and engine | `SettingsPage` right column | Keep; cable state cyan/muted | HIGH |
| «О приложении» | `SettingsPage` about block + `StatusBar` version | Keep version in the status bar | MEDIUM |

## 9. History (`pages/HistoryPage.qml`, section `history`)

| Reference element (evidence) | Target QML | Action | Confidence |
|---|---|---|---|
| History cards with direction, source/translated text, time | `HistoryPage` list + `Theme.incoming/outgoing` | Keep; card surface0/1 alternating? Use one level. | HIGH |
| Summary block | `HistoryPage` summary `Panel` | Keep | HIGH |
| Export JSON / TXT | `HistoryPage` + `AppButton` | Keep | HIGH |
| Clear/delete actions | `HistoryPage` + `AppIconButton` / `AppButton` | Keep; danger tint for destructive action | HIGH |
| Playback of a past entry | `HistoryPage` + audio action | Keep cyan audio icon | MEDIUM |

## 10. Phrases (`pages/PhrasesPage.qml`, section `phrases`)

| Reference element (evidence) | Target QML | Action | Confidence |
|---|---|---|---|
| Phrase bank cards (es source / ru translation) | `PhrasesPage` list + `Card.qml` | Keep card per phrase | HIGH |
| Select, speak, copy actions | `AppButton` / `AppIconButton` + cyan audio icon | Keep | HIGH |
| Add/edit phrase form | `PhrasesPage` form + `AppField`, `AppCombo` | Keep; fields use surface1 wells | HIGH |
| Custom-phrases persistence | `AppState` custom phrases (no UI token change) | Keep | HIGH |
| Search/filter | `AppField` | Keep if present; otherwise propose as P2 | MEDIUM |

## 11. Components touched by the redesign

`Theme.qml`, `Motion.qml` (tokens only) and then, in order of visual impact:
`Card.qml`, `Panel.qml`, `AppCard.qml`, `AppButton.qml`, `StatusPill.qml`,
`AppTabs.qml`/`AppTab.qml`, `SideNavEntry.qml`, `StatusBar.qml`,
`HeroBanner.qml`, `MicOrb.qml`, `WaveBars.qml`, `ModeSegment.qml`,
`ModelPipelineCard.qml`, `StartupVeil.qml`, `MotionReveal.qml`. Pages follow
per-tab.

## 12. Open points / UNVERIFIED

- Human visual comparison of any implemented screen against the references:
  **UNVERIFIED** (no owner review in this stream).
- Exact sidebar width: measured edge candidate 0.130, OCR nav text 0.044-0.048;
  token uses 208 px (0.13 at 1600) with a 196-224 range.
- Whether the mockups intend Audio/Diagnostics/About as separate tabs: the OCR
  shows them in the rail, but the app currently has seven sections. Owner
  decision needed; mapping above keeps them inside Settings.
- Per-page assignment inside the collages is inferred from OCR labels and the
  current page structure - MEDIUM confidence at best without a human looking at
  each board.
