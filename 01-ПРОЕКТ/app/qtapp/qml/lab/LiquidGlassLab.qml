import QtQuick
import Auraloom 1.0

/// Liquid Glass Lab - изолированный демонстрационный экран материала.
///
/// Не часть пользовательской навигации: открывается только
/// `python app/qtapp/glass_lab.py` (developer-only).
///
/// Сцена: настоящий контент Auraloom (текст, волна, цветовые поля, карточки,
/// прокручиваемая лента переводов, мягкий свет) внизу; поверх - три стеклянных
/// элемента: плавающая боковая навигация, компактная верхняя панель управления
/// и более плотный popover. Захват сцены общий (GlassBackdropSource), поэтому
/// стекло показывает реально видимый под ним контент, а не нарисованную имитацию.
Window {
    id: lab

    width: 1600
    height: 900
    minimumWidth: 1120
    minimumHeight: 720
    visible: true
    color: Theme.bg
    title: "Auraloom - Liquid Glass Lab (developer)"

    // ------------------------------------------------------------------
    // Состояние лаборатории
    // ------------------------------------------------------------------
    property string motionMode: "full"      // full | balanced | reduced | off
    property bool waveOn: true
    property bool scrollOn: true
    property bool freezeBackdrop: false
    property bool popoverOpen: false
    property int sceneVariant: 0
    property string section: "home"

    // Управляемые параметры материала (popover)
    property real tintBoost: 1.0
    property real refractionScale: 1.0
    property real blurScale: 1.0
    // Пресеты оптики: независимые frost / tint / преломление / дисперсия.
    property string materialPreset: "regular"   // clear | regular | frosted
    property bool diagnosticScene: false
    property bool refractionEnabled: true

    readonly property var presetValues: ({
        clear:   { frost: 0.03, tint: 0.05, refract: 1.05, dispersion: 0.18 },
        regular: { frost: 0.14, tint: 0.10, refract: 1.00, dispersion: 0.28 },
        frosted: { frost: 0.32, tint: 0.14, refract: 0.95, dispersion: 0.22 }
    })
    readonly property var preset: presetValues[materialPreset] || presetValues.regular
    readonly property real glassTint: preset.tint * tintBoost
    readonly property real glassFrost: preset.frost
    readonly property real glassRefraction: refractionEnabled
                                            ? preset.refract * refractionScale : 0.0
    readonly property real glassDispersion: preset.dispersion

    readonly property bool effectsOn: motionMode !== "off"
    readonly property bool contentAnimating: effectsOn && !freezeBackdrop
                                              && (waveOn || scrollOn)

    readonly property var scenes: [
        { name: "Ночная студия", color: "#4F6BF0", phrase: "Добро пожаловать в студию" },
        { name: "Изо-волна", color: "#28C67C", phrase: "Проверка микрофона" },
        { name: "Тёплый закат", color: "#E06B5A", phrase: "Начинаем запись" }
    ]
    readonly property var scene: scenes[sceneVariant % scenes.length]
    readonly property color sceneColor: scene.color

    readonly property var navItems: [
        { key: "home", icon: "icons/home.svg", label: "Главная" },
        { key: "live", icon: "icons/wave.svg", label: "Перевод" },
        { key: "voices", icon: "icons/mic.svg", label: "Голос" },
        { key: "settings", icon: "icons/settings.svg", label: "Настройки" },
        { key: "history", icon: "icons/history.svg", label: "История" }
    ]

    function sectionTitle(key) {
        if (key === "live") return "Живой перевод"
        if (key === "voices") return "Голос"
        if (key === "settings") return "Настройки"
        if (key === "history") return "История"
        return "Главная"
    }

    function navIndex(key) {
        for (var i = 0; i < navItems.length; i++)
            if (navItems[i].key === key) return i
        return 0
    }

    function applyMotion() {
        var mode = lab.motionMode
        Motion.apply({
            motionEnabled: mode !== "off",
            effectiveMotionMode: mode === "off" ? "reduced" : mode,
            motionSpeed: 100,
            backgroundEffects: mode === "full"
        })
    }
    onMotionModeChanged: applyMotion()
    Component.onCompleted: applyMotion()

    // Уровень «микрофона» для волны: демонстрационный сигнал лаборатории.
    property real waveLevel: 0.25
    property real wavePhase: 0
    Timer {
        interval: 40
        repeat: true
        running: lab.waveOn && lab.effectsOn
        onTriggered: {
            lab.wavePhase += 0.09
            lab.waveLevel = 0.22 + 0.20 * (0.5 + 0.5 * Math.sin(lab.wavePhase))
                       + 0.06 * Math.sin(lab.wavePhase * 2.7)
        }
    }

    // ==================================================================
    // Слой контента: всё, что видно ПОД стеклом (захватывается целиком)
    // ==================================================================
    Item {
        id: contentLayer
        anchors.fill: parent

        Rectangle { anchors.fill: parent; gradient: Theme.gradAppBg }

        // ---- мягкий динамический свет ----
        AmbientLight {
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: -60
            width: Math.min(680, parent.width * 0.55)
            height: 380
            intensity: 0.15
            lightColor: Theme.accent
        }
        AmbientLight {
            anchors.left: parent.left
            anchors.bottom: parent.bottom
            anchors.margins: -80
            width: Math.min(560, parent.width * 0.45)
            height: 430
            intensity: 0.16
            lightColor: Theme.accentPurple
        }
        AmbientLight {
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            anchors.rightMargin: -50
            width: Math.min(500, parent.width * 0.40)
            height: 400
            intensity: 0.10
            lightColor: Theme.accentCyan
        }

        // дрейфующее цветовое пятно: живой свет под стеклом
        Rectangle {
            id: driftOrb
            width: 380
            height: 380
            radius: 190
            color: lab.sceneColor
            opacity: 0.12
            x: parent.width * 0.52
            y: parent.height * 0.12
            SequentialAnimation on x {
                running: Motion.backgroundOn
                loops: Animation.Infinite
                NumberAnimation { to: lab.width * 0.62; duration: Motion.ambient(Motion.ambientDrift); easing.type: Easing.InOutSine }
                NumberAnimation { to: lab.width * 0.52; duration: Motion.ambient(Motion.ambientDrift); easing.type: Easing.InOutSine }
            }
            SequentialAnimation on y {
                running: Motion.backgroundOn
                loops: Animation.Infinite
                NumberAnimation { to: lab.height * 0.28; duration: Motion.ambient(Motion.ambientDrift * 1.3); easing.type: Easing.InOutSine }
                NumberAnimation { to: lab.height * 0.12; duration: Motion.ambient(Motion.ambientDrift * 1.3); easing.type: Easing.InOutSine }
            }
        }

        // ---- «обложка» под навигацией: цветное изображение с деталями,
        // чтобы стекло реально преломляло и размывало контент, а не градиент ----
        Item {
            id: artwork
            x: 0
            y: 150
            width: 320
            height: parent.height - 190
            clip: true

            Rectangle {
                anchors.fill: parent
                gradient: Gradient {
                    GradientStop { position: 0.0; color: "#1B2A6B" }
                    GradientStop { position: 0.35; color: lab.sceneColor }
                    GradientStop { position: 0.7; color: "#5A2A8F" }
                    GradientStop { position: 1.0; color: "#0B3B4A" }
                }
                opacity: 0.85
            }

            Repeater {
                model: 6
                delegate: Rectangle {
                    width: 90 + index * 26
                    height: width
                    radius: width / 2
                    x: (index * 61) % 220 - 40
                    y: index * 97 % Math.max(1, artwork.height - 100)
                    color: [Theme.accentCyan, Theme.accentMint, Theme.accentPurple,
                            Theme.warning, Theme.accent, Theme.danger][index % 6]
                    opacity: 0.20 + (index % 3) * 0.08
                }
            }

            Column {
                x: 22
                y: 24
                spacing: 6
                Text {
                    text: "AURA"
                    color: "#E8ECFA"
                    font.family: Theme.fontFamilyBrand
                    font.pixelSize: 54
                    font.weight: Theme.weightBold
                    opacity: 0.9
                }
                Text {
                    text: "liquid\nstudy 02"
                    color: "#FFFFFF"
                    font.family: Theme.fontFamilyMono
                    font.pixelSize: 22
                    lineHeight: 0.95
                    opacity: 0.75
                }
                Text {
                    width: 240
                    text: "цвет, текст и контраст под стеклом"
                    color: "#FFFFFF"
                    font.family: Theme.fontFamilyText
                    font.pixelSize: 12
                    wrapMode: Text.WordWrap
                    opacity: 0.70
                }
            }
        }

        // ---- заголовок сцены ----
        Column {
            x: 272
            y: 92
            spacing: 2
            Text {
                text: "Auraloom"
                color: Theme.textPrimary
                font.family: Theme.fontFamilyBrand
                font.pixelSize: 30
                font.weight: Theme.weightSemiBold
            }
            Text {
                text: "Liquid Glass Lab · Qt " + Qt.application.version
                      + " · " + (GraphicsInfo.api === GraphicsInfo.Direct3D11 ? "D3D11" : "RHI")
                      + " · developer prototype"
                color: Theme.textMuted
                font.family: Theme.fontFamilyText
                font.pixelSize: 11
            }
        }

        // ---- бегущая строка фраз: проходит под верхней панелью ----
        Item {
            id: ticker
            x: 0
            y: 26
            width: parent.width
            height: 44
            clip: true

            Row {
                id: tickerRow
                spacing: 10
                Repeater {
                    model: 14
                    delegate: Rectangle {
                        height: 30
                        width: tickerText.implicitWidth + 24
                        radius: 9
                        color: index % 3 === 0 ? Qt.rgba(1, 1, 1, 0.06)
                                              : Qt.rgba(1, 1, 1, 0.03)
                        border.width: 1
                        border.color: index % 3 === 0 ? lab.sceneColor : Theme.border
                        Text {
                            id: tickerText
                            anchors.centerIn: parent
                            text: ["RU → ES · привет, как дела", "ASR · faster-whisper",
                                   "MT · opus-mt", "TTS · Zonos", "PTT · F2",
                                   "RU → ES · добро пожаловать"][index % 6]
                            color: Theme.textSecondary
                            font.family: Theme.fontFamilyText
                            font.pixelSize: 11
                        }
                    }
                }
                NumberAnimation on x {
                    running: Motion.backgroundOn
                    loops: Animation.Infinite
                    from: 0
                    to: -tickerRow.width / 2
                    duration: 60000
                    easing.type: Easing.Linear
                }
            }
        }

        // ---- главная рабочая карточка: спокойный стандартный материал ----
        Rectangle {
            id: mainCard
            x: 272
            y: 150
            width: 620
            height: 280
            radius: 16
            gradient: Gradient {
                GradientStop { position: 0.0; color: Theme.surface1 }
                GradientStop { position: 1.0; color: Theme.surface0 }
            }
            border.width: 1
            border.color: Theme.border

            Column {
                anchors.fill: parent
                anchors.margins: 18
                spacing: 10

                Row {
                    spacing: 10
                    Icon { anchors.verticalCenter: parent.verticalCenter; source: "icons/wave.svg"; color: Theme.accentCyan; size: 18 }
                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        text: "Живой перевод · " + lab.sectionTitle(lab.section)
                        color: Theme.textPrimary
                        font.family: Theme.fontFamilyText
                        font.pixelSize: 17
                        font.weight: Theme.weightSemiBold
                    }
                }

                WaveBars {
                    width: parent.width
                    height: 54
                    level: lab.waveLevel
                    active: lab.waveOn
                    colorFrom: lab.sceneColor
                    colorTo: Theme.accentCyan
                }

                Text {
                    width: parent.width
                    text: "«" + lab.scene.phrase + "»"
                    color: Theme.textPrimary
                    font.family: Theme.fontFamilyText
                    font.pixelSize: 19
                    font.weight: Theme.weightMedium
                    elide: Text.ElideRight
                }
                Text {
                    width: parent.width
                    text: "→  «" + (lab.sceneVariant === 1 ? "Prueba de micrófono"
                            : lab.sceneVariant === 2 ? "Empezamos la grabación"
                            : "Bienvenido al estudio") + "»"
                    color: Theme.textSecondary
                    font.family: Theme.fontFamilyText
                    font.pixelSize: 15
                    elide: Text.ElideRight
                }

                Row {
                    spacing: 8
                    Repeater {
                        model: ["ES", "44.1 kHz", "16-bit", "opus-mt"]
                        delegate: Rectangle {
                            height: 22
                            width: chipText.implicitWidth + 16
                            radius: 11
                            color: Qt.rgba(1, 1, 1, 0.05)
                            border.width: 1
                            border.color: Theme.border
                            Text {
                                id: chipText
                                anchors.centerIn: parent
                                text: modelData
                                color: Theme.textMuted
                                font.family: Theme.fontFamilyMono
                                font.pixelSize: 10
                            }
                        }
                    }
                }

                Row {
                    spacing: 10
                    Rectangle {
                        width: 148
                        height: 32
                        radius: 10
                        gradient: Theme.gradAccentChip
                        Text {
                            anchors.centerIn: parent
                            text: "Начать слушать"
                            color: Theme.accentInk
                            font.family: Theme.fontFamilyText
                            font.pixelSize: 12
                            font.weight: Theme.weightSemiBold
                        }
                    }
                    Rectangle {
                        width: 124
                        height: 32
                        radius: 10
                        color: Theme.surface2
                        border.width: 1
                        border.color: Theme.borderStrong
                        Text {
                            anchors.centerIn: parent
                            text: "Зажать PTT"
                            color: Theme.textPrimary
                            font.family: Theme.fontFamilyText
                            font.pixelSize: 12
                        }
                    }
                }
            }
        }

        // ---- правая колонка: стандартные карточки ----
        Column {
            x: 912
            y: 150
            width: 412
            spacing: 12

            Rectangle {
                width: parent.width
                height: 132
                radius: 14
                color: Theme.surface0
                border.width: 1
                border.color: Theme.border

                Column {
                    anchors.fill: parent
                    anchors.margins: 14
                    spacing: 6
                    Text {
                        text: "Модели"
                        color: Theme.textPrimary
                        font.family: Theme.fontFamilyText
                        font.pixelSize: 14
                        font.weight: Theme.weightSemiBold
                    }
                    Repeater {
                        model: [
                            { role: "ASR", name: "faster-whisper", state: "готово", ok: true },
                            { role: "MT", name: "opus-mt-ru-es", state: "готово", ok: true },
                            { role: "TTS", name: "Zonos", state: "загрузка", ok: false }
                        ]
                        delegate: Row {
                            width: parent.width
                            spacing: 8
                            Rectangle { width: 6; height: 6; radius: 3; anchors.verticalCenter: parent.verticalCenter; color: modelData.ok ? Theme.success : Theme.warning }
                            Text { text: modelData.role; width: 34; color: Theme.textMuted; font.family: Theme.fontFamilyMono; font.pixelSize: 10; anchors.verticalCenter: parent.verticalCenter }
                            Text { text: modelData.name; width: 150; color: Theme.textSecondary; font.family: Theme.fontFamilyText; font.pixelSize: 11; anchors.verticalCenter: parent.verticalCenter }
                            Text { text: modelData.state; color: modelData.ok ? Theme.success : Theme.warning; font.family: Theme.fontFamilyText; font.pixelSize: 10; anchors.verticalCenter: parent.verticalCenter }
                        }
                    }
                }
            }

            Rectangle {
                width: parent.width
                height: 118
                radius: 14
                color: Theme.surface0
                border.width: 1
                border.color: Theme.border

                Column {
                    anchors.fill: parent
                    anchors.margins: 14
                    spacing: 8
                    Text {
                        text: "Направление"
                        color: Theme.textPrimary
                        font.family: Theme.fontFamilyText
                        font.pixelSize: 14
                        font.weight: Theme.weightSemiBold
                    }
                    Row {
                        spacing: 8
                        Rectangle { width: 90; height: 30; radius: 8; color: Theme.surface2; Text { anchors.centerIn: parent; text: "🇷🇺 Русский"; color: Theme.textPrimary; font.pixelSize: 11; font.family: Theme.fontFamilyText } }
                        Text { anchors.verticalCenter: parent.verticalCenter; text: "→"; color: Theme.textMuted }
                        Rectangle { width: 90; height: 30; radius: 8; color: Theme.surface2; Text { anchors.centerIn: parent; text: "🇪🇸 Español"; color: Theme.textPrimary; font.pixelSize: 11; font.family: Theme.fontFamilyText } }
                    }
                    Row {
                        spacing: 6
                        Repeater {
                            model: [Theme.accent, Theme.accentPurple, Theme.accentCyan, Theme.accentMint, Theme.warning]
                            delegate: Rectangle { width: 26; height: 18; radius: 6; color: modelData; opacity: 0.85 }
                        }
                    }
                }
            }

            Rectangle {
                width: parent.width
                height: 104
                radius: 14
                color: Theme.surface0
                border.width: 1
                border.color: Theme.border
                Column {
                    anchors.fill: parent
                    anchors.margins: 14
                    spacing: 6
                    Text { text: "Сцена под стеклом"; color: Theme.textPrimary; font.family: Theme.fontFamilyText; font.pixelSize: 14; font.weight: Theme.weightSemiBold }
                    Text { text: lab.scene.name + " · вариант " + (lab.sceneVariant + 1); color: lab.sceneColor; font.family: Theme.fontFamilyText; font.pixelSize: 12 }
                    Text { text: "Цвет, текст и волна меняются кнопкой в popover."; width: parent.width; wrapMode: Text.WordWrap; color: Theme.textMuted; font.family: Theme.fontFamilyText; font.pixelSize: 10 }
                }
            }
        }

        // ---- лента переводов: движущийся контент под неподвижным стеклом ----
        Item {
            id: transcriptBand
            x: 40
            anchors.bottom: parent.bottom
            anchors.bottomMargin: 22
            width: parent.width - 80
            height: Math.min(300, parent.height * 0.36)
            clip: true

            Rectangle {
                anchors.fill: parent
                radius: 14
                color: "#D9060A18"
                border.width: 1
                border.color: Theme.border
            }

            Column {
                anchors.fill: parent
                anchors.margins: 14
                spacing: 6

                Row {
                    spacing: 10
                    Icon { anchors.verticalCenter: parent.verticalCenter; source: "icons/history.svg"; color: Theme.accentCyan; size: 15 }
                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        text: "История переводов · живая лента под стеклом"
                        color: Theme.textPrimary
                        font.family: Theme.fontFamilyText
                        font.pixelSize: 13
                        font.weight: Theme.weightSemiBold
                    }
                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        text: lab.scrollOn ? "scroll" : "pause"
                        color: Theme.textMuted
                        font.family: Theme.fontFamilyMono
                        font.pixelSize: 10
                    }
                }

                ListView {
                    id: transcript
                    objectName: "labTranscript"
                    width: parent.width
                    height: parent.height - 26
                    clip: true
                    spacing: 2
                    boundsBehavior: Flickable.StopAtBounds

                    property int rowCount: 60
                    model: rowCount

                    delegate: Item {
                        width: transcript.width
                        height: 30
                        Row {
                            anchors.fill: parent
                            anchors.leftMargin: 6
                            anchors.rightMargin: 6
                            spacing: 10
                            Text {
                                width: 46
                                anchors.verticalCenter: parent.verticalCenter
                                text: "12:" + (10 + (index * 7) % 49)
                                color: Theme.textMuted
                                font.family: Theme.fontFamilyMono
                                font.pixelSize: 10
                            }
                            Rectangle {
                                width: 6; height: 6; radius: 3
                                anchors.verticalCenter: parent.verticalCenter
                                color: index % 3 === 0 ? lab.sceneColor : Theme.accentCyan
                            }
                            Text {
                                width: parent.width * 0.42
                                anchors.verticalCenter: parent.verticalCenter
                                text: ["Добро пожаловать в студию", "Начинаем запись", "Проверка микрофона", "Перевод готов", "Слушаю внимательно"][index % 5]
                                color: Theme.textPrimary
                                elide: Text.ElideRight
                                font.family: Theme.fontFamilyText
                                font.pixelSize: 12
                            }
                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                text: "→"
                                color: Theme.textMuted
                                font.pixelSize: 11
                            }
                            Text {
                                width: parent.width * 0.38
                                anchors.verticalCenter: parent.verticalCenter
                                text: ["Bienvenido al estudio", "Empezamos la grabación", "Prueba de micrófono", "Traducción lista", "Escuchando con atención"][index % 5]
                                color: Theme.textSecondary
                                elide: Text.ElideRight
                                font.family: Theme.fontFamilyText
                                font.pixelSize: 12
                            }
                        }
                    }
                }
            }

            // прокрутка ленты: единственный источник движения для доказательства
            Timer {
                interval: 33
                repeat: true
                running: lab.scrollOn && lab.effectsOn
                onTriggered: {
                    var max = transcript.contentHeight - transcript.height
                    if (max <= 0)
                        return
                    transcript.contentY += 1.4
                    if (transcript.contentY >= max)
                        transcript.contentY = 0
                }
            }
        }

        // нижняя служебная строка
        Text {
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            anchors.rightMargin: 40
            anchors.bottomMargin: 6
            text: "developer lab · сцена не входит в пользовательскую навигацию"
            color: Theme.textMuted
            font.family: Theme.fontFamilyMono
            font.pixelSize: 9
        }

        // ---- диагностический фон: линии, сетка, полосы, текст, волна ----
        DiagnosticBackdrop {
            objectName: "labDiagnosticBackdrop"
            anchors.fill: parent
            visible: lab.diagnosticScene
            z: 5
        }
    }

    // ==================================================================
    // Общий захват сцены для всех стеклянных поверхностей (sharp + frost).
    // ==================================================================
    GlassBackdropSource {
        id: backdrop
        objectName: "labBackdrop"
        sourceItem: contentLayer
        contentAnimating: lab.contentAnimating
    }

    // Маленький захват только для popover: как только второй видимый
    // ShaderEffect начинает читать общую текстуру, Qt перестаёт обновлять её
    // для остальных (воспроизведено в этой сессии: nav diff ~0 при открытом
    // popover). Захват ограничен площадью popover, а не экраном, и делит ту
    // же frost-ветку. Это не «полный захват на панель».
    GlassBackdropSource {
        id: popoverBackdrop
        objectName: "labPopoverBackdrop"
        sourceItem: contentLayer
        contentAnimating: lab.contentAnimating && lab.popoverOpen
        sourceRect: {
            var p = popover.mapToItem(contentLayer, -50, -50)
            return Qt.rect(Math.max(0, p.x), Math.max(0, p.y),
                           popover.width + 100, popover.height + 100)
        }
    }

    // ==================================================================
    // 1. Плавающая боковая навигация - стекло
    // ==================================================================
    GlassSurface {
        id: nav
        objectName: "labNav"
        material: "nav"
        radius: 22
        backdropSource: backdrop
        tintOpacity: lab.glassTint
        frostAmount: lab.glassFrost
        refractStrength: lab.glassRefraction
        dispersion: lab.glassDispersion
        blurScale: lab.blurScale
        width: 216
        height: 430
        anchors.left: parent.left
        anchors.leftMargin: 24
        anchors.verticalCenter: parent.verticalCenter

        // Единый индикатор активной секции: всегда видим и только
        // переезжает. Переключение видимости ShaderEffect останавливает
        // обновление общего захвата в этом окружении (см. отчёт),
        // поэтому индикатор - один постоянный элемент, как в main.qml.
        GlassSurface {
            objectName: "labNavPill"
            x: 12
            width: nav.width - 24
            height: 44
            y: 12 + 40 + 4 + 1 + 4 + lab.navIndex(lab.section) * 48
            radius: 12
            material: "control"
            backdropSource: backdrop
            tintOpacity: Math.min(0.4, lab.glassTint * 1.1)
            frostAmount: Math.min(0.4, lab.glassFrost * 1.1)
            refractStrength: lab.glassRefraction
            dispersion: lab.glassDispersion
            blurScale: lab.blurScale
            edgeLight: 0.8
            Behavior on y {
                NumberAnimation { duration: Motion.dur(Motion.navIndicator); easing.type: Easing.OutCubic }
            }
        }

        Column {
            anchors.fill: parent
            anchors.margins: 12
            spacing: 4

            Row {
                width: parent.width
                height: 40
                spacing: 10
                LogoMark { size: 26; anchors.verticalCenter: parent.verticalCenter }
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: "Auraloom"
                    color: Theme.textPrimary
                    font.family: Theme.fontFamilyBrand
                    font.pixelSize: 17
                    font.weight: Theme.weightSemiBold
                }
            }

            Divider { width: parent.width }

            Repeater {
                model: lab.navItems
                delegate: Item {
                    id: navEntry

                    readonly property bool active: lab.section === modelData.key
                    property bool hovered: entryHover.hovered

                    width: parent.width
                    height: 44
                    activeFocusOnTab: true
                    objectName: "labNav_" + modelData.key

                    Keys.onDownPressed: {
                        var next = navEntry.nextItemInFocusChain(true)
                        if (next) next.forceActiveFocus()
                    }
                    Keys.onUpPressed: {
                        var prev = navEntry.nextItemInFocusChain(false)
                        if (prev) prev.forceActiveFocus()
                    }
                    Keys.onReturnPressed: lab.section = modelData.key
                    Keys.onEnterPressed: lab.section = modelData.key
                    Keys.onSpacePressed: lab.section = modelData.key

                    // активный индикатор - общая стеклянная пилюля выше,
                    // здесь только локальный hover/focus отклик
                    Rectangle {
                        anchors.fill: parent
                        radius: 12
                        color: navEntry.hovered && !navEntry.active
                               ? Qt.rgba(1, 1, 1, 0.06) : "transparent"
                        border.width: navEntry.activeFocus ? 1 : 0
                        border.color: Theme.accent
                        Behavior on color { ColorAnimation { duration: Motion.dur(Motion.hover) } }
                    }

                    Row {
                        anchors.left: parent.left
                        anchors.leftMargin: 12
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 10
                        Icon {
                            anchors.verticalCenter: parent.verticalCenter
                            source: modelData.icon
                            color: navEntry.active ? Theme.accentBright : Theme.textSecondary
                            size: 17
                        }
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            text: modelData.label
                            color: navEntry.active ? Theme.textPrimary : Theme.textSecondary
                            font.family: Theme.fontFamilyText
                            font.pixelSize: 13
                            font.weight: navEntry.active ? Theme.weightSemiBold : Theme.weightMedium
                        }
                    }

                    HoverHandler { id: entryHover }
                    TapHandler {
                        onTapped: {
                            navEntry.forceActiveFocus()
                            lab.section = modelData.key
                        }
                    }
                }
            }

            Item { width: 1; height: 6 }

            Text {
                width: parent.width
                text: "Стекло: " + lab.motionMode + (lab.freezeBackdrop ? " · фон заморожен" : " · живой захват")
                color: Theme.textMuted
                font.family: Theme.fontFamilyMono
                font.pixelSize: 9
                wrapMode: Text.WordWrap
            }
        }
    }

    // ==================================================================
    // Материальный пробник: пустая стеклянная плашка над лентой.
    // Собственного текста нет - только так размытие фона измеримо
    // (подпись вынесена за пределы плашки).
    // ==================================================================
    GlassSurface {
        id: glassProbe
        objectName: "labGlassProbe"
        material: "control"
        radius: 14
        backdropSource: backdrop
        tintOpacity: lab.glassTint
        frostAmount: lab.glassFrost
        refractStrength: lab.glassRefraction
        dispersion: lab.glassDispersion
        blurScale: lab.blurScale
        x: 100
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 58
        width: 160
        height: 80

        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.top: parent.bottom
            anchors.topMargin: 3
            text: "material probe"
            color: Theme.textMuted
            font.family: Theme.fontFamilyMono
            font.pixelSize: 9
        }
    }

    // ==================================================================
    // 2. Компактная верхняя панель управления - стекло
    // ==================================================================
    GlassSurface {
        id: topBar
        objectName: "labTopBar"
        material: "panel"
        radius: 18
        backdropSource: backdrop
        tintOpacity: lab.glassTint
        frostAmount: lab.glassFrost
        refractStrength: lab.glassRefraction
        dispersion: lab.glassDispersion
        blurScale: lab.blurScale
        x: 272
        y: 20
        width: 680
        height: 56

        Row {
            anchors.fill: parent
            anchors.leftMargin: 10
            anchors.rightMargin: 10
            spacing: 8

            // сегменты режима движения: обычный материал, не стекло
            Row {
                anchors.verticalCenter: parent.verticalCenter
                spacing: 2
                Repeater {
                    model: [
                        { key: "full", label: "Full" },
                        { key: "balanced", label: "Balanced" },
                        { key: "reduced", label: "Reduced" },
                        { key: "off", label: "Off" }
                    ]
                    delegate: Rectangle {
                        objectName: "labMode_" + modelData.key
                        width: 62
                        height: 28
                        radius: 8
                        color: lab.motionMode === modelData.key ? Theme.accent : "transparent"
                        border.width: 1
                        border.color: lab.motionMode === modelData.key ? Theme.accentBright : Theme.border
                        Behavior on color { ColorAnimation { duration: Motion.dur(Motion.hover) } }
                        Text {
                            anchors.centerIn: parent
                            text: modelData.label
                            color: lab.motionMode === modelData.key ? Theme.textOnAccent : Theme.textSecondary
                            font.family: Theme.fontFamilyText
                            font.pixelSize: 11
                            font.weight: Theme.weightMedium
                        }
                        TapHandler { onTapped: lab.motionMode = modelData.key }
                    }
                }
            }

            Rectangle {
                width: 1
                height: 26
                color: Theme.divider
                anchors.verticalCenter: parent.verticalCenter
            }

            AppSwitch {
                anchors.verticalCenter: parent.verticalCenter
                checked: !lab.freezeBackdrop
                label: "Захват"
                onToggled: (on) => lab.freezeBackdrop = !on
            }

            AppSwitch {
                anchors.verticalCenter: parent.verticalCenter
                checked: lab.scrollOn
                label: "Лента"
                onToggled: (on) => lab.scrollOn = on
            }

            Item { width: 1; height: 1 }

            // триггер popover - стеклянная кнопка с локальной реакцией
            GlassSurface {
                objectName: "labGlassTrigger"
                anchors.verticalCenter: parent.verticalCenter
                width: 96
                height: 34
                radius: 11
                material: "control"
                backdropSource: backdrop
                tintOpacity: lab.glassTint
                frostAmount: lab.glassFrost
                refractStrength: lab.glassRefraction
                dispersion: lab.glassDispersion
                blurScale: lab.blurScale
                interactive: true
                onClicked: lab.popoverOpen = !lab.popoverOpen

                Text {
                    anchors.centerIn: parent
                    text: lab.popoverOpen ? "Скрыть" : "Стекло"
                    color: Theme.textPrimary
                    font.family: Theme.fontFamilyText
                    font.pixelSize: 12
                    font.weight: Theme.weightMedium
                }
            }
        }
    }

    // ==================================================================
    // 3. Popover - более выраженное стекло с интерактивными контролами
    // ==================================================================
    GlassSurface {
        id: popover
        objectName: "labPopover"
        material: "popover"
        radius: 20
        backdropSource: popoverBackdrop
        tintOpacity: Math.min(0.4, lab.glassTint * 1.2)
        frostAmount: Math.min(0.4, lab.glassFrost * 1.2)
        refractStrength: lab.glassRefraction
        dispersion: lab.glassDispersion
        blurScale: lab.blurScale
        x: 610
        y: 88
        width: 342
        height: 470
        transformOrigin: Item.Top
        visible: opacity > 0.01
        opacity: lab.popoverOpen ? 1 : 0
        scale: lab.popoverOpen ? 1 : 0.96
        Behavior on opacity { NumberAnimation { duration: Motion.dur(Motion.panel); easing.type: Easing.OutCubic } }
        Behavior on scale { NumberAnimation { duration: Motion.dur(Motion.panel); easing.type: Easing.OutCubic } }

        Shortcut {
            enabled: lab.popoverOpen
            sequence: "Escape"
            onActivated: lab.popoverOpen = false
        }

        Column {
            anchors.fill: parent
            anchors.margins: 16
            spacing: 10

            Row {
                width: parent.width
                Text {
                    text: "Материал стекла"
                    color: Theme.textPrimary
                    font.family: Theme.fontFamilyText
                    font.pixelSize: 15
                    font.weight: Theme.weightSemiBold
                }
                Item { width: parent.width - 130; height: 1 }
                Text {
                    text: "popover"
                    color: Theme.accentBright
                    font.family: Theme.fontFamilyMono
                    font.pixelSize: 10
                    anchors.verticalCenter: parent.verticalCenter
                }
            }

            AppSlider {
                width: parent.width
                label: "Плотность тона"
                from: 20
                to: 160
                value: lab.tintBoost * 100
                onMoved: (v) => lab.tintBoost = v / 100
            }
            AppSlider {
                width: parent.width
                label: "Преломление"
                from: 0
                to: 100
                value: lab.refractionScale * 40
                onMoved: (v) => lab.refractionScale = v / 40
            }
            AppSlider {
                width: parent.width
                label: "Размытие frost-ветки"
                from: 0
                to: 100
                value: lab.blurScale * 100
                onMoved: (v) => lab.blurScale = v / 100
            }

            Row {
                width: parent.width
                spacing: 6
                Repeater {
                    model: [
                        { key: "clear", label: "Clear" },
                        { key: "regular", label: "Regular" },
                        { key: "frosted", label: "Frosted" }
                    ]
                    delegate: Rectangle {
                        objectName: "labPreset_" + modelData.key
                        width: (parent.width - 12) / 3
                        height: 28
                        radius: 8
                        color: lab.materialPreset === modelData.key
                               ? Theme.accent : Qt.rgba(1, 1, 1, 0.06)
                        border.width: 1
                        border.color: lab.materialPreset === modelData.key
                                      ? Theme.accentBright : Theme.border
                        Text {
                            anchors.centerIn: parent
                            text: modelData.label
                            color: lab.materialPreset === modelData.key
                                   ? Theme.textOnAccent : Theme.textSecondary
                            font.family: Theme.fontFamilyText
                            font.pixelSize: 11
                        }
                        TapHandler { onTapped: lab.materialPreset = modelData.key }
                    }
                }
            }

            Row {
                width: parent.width
                spacing: 8
                AppSwitch {
                    checked: lab.diagnosticScene
                    label: "Диагностика"
                    onToggled: (on) => lab.diagnosticScene = on
                }
                AppSwitch {
                    checked: lab.refractionEnabled
                    label: "Преломление"
                    onToggled: (on) => lab.refractionEnabled = on
                }
            }

            AppSwitch {
                checked: lab.freezeBackdrop
                label: "Заморозить фон"
                onToggled: (on) => lab.freezeBackdrop = on
            }

            Divider { width: parent.width }

            Row {
                width: parent.width
                spacing: 8

                GlassSurface {
                    objectName: "labSceneButton"
                    width: (parent.width - 8) / 2
                    height: 36
                    radius: 11
                    material: "control"
                    backdropSource: backdrop
                    tintOpacity: lab.glassTint
                    frostAmount: lab.glassFrost
                    refractStrength: lab.glassRefraction
                    dispersion: lab.glassDispersion
                    blurScale: lab.blurScale
                    interactive: true
                    onClicked: lab.sceneVariant = (lab.sceneVariant + 1) % lab.scenes.length

                    Text {
                        anchors.centerIn: parent
                        text: "Сменить сцену"
                        color: Theme.textPrimary
                        font.family: Theme.fontFamilyText
                        font.pixelSize: 12
                    }
                }

                GlassSurface {
                    objectName: "labResetButton"
                    width: (parent.width - 8) / 2
                    height: 36
                    radius: 11
                    material: "control"
                    backdropSource: backdrop
                    tintOpacity: lab.glassTint
                    frostAmount: lab.glassFrost
                    refractStrength: lab.glassRefraction
                    dispersion: lab.glassDispersion
                    blurScale: lab.blurScale
                    interactive: true
                    onClicked: {
                        lab.tintBoost = 1.0
                        lab.refractionScale = 1.0
                        lab.blurScale = 1.0
                        lab.sceneVariant = 0
                    }

                    Text {
                        anchors.centerIn: parent
                        text: "Сброс"
                        color: Theme.textPrimary
                        font.family: Theme.fontFamilyText
                        font.pixelSize: 12
                    }
                }
            }

            Text {
                width: parent.width
                text: "Tab - фокус · Esc - закрыть · кнопки и слайдеры реагируют на hover/press"
                color: Theme.textMuted
                font.family: Theme.fontFamilyText
                font.pixelSize: 9
                wrapMode: Text.WordWrap
            }
        }
    }
}
