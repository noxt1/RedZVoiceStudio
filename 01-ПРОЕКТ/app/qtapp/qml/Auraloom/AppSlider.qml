import QtQuick
import Auraloom 1.0

/// Слайдер с меткой и значением. Кастомный — без QtQuick.Controls.
///
/// Управляемый: значение приходит извне (`value`), а жест/клавиатура только
/// испускают `moved(v)`. Компонент не присваивает `value` сам, иначе одно
/// нажатие разрывает биндинг на appState.* и слайдер начинает врать.
/// Изменение значения разрешено только после нажатия ЛКМ (или с клавиатуры
/// при фокусе) — наведение мыши ничего не меняет.
Item {
    id: root
    objectName: "appSlider"

    property real value: 0.5
    property real from: 0.0
    property real to: 1.0
    /// Шаг стрелок клавиатуры; 0 = 1% диапазона.
    property real step: 0
    property string label: ""
    property string suffix: ""
    property int decimals: 0
    property color accent: Theme.accent

    signal moved(real value)
    /// Жест завершён (отпускание/отмена): потребитель может сразу
    /// зафиксировать настройку на диске, не дожидаясь debounce.
    signal committed()

    implicitWidth: 240
    implicitHeight: 30

    activeFocusOnTab: true
    Accessible.role: Accessible.Slider
    Accessible.name: root.label !== "" ? root.label : "Слайдер"
    Accessible.focusable: true

    readonly property real pos: {
        var r = (root.to - root.from)
        return r === 0 ? 0 : (root.value - root.from) / r
    }

    // Локальная позиция жеста: живёт только пока держат ЛКМ. Вне жеста
    // показывается внешнее value, поэтому биндинг потребителя не теряется.
    property real dragPos: -1
    readonly property real shownPos: sliderArea.pressed && dragPos >= 0
                                        ? dragPos : Math.max(0, Math.min(1, pos))

    function clamp01(p) { return Math.max(0, Math.min(1, p)) }

    function emitPosition(p) {
        p = clamp01(p)
        root.moved(root.from + (root.to - root.from) * p)
    }

    function stepSize() {
        if (root.step > 0) return root.step
        return (root.to - root.from) / 100
    }

    function nudge(delta) {
        if (!root.enabled) return
        var v = Math.max(root.from, Math.min(root.to, root.value + delta))
        if (v !== root.value) root.moved(v)
    }

    Keys.onPressed: (event) => {
        var s = stepSize()
        if (event.key === Qt.Key_Left || event.key === Qt.Key_Down) {
            nudge(-s); event.accepted = true
        } else if (event.key === Qt.Key_Right || event.key === Qt.Key_Up) {
            nudge(s); event.accepted = true
        } else if (event.key === Qt.Key_PageDown) {
            nudge(-s * 10); event.accepted = true
        } else if (event.key === Qt.Key_PageUp) {
            nudge(s * 10); event.accepted = true
        } else if (event.key === Qt.Key_Home) {
            nudge(root.from - root.value); event.accepted = true
        } else if (event.key === Qt.Key_End) {
            nudge(root.to - root.value); event.accepted = true
        }
    }

    Row {
        anchors.fill: parent
        spacing: Theme.spaceSM

        Text {
            id: labelText
            text: root.label
            // метка получает всю нужную ширину, если остаётся место под
            // дорожку (минимум 30 px); иначе ужимается и обрезается
            width: Math.min(implicitWidth,
                            Math.max(40, parent.width - valueText.width
                                     - 30 - Theme.spaceSM * 2))
            elide: Text.ElideRight
            color: Theme.textSecondary
            font.family: Theme.fontFamilyText
            font.pixelSize: Theme.fontSmallPx
            verticalAlignment: Text.AlignVCenter
            visible: root.label !== ""
        }

        Item {
            id: trackArea
            implicitWidth: 130
            width: Math.max(30, parent.width - labelText.width
                            - valueText.width - Theme.spaceSM * 2)
            implicitHeight: 30
            anchors.verticalCenter: parent.verticalCenter

            Rectangle {
                id: track
                anchors.verticalCenter: parent.verticalCenter
                x: 0
                width: trackArea.width
                height: Theme.sliderTrackHeight
                radius: height / 2
                color: Theme.surface2
            }

            Rectangle {
                id: fill
                anchors.verticalCenter: track.verticalCenter
                x: 0
                width: track.width * root.shownPos
                height: Theme.sliderTrackHeight
                radius: height / 2
                color: root.accent
            }

            Rectangle {
                id: handle
                width: 16
                height: 16
                radius: 8
                color: Theme.textPrimary
                border.color: root.accent
                border.width: (sliderArea.containsMouse || root.activeFocus) ? 2 : 0
                anchors.verticalCenter: track.verticalCenter
                x: track.width * root.shownPos - 8
                scale: sliderArea.pressed ? 1.15
                                         : (sliderArea.containsMouse ? 1.06 : 1.0)
                Behavior on x { NumberAnimation { duration: Motion.dur(Motion.hover) } }
                Behavior on scale { NumberAnimation { duration: Motion.dur(Motion.hover); easing.type: Easing.OutCubic } }
                Behavior on border.width { NumberAnimation { duration: Motion.dur(Motion.hover) } }
            }

            MouseArea {
                id: sliderArea
                objectName: "sliderMouseArea"
                anchors.fill: parent
                hoverEnabled: true
                acceptedButtons: Qt.LeftButton
                // не отдавать перетаскивание родительскому Flickable
                preventStealing: true
                cursorShape: Qt.PointingHandCursor

                onPressed: (mouse) => {
                    if (mouse.button !== Qt.LeftButton) return
                    root.forceActiveFocus()
                    root.dragPos = root.clamp01(mouse.x / track.width)
                    root.emitPosition(root.dragPos)
                }
                // срабатывает и на наведение; менять значение можно только
                // при зажатой ЛКМ
                onPositionChanged: (mouse) => {
                    if (!sliderArea.pressed) return
                    if (!(mouse.buttons & Qt.LeftButton)) return
                    root.dragPos = root.clamp01(mouse.x / track.width)
                    root.emitPosition(root.dragPos)
                }
                onReleased: {
                    if (root.dragPos >= 0)
                        root.committed()
                    root.dragPos = -1
                }
                onCanceled: {
                    if (root.dragPos >= 0)
                        root.committed()
                    root.dragPos = -1
                }
            }
        }

        Text {
            id: valueText
            text: root.value.toFixed(root.decimals) + root.suffix
            color: Theme.textPrimary
            font.family: Theme.fontFamilyMono
            font.pixelSize: Theme.fontSmallPx
            verticalAlignment: Text.AlignVCenter
        }
    }
}
