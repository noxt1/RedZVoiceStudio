import QtQuick
import Auraloom 1.0

/// Обёртка появления: прозрачность + сдвиг + лёгкий масштаб.
/// Длительность берётся из Motion, поэтому Reduced Motion и «без анимаций»
/// работают и здесь. `shown` переключается из состояния приложения.
Item {
    id: root

    default property alias content: holder.data

    property bool shown: true
    property int fromY: 10
    property real fromScale: 0.995
    property int baseDuration: Motion.base
    property int delay: 0

    implicitWidth: holder.childrenRect.width
    implicitHeight: holder.childrenRect.height

    Item {
        id: holder
        anchors.fill: parent
        opacity: root.shown ? 1.0 : 0.0
        scale: root.shown ? 1.0 : root.fromScale
        transform: Translate {
            id: shift
            y: root.shown ? 0 : root.fromY
            Behavior on y {
                NumberAnimation {
                    duration: Motion.reveal(root.baseDuration)
                    easing.type: root.shown ? Motion.easeEnter : Motion.easeExit
                }
            }
        }
        Behavior on opacity {
            NumberAnimation {
                duration: Motion.reveal(root.baseDuration)
                easing.type: root.shown ? Motion.easeEnter : Motion.easeExit
            }
        }
        Behavior on scale {
            NumberAnimation {
                duration: Motion.reveal(root.baseDuration)
                easing.type: root.shown ? Motion.easeEnter : Motion.easeExit
            }
        }
    }
}
