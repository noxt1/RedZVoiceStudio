import QtQuick
import QtQuick.Window
import Auraloom 1.0

/// Тестовый стенд O5: AppCombo управляется внешними свойствами.
/// Если компонент присваивает currentIndex/currentText сам, биндинг
/// потребителя рвётся и внешнее изменение перестаёт доходить.
Window {
    id: probe
    width: 420
    height: 320
    visible: true
    color: Theme.bg

    property int externalIndex: 0
    property string externalText: "Alpha"
    property int activations: 0

    AppCombo {
        objectName: "probeCombo"
        x: 40
        y: 40
        width: 240
        height: 38
        model: [{ "label": "Alpha", "value": "a" },
                { "label": "Beta", "value": "b" }]
        currentIndex: probe.externalIndex
        currentText: probe.externalText
        onActivated: (i) => {
            probe.activations++
            probe.externalIndex = i
            probe.externalText = i === 0 ? "Alpha" : "Beta"
        }
    }
}
