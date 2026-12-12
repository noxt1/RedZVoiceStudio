import QtQuick
import Auraloom 1.0

/// Карточка состояния движка в сайдбаре (низ): точка, статус, GPU,
/// VRAM и мини-график загрузки.
Item {
    id: root

    implicitWidth: 212
    implicitHeight: 108

    readonly property bool ready: appState.engineState === "READY"
    readonly property bool engineError: appState.engineState === "ERROR"
    readonly property real load: appState.vramTotal > 0
                                  ? Math.min(1, appState.vramUsed / appState.vramTotal)
                                  : 0

    Rectangle {
        anchors.fill: parent
        radius: Theme.radiusInner
        color: Theme.surface1
        border.width: 1
        border.color: root.ready ? Theme.successDeep
                      : root.engineError ? Theme.dangerDeep : Theme.border
        Behavior on border.color { ColorAnimation { duration: Motion.dur(Motion.cardState) } }

        // верхняя кромка стекла
        Rectangle {
            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.margins: 1
            height: 1
            radius: 1
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop { position: 0.0; color: "transparent" }
                GradientStop { position: 0.5; color: Theme.borderGlass }
                GradientStop { position: 1.0; color: "transparent" }
            }
            opacity: Motion.glowOn ? 1.0 : 0.4
        }

        Column {
            anchors.fill: parent
            anchors.margins: 12
            spacing: 6

            Row {
                spacing: 7

                Rectangle {
                    width: 8
                    height: 8
                    radius: 4
                    anchors.verticalCenter: parent.verticalCenter
                    color: root.ready ? Theme.success
                         : (appState.engineState === "LOADING" ? Theme.warning
                            : (root.engineError ? Theme.danger : Theme.textMuted))

                    SequentialAnimation on opacity {
                        running: appState.engineState === "LOADING" && Motion.enabled
                        loops: Animation.Infinite
                        alwaysRunToEnd: true
                        NumberAnimation { to: 0.3; duration: Motion.dur(Motion.pulse); easing.type: Easing.InOutSine }
                        NumberAnimation { to: 1.0; duration: Motion.dur(Motion.pulse); easing.type: Easing.InOutSine }
                    }
                }

                Text {
                    text: root.ready ? "Движок: готов"
                         : (appState.engineState === "LOADING" ? "Загрузка моделей…"
                            : (root.engineError ? "Ошибка" : "Остановлен"))
                    color: Theme.textPrimary
                    font.family: Theme.fontFamilyText
                    font.pixelSize: 12
                    font.weight: Theme.weightMedium
                }
            }

            Text {
                width: parent.width
                text: appState.gpuName
                      ? appState.gpuName
                        + (appState.vramTotal > 0
                           ? " · " + (appState.vramUsed / 1024).toFixed(1) + " GB" : "")
                      : "GPU не определён"
                elide: Text.ElideRight
                color: Theme.textMuted
                font.family: Theme.fontFamilyMono
                font.pixelSize: 10
            }

            // мини-график загрузки VRAM
            Item {
                width: parent.width
                height: 26

                Row {
                    anchors.left: parent.left
                    anchors.bottom: parent.bottom
                    spacing: 3

                    Repeater {
                        model: 16
                        delegate: Rectangle {
                            width: 5
                            radius: 2
                            height: {
                                var t = index / 15
                                var filled = t <= root.load
                                return filled ? 6 + 18 * t : 5
                            }
                            anchors.bottom: parent.bottom
                            gradient: (index / 15) <= root.load ? Theme.gradAccent : null
                            color: (index / 15) <= root.load ? "transparent" : Theme.surface2
                            Behavior on height { NumberAnimation { duration: Motion.dur(Motion.base); easing.type: Easing.OutCubic } }
                        }
                    }
                }
            }
        }
    }
}
