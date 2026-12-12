import QtQuick
import Auraloom 1.0

/// Компоновка вкладок (segmented control) Liquid Glass.
Item {
    id: root

    property var tabs: [] // [{text, icon}]
    property int currentIndex: -1
    signal tabSelected(int index)

    implicitWidth: parent ? parent.width : 600
    implicitHeight: Theme.tabsHeight

    readonly property int activeTab: root.currentIndex !== -1 ? root.currentIndex : 0

    Row {
        anchors.fill: parent
        spacing: Theme.spaceXXS

        Repeater {
            model: root.tabs
            delegate: Item {
                id: tabDelegate
                property int tabIndex: index
                width: tabItem.implicitWidth + Theme.spaceLG
                height: Theme.tabsHeight

                readonly property bool active: root.activeTab === tabDelegate.tabIndex

                Rectangle {
                    id: tabItem
                    anchors.fill: parent
                    radius: Theme.radiusControl
                    color: "transparent"
                    border.color: tabDelegate.active ? Theme.borderFocus : "transparent"
                    border.width: 1.5

                    // активная стеклянная заливка
                    Rectangle {
                        anchors.fill: parent
                        radius: parent.radius
                        gradient: Theme.gradNavActive
                        opacity: tabDelegate.active ? 1.0 : 0.0
                        Behavior on opacity {
                            NumberAnimation {
                                duration: Motion.dur(Motion.indicator)
                                easing.type: Easing.OutCubic
                            }
                        }
                    }

                    // hover-подсветка
                    Rectangle {
                        anchors.fill: parent
                        radius: parent.radius
                        color: "#FFFFFF"
                        opacity: tabMouse.containsMouse && !tabDelegate.active
                                 ? Theme.hoverOverlayOpacity : 0.0
                        Behavior on opacity {
                            NumberAnimation { duration: Motion.dur(Motion.hover) }
                        }
                    }

                    Row {
                        anchors.centerIn: parent
                        spacing: Theme.spaceXS

                        Icon {
                            source: modelData.icon
                            color: tabDelegate.active ? Theme.accentBright : Theme.textSecondary
                            size: Theme.navIconSize - 4
                        }

                        Text {
                            text: modelData.text
                            color: tabDelegate.active ? Theme.textPrimary : Theme.textSecondary
                            font.family: Theme.fontFamilyText
                            font.pixelSize: Theme.fontBodyPx
                            font.weight: Theme.weightMedium
                        }
                    }
                }

                MouseArea {
                    id: tabMouse
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: {
                        // Управляемый компонент: текущую вкладку задаёт
                        // потребитель через currentIndex, здесь только сигнал.
                        root.tabSelected(tabDelegate.tabIndex)
                    }
                }
            }
        }
    }
}
