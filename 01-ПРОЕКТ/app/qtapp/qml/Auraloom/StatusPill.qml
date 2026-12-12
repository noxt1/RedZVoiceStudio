import QtQuick
import Auraloom 1.0

/// Статусная пилюля: точка + текст. Состояния: idle / loading / ready / error / warn.
/// Цвет и пульс — только от реального состояния, пульс отключается Motion.
Item {
    id: root

    property string text: ""
    property string pillState: "idle"
    property int pillHeight: Theme.pillHeight

    readonly property color dotColor: {
        if (root.pillState === "ready") return Theme.success
        if (root.pillState === "loading") return Theme.warning
        if (root.pillState === "error") return Theme.danger
        if (root.pillState === "warn") return Theme.warning
        return Theme.textMuted
    }

    readonly property color bgColor: {
        if (root.pillState === "ready") return Theme.successDeep
        if (root.pillState === "loading") return Theme.warningDeep
        if (root.pillState === "error") return Theme.dangerDeep
        if (root.pillState === "warn") return Theme.warningDeep
        return Theme.surface1
    }

    implicitWidth: dot.implicitWidth + textItem.implicitWidth + Theme.spaceMD * 2 + Theme.spaceXS
    implicitHeight: root.pillHeight

    Rectangle {
        anchors.fill: parent
        radius: Theme.radiusPill
        color: root.bgColor
        opacity: Theme.pillOpacity
        border.color: root.dotColor
        border.width: 1

        Behavior on color {
            ColorAnimation { duration: Motion.dur(Motion.cardState) }
        }
        Behavior on border.color {
            ColorAnimation { duration: Motion.dur(Motion.cardState) }
        }

        // верхний блик пилюли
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
    }

    Rectangle {
        id: dot
        width: 8
        height: 8
        radius: 4
        color: root.dotColor
        anchors.left: parent.left
        anchors.leftMargin: Theme.spaceMD
        anchors.verticalCenter: parent.verticalCenter

        Behavior on color {
            ColorAnimation { duration: Motion.dur(Motion.cardState) }
        }

        SequentialAnimation on opacity {
            running: root.pillState === "loading" && Motion.enabled
            loops: Animation.Infinite
            // доигрывает цикл до opacity 1.0, чтобы точка не застыла на 0.25
            alwaysRunToEnd: true
            NumberAnimation { to: 0.25; duration: Motion.dur(Motion.pulse); easing.type: Easing.InOutSine }
            NumberAnimation { to: 1.0; duration: Motion.dur(Motion.pulse); easing.type: Easing.InOutSine }
        }
    }

    Text {
        id: textItem
        text: root.text
        color: Theme.textPrimary
        font.family: Theme.fontFamilyText
        font.pixelSize: Theme.fontSmallPx
        font.weight: Theme.weightMedium
        anchors.left: dot.right
        anchors.leftMargin: Theme.spaceXS
        anchors.verticalCenter: parent.verticalCenter
    }
}
