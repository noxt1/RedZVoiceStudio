import QtQuick
import Auraloom 1.0

/// Переключатель (switch) — премиум-стиль, скруглённый трек.
Item {
    id: root

    property bool checked: false
    property color onColor: Theme.accent
    property color offColor: Theme.surface3
    property string label: ""

    signal toggled(bool checked)

    implicitWidth: root.label === "" ? Theme.switchWidth : labelText.implicitWidth + Theme.switchWidth + Theme.spaceXS
    implicitHeight: Theme.switchHeight

    Row {
        anchors.verticalCenter: parent.verticalCenter
        spacing: Theme.spaceSM

        Rectangle {
            id: track
            width: Theme.switchWidth
            height: Theme.switchHeight
            radius: height / 2
            color: root.checked ? root.onColor : root.offColor
            border.color: root.checked ? root.onColor : Theme.borderStrong
            border.width: 1
            Behavior on color { ColorAnimation { duration: Motion.dur(Motion.base) } }

            Rectangle {
                id: handle
                width: Theme.switchHeight - 6
                height: Theme.switchHeight - 6
                radius: height / 2
                color: Theme.textPrimary
                anchors.verticalCenter: parent.verticalCenter
                x: root.checked ? parent.width - width - 3 : 3
                Behavior on x { NumberAnimation { duration: Motion.dur(Motion.base); easing.type: Easing.OutCubic } }
                Behavior on scale { NumberAnimation { duration: Motion.dur(Motion.fast) } }
            }
        }

        Text {
            id: labelText
            text: root.label
            color: root.checked ? Theme.textPrimary : Theme.textSecondary
            font.family: Theme.fontFamilyText
            font.pixelSize: Theme.fontBodyPx
            verticalAlignment: Text.AlignVCenter
        }
    }

    MouseArea {
        anchors.fill: parent
        onPressed: handle.scale = 0.88
        onReleased: handle.scale = 1.0
        onClicked: {
            // Контрол управляемый: не меняем `checked` локально, иначе
            // присваивание разрывает биндинг на appState.*, и после
            // неудачного старта моста переключатель врёт до переоткрытия
            // страницы. Состояние приходит обратно через notify-сигнал.
            root.toggled(!root.checked)
        }
    }
}
