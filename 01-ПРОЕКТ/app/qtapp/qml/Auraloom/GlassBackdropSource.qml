import QtQuick
import Auraloom 1.0

/// Один общий захват сцены под стеклянными поверхностями.
///
/// Снимается только слой контента (никогда само стекло), поэтому рекурсии
/// нет. Текстура половинного разрешения: размытие всё равно гасит детали,
/// а цена ниже. Обновление захвата ограничено: Full - каждый кадр только
/// пока контент реально движется, Balanced - 20 Гц, Reduced/Off - статичный
/// кадр (обновляется по изменению сцены, а не каждый кадр).
///
/// `sourceRect` ограничивает захват областью поверхности (попап): второй
/// захват тогда стоит только своей маленькой площади.
Item {
    id: root

    /// Слой контента, который виден сквозь стекло (не стеклянные панели).
    property Item sourceItem: null
    /// Контент сейчас движется: только тогда захват имеет смысл обновлять.
    property bool contentAnimating: false
    /// Доля разрешения захвата (0.5 = половина стороны).
    property real textureScale: 0.5
    /// Область захвата в координатах sourceItem; пусто = весь слой.
    property rect sourceRect: Qt.rect(0, 0, 0, 0)

    readonly property bool hasSourceRect: sourceRect.width > 0 && sourceRect.height > 0
    readonly property point captureOrigin: hasSourceRect
        ? Qt.point(sourceRect.x, sourceRect.y) : Qt.point(0, 0)
    readonly property size captureSize: hasSourceRect
        ? Qt.size(sourceRect.width, sourceRect.height)
        : Qt.size(width, height)

    readonly property string mode: !Motion.enabled ? "off" : String(Motion.mode || "full")
    readonly property bool effectsEnabled: mode !== "off"
    readonly property bool reduced: mode === "reduced"
    readonly property bool liveUpdates: effectsEnabled && contentAnimating && mode === "full"
    readonly property int updateIntervalMs: mode === "balanced" ? 50 : 16

    /// Текстура захвата для ShaderEffect-материала.
    readonly property var captureTexture: capture

    visible: false
    width: sourceItem ? sourceItem.width : 0
    height: sourceItem ? sourceItem.height : 0

    function refresh() {
        capture.scheduleUpdate()
    }

    onSourceItemChanged: refresh()
    onSourceRectChanged: refresh()
    onContentAnimatingChanged: {
        if (!contentAnimating)
            refresh()   // последний кадр после остановки движения
    }
    onWidthChanged: refresh()
    onHeightChanged: refresh()
    Component.onCompleted: refresh()

    ShaderEffectSource {
        id: capture
        objectName: "capture"
        anchors.fill: parent
        sourceItem: root.sourceItem
        sourceRect: root.hasSourceRect ? root.sourceRect
                                      : Qt.rect(0, 0, root.width, root.height)
        live: root.liveUpdates
        hideSource: false
        recursive: false
        smooth: true
        textureSize: Qt.size(Math.max(1, Math.round(root.captureSize.width * root.textureScale)),
                             Math.max(1, Math.round(root.captureSize.height * root.textureScale)))
    }

    // Обновление с ограниченной частотой (Full 60 Гц, Balanced 20 Гц):
    // live-режим ShaderEffectSource не используем - при появлении нового
    // потребителя Qt перестаёт обновлять общую текстуру (воспроизведено).
    Timer {
        interval: root.updateIntervalMs
        repeat: true
        running: root.effectsEnabled && !root.reduced
                 && root.contentAnimating && !root.liveUpdates
        onTriggered: capture.scheduleUpdate()
    }
}
