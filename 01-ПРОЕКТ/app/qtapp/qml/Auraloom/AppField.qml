import QtQuick
import Auraloom 1.0

/// Текстовое поле с меткой и фокусной рамкой.
Item {
    id: root

    property string label: ""
    property string placeholderText: ""
    property string text: ""
    property bool readOnly: false
    property int fieldHeight: 38
    property int echoMode: TextInput.Normal

    signal textEdited(string text)
    signal accepted()

    implicitWidth: 240
    implicitHeight: root.label === "" ? root.fieldHeight : root.fieldHeight + 26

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

        Rectangle {
            id: field
            width: parent.width
            height: root.fieldHeight
            radius: Theme.radiusControl
            color: Theme.surface1
            border.color: input.activeFocus ? Theme.borderFocus : Theme.border
            border.width: input.activeFocus ? 1.5 : 1
            Behavior on border.color { ColorAnimation { duration: Motion.dur(Motion.button) } }
            Behavior on border.width { NumberAnimation { duration: Motion.dur(Motion.button) } }

            // верхний блик поля ввода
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

            TextInput {
                id: input
                anchors.verticalCenter: parent.verticalCenter
                anchors.left: parent.left
                anchors.leftMargin: Theme.spaceMD
                anchors.right: parent.right
                anchors.rightMargin: Theme.spaceMD
                text: root.text
                color: Theme.textPrimary
                font.family: Theme.fontFamilyText
                font.pixelSize: Theme.fontBodyPx
                readOnly: root.readOnly
                echoMode: root.echoMode
                selectByMouse: true
                clip: true
                onTextChanged: root.textEdited(input.text)
                onAccepted: root.accepted()
                Keys.onEscapePressed: input.focus = false
            }

            // подсказка (своя, TextInput её не умеет)
            Text {
                anchors.verticalCenter: parent.verticalCenter
                anchors.left: parent.left
                anchors.leftMargin: Theme.spaceMD
                anchors.right: parent.right
                anchors.rightMargin: Theme.spaceMD
                text: root.placeholderText
                color: Theme.textMuted
                font.family: Theme.fontFamilyText
                font.pixelSize: Theme.fontBodyPx
                visible: input.text === "" && root.placeholderText !== ""
                elide: Text.ElideRight
            }
        }
    }

    function setFocus() { input.forceActiveFocus() }
}