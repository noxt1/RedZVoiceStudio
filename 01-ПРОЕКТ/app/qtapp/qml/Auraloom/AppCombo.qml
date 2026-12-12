import QtQuick
import QtQuick.Controls
import Auraloom 1.0

/// Выпадающий список (кастомный, тёмный).
Item {
    id: root

    property var model: []          // string[] или [{label, value}]
    property string currentText: ""
    property int currentIndex: -1
    property string label: ""
    property int fieldHeight: 38

    signal activated(int index)

    implicitWidth: 240
    implicitHeight: root.label === "" ? root.fieldHeight : root.fieldHeight + 26

    function itemLabel(i) {
        var it = root.model[i]
        if (typeof it === "string") return it
        return it.label !== undefined ? it.label : String(it)
    }
    function itemValue(i) {
        var it = root.model[i]
        if (typeof it === "string") return it
        return it.value !== undefined ? it.value : it
    }

    Column {
        anchors.fill: parent
        spacing: Theme.spaceXXS

        Text {
            text: root.label
            color: Theme.textMuted
            font.family: Theme.fontFamilyText
            font.pixelSize: Theme.fontTinyPx
            font.weight: Theme.weightMedium
            visible: root.label !== ""
            font.letterSpacing: 0.4
        }

        Item {
            id: boxRow
            width: parent.width
            height: root.fieldHeight

            Rectangle {
                id: box
                anchors.fill: parent
                radius: Theme.radiusControl
                color: Theme.surface1
                border.color: popup.opened ? Theme.borderFocus : Theme.border
                border.width: popup.opened ? 1.5 : 1
                Behavior on border.color { ColorAnimation { duration: Motion.dur(Motion.button) } }
                Behavior on border.width { NumberAnimation { duration: Motion.dur(Motion.button) } }

                // верхний блик поля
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
                    opacity: Motion.glowOn ? 0.8 : 0.3
                }

                Text {
                    id: boxText
                    anchors.verticalCenter: parent.verticalCenter
                    anchors.left: parent.left
                    anchors.leftMargin: Theme.spaceMD
                    anchors.right: chevron.left
                    anchors.rightMargin: Theme.spaceSM
                    text: root.currentText
                    color: root.currentIndex >= 0 ? Theme.textPrimary : Theme.textMuted
                    font.family: Theme.fontFamilyText
                    font.pixelSize: Theme.fontBodyPx
                    elide: Text.ElideRight
                }

                Icon {
                    id: chevron
                    source: "icons/chevron-down.svg"
                    color: popup.opened ? Theme.accentBright : Theme.textMuted
                    size: 16
                    rotation: popup.opened ? 180 : 0
                    anchors.right: parent.right
                    anchors.rightMargin: Theme.spaceSM
                    anchors.verticalCenter: parent.verticalCenter
                    Behavior on rotation { NumberAnimation { duration: Motion.dur(Motion.indicator); easing.type: Easing.OutCubic } }
                    Behavior on color { ColorAnimation { duration: Motion.dur(Motion.indicator) } }
                }
            }

            MouseArea {
                anchors.fill: parent
                onClicked: popup.opened ? popup.close() : popup.open()
            }

            Popup {
                id: popup
                y: boxRow.height - 2
                width: boxRow.width
                height: Math.min(count * 34 + 12, 280)
                padding: 6
                closePolicy: Popup.CloseOnPressOutside | Popup.CloseOnEscape
                enter: Transition {
                    ParallelAnimation {
                        NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Motion.dur(Motion.button); easing.type: Easing.OutCubic }
                        NumberAnimation { property: "y"; from: boxRow.height - 10; to: boxRow.height - 2; duration: Motion.dur(Motion.button); easing.type: Easing.OutCubic }
                    }
                }
                exit: Transition {
                    NumberAnimation { property: "opacity"; from: 1; to: 0; duration: Motion.dur(Motion.fast); easing.type: Easing.InCubic }
                }
                background: Rectangle {
                    color: Theme.surface1
                    border.color: Theme.borderStrong
                    border.width: 1
                    radius: Theme.radiusInner
                }

                ListView {
                    anchors.fill: parent
                    clip: true
                    model: root.model.length
                    currentIndex: root.currentIndex
                    highlight: Rectangle {
                        color: Theme.surfaceActive
                        radius: Theme.radiusInner - 4
                    }
                    highlightFollowsCurrentItem: true

                    delegate: Item {
                        id: item
                        width: ListView.view.width
                        height: 34
                        required property int index

                        Rectangle {
                            anchors.fill: parent
                            radius: Theme.radiusInner - 4
                            color: item.hovered ? Theme.surfaceActive
                                  : (root.currentIndex === item.index ? Theme.surface2
                                                                     : "transparent")
                            Behavior on color { ColorAnimation { duration: Motion.dur(Motion.hover) } }
                        }

                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            anchors.left: parent.left
                            anchors.leftMargin: Theme.spaceSM
                            anchors.right: parent.right
                            anchors.rightMargin: Theme.spaceSM
                            text: root.itemLabel(item.index)
                            color: root.currentIndex === item.index ? Theme.accentBright
                                                                    : Theme.textPrimary
                            font.family: Theme.fontFamilyText
                            font.pixelSize: Theme.fontBodyPx
                            elide: Text.ElideRight
                        }

                        MouseArea {
                            anchors.fill: parent
                            hoverEnabled: true
                            onEntered: item.hovered = true
                            onExited: item.hovered = false
                            onClicked: {
                                // Управляемый: не присваиваем currentIndex/
                                // currentText, иначе разрывается биндинг
                                // потребителя и после этого комбобокс
                                // показывает устаревший выбор. Состояние
                                // приходит обратно от appState.
                                popup.close()
                                root.activated(item.index)
                            }
                        }

                        property bool hovered: false
                    }
                }
            }
        }
    }

    readonly property int count: root.model.length
}