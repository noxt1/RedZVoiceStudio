import QtQuick
import Auraloom 1.0

/// Всплывающее уведомление.
Item {
    id: root

    property string text: ""
    property string kind: "info"
    /// Направление перехода: true = показывается, false = скрывается.
    /// Behavior читает флаг в момент старта, поэтому fade-in/out не путаются.
    property bool shown: false

    width: toastBg.implicitWidth + Theme.spaceXL
    height: toastBg.implicitHeight
    opacity: shown ? 1.0 : 0.0
    visible: opacity > 0.01

    function show(msg: string, messageKind: string) {
        root.text = msg
        root.kind = messageKind || "info"
        root.shown = true
        hideTimer.restart()
    }

    Rectangle {
        id: toastBg
        anchors.centerIn: parent
        implicitWidth: toastText.implicitWidth + Theme.spaceXL
        implicitHeight: 44
        radius: Theme.radiusPill
        gradient: Theme.gradCard
        border.color: {
            if (root.kind === "ok") return Theme.success
            if (root.kind === "warn") return Theme.warning
            if (root.kind === "err") return Theme.danger
            return Theme.borderStrong
        }
        border.width: 1.5
        opacity: 0.97
        Behavior on border.color { ColorAnimation { duration: Motion.dur(Motion.cardState) } }

        // верхний блик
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

        Text {
            id: toastText
            anchors.centerIn: parent
            text: root.text
            color: Theme.textPrimary
            font.family: Theme.fontFamilyText
            font.pixelSize: Theme.fontSmallPx
        }
    }

    Behavior on opacity {
        NumberAnimation {
            duration: root.shown ? Motion.reveal(Motion.toastIn)
                                 : Motion.reveal(Motion.toastOut)
            easing.type: root.shown ? Motion.easeEnter : Motion.easeExit
        }
    }

    // мягкий подъём снизу вместе с появлением
    transform: Translate { y: (1.0 - root.opacity) * 12 }

    Timer {
        id: hideTimer
        interval: 3200
        onTriggered: root.shown = false
    }
}