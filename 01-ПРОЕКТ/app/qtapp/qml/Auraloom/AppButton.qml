import QtQuick
import Auraloom 1.0

/// Кнопка primary: акцентная заливка, стеклянные кромки,
/// hover / pressed / disabled состояния. Всё движение — через Motion.
Item {
    id: root

    property string text: ""
    property string iconSource: ""
    property color baseColor: Theme.accentPrimaryFill
    property color textColor: Theme.textOnAccent
    property bool flat: false
    property bool highlighted: false
    property bool glow: true
    property int controlHeight: Theme.buttonHeight
    property real fontSize: Theme.fontBodyPx

    signal clicked()

    implicitWidth: contentRow.implicitWidth + Theme.spaceLG * 2
    implicitHeight: root.controlHeight
    clip: true

    Glow {
        anchors.fill: bg
        glowColor: root.baseColor
        intensity: root.highlighted ? Theme.glowButtonHighlighted
                                   : Theme.glowButtonIntensity
        spread: Theme.glowButtonSpread
        cornerRadius: Theme.radiusControl
        visible: root.glow && root.enabled && !root.flat
    }

    Rectangle {
        id: bg
        anchors.fill: parent
        radius: Theme.radiusControl
        color: {
            if (!root.enabled) return Theme.surface2
            if (root.flat) return "transparent"
            return root.highlighted ? Qt.lighter(root.baseColor, 1.12) : root.baseColor
        }
        border.color: root.flat
                      ? (root.highlighted ? Theme.accent : Theme.borderStrong)
                      : Qt.rgba(1, 1, 1, 0.10)
        border.width: root.flat ? 1.2 : 1
        opacity: root.enabled ? 1.0 : Theme.disabledOpacity

        Behavior on color {
            ColorAnimation { duration: Motion.dur(Motion.button); easing.type: Easing.OutCubic }
        }
        Behavior on opacity {
            NumberAnimation { duration: Motion.dur(Motion.button) }
        }
        Behavior on scale {
            NumberAnimation { duration: Motion.dur(Motion.button); easing.type: Easing.OutCubic }
        }

        // верхний блик кнопки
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
                GradientStop { position: 0.5; color: "#38FFFFFF" }
                GradientStop { position: 1.0; color: "transparent" }
            }
            visible: !root.flat
            opacity: Motion.glowOn ? 0.9 : 0.4
        }

        // нижняя тень заливки
        Rectangle {
            anchors.bottom: parent.bottom
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.margins: 1
            height: 1
            radius: 1
            color: "#55000000"
            visible: !root.flat
        }

        // hover-подсветка
        Rectangle {
            anchors.fill: parent
            radius: Theme.radiusControl
            color: "#FFFFFF"
            opacity: root.highlighted && root.enabled ? Theme.hoverOverlayOpacity : 0.0
            Behavior on opacity {
                NumberAnimation { duration: Motion.dur(Motion.hover); easing.type: Easing.OutCubic }
            }
        }
    }

    Row {
        id: contentRow
        anchors.centerIn: parent
        spacing: Theme.spaceXS

        Icon {
            source: root.iconSource
            color: !root.enabled ? Theme.textMuted
                 : (root.flat ? (root.highlighted ? Theme.accentBright : Theme.accent)
                              : root.textColor)
            size: 18
            visible: root.iconSource !== ""
        }

        Text {
            text: root.text
            color: !root.enabled ? Theme.textMuted
                 : (root.flat ? (root.highlighted ? Theme.accentBright : Theme.accent)
                              : root.textColor)
            font.family: Theme.fontFamilyText
            font.pixelSize: root.fontSize
            font.weight: Theme.weightMedium
            verticalAlignment: Text.AlignVCenter
        }
    }

    MouseArea {
        anchors.fill: parent
        hoverEnabled: true
        acceptedButtons: Qt.LeftButton
        onEntered: root.highlighted = true
        onExited: root.highlighted = false
        onPressed: bg.scale = 0.97
        onReleased: bg.scale = 1.0
        onClicked: if (root.enabled) root.clicked()
    }

    states: [
        State {
            name: "pressed"
            when: bg.scale < 1.0
            PropertyChanges { target: bg; scale: 0.97 }
        }
    ]
}
