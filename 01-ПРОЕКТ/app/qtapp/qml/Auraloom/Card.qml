import QtQuick
import Auraloom 1.0

/// Карточка Liquid Glass: многослойное стекло на неоновом фоне.
///
/// Слои: градиентная поверхность → 1 px рамка → верхний блик кромки →
/// боковой отблеск → нижняя тень → hover-подсветка → тонировка состояния.
/// Всё движение управляется Motion, поэтому Reduced Motion и «без анимаций»
/// отключают его автоматически.
Item {
    id: root

    default property alias content: holder.data

    property int padding: Theme.cardPadding
    property int cornerRadius: Theme.radiusCard
    property color topColor: Theme.cardTop
    property color bottomColor: Theme.cardBottom
    property color borderColor: Theme.border
    property real borderWidth: 1

    // ---- Liquid Glass state API (опционально; состояние приходит извне) ----
    /// Hover-отклик включён по умолчанию: это реальное положение курсора,
    /// а не имитация клика. Статичную карточку можно отключить interactive: false.
    property bool interactive: true
    property bool hovered: false
    property bool selected: false
    /// "" | "loading" | "success" | "error" — только реальное состояние.
    property string surfaceState: ""
    property bool expanded: true
    property bool shown: true

    readonly property bool hoverActive: root.interactive
                                         && (root.hovered || hoverHandler.hovered)
    readonly property color effectiveBorder: root.surfaceState === "error" ? Theme.danger
                                           : root.surfaceState === "success" ? Theme.success
                                           : root.surfaceState === "loading" ? Theme.accentCyan
                                           : root.selected ? Theme.accent
                                           : root.hoverActive ? Theme.borderStrong
                                           : root.borderColor
    readonly property color stateTint: root.surfaceState === "error" ? Theme.danger
                                     : root.surfaceState === "success" ? Theme.success
                                     : root.surfaceState === "loading" ? Theme.accentCyan
                                     : root.selected ? Theme.accent : Theme.accentBright

    opacity: root.shown ? 1.0 : 0.0
    scale: root.hoverActive ? 1.004 : 1.0

    Behavior on opacity {
        NumberAnimation {
            duration: Motion.reveal(Motion.base)
            easing.type: Easing.OutCubic
        }
    }
    Behavior on scale {
        NumberAnimation {
            duration: Motion.dur(Motion.hover)
            easing.type: Easing.OutCubic
        }
    }

    // Наблюдатель hover: не перехватывает клики у детей.
    HoverHandler { id: hoverHandler }

    // Пульс тонировки при реальной загрузке (не декоративный таймер).
    property real loadingPulse: 0.5
    SequentialAnimation on loadingPulse {
        running: root.surfaceState === "loading" && Motion.enabled
        loops: Animation.Infinite
        NumberAnimation { to: 1.0; duration: Motion.dur(Motion.pulse); easing.type: Easing.InOutSine }
        NumberAnimation { to: 0.35; duration: Motion.dur(Motion.pulse); easing.type: Easing.InOutSine }
        // сброс к нейтральному значению, чтобы пульс не застыл на 0.35
        onStopped: root.loadingPulse = 0.5
    }

    // ---- стеклянная подложка ----
    Rectangle {
        id: base
        anchors.fill: parent
        radius: root.cornerRadius
        gradient: Gradient {
            GradientStop { position: 0.0; color: root.topColor }
            GradientStop { position: 1.0; color: root.bottomColor }
        }
        border.color: root.effectiveBorder
        border.width: root.borderWidth

        Behavior on border.color {
            ColorAnimation {
                duration: Motion.dur(Motion.cardState)
                easing.type: Easing.OutCubic
            }
        }

        // кромка стекла: верхний блик, боковые отблески, нижняя тень
        GlassEdge { anchors.fill: parent }

        // внутреннее отражение: верх стекла светлее, низ мягко гаснет
        Rectangle {
            anchors.fill: parent
            radius: root.cornerRadius
            gradient: Gradient {
                GradientStop { position: 0.0; color: Theme.glassHighlight }
                GradientStop { position: 0.42; color: "transparent" }
                GradientStop { position: 1.0; color: "#08FFFFFF" }
            }
            opacity: Motion.glowOn ? 1.0 : 0.5
        }

        // hover-подсветка
        Rectangle {
            anchors.fill: parent
            radius: root.cornerRadius
            color: "#FFFFFF"
            opacity: root.hoverActive ? Theme.hoverOverlayOpacity : 0.0
            Behavior on opacity {
                NumberAnimation {
                    duration: Motion.dur(Motion.hover)
                    easing.type: Easing.OutCubic
                }
            }
        }

        // тонировка состояния: selected / loading / success / error
        Rectangle {
            anchors.fill: parent
            radius: root.cornerRadius
            color: root.stateTint
            opacity: {
                if (!root.shown)
                    return 0
                if (root.surfaceState === "loading")
                    return Motion.enabled ? 0.05 + 0.07 * root.loadingPulse : 0.07
                if (root.surfaceState === "success" || root.surfaceState === "error")
                    return 0.08
                if (root.selected)
                    return 0.10
                return 0
            }
            Behavior on opacity {
                NumberAnimation {
                    duration: Motion.dur(Motion.cardState)
                    easing.type: Easing.OutCubic
                }
            }
        }
    }

    // ---- содержимое ----
    Item {
        id: holder
        anchors.fill: parent
        anchors.margins: root.padding
        opacity: root.expanded ? 1.0 : 0.0
        Behavior on opacity {
            NumberAnimation {
                duration: Motion.dur(Motion.cardState)
                easing.type: Easing.OutCubic
            }
        }
    }
}
