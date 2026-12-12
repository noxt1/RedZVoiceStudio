import QtQuick
import Auraloom 1.0

/// Верхняя вкладка приложения: стеклянная капсула с hover и активным состоянием.
Item {
    id: root

    property string label: ""
    property bool active: false

    signal clicked()

    implicitWidth: 120
    implicitHeight: Theme.tabsHeight

    Rectangle {
        anchors.fill: parent
        radius: Theme.radiusControl
        color: root.active ? Theme.surface2 : "transparent"
        border.color: root.active ? Theme.accent : "transparent"
        border.width: root.active ? 2 : 0

        Behavior on color {
            ColorAnimation { duration: Motion.dur(Motion.indicator); easing.type: Easing.OutCubic }
        }
        Behavior on border.width {
            NumberAnimation { duration: Motion.dur(Motion.indicator) }
        }

        Rectangle {
            anchors.fill: parent
            radius: parent.radius
            color: "#FFFFFF"
            opacity: tabHover.containsMouse && !root.active
                     ? Theme.hoverOverlayOpacity : 0.0
            Behavior on opacity { NumberAnimation { duration: Motion.dur(Motion.hover) } }
        }
    }

    Text {
        anchors.centerIn: parent
        text: root.label
        color: root.active ? Theme.textPrimary : Theme.textSecondary
        font.family: Theme.fontFamilyText
        font.pixelSize: Theme.fontBodyPx
        font.weight: root.active ? Theme.weightSemiBold : Theme.weightMedium
        Behavior on color { ColorAnimation { duration: Motion.dur(Motion.indicator) } }
    }

    MouseArea {
        id: tabHover
        anchors.fill: parent
        onClicked: root.clicked()
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
    }
}
