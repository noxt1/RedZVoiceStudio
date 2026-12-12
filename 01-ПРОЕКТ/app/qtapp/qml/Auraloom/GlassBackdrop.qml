import QtQuick
import QtQuick.Effects
import Auraloom 1.0

/// Один проход «замороженного» фона на всю страницу: настоящий frosted-glass
/// backdrop без MultiEffect на каждой карточке.
///
/// Снимает уже нарисованный фоновый слой (градиент + мягкий свет), размывает
/// его и кладёт под полупрозрачные стеклянные поверхности. Живой захват
/// включён только когда фон действительно анимируется (Full Motion), иначе
/// текстура снимается один раз. В Reduced/Off шейдер размытия не рисуется.
Item {
    id: root

    property Item source: null
    /// Живой захват: только для реально анимированного фона.
    property bool animated: false
    property real blurAmount: 0.55

    visible: root.source !== null

    ShaderEffectSource {
        id: capture
        anchors.fill: parent
        sourceItem: root.source
        live: root.animated && Motion.backgroundOn
        hideSource: false
        recursive: false
        mipmap: true
        smooth: true
        // Половина разрешения: размытие всё равно гасит детали, а цена ниже.
        textureSize: Qt.size(Math.max(1, Math.round(width / 2)),
                             Math.max(1, Math.round(height / 2)))
    }

    MultiEffect {
        anchors.fill: parent
        source: capture
        // Дорогое размытие только там, где движение разрешено.
        blurEnabled: Motion.glowOn
        blur: Motion.glowOn ? root.blurAmount : 0.0
        blurMax: 32
        saturation: 0.95
    }
}
