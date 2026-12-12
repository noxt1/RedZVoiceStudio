import QtQuick
import QtQuick.Controls
import Auraloom 1.0

/// Настройки — неоновый каркас: общие параметры, перевод/модели,
/// устройства и состояние движка. Вся логика и привязки сохранены.
Item {
    id: page

    property string hkDraft: appState.hotkeyCombo
    property string diagText: ""

    property var micItems: []
    property int micIndex: -1
    property var outItems: []
    property int outIndex: -1
    property var monitorItems: []
    property int monitorIndex: 0

    // ---- живые истории телеметрии (только реальные значения) ----
    property var cpuHistory: []
    property var ramHistory: []
    property var vramHistory: []
    property var latencyHistory: []
    property var queueHistory: []

    function pushSample(arr, value) {
        var out = (arr || []).slice()
        out.push(Number(value) || 0)
        if (out.length > 60) out.shift()
        return out
    }

    readonly property var sessions: [
        {
            "name": "ASR",
            "text": appState.engineState === "READY"
                    ? (liveEngine.busy ? "Активен" : "Готов")
                    : (appState.engineState === "LOADING" ? "Загрузка"
                       : (appState.engineState === "ERROR" ? "Ошибка" : "Остановлен")),
            "state": appState.engineState === "READY"
                     ? (liveEngine.busy ? "loading" : "ready")
                     : (appState.engineState === "LOADING" ? "loading"
                        : (appState.engineState === "ERROR" ? "error" : "idle"))
        },
        {
            "name": "MT",
            "text": appState.engineState === "READY" ? "Готов" : "Нет движка",
            "state": appState.engineState === "READY" ? "ready"
                     : (appState.engineState === "ERROR" ? "error" : "idle")
        },
        {
            "name": "TTS",
            "text": liveEngine.ttsState,
            "state": liveEngine.ttsState === "READY" ? "ready"
                     : (liveEngine.ttsState === "LOADING" || liveEngine.ttsState === "WARMING"
                        ? "loading"
                        : (liveEngine.ttsState === "ERROR" || liveEngine.ttsState === "MODEL_MISSING"
                           ? "error" : "idle"))
        },
        {
            "name": "Audio Output",
            "text": appState.bridgeOn ? "Мост включён" : "Мост выключен",
            "state": appState.bridgeOn ? "ready" : "idle"
        },
        {
            "name": "Incoming",
            "text": !liveEngine.incomingOn ? "Выключен"
                    : (liveEngine.incomingActive ? "Активен" : "Готов"),
            "state": !liveEngine.incomingOn ? "idle"
                     : (liveEngine.incomingActive ? "loading" : "ready")
        },
        {
            "name": "Outgoing",
            "text": liveEngine.outgoingOn ? "Включён" : "Выключен",
            "state": liveEngine.outgoingOn ? "ready" : "idle"
        }
    ]

    readonly property var telemetry: [
        {
            "label": "CPU",
            "value": systemStats.cpuPercent.toFixed(0) + "%",
            "values": page.cpuHistory,
            "color": Theme.accentCyan
        },
        {
            "label": "RAM",
            "value": systemStats.ramTotalMb > 0
                     ? (systemStats.ramUsedMb / 1024).toFixed(1) + " / "
                       + (systemStats.ramTotalMb / 1024).toFixed(1) + " ГБ"
                     : "нет данных",
            "values": page.ramHistory,
            "color": Theme.accentBlue
        },
        {
            "label": "VRAM",
            "value": appState.vramTotal > 0
                     ? (appState.vramUsed / 1024).toFixed(1) + " / "
                       + (appState.vramTotal / 1024).toFixed(1) + " ГБ"
                     : "нет данных",
            "values": page.vramHistory,
            "color": Theme.accent
        },
        {
            "label": "Задержка",
            "value": liveEngine.lastMetrics["total_ms"] !== undefined
                     ? liveEngine.lastMetrics["total_ms"] + " мс" : "нет данных",
            "values": page.latencyHistory,
            "color": Theme.success
        },
        {
            "label": "Очередь",
            "value": liveEngine.lastMetrics["queue"] !== undefined
                     ? String(liveEngine.lastMetrics["queue"]) : "нет данных",
            "values": page.queueHistory,
            "color": Theme.warning
        }
    ]

    readonly property var uiLangItems: [{ "label": "Русский", "value": "ru" }]
    readonly property var bankLangItems: [
        { "label": "Испанский (es)", "value": "es" },
        { "label": "Английский (en)", "value": "en" },
        { "label": "Old West (ow)", "value": "ow" },
        { "label": "Итальянский (it)", "value": "it" }
    ]
    readonly property var screenItems: [
        { "label": "Полный экран", "value": "full" },
        { "label": "Окно", "value": "window" }
    ]
    readonly property var modeItems: [
        { "label": "Fast — минимальная задержка", "value": "fast" },
        { "label": "Balanced — баланс", "value": "balanced" },
        { "label": "Quality — максимум качества", "value": "quality" },
        { "label": "Manual — ручной выбор", "value": "manual" }
    ]
    readonly property var motionModeItems: [
        { "label": "Авто (по железу)", "value": "auto" },
        { "label": "Full Motion", "value": "full" },
        { "label": "Balanced Motion", "value": "balanced" },
        { "label": "Reduced Motion", "value": "reduced" }
    ]

    function motionIndex() {
        for (var i = 0; i < motionModeItems.length; i++)
            if (motionModeItems[i].value === appState.motionMode) return i
        return 0
    }

    function motionWord(code) {
        if (code === "reduced") return "уменьшенный"
        if (code === "balanced") return "сбалансированный"
        if (code === "full") return "полный"
        return code
    }

    function modeIndex() {
        for (var i = 0; i < modeItems.length; i++)
            if (modeItems[i].value === appState.mode) return i
        return 1
    }

    function bankIndex() {
        for (var i = 0; i < bankLangItems.length; i++) {
            if (bankLangItems[i].value === appState.bankLang) return i
        }
        return 0
    }

    function asrIndex() {
        var items = liveEngine.asrModels
        var want = appState.asrModel
        for (var i = 0; i < items.length; i++)
            if (want && items[i].name === want) return i
        for (var j = 0; j < items.length; j++)
            if (items[j].active) return j
        return 0
    }

    function refreshDevices() {
        var ins = appState.inputDevices
        var outs = appState.outputDevices
        var mi = []
        for (var i = 0; i < ins.length; i++) mi.push({ "label": ins[i].name, "value": ins[i].id })
        var mo = []
        for (var j = 0; j < outs.length; j++) mo.push({ "label": outs[j].name, "value": outs[j].id })
        page.micItems = mi
        page.outItems = mo
        var mm = [{ "label": "авто (наушники по умолчанию)", "value": -1 }]
        for (var m = 0; m < outs.length; m++)
            mm.push({ "label": outs[m].name, "value": outs[m].id })
        page.monitorItems = mm

        var idx = -1
        for (var k = 0; k < mi.length; k++) if (mi[k].value === appState.inDevice) idx = k
        page.micIndex = idx
        var odx = -1
        for (var n = 0; n < mo.length; n++) if (mo[n].value === appState.outDevice) odx = n
        page.outIndex = odx
        var mdx = 0
        for (var p = 0; p < mm.length; p++)
            if (mm[p].value === appState.monitorDevice) mdx = p
        page.monitorIndex = mdx
    }

    Component.onCompleted: refreshDevices()

    // Снимок диагностики обновляется раз в секунду: устройства и мост
    // меняются на лету, а обновлять всё окно из-за этого не нужно.
    Timer {
        interval: 1000
        running: true
        repeat: true
        triggeredOnStart: true
        onTriggered: page.diagText = appState.diagnostics()
    }

    Connections {
        target: appState
        function onDevicesChanged() { page.refreshDevices() }
        function onSettingsChanged() { }
        function onVramChanged() {
            page.vramHistory = page.pushSample(page.vramHistory, appState.vramUsed)
        }
    }

    Column {
        anchors.fill: parent
        spacing: 14

        // ---------------- шапка ----------------
        Item {
            width: parent.width
            height: 84

            Row {
                anchors.left: parent.left
                anchors.verticalCenter: parent.verticalCenter
                spacing: 16

                Rectangle {
                    width: 56
                    height: 56
                    radius: 16
                    color: Theme.accentTile
                    border.width: 1
                    border.color: Theme.accentDeep
                    anchors.verticalCenter: parent.verticalCenter

                    Glow {
                        anchors.fill: parent
                        glowColor: Theme.accent
                        intensity: 0.45
                        cornerRadius: 16
                    }

                    Icon {
                        anchors.centerIn: parent
                        source: "icons/settings.svg"
                        color: Theme.accentCyan
                        size: 26
                    }
                }

                Column {
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 2

                    Text {
                        text: "Настройки"
                        color: Theme.textPrimary
                        font.family: Theme.fontFamilyText
                        font.pixelSize: 27
                        font.weight: Theme.weightSemiBold
                    }
                    Text {
                        text: "Интерфейс, перевод, устройства и состояние движка"
                        color: Theme.textSecondary
                        font.family: Theme.fontFamilyText
                        font.pixelSize: 12
                    }
                }
            }
        }

        // ---------------- контент ----------------
        Flickable {
            width: parent.width
            height: parent.height - 98
            clip: true
            contentWidth: width
            contentHeight: body.implicitHeight
            boundsBehavior: Flickable.StopAtBounds
            // Без видимого ползунка было непонятно, что низ «Управления»
            // не обрезан, а просто требует прокрутки.
            ScrollBar.vertical: ScrollBar {
                policy: body.implicitHeight > parent.height ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff
                width: 6
                contentItem: Rectangle {
                    implicitWidth: 6
                    radius: 3
                    color: Theme.accent
                    opacity: 0.55
                }
                background: Rectangle { color: "transparent" }
            }

            Row {
                id: body
                width: parent.width
                spacing: 14

                // ============ левая колонка ============
                Column {
                    width: parent.width - 334
                    spacing: 14

                    // ---------- общие ----------
                    Card {
                        width: parent.width
                        implicitHeight: general.implicitHeight + 32
                        padding: 16

                        Column {
                            id: general
                            width: parent.width
                            spacing: 10

                            Text {
                                text: "Общие"
                                color: Theme.textPrimary
                                font.family: Theme.fontFamilyText
                                font.pixelSize: 15
                                font.weight: Theme.weightSemiBold
                            }

                            Row {
                                width: parent.width
                                spacing: 10
                                Icon { source: "icons/layers.svg"; color: Theme.textMuted; size: 16; anchors.verticalCenter: parent.verticalCenter }
                                Text { text: "Язык интерфейса"; width: 180; color: Theme.textSecondary; font.family: Theme.fontFamilyText; font.pixelSize: 13; anchors.verticalCenter: parent.verticalCenter }
                                AppCombo { width: parent.width - 206; model: page.uiLangItems; currentIndex: 0; currentText: page.uiLangItems[0].label }
                            }

                            Row {
                                width: parent.width
                                spacing: 10
                                Icon { source: "icons/translate.svg"; color: Theme.textMuted; size: 16; anchors.verticalCenter: parent.verticalCenter }
                                Text { text: "Язык банка фраз"; width: 180; color: Theme.textSecondary; font.family: Theme.fontFamilyText; font.pixelSize: 13; anchors.verticalCenter: parent.verticalCenter }
                                AppCombo { width: parent.width - 206; model: page.bankLangItems; currentIndex: page.bankIndex(); currentText: page.bankLangItems[page.bankIndex()].label; onActivated: (i) => appState.setBankLang(page.bankLangItems[i].value) }
                            }

                            Row {
                                width: parent.width
                                spacing: 10
                                Icon { source: "icons/folder.svg"; color: Theme.textMuted; size: 16; anchors.verticalCenter: parent.verticalCenter }
                                Text { text: "Режим экрана"; width: 180; color: Theme.textSecondary; font.family: Theme.fontFamilyText; font.pixelSize: 13; anchors.verticalCenter: parent.verticalCenter }
                                AppCombo { width: parent.width - 206; model: page.screenItems; currentIndex: appState.fullscreen ? 0 : 1; currentText: appState.fullscreen ? "Полный экран" : "Окно"; onActivated: (i) => appState.setFullscreen(i === 0) }
                            }

                            Rectangle { width: parent.width; height: 1; color: Theme.border }

                            Row {
                                width: parent.width; spacing: 10
                                Icon { source: "icons/info.svg"; color: Theme.textMuted; size: 16; anchors.verticalCenter: parent.verticalCenter }
                                Text { text: "Показывать подсказки"; width: 180; color: Theme.textSecondary; font.family: Theme.fontFamilyText; font.pixelSize: 13; anchors.verticalCenter: parent.verticalCenter }
                                AppSwitch { checked: appState.hintsOn; onToggled: (on) => appState.setHints(on) }
                            }

                            Row {
                                width: parent.width; spacing: 10
                                Icon { source: "icons/bolt.svg"; color: Theme.textMuted; size: 16; anchors.verticalCenter: parent.verticalCenter }
                                Text { text: "Автозагрузка моделей"; width: 180; color: Theme.textSecondary; font.family: Theme.fontFamilyText; font.pixelSize: 13; anchors.verticalCenter: parent.verticalCenter }
                                AppSwitch { checked: appState.autoStartEngine; onToggled: (on) => appState.setAutoStartEngine(on) }
                                Text { text: "по умолчанию выкл."; color: Theme.textMuted; font.family: Theme.fontFamilyText; font.pixelSize: 11; anchors.verticalCenter: parent.verticalCenter }
                            }

                            Row {
                                width: parent.width; spacing: 10
                                Icon { source: "icons/folder.svg"; color: Theme.textMuted; size: 16; anchors.verticalCenter: parent.verticalCenter }
                                Text { text: "Автоскачивание пакетов"; width: 180; color: Theme.textSecondary; font.family: Theme.fontFamilyText; font.pixelSize: 13; anchors.verticalCenter: parent.verticalCenter }
                                AppSwitch { checked: appState.autoDownload; onToggled: (on) => appState.setAutoDownload(on) }
                                Text { text: "может скачивать из интернета"; color: Theme.textMuted; font.family: Theme.fontFamilyText; font.pixelSize: 11; anchors.verticalCenter: parent.verticalCenter }
                            }
                        }
                    }

                    // ---------- интерфейс и звук ----------
                    Card {
                        objectName: "motionSoundCard"
                        width: parent.width
                        implicitHeight: look.implicitHeight + 32
                        padding: 16

                        Column {
                            id: look
                            width: parent.width
                            spacing: 10

                            Text {
                                text: "Интерфейс и звук"
                                color: Theme.textPrimary
                                font.family: Theme.fontFamilyText
                                font.pixelSize: 15
                                font.weight: Theme.weightSemiBold
                            }

                            Row {
                                width: parent.width; spacing: 10
                                Icon { source: "icons/sparkles.svg"; color: Theme.textMuted; size: 16; anchors.verticalCenter: parent.verticalCenter }
                                Text { text: "Анимации интерфейса"; width: 180; color: Theme.textSecondary; font.family: Theme.fontFamilyText; font.pixelSize: 13; anchors.verticalCenter: parent.verticalCenter }
                                AppSwitch { checked: appState.motionEnabled; onToggled: (on) => appState.setMotionEnabled(on) }
                                Text { text: "всё работает и без них"; color: Theme.textMuted; font.family: Theme.fontFamilyText; font.pixelSize: 11; anchors.verticalCenter: parent.verticalCenter }
                            }

                            Row {
                                width: parent.width; spacing: 10
                                Icon { source: "icons/cpu.svg"; color: Theme.textMuted; size: 16; anchors.verticalCenter: parent.verticalCenter }
                                Text { text: "Режим движения"; width: 180; color: Theme.textSecondary; font.family: Theme.fontFamilyText; font.pixelSize: 13; anchors.verticalCenter: parent.verticalCenter }
                                AppCombo {
                                    width: parent.width - 320
                                    model: page.motionModeItems
                                    currentIndex: page.motionIndex()
                                    currentText: page.motionModeItems[page.motionIndex()].label
                                    onActivated: (i) => appState.setMotionMode(page.motionModeItems[i].value)
                                }
                                StatusPill {
                                    pillHeight: 22
                                    anchors.verticalCenter: parent.verticalCenter
                                    text: appState.motionEnabled
                                          ? "сейчас: " + page.motionWord(appState.effectiveMotionMode) : "выключено"
                                    pillState: appState.motionEnabled ? "ready" : "idle"
                                }
                            }

                            Row {
                                width: parent.width; spacing: 10
                                Icon { source: "icons/wave.svg"; color: Theme.textMuted; size: 16; anchors.verticalCenter: parent.verticalCenter }
                                Text { text: "Скорость переходов"; width: 180; color: Theme.textSecondary; font.family: Theme.fontFamilyText; font.pixelSize: 13; anchors.verticalCenter: parent.verticalCenter }
                                AppSlider {
                                    width: parent.width - 206
                                    from: 50; to: 200
                                    value: appState.motionSpeed
                                    suffix: "%"
                                    onMoved: (v) => appState.setMotionSpeed(Math.round(v))
                                    onCommitted: appState.flushSettings()
                                }
                            }

                            Row {
                                width: parent.width; spacing: 10
                                Icon { source: "icons/layers.svg"; color: Theme.textMuted; size: 16; anchors.verticalCenter: parent.verticalCenter }
                                Text { text: "Фоновые эффекты"; width: 180; color: Theme.textSecondary; font.family: Theme.fontFamilyText; font.pixelSize: 13; anchors.verticalCenter: parent.verticalCenter }
                                AppSwitch { checked: appState.backgroundEffects; onToggled: (on) => appState.setBackgroundEffects(on) }
                                Text { text: "волны и свечение (Full Motion)"; color: Theme.textMuted; font.family: Theme.fontFamilyText; font.pixelSize: 11; anchors.verticalCenter: parent.verticalCenter }
                            }

                            Rectangle { width: parent.width; height: 1; color: Theme.border }

                            Row {
                                width: parent.width; spacing: 10
                                Icon { source: "icons/volume.svg"; color: Theme.textMuted; size: 16; anchors.verticalCenter: parent.verticalCenter }
                                Text { text: "Звуки интерфейса"; width: 180; color: Theme.textSecondary; font.family: Theme.fontFamilyText; font.pixelSize: 13; anchors.verticalCenter: parent.verticalCenter }
                                AppSwitch { checked: appState.uiSounds; onToggled: (on) => appState.setUiSounds(on) }
                                Text { text: "запуск, запись, синтез, установка"; color: Theme.textMuted; font.family: Theme.fontFamilyText; font.pixelSize: 11; anchors.verticalCenter: parent.verticalCenter }
                            }

                            Row {
                                width: parent.width; spacing: 10
                                Icon { source: "icons/volume.svg"; color: Theme.textMuted; size: 16; anchors.verticalCenter: parent.verticalCenter }
                                Text { text: "Громкость звуков"; width: 180; color: Theme.textSecondary; font.family: Theme.fontFamilyText; font.pixelSize: 13; anchors.verticalCenter: parent.verticalCenter }
                                AppSlider {
                                    width: parent.width - 300
                                    from: 0; to: 100
                                    value: appState.uiSoundVolume
                                    suffix: "%"
                                    onMoved: (v) => appState.setUiSoundVolume(Math.round(v))
                                    onCommitted: appState.flushSettings()
                                }
                                AppButton {
                                    width: 84
                                    controlHeight: 26
                                    flat: true
                                    fontSize: Theme.fontTinyPx
                                    text: "Проверить"
                                    onClicked: uiSound.play("modelInstalled")
                                }
                            }

                            Row {
                                width: parent.width; spacing: 10
                                Icon { source: "icons/stop.svg"; color: Theme.textMuted; size: 16; anchors.verticalCenter: parent.verticalCenter }
                                Text { text: "Выключить звук"; width: 180; color: Theme.textSecondary; font.family: Theme.fontFamilyText; font.pixelSize: 13; anchors.verticalCenter: parent.verticalCenter }
                                AppSwitch { checked: appState.uiSoundsMuted; onToggled: (on) => appState.setUiSoundsMuted(on) }
                                Text { text: "без потери громкости"; color: Theme.textMuted; font.family: Theme.fontFamilyText; font.pixelSize: 11; anchors.verticalCenter: parent.verticalCenter }
                            }

                            Text {
                                width: parent.width
                                text: "Звуки идут только в обычный выход: "
                                      + (uiSound.deviceName !== "" ? uiSound.deviceName : "устройство не найдено")
                                      + ". VB-CABLE и виртуальные кабели исключены."
                                color: Theme.textMuted
                                font.family: Theme.fontFamilyText
                                font.pixelSize: 10
                                wrapMode: Text.WordWrap
                            }
                        }
                    }

                    // ---------- перевод и модели ----------
                    Card {
                        width: parent.width
                        implicitHeight: trans.implicitHeight + 32
                        padding: 16

                        Column {
                            id: trans
                            width: parent.width
                            spacing: 10

                            Text {
                                text: "Перевод и модели"
                                color: Theme.textPrimary
                                font.family: Theme.fontFamilyText
                                font.pixelSize: 15
                                font.weight: Theme.weightSemiBold
                            }

                            Row {
                                width: parent.width
                                spacing: 10
                                Text { text: "Режим работы"; width: 180; color: Theme.textSecondary; font.family: Theme.fontFamilyText; font.pixelSize: 13; anchors.verticalCenter: parent.verticalCenter }
                                AppCombo { width: parent.width - 206; model: page.modeItems; currentIndex: page.modeIndex(); currentText: page.modeItems[page.modeIndex()].label; onActivated: (i) => appState.setMode(page.modeItems[i].value) }
                            }

                            Text {
                                width: parent.width
                                visible: liveEngine.modeInfo !== ""
                                text: liveEngine.modeInfo
                                color: Theme.textMuted
                                font.family: Theme.fontFamilyMono
                                font.pixelSize: 10
                                wrapMode: Text.WordWrap
                            }

                            Rectangle { width: parent.width; height: 1; color: Theme.border }

                            Row {
                                width: parent.width
                                spacing: 10
                                Text { text: "Распознавание"; width: 180; color: Theme.textSecondary; font.family: Theme.fontFamilyText; font.pixelSize: 13; anchors.verticalCenter: parent.verticalCenter }
                                AppCombo {
                                    width: parent.width - 206
                                    model: liveEngine.asrModels
                                    currentIndex: liveEngine.asrModels.length > 0 ? page.asrIndex() : -1
                                    currentText: liveEngine.asrModels.length > 0 ? liveEngine.asrModels[page.asrIndex()].label : "движок не запущен"
                                    enabled: appState.mode === "manual" && liveEngine.asrModels.length > 1
                                    opacity: enabled ? 1.0 : 0.7
                                    onActivated: (i) => appState.setAsrModel(liveEngine.asrModels[i].name)
                                }
                            }

                            Row {
                                width: parent.width
                                spacing: 10
                                Text { text: "Озвучка (TTS)"; width: 180; color: Theme.textSecondary; font.family: Theme.fontFamilyText; font.pixelSize: 13; anchors.verticalCenter: parent.verticalCenter }
                                Text { text: liveEngine.ttsModel || "—"; width: parent.width - 206; color: Theme.textPrimary; font.family: Theme.fontFamilyMono; font.pixelSize: 11; elide: Text.ElideRight; anchors.verticalCenter: parent.verticalCenter }
                            }

                            Text {
                                text: "Перевод: " + liveEngine.mtSummary()
                                width: parent.width
                                wrapMode: Text.WordWrap
                                color: Theme.textMuted
                                font.family: Theme.fontFamilyText
                                font.pixelSize: 11
                            }

                            Row {
                                width: parent.width
                                spacing: 10
                                Text { text: "В списке только установленные модели"; color: Theme.textMuted; font.family: Theme.fontFamilyText; font.pixelSize: 11; anchors.verticalCenter: parent.verticalCenter }
                                Item { width: 1; height: 1 }
                                AppButton { width: 150; controlHeight: 30; text: "Обновить список"; flat: true; onClicked: liveEngine.requestModels() }
                            }
                        }
                    }

                    // ---------- горячие клавиши ----------
                    Card {
                        width: parent.width
                        implicitHeight: hotkeys.implicitHeight + 32
                        padding: 16

                        Column {
                            id: hotkeys
                            width: parent.width
                            spacing: 10

                            Text {
                                text: "Управление"
                                color: Theme.textPrimary
                                font.family: Theme.fontFamilyText
                                font.pixelSize: 15
                                font.weight: Theme.weightSemiBold
                            }

                            Row {
                                width: parent.width
                                spacing: 10
                                Icon { source: "icons/plug.svg"; color: Theme.textMuted; size: 16; anchors.verticalCenter: parent.verticalCenter }
                                Text { text: "Мост микрофон → кабель"; width: 180; color: Theme.textSecondary; font.family: Theme.fontFamilyText; font.pixelSize: 13; anchors.verticalCenter: parent.verticalCenter }
                                AppSwitch { checked: appState.bridgeOn; onToggled: (on) => appState.toggleBridge() }
                                StatusPill { text: appState.bridgeOn ? "работает" : "выключен"; pillState: appState.bridgeOn ? "ready" : "idle"; pillHeight: 22; anchors.verticalCenter: parent.verticalCenter }
                            }

                            Row {
                                width: parent.width
                                spacing: 10
                                Text { text: "Горячая клавиша"; width: 180; color: Theme.textSecondary; font.family: Theme.fontFamilyText; font.pixelSize: 13; anchors.verticalCenter: parent.verticalCenter }
                                AppField { width: 170; fieldHeight: 34; text: page.hkDraft; placeholderText: "alt+capslock"; onTextEdited: (t) => page.hkDraft = t; anchors.verticalCenter: parent.verticalCenter }
                                AppButton { width: 110; controlHeight: 34; text: "Применить"; flat: true; onClicked: appState.setHotkey(page.hkDraft) }
                                AppButton {
                                    width: 130
                                    controlHeight: 34
                                    flat: false
                                    objectName: "hotkeysToggle"
                                    text: appState.hotkeysOn ? "Выключить" : "Включить"
                                    baseColor: appState.hotkeysOn ? Theme.surface3 : Theme.accentPrimaryFill
                                    textColor: appState.hotkeysOn ? Theme.textPrimary : Theme.textOnAccent
                                    onClicked: appState.toggleHotkeys()
                                }
                            }

                            StatusPill {
                                objectName: "hotkeysStatusPill"
                                pillHeight: 24
                                text: appState.hotkeyStatus === "on"
                                      ? "БЫСТРЫЕ КЛАВИШИ АКТИВНЫ"
                                      : (appState.hotkeyStatus === "error"
                                         ? "НЕ УДАЛОСЬ ВКЛЮЧИТЬ"
                                         : "БЫСТРЫЕ КЛАВИШИ ВЫКЛЮЧЕНЫ")
                                pillState: appState.hotkeyStatus === "on"
                                           ? "ready"
                                           : (appState.hotkeyStatus === "error" ? "error" : "idle")
                            }

                            Text {
                                text: "Говорить (удерживать) · " + appState.hotkeyPretty()
                                color: Theme.textMuted
                                font.family: Theme.fontFamilyText
                                font.pixelSize: 11
                            }
                        }
                    }

                    // ---------- диагностика ----------
                    Card {
                        objectName: "diagnosticsCard"
                        width: parent.width
                        implicitHeight: diag.implicitHeight + 32
                        padding: 16

                        Column {
                            id: diag
                            width: parent.width
                            spacing: 8

                            Text {
                                text: "Диагностика"
                                color: Theme.textPrimary
                                font.family: Theme.fontFamilyText
                                font.pixelSize: 15
                                font.weight: Theme.weightSemiBold
                            }

                            Text {
                                width: parent.width
                                text: liveEngine.lastMetrics["total_ms"] !== undefined
                                      ? ("ASR " + liveEngine.lastMetrics["asr_ms"] + " мс · перевод "
                                         + liveEngine.lastMetrics["mt_ms"] + " мс · до первого звука "
                                         + liveEngine.lastMetrics["total_ms"] + " мс · очередь "
                                         + liveEngine.lastMetrics["queue"])
                                      : (liveEngine.lastMetrics["tts_first_ms"] !== undefined
                                         ? ("первый аудиочанк " + liveEngine.lastMetrics["tts_first_ms"] + " мс")
                                         : "нет данных — скажите фразу в игре")
                                color: Theme.textPrimary
                                font.family: Theme.fontFamilyMono
                                font.pixelSize: 10
                                wrapMode: Text.WordWrap
                            }

                            Text {
                                width: parent.width
                                text: "отброшено: " + (liveEngine.lastMetrics["dropped"] || 0)
                                      + " · отменено: " + (liveEngine.lastMetrics["cancelled"] || 0)
                                      + " · logs/diagnostics.log"
                                color: Theme.textMuted
                                font.family: Theme.fontFamilyText
                                font.pixelSize: 10
                                wrapMode: Text.WordWrap
                            }

                            // Сессии: Selected → Loading → Ready → Active по
                            // реальному состоянию движка, без декоративных фаз.
                            Flow {
                                width: parent.width
                                spacing: 8

                                Repeater {
                                    model: page.sessions
                                    delegate: StatusPill {
                                        text: modelData.name + ": " + modelData.text
                                        pillState: modelData.state
                                        pillHeight: 24
                                    }
                                }
                            }

                            // Живые графики: только измеренные значения.
                            // Пустая история честно пишет «нет данных».
                            Column {
                                width: parent.width
                                spacing: 4

                                Repeater {
                                    model: page.telemetry
                                    delegate: Row {
                                        width: parent.width
                                        spacing: 8

                                        Text {
                                            text: modelData.label
                                            width: 66
                                            color: Theme.textSecondary
                                            font.family: Theme.fontFamilyText
                                            font.pixelSize: 10
                                            anchors.verticalCenter: parent.verticalCenter
                                        }
                                        StatSpark {
                                            width: Math.max(80, parent.width - 200)
                                            height: 22
                                            values: modelData.values
                                            lineColor: modelData.color
                                            anchors.verticalCenter: parent.verticalCenter
                                        }
                                        Text {
                                            width: 118
                                            text: modelData.values.length >= 2
                                                  ? modelData.value : "нет данных"
                                            color: Theme.textMuted
                                            font.family: Theme.fontFamilyMono
                                            font.pixelSize: 9
                                            elide: Text.ElideRight
                                            anchors.verticalCenter: parent.verticalCenter
                                        }
                                    }
                                }
                            }

                            // Ошибка и восстановление: причина + реальное действие
                            Row {
                                width: parent.width
                                spacing: 8
                                visible: appState.engineState === "ERROR"
                                         || liveEngine.downloadError !== ""

                                Text {
                                    width: parent.width - 170
                                    text: appState.engineState === "ERROR"
                                          ? (appState.engineError || "движок: ошибка")
                                          : liveEngine.downloadError
                                    color: Theme.danger
                                    font.family: Theme.fontFamilyText
                                    font.pixelSize: 10
                                    wrapMode: Text.WordWrap
                                }
                                AppButton {
                                    width: 160
                                    controlHeight: 28
                                    flat: true
                                    text: appState.engineState === "ERROR"
                                          ? "Перезапустить движок" : "Обновить каталог"
                                    onClicked: appState.engineState === "ERROR"
                                               ? appState.startEngine()
                                               : liveEngine.refreshCatalog()
                                }
                            }

                            Rectangle { width: parent.width; height: 1; color: Theme.border }

                            Text {
                                width: parent.width
                                text: page.diagText
                                color: Theme.textSecondary
                                font.family: Theme.fontFamilyMono
                                font.pixelSize: 10
                                lineHeight: 1.3
                                wrapMode: Text.WrapAnywhere
                            }

                            Row {
                                width: parent.width
                                spacing: 8
                                AppButton {
                                    width: 220
                                    controlHeight: 34
                                    text: "Сформировать диагностический отчёт"
                                    enabled: appState.reportStatus !== "собираю…"
                                    onClicked: appState.collectReport()
                                }
                                AppButton {
                                    width: 150
                                    controlHeight: 34
                                    text: "Открыть папку"
                                    flat: true
                                    onClicked: appState.openReportsFolder()
                                }
                            }

                            Row {
                                width: parent.width
                                spacing: 8
                                AppSwitch {
                                    id: deviceNamesToggle
                                    checked: appState.includeDeviceNames
                                    onToggled: (on) => appState.setIncludeDeviceNames(on)
                                }
                                Text {
                                    width: parent.width - 40
                                    text: "Включить названия аудиоустройств"
                                    color: Theme.textSecondary
                                    font.family: Theme.fontFamilyText
                                    font.pixelSize: 10
                                    wrapMode: Text.WordWrap
                                }
                            }

                            Text {
                                width: parent.width
                                text: appState.reportStatus !== ""
                                      ? (appState.reportStatus + (appState.reportSummary !== ""
                                         ? " · " + appState.reportSummary : ""))
                                      : ("ZIP сохраняется в папку отчётов рабочей папки (workspace/reports). "
                                         + "Один архив: сводка этапов, события последних 5 минут и окружение. "
                                         + "Без аудио, полных фраз, истории и названий устройств.")
                                color: appState.reportStatus.indexOf("не собрался") === 0
                                       ? Theme.danger : Theme.textMuted
                                font.family: Theme.fontFamilyText
                                font.pixelSize: 10
                                wrapMode: Text.WordWrap
                            }
                        }
                    }
                }

                // ============ правая колонка ============
                Column {
                    width: 320
                    spacing: 14

                    Card {
                        width: parent.width
                        implicitHeight: dev.implicitHeight + 32
                        padding: 16

                        Column {
                            id: dev
                            width: parent.width
                            spacing: 10

                            Text {
                                text: "Устройства"
                                color: Theme.textPrimary
                                font.family: Theme.fontFamilyText
                                font.pixelSize: 15
                                font.weight: Theme.weightSemiBold
                            }

                            Text { text: "Микрофон"; color: Theme.textSecondary; font.family: Theme.fontFamilyText; font.pixelSize: 12 }
                            AppCombo {
                                width: parent.width
                                model: page.micItems
                                currentIndex: page.micIndex
                                currentText: page.micIndex >= 0 && page.micItems.length > 0 ? page.micItems[page.micIndex].label : "нет устройств"
                                onActivated: (i) => {
                                    page.micIndex = i
                                    appState.setInDevice(page.micItems[i].value)
                                    liveEngine.setMicDevice(page.micItems[i].value)
                                }
                            }

                            Text { text: "Выход"; color: Theme.textSecondary; font.family: Theme.fontFamilyText; font.pixelSize: 12 }
                            AppCombo {
                                width: parent.width
                                model: page.outItems
                                currentIndex: page.outIndex
                                currentText: page.outIndex >= 0 && page.outItems.length > 0 ? page.outItems[page.outIndex].label : "нет устройств"
                                onActivated: (i) => {
                                    page.outIndex = i
                                    appState.setOutDevice(page.outItems[i].value)
                                    liveEngine.setOutDevice(page.outItems[i].value)
                                }
                            }

                            Text { text: "Наушники для перевода"; color: Theme.textSecondary; font.family: Theme.fontFamilyText; font.pixelSize: 12 }
                            AppCombo {
                                width: parent.width
                                model: page.monitorItems
                                currentIndex: page.monitorIndex
                                currentText: page.monitorIndex >= 0 && page.monitorItems.length > 0
                                             ? page.monitorItems[page.monitorIndex].label
                                             : "авто (наушники по умолчанию)"
                                onActivated: (i) => {
                                    page.monitorIndex = i
                                    appState.setMonitorDevice(page.monitorItems[i].value)
                                }
                            }

                            AppButton {
                                width: parent.width
                                text: "Настроить под кабель"
                                iconSource: "icons/bolt.svg"
                                onClicked: appState.autoRoute()
                            }
                        }
                    }

                    Card {
                        width: parent.width
                        implicitHeight: cab.implicitHeight + 32
                        padding: 16

                        Column {
                            id: cab
                            width: parent.width
                            spacing: 10

                            Text {
                                text: "Кабель и движок"
                                color: Theme.textPrimary
                                font.family: Theme.fontFamilyText
                                font.pixelSize: 15
                                font.weight: Theme.weightSemiBold
                            }

                            Row {
                                width: parent.width
                                spacing: 8
                                Text { text: "Виртуальный кабель"; color: Theme.textSecondary; font.family: Theme.fontFamilyText; font.pixelSize: 13; anchors.verticalCenter: parent.verticalCenter }
                                Item { width: 1; height: 1 }
                                StatusPill { text: appState.cableStatus(); pillState: appState.cableStatus() === "установлен" ? "ready" : (appState.cableStatus() === "нужна перезагрузка" ? "loading" : "warn"); pillHeight: 22; anchors.verticalCenter: parent.verticalCenter }
                            }

                            AppButton {
                                width: parent.width
                                text: "Установить VB-CABLE"
                                iconSource: "icons/folder.svg"
                                flat: true
                                visible: appState.cableStatus() === "не установлен"
                                onClicked: appState.installCable()
                            }

                            Text {
                                width: parent.width
                                visible: appState.cableStatus() === "нужна перезагрузка"
                                text: "Драйвер уже установлен, но Windows ещё не видит устройств: перезагрузи компьютер, потом нажми «Перечитать устройства»."
                                wrapMode: Text.WordWrap
                                color: Theme.textMuted
                                font.family: Theme.fontFamilyText
                                font.pixelSize: 11
                            }

                            AppButton {
                                width: parent.width
                                text: "Перечитать устройства"
                                iconSource: "icons/refresh.svg"
                                flat: true
                                onClicked: appState.refreshAudioDevices()
                            }

                            Rectangle { width: parent.width; height: 1; color: Theme.border }

                            Row {
                                width: parent.width
                                spacing: 8
                                Text { text: "Движок TTS"; color: Theme.textSecondary; font.family: Theme.fontFamilyText; font.pixelSize: 13; anchors.verticalCenter: parent.verticalCenter }
                                Item { width: 1; height: 1 }
                                StatusPill { text: appState.engineInstalled() === "да" ? "установлен" : "нет"; pillState: appState.engineInstalled() === "да" ? "ready" : "warn"; pillHeight: 22; anchors.verticalCenter: parent.verticalCenter }
                            }

                            Text {
                                text: "Движок ставится один раз:\ntools\\setup_env.ps1"
                                color: Theme.textMuted
                                font.family: Theme.fontFamilyMono
                                font.pixelSize: 11
                                lineHeight: 1.3
                            }

                            AppButton {
                                width: parent.width
                                text: "Пройти мастер настройки заново"
                                iconSource: "icons/refresh.svg"
                                flat: true
                                onClicked: appState.reopenSetup()
                            }

                            Text {
                                width: parent.width
                                text: "Микрофон, кабель и наушники, видеокарта, модели и проверка READY — "
                                      + "те же шаги, что при первом запуске. Настройки не сбрасываются."
                                wrapMode: Text.WordWrap
                                color: Theme.textMuted
                                font.family: Theme.fontFamilyText
                                font.pixelSize: 11
                            }

                            Rectangle { width: parent.width; height: 1; color: Theme.border }

                            Row {
                                width: parent.width
                                spacing: 8
                                Text { text: "Русский микрофон в кабеле"; color: Theme.textSecondary; font.family: Theme.fontFamilyText; font.pixelSize: 13; anchors.verticalCenter: parent.verticalCenter }
                                Item { width: 1; height: 1 }
                                AppSwitch {
                                    checked: appState.cableMicOn
                                    onToggled: (on) => appState.setCableMic(on)
                                }
                            }
                            Text {
                                width: parent.width
                                text: "Выключено: в игру уходит только перевод. Включено: собеседники слышат и ваш русский голос."
                                color: Theme.textMuted
                                font.family: Theme.fontFamilyText
                                font.pixelSize: 10
                                wrapMode: Text.WordWrap
                            }

                            Rectangle { width: parent.width; height: 1; color: Theme.border }

                            Text {
                                width: parent.width
                                text: appState.gpuName !== "" ? appState.gpuName : "GPU не определён"
                                elide: Text.ElideRight
                                color: Theme.textSecondary
                                font.family: Theme.fontFamilyMono
                                font.pixelSize: 10
                            }
                            Text {
                                width: parent.width
                                text: appState.vramTotal > 0 ? (appState.vramUsed / 1024).toFixed(1) + " / " + Math.round(appState.vramTotal / 1024) + " GB VRAM" : "VRAM: нет данных"
                                color: Theme.textMuted
                                font.family: Theme.fontFamilyMono
                                font.pixelSize: 10
                            }
                        }
                    }
                }
            }
        }

        // ---- Профили производительности (реальный каталог движка) ----
        Card {
            width: parent.width
            Column {
                width: parent.width
                spacing: 8
                Text { text: "Производительность"; color: Theme.textPrimary; font.family: Theme.fontFamilyText; font.pixelSize: 14; font.bold: true }
                AppCombo {
                    width: parent.width
                    label: "ПРОФИЛЬ (AUTO / LIGHT / BALANCED / QUALITY / CUSTOM)"
                    model: liveEngine.hardwareProfileItems
                    currentIndex: {
                        var m = liveEngine.hardwareProfileItems
                        for (var i = 0; i < m.length; i++)
                            if (m[i].value === liveEngine.hardwareProfile) return i
                        return -1
                    }
                    currentText: {
                        var m = liveEngine.hardwareProfileItems
                        for (var i = 0; i < m.length; i++)
                            if (m[i].value === liveEngine.hardwareProfile) return m[i].label
                        return "Auto (не выбран)"
                    }
                    onActivated: (i) => appState.setHardwareProfile(
                        liveEngine.hardwareProfileItems[i].value)
                }
                Text { text: liveEngine.hardwareProfileSummary; color: Theme.textSecondary; font.family: Theme.fontFamilyText; font.pixelSize: 12; wrapMode: Text.WordWrap; width: parent.width }
            }
        }

        // ---- Component Lifecycle (independent software components) ----
        Card {
            width: parent.width
            Column {
                width: parent.width
                spacing: 8
                Text { text: "Компоненты: MT.Marian / Streaming Engine"; color: Theme.textPrimary; font.family: Theme.fontFamilyText; font.pixelSize: 14; font.bold: true }
                Text { text: appState.componentSummary; color: Theme.textSecondary; font.family: Theme.fontFamilyText; font.pixelSize: 12; wrapMode: Text.WordWrap; width: parent.width }
                Text { text: appState.componentStatus; color: Theme.textSecondary; font.family: Theme.fontFamilyText; font.pixelSize: 12; wrapMode: Text.WordWrap; width: parent.width }
                Row {
                    width: parent.width
                    spacing: 8
                    AppButton {
                        width: (parent.width - 16) / 3
                        text: appState.componentRunning ? "Обновление…" : "Обновить MT.Marian"
                        enabled: !appState.componentRunning
                        onClicked: appState.updateMtMarianComponent()
                    }
                    AppButton {
                        width: (parent.width - 16) / 3
                        text: appState.componentRunning ? "Обновление…" : "Обновить Streaming Engine"
                        enabled: !appState.componentRunning
                        onClicked: appState.updateStreamingEngineComponent()
                    }
                    AppButton {
                        width: (parent.width - 16) / 3
                        text: appState.componentRunning ? "Обновление…" : "Откатить Streaming Engine"
                        enabled: !appState.componentRunning
                        onClicked: appState.rollbackStreamingEngineComponent()
                    }
                }
                ListView {
                    width: parent.width
                    height: 120
                    model: appState.componentLog
                    clip: true
                    delegate: Text {
                        width: ListView.view.width
                        text: modelData
                        color: Theme.textMuted
                        font.family: Theme.fontFamilyMono
                        font.pixelSize: 10
                        wrapMode: Text.WrapAnywhere
                    }
                }
            }
        }
    }

    // Истории телеметрии копятся из фактических измерений (не из таймера
    // «красоты»): CPU/RAM раз в 2 с, задержка и очередь — по событиям метрик.
    Connections {
        target: systemStats
        function onSampleChanged() {
            page.cpuHistory = page.pushSample(page.cpuHistory, systemStats.cpuPercent)
            page.ramHistory = page.pushSample(page.ramHistory, systemStats.ramUsedMb)
        }
    }

    Connections {
        target: liveEngine
        function onMetricsChanged() {
            var m = liveEngine.lastMetrics
            if (m["total_ms"] !== undefined)
                page.latencyHistory = page.pushSample(page.latencyHistory, m["total_ms"])
            if (m["queue"] !== undefined)
                page.queueHistory = page.pushSample(page.queueHistory, m["queue"])
        }
    }
}
