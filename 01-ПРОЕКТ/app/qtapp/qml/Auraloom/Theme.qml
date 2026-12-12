pragma Singleton

import QtQuick

/// Дизайн-система Auraloom — Liquid Glass 2026-12.
///
/// Один источник правды для цвета, типографики, отступов, радиусов,
/// уровней поверхностей и токенов движения. Значения взяты из
/// Documentation/UI_REFERENCE_2026-12-12/ui_design_tokens.json
/// (сине-доминантная палитра, измеренная по трём owner-approved референсам).
/// Страницы и компоненты читают токены; собственных палитр быть не должно.
QtObject {
    id: theme

    // ------------------------------------------------------------------
    // Поверхности (уровни 0…7)
    // ------------------------------------------------------------------
    readonly property color bg:            "#060A18"   // level 0: canvas
    readonly property color bgDeep:        "#03050E"
    readonly property color bgGlow:        "#0B1230"   // ambient blue
    readonly property color sidebar:       "#080D1F"   // level 1: chrome
    readonly property color statusBar:     "#070B1A"
    readonly property color surface0:      "#0B1126"   // level 2: panel
    readonly property color surface1:      "#101830"   // level 3: glass
    readonly property color surface2:      "#16203E"   // level 4: raised
    readonly property color surface3:      "#1D2A4E"   // level 5: active
    readonly property color surfaceHover:  "#24345C"   // level 6
    readonly property color surfaceActive: "#2C3F6E"   // level 7
    readonly property color surfaceGlass:  "#101830"
    readonly property color overlayScrim:  "#B3030612"

    // ------------------------------------------------------------------
    // Границы
    // ------------------------------------------------------------------
    readonly property color border:        "#1E2A4A"
    readonly property color borderStrong:  "#2C3D63"
    readonly property color borderFocus:   "#4F6BF0"
    readonly property color borderGlass:   "#24FFFFFF"   // 14% white top edge
    readonly property color divider:       "#1A2440"

    // ------------------------------------------------------------------
    // Палитра: синий primary, фиолетовый secondary, cyan/mint — аудио
    // ------------------------------------------------------------------
    readonly property color accent:        "#4F6BF0"
    readonly property color accentPrimaryFill: "#5E78FF"  // AA 5.31:1 с accentInk
    readonly property color accentBright:  "#7A8DFF"
    readonly property color accentDeep:    "#1E2C74"
    readonly property color accentInk:     "#05081A"
    readonly property color accentCyan:    "#52DAFE"
    readonly property color accentBlue:    "#4F6BF0"
    readonly property color accentPurple:  "#8B54EF"
    readonly property color accentMint:    "#28C67C"

    // плитки-иконки на карточках
    readonly property color accentTile:    "#101A38"

    readonly property color incoming:      "#52DAFE"
    readonly property color incomingDeep:  "#0E5A73"
    readonly property color outgoing:      "#8B54EF"
    readonly property color outgoingDeep:  "#3B1F66"

    // ------------------------------------------------------------------
    // Статусы
    // ------------------------------------------------------------------
    readonly property color success:       "#2AC45A"
    readonly property color successDeep:   "#0E3D22"
    readonly property color warning:       "#F09628"
    readonly property color warningDeep:   "#4A2A08"
    readonly property color danger:        "#E06B5A"
    readonly property color dangerDeep:    "#4A1712"
    readonly property color info:          "#52DAFE"
    readonly property color idle:          "#737D9C"

    readonly property color successTile:   "#0E2A1C"
    readonly property color dangerTile:    "#2A1216"

    // ------------------------------------------------------------------
    // Текст
    // ------------------------------------------------------------------
    // Контраст на стекле проверен tools-скриптом tests/ui_contrast_audit.py:
    // textMuted >= 5.0:1 и textFaint >= 4.5:1 на всех реальных поверхностях
    // (раньше было 4.29 / 1.86 на control/input fill). Тёмная палитра не даёт
    // держать два тусклых уровня далеко друг от друга и проходить AA - faint
    // остаётся самым тусклым, иерархия держится размером и назначением.
    readonly property color textPrimary:   "#E8ECFA"
    readonly property color textSecondary: "#AAB2D0"
    readonly property color textMuted:     "#7E89AB"
    readonly property color textFaint:     "#7781A1"
    readonly property color textOnAccent:  "#05081A"
    readonly property color textInverse:   "#060A18"

    // ------------------------------------------------------------------
    // Прозрачности стекла
    // ------------------------------------------------------------------
    // Иерархия материалов: чем ближе элемент к пользователю, тем плотнее.
    // Альфа относится к заливке поверхности, а не ко всему элементу
    // (opacity всего элемента гасит ещё и текст с рамкой).
    readonly property real glassMain:      0.62   // основная поверхность страницы
    readonly property real glassCard:      0.56   // вложенная карточка
    readonly property real glassNested:    0.46   // карточка в карточке
    readonly property real glassControl:   0.40   // панель управления
    readonly property real glassInput:     0.34   // поле ввода
    readonly property real glassSegment:   0.42   // сегментный переключатель
    readonly property real glassActive:    0.58   // активная кнопка/сегмент
    readonly property real glassIndicator: 0.52   // плавающий индикатор

    // Готовые полупрозрачные заливки (#AARRGGBB): стекло над фоном.
    readonly property color glassTop:       "#9E101830"
    readonly property color glassBottom:    "#8A0B1126"
    readonly property color glassPanelTop:  "#8C101830"
    readonly property color glassPanelBottom: "#730B1126"
    readonly property color glassControlFill: "#6616203E"
    readonly property color glassInputFill:   "#5716203E"
    readonly property color glassActiveFill:  "#992A3A8F"
    readonly property color glassHighlight: "#1FFFFFFF"
    readonly property color glassReflection: "#14FFFFFF"

    readonly property real glassCardOpacity:     0.85
    readonly property real glassPanelOpacity:    0.92
    readonly property real borderSubtleOpacity:   0.10
    readonly property real borderGlassTopOpacity: 0.14
    readonly property real hoverOverlayOpacity:   0.06
    readonly property real pressedOverlayOpacity: 0.10
    readonly property real disabledOpacity:       0.45
    readonly property real glowOpacity:           0.50
    readonly property real pillOpacity:           0.90
    readonly property real scrimOpacity:          0.70

    // ------------------------------------------------------------------
    // Типографика
    // ------------------------------------------------------------------
    readonly property string fontFamily: "Segoe UI Variable Display"
    readonly property string fontFamilyText: "Segoe UI Variable Text"
    readonly property string fontFamilyMono: "Cascadia Mono"
    readonly property string fontFamilyBrand: "Segoe UI Variable Display"

    readonly property int fontDisplay: 34
    readonly property int fontTitle:   24
    readonly property int fontH1:      19
    readonly property int fontH2:      16
    readonly property int fontBody:    14
    readonly property int fontSmall:   12
    readonly property int fontTiny:    11

    readonly property int weightRegular:  400
    readonly property int weightMedium:   500
    readonly property int weightSemiBold: 600
    readonly property int weightBold:     700

    readonly property real fontDisplayPx: fontDisplay * 1.34
    readonly property real fontTitlePx:   fontTitle * 1.34
    readonly property real fontH1Px:      fontH1 * 1.34
    readonly property real fontH2Px:      fontH2 * 1.34
    readonly property real fontBodyPx:    fontBody * 1.34
    readonly property real fontSmallPx:   fontSmall * 1.34
    readonly property real fontTinyPx:    fontTiny * 1.34

    // межбуквенные интервалы из токенов
    readonly property real letterSpacingBrand: 0.4
    readonly property real letterSpacingNav:   0.2
    readonly property real letterSpacingCaps:  1.4

    // ------------------------------------------------------------------
    // Отступы
    // ------------------------------------------------------------------
    readonly property int spaceXXS: 4
    readonly property int spaceXS:  8
    readonly property int spaceSM:  12
    readonly property int spaceMD:  16
    readonly property int spaceLG:  24
    readonly property int spaceXL:  32
    readonly property int spaceXXL: 48

    readonly property int pageGap:        14
    readonly property int pageGapCompact: 10
    readonly property int rowGap:         8
    readonly property int sectionGap:     24
    readonly property int cardPadding:    20
    readonly property int cardPaddingCompact: 16
    readonly property int innerPadding:   12

    // ------------------------------------------------------------------
    // Радиусы
    // ------------------------------------------------------------------
    readonly property int radiusWindow: 20
    readonly property int radiusCard:   16
    readonly property int radiusInner:  12
    readonly property int radiusControl: 10
    readonly property int radiusPill:   999
    readonly property int radiusOrb:    999

    // ------------------------------------------------------------------
    // Размеры и раскладка
    // ------------------------------------------------------------------
    readonly property int sidebarWidth:      208   // preferred; range 196…224
    readonly property int sidebarWidthMin:   196
    readonly property int sidebarWidthMax:   224
    readonly property int statusBarHeight:   36
    readonly property int navItemHeight:     36
    readonly property int navItemSpacing:    4
    readonly property int navIconSize:       20
    readonly property int navHPadding:       16
    readonly property int navIndicatorRadius: 10

    readonly property int pageMargin:        20
    readonly property int pageMarginCompact: 14

    readonly property int buttonHeight:        42
    readonly property int buttonHeightCompact: 32
    readonly property int buttonHeightSmall:   28
    readonly property int pillHeight:          26
    readonly property int pillHeightCompact:   22
    readonly property int tabsHeight:          44
    readonly property int switchWidth:         44
    readonly property int switchHeight:        24
    readonly property int sliderTrackHeight:   6

    readonly property int heroHeight:        96
    readonly property int heroHeightCompact: 80
    readonly property int micOrbMax:          320
    readonly property int engineBadgeHeight:  104

    // ------------------------------------------------------------------
    // Тени и свечение
    // ------------------------------------------------------------------
    readonly property int shadowCardBlur:      16
    readonly property int shadowCardOffsetY:   4
    readonly property real shadowCardOpacity:  0.35
    readonly property color shadowColor:        "#02030A"
    readonly property int shadowPopoverBlur:   24
    readonly property int shadowPopoverOffsetY: 8
    readonly property real shadowPopoverOpacity: 0.45

    readonly property int glowButtonSpread: 8
    readonly property real glowButtonIntensity: 0.4
    readonly property real glowButtonHighlighted: 0.7
    readonly property int glowNavSpread: 9
    readonly property real glowNavIntensity: 0.5
    readonly property real glowOrbIntensity: 0.35
    readonly property real glowOrbHalo: 0.35
    readonly property int ambientOrbSize: 520
    readonly property real ambientOrbOpacity: 0.16
    readonly property int ambientDriftMs: 9000
    readonly property int glowBlurMax: 48

    // ------------------------------------------------------------------
    // Готовые градиенты
    // ------------------------------------------------------------------
    // основной акцент: синий -> фиолетовый -> циан
    readonly property var gradAccent: Gradient {
        GradientStop { position: 0.0; color: theme.accent }
        GradientStop { position: 0.55; color: theme.accentPurple }
        GradientStop { position: 1.0; color: theme.accentCyan }
    }

    // активные сегменты/чипы: светлее основного градиента, чтобы тёмная
    // подпись accentInk держала AA на каждом стопе (6.03 / 5.72 / 13.36:1)
    readonly property var gradAccentChip: Gradient {
        GradientStop { position: 0.0; color: "#6B84FF" }
        GradientStop { position: 0.55; color: "#A06BFF" }
        GradientStop { position: 1.0; color: "#6FE3FF" }
    }

    // логотип: светлее к левому краю
    readonly property var gradBrand: Gradient {
        GradientStop { position: 0.0; color: theme.accentBright }
        GradientStop { position: 0.5; color: theme.accentPurple }
        GradientStop { position: 1.0; color: theme.accentCyan }
    }

    readonly property var gradIncoming: Gradient {
        GradientStop { position: 0.0; color: theme.incoming }
        GradientStop { position: 1.0; color: theme.incomingDeep }
    }

    readonly property var gradSuccess: Gradient {
        GradientStop { position: 0.0; color: theme.success }
        GradientStop { position: 1.0; color: theme.successDeep }
    }

    readonly property var gradDanger: Gradient {
        GradientStop { position: 0.0; color: theme.danger }
        GradientStop { position: 1.0; color: theme.dangerDeep }
    }

    // аудио: cyan -> mint (только для реального уровня)
    readonly property var gradAudio: Gradient {
        GradientStop { position: 0.0; color: theme.accentCyan }
        GradientStop { position: 1.0; color: theme.accentMint }
    }

    readonly property var gradAppBg: Gradient {
        GradientStop { position: 0.0; color: theme.bgGlow }
        GradientStop { position: 0.5; color: "#070B1A" }
        GradientStop { position: 1.0; color: theme.bgDeep }
    }

    // активный пункт навигации: сине-индиговая пилюля
    readonly property var gradNavActive: Gradient {
        GradientStop { position: 0.0; color: "#2A3A8F" }
        GradientStop { position: 1.0; color: "#1A2350" }
    }

    // карточка: стекло — светлее сверху
    readonly property var gradCard: Gradient {
        GradientStop { position: 0.0; color: theme.cardTop }
        GradientStop { position: 1.0; color: theme.cardBottom }
    }

    // Стеклянная карточка: полупрозрачная, светлее сверху. Тёмный фон
    // просвечивает, а верхняя кромка ловит свет.
    readonly property color cardTop:    "#9E101830"
    readonly property color cardBottom: "#8A0B1126"
}
