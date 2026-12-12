import QtQuick
import Auraloom 1.0

/// Переиспользуемая стеклянная поверхность Liquid Glass.
///
/// Материал: общий захват сцены (GlassBackdropSource) → локальное размытие
/// только в пределах поверхности → тонировка по яркости фона → тонкая
/// направленная световая кромка → мягкие блики → тень/глубина → умеренное
/// преломление у кромок. N панелей стоят один захват, потому что текстура
/// общая; каждая панель обрабатывает только свою площадь.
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
    /// Общий источник захвата (GlassBackdropSource).
    property Item backdropSource: null
    readonly property Item backdropItem: backdropSource ? backdropSource.sourceItem : null

    property color tint: "#0E162E"
    property real tintStrength: material === "popover" ? 0.46
                               : material === "nav" ? 0.36
                               : material === "control" ? 0.30 : 0.33
    property real edgeLight: material === "popover" ? 0.95
                          : material === "nav" ? 0.75
                          : material === "control" ? 0.55 : 0.65
    property real specular: material === "popover" ? 0.85
                         : material === "nav" ? 0.60
                         : material === "control" ? 0.45 : 0.55
    property real refraction: material === "popover" ? 7.0
                          : material === "nav" ? 4.0
                          : material === "control" ? 2.0 : 3.0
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
        property vector2d backdropOrigin: {
            if (!root.backdropItem)
                return Qt.vector2d(0, 0)
            var pt = glass.mapToItem(root.backdropItem, 0, 0)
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
        property real tintStrength: root.tintStrength
        property real edgeLight: root.edgeLight
        property real specular: root.specular
        property real refraction: root.refraction
                                  * (root.motionMode === "reduced" ? 0.25 : 1.0)
        property real hover: root.hoverProgress
        property real pressed: root.pressProgress
        property real focusRing: root.activeFocus ? 1.0 : 0.0
        property real quality: root.quality
        property real blurScale: root.blurScale
        property real shadowStrength: root.shadowStrength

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
