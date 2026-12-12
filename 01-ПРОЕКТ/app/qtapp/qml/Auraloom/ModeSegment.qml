import QtQuick
import Auraloom 1.0

/// Режим работы моделей: Fast / Balanced / Quality / Manual.
///
/// `value` — код режима (fast/balanced/quality/manual), берётся из
/// `appState.mode`; клик вызывает `appState.setMode(code)`.
Item {
    id: root

    property string value: appState.mode
    property bool vertical: false
    property bool compact: false

    implicitHeight: vertical ? layout.height : Theme.tabsHeight
    implicitWidth: vertical ? 260 : layout.width

    readonly property var modes: [
        { "code": "fast",     "label": "Быстро",   "icon": "icons/bolt.svg" },
        { "code": "balanced", "label": "Баланс",   "icon": "icons/compare.svg" },
        { "code": "quality",  "label": "Качество", "icon": "icons/sparkles.svg" },
        { "code": "manual",   "label": "Вручную",  "icon": "icons/layers.svg" }
    ]

    Grid {
        id: layout
        width: root.vertical ? root.width : implicitWidth
        columns: root.vertical ? 1 : 4
        rowSpacing: 6
        columnSpacing: 6

        Repeater {
            model: root.modes
            delegate: Item {
                id: modeItem
                width: root.vertical ? root.width
                                     : (root.compact ? 60 : 72)
                height: root.vertical ? 34 : Theme.tabsHeight

                readonly property bool active: root.value === modelData.code

                Rectangle {
                    id: modeBg
                    anchors.fill: parent
                    radius: Theme.radiusControl
                    color: Theme.surface1
                    border.width: 1
                    border.color: modeItem.active ? Theme.accent : Theme.border
                    opacity: modeItem.active ? 1.0 : (modeHover.containsMouse ? 0.9 : 0.72)

                    Behavior on opacity {
                        NumberAnimation {
                            duration: Motion.dur(Motion.indicator)
                            easing.type: Easing.OutCubic
                        }
                    }
                    Behavior on border.color {
                        ColorAnimation { duration: Motion.dur(Motion.indicator) }
                    }
                }

                // активная градиентная заливка поверх стекла
                Rectangle {
                    anchors.fill: parent
                    radius: Theme.radiusControl
                    gradient: Theme.gradAccentChip
                    opacity: modeItem.active ? 1.0 : 0.0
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
                    radius: Theme.radiusControl
                    color: "#FFFFFF"
                    opacity: modeHover.containsMouse && !modeItem.active
                             ? Theme.hoverOverlayOpacity : 0.0
                    Behavior on opacity { NumberAnimation { duration: Motion.dur(Motion.hover) } }
                }

                Row {
                    anchors.centerIn: parent
                    spacing: 6

                    Icon {
                        anchors.verticalCenter: parent.verticalCenter
                        source: modelData.icon
                        color: modeItem.active ? Theme.accentInk : Theme.textSecondary
                        size: 15
                        Behavior on color { ColorAnimation { duration: Motion.dur(Motion.indicator) } }
                    }
                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        text: modelData.label
                        visible: root.vertical || !root.compact
                        color: modeItem.active ? Theme.accentInk : Theme.textSecondary
                        font.family: Theme.fontFamilyText
                        font.pixelSize: Theme.fontTinyPx
                        font.weight: modeItem.active ? Theme.weightSemiBold : Theme.weightRegular
                        Behavior on color { ColorAnimation { duration: Motion.dur(Motion.indicator) } }
                    }
                }

                MouseArea {
                    id: modeHover
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: appState.setMode(modelData.code)
                }
            }
        }
    }
}
