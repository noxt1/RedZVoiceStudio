import QtQuick
import Auraloom 1.0

/// Переиспользуемая стеклянная поверхность Liquid Glass.
///
/// Материал: общий резкий захват сцены (GlassBackdropSource) → преломление у
/// кромок по SDF-нормали и ограниченному закону Снеллиуса → хроматическая
/// дисперсия у кромки → матовая ветка из ТОГО ЖЕ захвата (общий frost,
/// без blur-прохода на панель) → тонировка по яркости фона → тонкая
/// направленная световая кромка → мягкие блики → тень/глубина.
/// N панелей стоят один захват и одну frost-ветку, потому что текстуры общие;
/// каждая панель обрабатывает только свою площадь.
///
/// Иерархия материалов: `material` = nav | panel | popover | control.
/// Чем ближе слой к пользователю, тем плотнее тон и выразительнее оптика.
/// В Reduced оптика дешевле (без хроматического края, меньше разброс),
/// в Off шейдер не рисуется вообще - остаётся читаемая заливка с кромкой.
Item {
    id: root

    // ------------------------------------------------------------------
    // Материал
    // ------------------------------------------------------------------
    /// nav | panel | popover | control
    property string material: "panel"
    property int radius: Theme.radiusCard
    /// Общий источник захвата (GlassBackdropSource): sharp + frost.
    property Item backdropSource: null
    readonly property Item backdropItem: backdropSource ? backdropSource.sourceItem : null

    // Независимые оптические параметры (см. отчёт для пресетов).
    property color tint: "#0E162E"
    property real tintOpacity: material === "popover" ? 0.16
                               : material === "nav" ? 0.12
                               : material === "control" ? 0.09 : 0.11
    property real frostAmount: material === "popover" ? 0.20
                               : material === "nav" ? 0.15
                               : material === "control" ? 0.10 : 0.13
    property real refractStrength: 1.0
    property real refractiveIndex: 1.50
    property real dispersion: 0.28
    property real rimWidth: 1.0
    property real keyLight: 1.0
    property real ambientLight: 0.35
    property real saturation: 1.08
    property real bevelWidth: material === "popover" ? 18
                              : material === "nav" ? 16
                              : material === "control" ? 10 : 14
    property real edgeLight: material === "popover" ? 0.95
                          : material === "nav" ? 0.75
                          : material === "control" ? 0.55 : 0.65
    property real specular: material === "popover" ? 0.85
                         : material === "nav" ? 0.60
                         : material === "control" ? 0.45 : 0.55
    /// Legacy-множитель матовой ветки: 1 = frostAmount, 0 = только sharp.
    property real blurScale: 1.0
    property int shadowMargin: 28
    property real shadowStrength: material === "popover" ? 0.70 : 0.50

    // ------------------------------------------------------------------
    // Локальная реакция материала на состояние
    // ------------------------------------------------------------------
    property bool interactive: false
    property bool hovered: hoverHandler.hovered
    property bool pressed: tapHandler.pressed
    signal clicked()

    default property alias content: contentItem.data

    // ------------------------------------------------------------------
    // Режим движения: Full / Balanced / Reduced / Off
    // ------------------------------------------------------------------
    readonly property string motionMode: !Motion.enabled ? "off" : String(Motion.mode || "full")
    readonly property real quality: motionMode === "full" ? 1.0
                                   : motionMode === "balanced" ? 0.7
                                   : motionMode === "reduced" ? 0.35 : 0.0
    readonly property bool shaderActive: backdropSource !== null
                                         && backdropItem !== null
                                         && motionMode !== "off"

    // Сглаженные состояния: анимируются только дешёвые uniform-ы;
    // размеры эффектов (размытие, площадь) не анимируются.
    property real hoverProgress: 0
    property real pressProgress: 0
    property point pointer: Qt.point(width / 2, height / 3)

    Behavior on hoverProgress {
        NumberAnimation { duration: Motion.dur(Motion.hover); easing.type: Easing.OutCubic }
    }
    Behavior on pressProgress {
        NumberAnimation { duration: Motion.dur(Motion.fast); easing.type: Easing.OutCubic }
    }
    onHoveredChanged: hoverProgress = hovered ? 1 : 0
    onPressedChanged: pressProgress = pressed ? 1 : 0

    activeFocusOnTab: interactive
    Accessible.role: interactive ? Accessible.Button : Accessible.NoRole
    Accessible.focusable: interactive

    Keys.onSpacePressed: if (root.interactive) root.activateFromKeyboard()
    Keys.onReturnPressed: if (root.interactive) root.activateFromKeyboard()

    function activateFromKeyboard() {
        root.clicked()
        root.pressProgress = 1
        keyboardPressTimer.restart()
    }
    Timer {
        id: keyboardPressTimer
        interval: 120
        onTriggered: root.pressProgress = 0
    }

    HoverHandler {
        id: hoverHandler
        onPointChanged: root.pointer = point.position
    }
    TapHandler {
        id: tapHandler
        onTapped: root.clicked()
    }

    // ------------------------------------------------------------------
    // Шейдерный слой материала (только когда захват доступен и эффекты вкл.)
    // ------------------------------------------------------------------
    ShaderEffect {
        id: glass
        anchors.fill: parent
        anchors.margins: -root.shadowMargin
        visible: root.shaderActive

        property variant backdrop: root.backdropSource
                                   ? root.backdropSource.captureTexture : null
        property variant frostBackdrop: root.backdropSource
                                        ? root.backdropSource.frostTexture : null
        property vector2d backdropOrigin: {
            if (!root.backdropItem)
                return Qt.vector2d(0, 0)
            // Именно поверхность (root), а не ShaderEffect с тенью: p в шейдере
            // отсчитывается от угла поверхности, а не от внешнего края тени.
            var pt = root.mapToItem(root.backdropItem, 0, 0)
            var off = root.backdropSource.captureOrigin
            return Qt.vector2d(pt.x - off.x, pt.y - off.y)
        }
        property vector2d backdropSize: {
            if (!root.backdropItem)
                return Qt.vector2d(1, 1)
            var sz = root.backdropSource.captureSize
            return Qt.vector2d(Math.max(1, sz.width), Math.max(1, sz.height))
        }
        property vector2d surfaceSize: Qt.vector2d(root.width, root.height)
        property vector2d pointer: Qt.vector2d(root.pointer.x, root.pointer.y)
        property real margin: root.shadowMargin
        property real radius: root.radius
        property color tint: root.tint
        property real tintStrength: root.tintOpacity
        property real edgeLight: root.edgeLight
        property real specular: root.specular
        property real refraction: root.refractStrength
                                  * (root.motionMode === "reduced" ? 0.25 : 1.0)
        property real hover: root.hoverProgress
        property real pressed: root.pressProgress
        property real focusRing: root.activeFocus ? 1.0 : 0.0
        property real quality: root.quality
        property real blurScale: root.blurScale
        property real shadowStrength: root.shadowStrength
        property real frostAmount: root.frostAmount
        property real refractiveIndex: root.refractiveIndex
        property real dispersion: root.dispersion
        property real rimWidth: root.rimWidth
        property real keyLight: root.keyLight
        property real ambientLight: root.ambientLight
        property real saturation: root.saturation
        property real bevelWidth: root.bevelWidth

        // Предкомпилированный .qsb: runtime-сборка шейдеров ShaderEffect
        // в этом окружении молча не работает (проверено). Исходник и команда
        // сборки - shaders/liquidglass.frag.
        fragmentShader: "shaders/liquidglass.frag.qsb"
    }

    // ------------------------------------------------------------------
    // Читаемый фолбэк: Off, нет захвата или нет RHI-эффектов.
    // ------------------------------------------------------------------
    Rectangle {
        anchors.fill: parent
        visible: !root.shaderActive
        radius: root.radius
        // Плотнее стеклянной заливки: fallback обязан держать текст читаемым
        // поверх любого контента, а не имитировать прозрачность.
        gradient: Gradient {
            GradientStop { position: 0.0; color: "#F0101830" }
            GradientStop { position: 1.0; color: "#E60B1126" }
        }
        border.width: 1
        border.color: root.activeFocus ? Theme.accent
                                        : (root.hovered ? Theme.borderStrong : Theme.border)

        GlassEdge { anchors.fill: parent }
    }

    // ------------------------------------------------------------------
    // Содержимое: текст и контролы остаются резкими над стеклом.
    // ------------------------------------------------------------------
    Item {
        id: contentItem
        anchors.fill: parent
    }
}
