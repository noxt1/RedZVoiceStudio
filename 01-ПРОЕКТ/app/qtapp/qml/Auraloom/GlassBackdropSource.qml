import QtQuick
import QtQuick.Effects
import Auraloom 1.0

/// Один общий захват сцены под стеклянными поверхностями.
///
/// Снимается только слой контента (никогда само стекло), поэтому рекурсии
/// нет. Архитектура (по мотивам Liquid Glass Lab V2, см. LEGAL notices):
/// - sharp: резкий захват, из него шейдер берёт преломление, мелкий текст и
///   геометрию под стеклом;
/// - frost: вторая ветка из ТОГО ЖЕ захвата - даунсэмпл + гауссово размытие
///   один раз на весь интерфейс, все стеклянные поверхности читают её.
/// На панель не приходится ни одного собственного blur-прохода.
///
/// Обновление захвата ограничено: Full - каждый кадр только пока контент
/// реально движется, Balanced - 20 Гц, Reduced/Off - статичный кадр
/// (обновляется по изменению сцены, а не каждый кадр).
///
/// `sourceRect` ограничивает захват областью поверхности (попап): второй
/// захват тогда стоит только своей маленькой площади.
Item {
    id: root

    /// Слой контента, который виден сквозь стекло (не стеклянные панели).
    property Item sourceItem: null
    /// Контент сейчас движется: только тогда захват имеет смысл обновлять.
    property bool contentAnimating: false
    /// Доля разрешения sharp-захвата (1.0 = полное логическое разрешение).
    property real textureScale: 1.0
    /// Доля разрешения frost-ветки относительно sharp-захвата.
    property real frostScale: 0.5
    /// Сила размытия frost-ветки (MultiEffect blur, 0..1).
    property real frostBlur: 0.55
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

    /// Резкая текстура захвата для преломления и деталей.
    readonly property var captureTexture: capture
    /// Размытая ветка того же захвата для матовой компоненты.
    readonly property var frostTexture: frostCapture

    visible: false
    width: sourceItem ? sourceItem.width : 0
    height: sourceItem ? sourceItem.height : 0

    function refresh() {
        capture.scheduleUpdate()
        frostCapture.scheduleUpdate()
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

    // Одна общая frost-ветка: размытие считается здесь, а не в каждой панели.
    // MultiEffect рисует только в offscreen-текстуру frostCapture (root
    // невидим), поэтому в сцене лишнего прохода нет.
    MultiEffect {
        id: frostEffect
        source: capture
        width: capture.width
        height: capture.height
        autoPaddingEnabled: false
        blurEnabled: root.frostBlur > 0.0
        blur: root.frostBlur
        blurMax: 24
        saturation: 0.95
    }

    ShaderEffectSource {
        id: frostCapture
        objectName: "frostCapture"
        anchors.fill: parent
        sourceItem: frostEffect
        live: false
        hideSource: true
        recursive: false
        smooth: true
        textureSize: Qt.size(Math.max(1, Math.round(root.captureSize.width
                                                   * root.textureScale * root.frostScale)),
                             Math.max(1, Math.round(root.captureSize.height
                                                    * root.textureScale * root.frostScale)))
    }

    // Обновление с ограниченной частотой (Full 60 Гц, Balanced 20 Гц):
    // live-режим ShaderEffectSource не используем - при появлении нового
    // потребителя Qt перестаёт обновлять общую текстуру (воспроизведено).
    Timer {
        interval: root.updateIntervalMs
        repeat: true
        running: root.effectsEnabled && !root.reduced
                 && root.contentAnimating && !root.liveUpdates
        onTriggered: root.refresh()
    }
}
