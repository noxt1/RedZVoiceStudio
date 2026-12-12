import QtQuick
import Auraloom 1.0

/// Карточка — базовый контейнер с эффектом hover.
Item {
    id: root

    // свойства взаимодействия с родителем (width/height по детям)
    property alias contentItem: container.children
    property bool hovered: false
    readonly property real shadowBlur: Theme.shadowCardBlur
    readonly property real shadowOpacity: Theme.shadowCardOpacity
    readonly property real radius: Theme.radiusCard

    implicitWidth: container.implicitWidth
    implicitHeight: container.implicitHeight

    // Фоновый контейнер карточки
    Rectangle {
        id: cardRect
        anchors.centerIn: parent
        width: container.implicitWidth + Theme.spaceMD * 2
        height: container.implicitHeight + Theme.spaceMD * 2
        radius: root.radius
        gradient: Theme.gradCard
        border.color: root.hovered ? Theme.borderFocus : Theme.border
        border.width: root.hovered ? 1 : 0
        visible: !root.hovered

        Behavior on border.width {
            NumberAnimation { duration: Motion.dur(Motion.hover); easing.type: Easing.OutCubic }
        }
    }

    // Основной контейнер с контентом (сдвинут вниз для hover-эффекта)
    Item {
        id: container
        anchors.centerIn: parent
        anchors.topMargin: -Theme.spaceMD
        anchors.leftMargin: -Theme.spaceMD
        width: implicitWidth
        height: implicitHeight
        scale: root.hovered ? 1.02 : 1.0
        y: root.hovered ? -Theme.spaceXS : 0
        Behavior on scale {
            NumberAnimation { duration: Motion.dur(Motion.hover); easing.type: Easing.OutCubic }
        }
        Behavior on y {
            NumberAnimation { duration: Motion.dur(Motion.hover); easing.type: Easing.OutCubic }
        }

        Rectangle {
            anchors.fill: parent
            radius: root.radius
            gradient: Theme.gradCard
            border.color: Theme.border
            border.width: 1

            GlassEdge { anchors.fill: parent }
        }
    }

    MouseArea {
        anchors.fill: parent
        hoverEnabled: true
        onEntered: root.hovered = true
        onExited: root.hovered = false
        onClicked: root.clicked()
    }

    signal clicked()
}
