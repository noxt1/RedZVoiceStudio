# Liquid Glass: реализация в QML

- Дата: 2026-12-12
- Worktree: `B:\Auraloom-Wave-UI\qml`
- Ветка: `ui/liquid-glass-implementation-2026-12-12`
- База: `b3d8a7a` (docs: reference-derived design tokens)
- Источник значений:
  [ui_design_tokens.json](ui_design_tokens.json),
  [UI_REFERENCE_IMPLEMENTATION_GUIDE.md](UI_REFERENCE_IMPLEMENTATION_GUIDE.md),
  [UI_REFERENCE_MAPPING.md](UI_REFERENCE_MAPPING.md)

## 1. Токены

`Auraloom/Theme.qml` расширен, старые имена сохранены (страницы продолжают
работать):

- поверхности уровня 0–7 (`bg`, `sidebar`, `surface0`…`surfaceActive`,
  `surfaceGlass`, `overlayScrim`);
- границы (`border`, `borderStrong`, `borderFocus`, `borderGlass`,
  `divider`);
- акценты: синий primary, фиолетовый secondary, cyan/mint для аудио,
  `incoming`/`outgoing`;
- статусы и тексты (`textPrimary/Secondary/Muted/Faint/OnAccent`);
- прозрачности стекла, радиусы, отступы, размеры контролов, ширина
  сайдбара 208 (196–224), высота статус-бара 36, hero 96/80;
- тени/свечение и готовые градиенты (`gradAccent`, `gradBrand`, `gradAudio`,
  `gradAppBg`, `gradNavActive`, `gradCard`).

`Auraloom/Motion.qml` дополнен таймингами из гайда: `fast 110`, `base 180`,
`slow 280`, `reveal 420`, `hover 120`, `button 150`, `indicator 140`,
`cardState 190`, `panel 260`, `pageFade 180`, `pageSlide 280`, `startup 450`,
`toastIn/Out`, `ambientDrift 9000`, `pulse 500`, `progressIndeterminate 1100`
и кривые `easeEnter/easeExit/easeMove/easeEmphasis`. `dur()`, `ambient()`,
`reveal()` и режимы Full/Balanced/Reduced сохранены.

## 2. Компоненты

Порядок из задания: `Card`, `Panel`, `AppCard`, `AppButton`, `StatusPill`,
`AppTabs`, `AppTab`, `SideNav`, `SideNavEntry`, `StatusBar`, `HeroBanner`,
`MicOrb`, `WaveBars`, `ModeSegment`, `ModelPipelineCard`, `StartupVeil`.
`Theme`/`Motion`/`MotionReveal`/`Glow`/`NeonWave`/`EngineBadge`/`LogoMark`/
`Toast`/`AppField`/`AppCombo`/`AppSwitch`/`AppSlider`/`LangCombo` также
приведены к системе.

Многослойное стекло: градиент поверхности → 1 px рамка → верхний блик
кромки → боковой отблеск → нижняя внутренняя тень → hover-подсветка →
тонировка состояния. Без backdrop-blur (дорого на каждый делегат);
размытие остаётся только в `Glow` и включается через `Motion.glowOn`.

## 3. Страницы

- `HomePage`: hero 96/80, кнопки 42, hover-анимации плиток и swap.
- `LivePage`: стеклянная PTT-плитка, уровень через `scale` (не `width`),
  статус-пилюли получили реальное состояние (`pillState`, ранее ошибочно
  `state` — свойство `Item.state`).
- `VoicesPage`: выбранный дубль/чекбокс анимированы, hover исправлен
  (`MouseArea.containsMouse` вместо несуществующего `hovered`).
- `ModelsPage`: сегменты и чипы языков на токенах, анимация активного
  сегмента.
- `SettingsPage`: локальная раскладка сохранена; страница уже была на
  токенах и получает новый вид через `Card`/`StatusPill`/`StatSpark`/
  скроллбары.
- `HistoryPage`, `PhrasesPage`: hover-состояния реально работают и плавно
  анимированы; `#hex` заменены на токены.
- `main.qml`: сайдбар 196–224 (208 preferred), пункты 36 + 4, индикатор
  `gradNavActive`, переходы страниц `pageFade`/`pageSlide`.

## 4. Движение по уровням

| Уровень | Что | Токены |
|---|---|---|
| Фон (медленно) | дрейф ambient orb, `NeonWave` | `ambientDrift 9000`, `Motion.backgroundOn` |
| Стеклянные поверхности | блики, hover, границы | `hover 120`, `cardState 190`, `panel 260` |
| Карточки | appear (`shown`), selected, loading, success, error, hover, expand | `cardState 190`, `pulse 500` |
| Интерактивные контролы | кнопки, табы, nav, combo/slider/switch | `button 150`, `indicator 140`, `hover 120` |
| Живые индикаторы | статус-пилюли, dots, progress | `pulse 500`, `progressIndeterminate 1100` |
| Страницы/старт | fade+slide, `StartupVeil` | `pageFade 180`, `pageSlide 280`, `startup 450` |

Все анимации читают реальное состояние: уровень микрофона, состояние
движка, загрузки, записи. `MicOrb`/`WaveBars` останавливают таймер без
активности и без сигнала; индикатор загрузки модели крутится только при
реальной загрузке; при выключенных анимациях или Reduced Motion
`Motion.dur()` возвращает 0/уменьшенное значение. Убраны декоративные полы
уровня и демонстрационный спарклайн (`StatSpark.values` по умолчанию пуст).

## 5. Проверки

| Проверка | Команда | Результат |
|---|---|---|
| qmllint (проектный) | `pyside6-qmllint -I app/qtapp/qml <51 файл>` | **0 errors**, exit 0; 825 warnings — только прежние категории `unqualified` (820), `id-shadows-member` (4), `block-scope-var-declaration` (1). Лог: [qmllint-liquid-glass.log](qmllint-liquid-glass.log) |
| UI-набор | `python tools/run_tests.py ui` | 517 тестов: **515 OK**, 2 FAIL в `test_voice_navigation` — отсутствуют аудио-эталоны подсказок (`prompt_library.audio_path()` → `None`), не связано с QML |
| Offscreen smoke | `python tests/qml_motion_shots.py` | **PASS** (7 разделов, режимы, 1280×840/1600×960) |
| Матрица снимков | `python tests/qml_liquid_glass_shots.py --all-scales` | **PASS**: scale 100 = 63, 125/150/200 = по 21 кадру |

## 6. Скриншоты

Каталог: `shots/liquid-glass/`.

- `scale-100/`: 3 размера × Full/Reduced/Off × 7 вкладок = 63 PNG.
- `scale-125/`, `scale-150/`, `scale-200/`: 3 размера × Full × 7 вкладок =
  по 21 PNG (Reduced/Off сняты на 100 %, движение там уже выключено).

Всего 126 PNG. Имена: `<ширина>x<высота>_<режим>_<вкладка>.png`.

## 7. Что осталось и что не проверено

- `SetupWizard`, `DiscordHelpWindow`, `shot_main.qml` не перестилизованы
  (не входят в семь вкладок; мастер первого запуска вне задачи).
- `SettingsPage` не менял локальную раскладку — только наследует новые
  компоненты и токены.
- `AppTabs`, `Panel`, `SideNav` в живом окне не используются (навигация в
  `main.qml` inline), но приведены к системе.
- Настоящего backdrop-blur нет по задумке: стекло собрано слоями.
- **UNVERIFIED**: человеческая визуальная оценка сходства с референсами,
  ощущение движения, читаемость на реальном железе. Статические мокапы не
  доказывают motion; нужен просмотр владельцем.
