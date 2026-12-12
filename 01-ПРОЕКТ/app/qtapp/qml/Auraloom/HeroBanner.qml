import QtQuick
import Auraloom 1.0

/// Верхний баннер из референсов: знак, название, подпись, волны, статус.
/// Высота задаётся страницей (96 / 80 compact).
Item {
    id: root

    implicitWidth: 640
    implicitHeight: Theme.heroHeight
    property string subtitle: brandTagline

    readonly property bool engineReady: appState.engineState === "READY"
    readonly property bool engineLoading: appState.engineState === "LOADING"
    readonly property bool engineError: appState.engineState === "ERROR"
    readonly property color stateColor: root.engineReady ? Theme.success
                                       : root.engineLoading ? Theme.warning
                                       : root.engineError ? Theme.danger
                                       : Theme.textMuted

    Rectangle {
        anchors.fill: parent
        radius: Theme.radiusCard
        gradient: Theme.gradCard
        border.width: 1
        border.color: Theme.border
        clip: true

        GlassEdge { anchors.fill: parent }

        // O3: никаких параллельных лучей рядом со статусом. Один мягкий
        // источник света с медленным дыханием вместо конкурирующих слоёв.
        AmbientLight {
            id: heroAmbient
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.bottom: parent.bottom
            anchors.margins: 10
            width: Math.min(parent.width * 0.52, 460)
            intensity: 0.16
            lightColor: Theme.accent
        }
        SequentialAnimation {
            running: Motion.backgroundOn
            loops: Animation.Infinite
            NumberAnimation {
                target: heroAmbient; property: "intensity"
                to: 0.22; duration: Motion.ambient(Motion.ambientDrift)
                easing.type: Easing.InOutSine
            }
            NumberAnimation {
                target: heroAmbient; property: "intensity"
                to: 0.14; duration: Motion.ambient(Motion.ambientDrift)
                easing.type: Easing.InOutSine
            }
            // не застывать на промежуточной яркости при смене режима
            onStopped: heroAmbient.intensity = 0.16
        }

        Row {
            anchors.left: parent.left
            anchors.leftMargin: Theme.spaceMD + 2
            anchors.verticalCenter: parent.verticalCenter
            spacing: Theme.spaceMD

            LogoMark { size: 58 }

            Column {
                anchors.verticalCenter: parent.verticalCenter
                spacing: 1

                Text {
                    text: brandName
                    color: Theme.textPrimary
                    font.family: Theme.fontFamilyBrand
                    font.pixelSize: Theme.fontTitlePx
                    font.weight: Theme.weightSemiBold
                    font.letterSpacing: Theme.letterSpacingBrand
                }
                Text {
                    text: root.subtitle
                    color: Theme.textSecondary
                    font.family: Theme.fontFamilyText
                    font.pixelSize: Theme.fontSmallPx
                }
            }
        }

        // статус справа: только реальное состояние движка
        Rectangle {
            id: statusPill
            anchors.right: parent.right
            anchors.rightMargin: Theme.spaceMD + 2
            anchors.verticalCenter: parent.verticalCenter
            width: pillRow.implicitWidth + Theme.spaceLG
            height: Theme.pillHeight
            radius: Theme.radiusPill
            color: Theme.surface1
            opacity: Theme.pillOpacity
            border.width: 1
            border.color: root.stateColor
            Behavior on border.color { ColorAnimation { duration: Motion.dur(Motion.cardState) } }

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
                opacity: Motion.glowOn ? 0.9 : 0.35
            }

            Row {
                id: pillRow
                anchors.centerIn: parent
                spacing: 7

                Rectangle {
                    width: 8
                    height: 8
                    radius: 4
                    anchors.verticalCenter: parent.verticalCenter
                    color: root.stateColor
                    Behavior on color { ColorAnimation { duration: Motion.dur(Motion.cardState) } }

                    SequentialAnimation on opacity {
                        running: root.engineLoading && Motion.enabled
                        loops: Animation.Infinite
                        alwaysRunToEnd: true
                        NumberAnimation { to: 0.3; duration: Motion.dur(Motion.pulse); easing.type: Easing.InOutSine }
                        NumberAnimation { to: 1.0; duration: Motion.dur(Motion.pulse); easing.type: Easing.InOutSine }
                    }
                }
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: root.engineReady ? "Готов к работе"
                         : (root.engineLoading ? "Загрузка…"
                            : (root.engineError ? "Ошибка" : "Остановлен"))
                    color: Theme.textPrimary
                    font.family: Theme.fontFamilyText
                    font.pixelSize: Theme.fontSmallPx
                }
            }
        }
    }
}
