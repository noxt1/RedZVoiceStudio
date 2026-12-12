import QtQuick
import Auraloom 1.0

/// Боковая навигация: иконка + текст + бейдж. Выделение при активном пункте.
Item {
    id: root

    property string label: ""
    property string iconSource: ""
    property bool active: false
    property int badge: 0

    signal clicked()

    implicitWidth: Theme.sidebarWidth - Theme.spaceMD * 2
    implicitHeight: Theme.navItemHeight

    Rectangle {
        anchors.fill: parent
        radius: Theme.navIndicatorRadius
        color: root.active ? "transparent"
                           : (root.hovered ? Theme.surface2 : "transparent")
        border.color: root.active ? Theme.accent : "transparent"
        border.width: root.active ? 1 : 0

        // активная стеклянная пилюля
        Rectangle {
            anchors.fill: parent
            radius: parent.radius
            gradient: Theme.gradNavActive
            opacity: root.active ? 1.0 : 0.0
            Behavior on opacity {
                NumberAnimation {
                    duration: Motion.dur(Motion.navIndicator)
                    easing.type: Easing.OutCubic
                }
            }
        }

        // верхний блик активной пилюли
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
            opacity: root.active ? (Motion.glowOn ? 1.0 : 0.4) : 0.0
            Behavior on opacity { NumberAnimation { duration: Motion.dur(Motion.hover) } }
        }
    }

    Row {
        anchors.left: parent.left
        anchors.leftMargin: Theme.navHPadding
        anchors.verticalCenter: parent.verticalCenter
        spacing: Theme.spaceSM

        Icon {
            source: root.iconSource
            color: root.active ? Theme.accentBright : Theme.textSecondary
            size: Theme.navIconSize
            anchors.verticalCenter: parent.verticalCenter
            Behavior on color { ColorAnimation { duration: Motion.dur(Motion.indicator) } }
        }

        Text {
            text: root.label
            color: root.active ? Theme.textPrimary : Theme.textSecondary
            font.family: Theme.fontFamilyText
            font.pixelSize: Theme.fontBodyPx
            font.weight: root.active ? Theme.weightSemiBold : Theme.weightMedium
            font.letterSpacing: Theme.letterSpacingNav
            verticalAlignment: Text.AlignVCenter
            anchors.verticalCenter: parent.verticalCenter
            Behavior on color { ColorAnimation { duration: Motion.dur(Motion.indicator) } }
        }

        Rectangle {
            width: 20
            height: 20
            radius: 10
            color: Theme.accentDeep
            visible: root.badge > 0
            anchors.verticalCenter: parent.verticalCenter
            Text {
                anchors.centerIn: parent
                text: root.badge > 99 ? "99+" : String(root.badge)
                color: Theme.textPrimary
                font.family: Theme.fontFamilyMono
                font.pixelSize: 10
                font.weight: Theme.weightBold
            }
        }
    }

    MouseArea {
        anchors.fill: parent
        hoverEnabled: true
        onEntered: root.hovered = true
        onExited: root.hovered = false
        onClicked: root.clicked()
    }

    property bool hovered: false
}
