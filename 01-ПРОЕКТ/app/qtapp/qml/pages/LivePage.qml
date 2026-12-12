import QtQuick
import Auraloom 1.0

/// Страница «Перевод»: живой перевод в обе стороны.
///
/// Исходящее: русская речь (PTT / непрерывно) -> язык вывода -> кабель.
/// Входящее: речь собеседника (loopback) -> incomingLang -> наушники.
Item {
    id: page
    anchors.fill: parent

    property real micLevel: 0.0
    property real micPeak: 0.0
    property real pressBoost: 0.0

    PropertyAnimation {
        id: pressAnim
        target: page
        property: "pressBoost"
        to: 0.0
        duration: Motion.dur(620)
        easing.type: Easing.OutCubic
    }
    function micPulse() {
        page.pressBoost = 1.0
        pressAnim.restart()
    }
    property string activeControl: ""   // "live" | ""

    readonly property var inputLangItems: [
        { "label": "Русский - ru_RU", "value": "ru" }
    ]
    readonly property var outputLangItems: appState.targetLangItems

    function targetIndex() {
        var items = appState.targetLangItems
        for (var i = 0; i < items.length; i++)
            if (items[i].value === appState.targetLang) return i
        return 0
    }

    readonly property var srcItems: {
        var out = []
        var m = liveEngine.srcModels
        for (var i = 0; i < m.length; i++)
            out.push({ "label": m[i].label, "value": m[i].code })
        if (out.length === 0)
            out.push({ "label": "Русский", "value": "ru" })
        return out
    }

    function srcIndex() {
        var items = page.srcItems
        for (var i = 0; i < items.length; i++)
            if (items[i].value === appState.srcLang) return i
        return 0
    }

    function peerIndex() {
        var items = appState.peerLangItems
        for (var i = 0; i < items.length; i++)
            if (items[i].value === appState.peerLang) return i
        return 0
    }

    function incomingIndex() {
        var items = appState.incomingLangItems
        for (var i = 0; i < items.length; i++)
            if (items[i].value === appState.incomingLang) return i
        return 0
    }

    function ttsIndex() {
        var items = appState.ttsEngineItems
        for (var i = 0; i < items.length; i++)
            if (items[i].value === appState.ttsEngine) return i
        return 0
    }

    Column {
        anchors.fill: parent
        spacing: 16

        // ====================== профиль перевода ======================
        Card {
            width: parent.width
            height: 196
            padding: 18

            Column {
                anchors.fill: parent
                spacing: 12

                Row {
                    width: parent.width
                    spacing: 10

                    Text {
                        text: "ЖИВОЙ ПЕРЕВОД"
                        color: Theme.textPrimary
                        font.family: Theme.fontFamilyText
                        font.pixelSize: Theme.fontBodyPx
                        font.weight: Theme.weightSemiBold
                        anchors.verticalCenter: parent.verticalCenter
                    }
                    Text {
                        text: "русский → выбранный язык"
                        color: Theme.textMuted
                        font.family: Theme.fontFamilyText
                        font.pixelSize: Theme.fontTinyPx
                        anchors.verticalCenter: parent.verticalCenter
                    }
                    Item { width: 1; height: 1 }

                    AppSwitch {
                        label: "Исходящий"
                        checked: appState.outgoingOn
                        onToggled: (on) => appState.setOutgoing(on)
                        anchors.verticalCenter: parent.verticalCenter
                    }

                    StatusPill {
                        text: appState.engineStatusText()
                        pillState: {
                            var s = appState.engineState
                            if (s === "READY") return "ready"
                            if (s === "LOADING") return "loading"
                            if (s === "ERROR") return "error"
                            return "idle"
                        }
                        pillHeight: 24
                        anchors.verticalCenter: parent.verticalCenter
                    }
                    AppButton {
                        controlHeight: 34
                        text: appState.engineState === "READY" ? "Остановить движок"
                                                              : "Запустить движок"
                        iconSource: appState.engineState === "READY"
                                    ? "icons/stop.svg" : "icons/play.svg"
                        flat: true
                        onClicked: {
                            if (appState.engineState === "READY") appState.stopEngine()
                            else appState.startEngine()
                        }
                    }
                }

                Row {
                    width: parent.width
                    spacing: 16

                    LangCombo {
                        label: "ЯЗЫК ПОЛЬЗОВАТЕЛЯ"
                        width: 220
                        items: page.srcItems
                        currentLabel: page.srcItems[page.srcIndex()].label
                        currentIndex: page.srcIndex()
                        onChanged: (i) => appState.setSrcLang(
                            page.srcItems[i].value)
                    }

                    LangCombo {
                        label: "ЯЗЫК ВЫВОДА"
                        width: 240
                        items: page.outputLangItems
                        currentLabel: appState.targetLangItems[page.targetIndex()].label
                        currentIndex: page.targetIndex()
                        onChanged: (i) => appState.setTargetLang(
                            page.outputLangItems[i].value)
                    }

                    // TTS переключается здесь же, в один клик: без похода
                    // в «Настройки» или «Модели». В подписи — состояние.
                    AppCombo {
                        label: "TTS — " + liveEngine.ttsState
                        width: 260
                        model: appState.ttsEngineItems
                        currentIndex: page.ttsIndex()
                        currentText: appState.ttsEngineItems[page.ttsIndex()].label
                        onActivated: (i) => appState.setTtsEngine(
                            appState.ttsEngineItems[i].value)
                    }

                    // Режим показывается только если движок реально умеет
                    // больше одного: prefix без настоящего декодера не появится.
                    AppCombo {
                        visible: liveEngine.ttsModes.length > 1
                        label: "РЕЖИМ TTS"
                        width: 200
                        model: liveEngine.ttsModes
                        currentIndex: Math.max(0, liveEngine.ttsModes.indexOf(
                                                   liveEngine.ttsMode))
                        currentText: liveEngine.ttsMode === "prefix"
                                     ? "Prefix streaming" : "Full synthesis"
                        onActivated: (i) => liveEngine.setTtsMode(
                            liveEngine.ttsModes[i])
                    }

                    Text {
                        width: Math.max(120, parent.width - 760)
                        text: liveEngine.ttsStatusText
                        color: liveEngine.ttsState === "ERROR" ? Theme.danger
                               : (liveEngine.ttsState === "READY" ? Theme.success
                               : (liveEngine.ttsState === "MODEL_MISSING" ? Theme.warning
                                                                          : Theme.textMuted))
                        font.family: Theme.fontFamilyText
                        font.pixelSize: Theme.fontTinyPx
                        elide: Text.ElideRight
                        anchors.verticalCenter: parent.verticalCenter
                    }
                }

                Row {
                    width: parent.width
                    spacing: 10

                    Icon {
                        source: "icons/mic.svg"
                        color: Theme.textMuted
                        size: 16
                        anchors.verticalCenter: parent.verticalCenter
                    }
                    Text {
                        text: "УРОВЕНЬ МИКРОФОНА"
                        color: Theme.textMuted
                        font.family: Theme.fontFamilyText
                        font.pixelSize: Theme.fontTinyPx
                        font.weight: Theme.weightBold
                        font.letterSpacing: 1.0
                        anchors.verticalCenter: parent.verticalCenter
                    }
                    // Та же живая волна, что на Главной: бежит вбок и
                    // раздвигается по громкости, а не просто столбики.
                    WaveBars {
                        id: micWave
                        // иконка (16) + подпись (~190) + проценты (46) + отступы
                        width: Math.max(140, parent.width - 300)
                        height: 44
                        level: page.micLevel
                        active: liveEngine.captureOn || liveEngine.busy
                                || pttArea.pressed
                        pressBoost: page.pressBoost
                        anchors.verticalCenter: parent.verticalCenter
                    }

                    Text {
                        text: Math.round(Math.min(1, page.micLevel) * 100) + "%"
                        width: 46
                        horizontalAlignment: Text.AlignRight
                        color: page.micLevel > 0.05 ? Theme.accentCyan : Theme.textMuted
                        font.family: Theme.fontFamilyMono
                        font.pixelSize: Theme.fontTinyPx
                        anchors.verticalCenter: parent.verticalCenter
                    }
                }

                // Входящий поток: реальный уровень собеседника (не рисунок).
                Row {
                    width: parent.width
                    spacing: 10

                    Icon {
                        source: "icons/volume.svg"
                        color: Theme.textMuted
                        size: 16
                        anchors.verticalCenter: parent.verticalCenter
                    }
                    Text {
                        text: "УРОВЕНЬ ВХОДЯЩЕГО"
                        color: Theme.textMuted
                        font.family: Theme.fontFamilyText
                        font.pixelSize: Theme.fontTinyPx
                        font.weight: Theme.weightBold
                        font.letterSpacing: 1.0
                        anchors.verticalCenter: parent.verticalCenter
                    }
                    WaveBars {
                        id: peerWave
                        width: Math.max(120, parent.width - 470)
                        height: 40
                        level: liveEngine.peerLevel
                        active: liveEngine.incomingActive
                        colorFrom: Theme.incoming
                        colorTo: Theme.accentCyan
                        anchors.verticalCenter: parent.verticalCenter
                    }
                    Text {
                        text: Math.round(Math.min(1, liveEngine.peerLevel) * 100) + "%"
                        width: 40
                        horizontalAlignment: Text.AlignRight
                        color: liveEngine.peerLevel > 0.05 ? Theme.incoming : Theme.textMuted
                        font.family: Theme.fontFamilyMono
                        font.pixelSize: Theme.fontTinyPx
                        anchors.verticalCenter: parent.verticalCenter
                    }

                    // Full или Prefix — по фактическому режиму движка, а не по
                    // декорации: prefix показывается только если он реализован.
                    StatusPill {
                        anchors.verticalCenter: parent.verticalCenter
                        pillHeight: 22
                        text: "TTS " + (liveEngine.ttsMode === "prefix" ? "Prefix" : "Full")
                              + (liveEngine.ttsReadyEngine !== "" ? " · готов"
                                 : " · " + liveEngine.ttsState)
                        pillState: liveEngine.ttsState === "READY" ? "ready"
                                 : (liveEngine.ttsState === "LOADING"
                                    || liveEngine.ttsState === "WARMING" ? "loading"
                                    : (liveEngine.ttsState === "ERROR"
                                       || liveEngine.ttsState === "MODEL_MISSING"
                                       ? "error" : "idle"))
                    }
                }

            }
        }

        // ====================== основная область ======================
        Row {
            width: parent.width
            height: parent.height - 196 - 16
            spacing: 16

            // ----- слева: PTT и история -----
            Card {
                width: parent.width * 0.62
                height: parent.height
                padding: 18

                Column {
                    anchors.fill: parent
                    spacing: 12

                    Rectangle {
                        id: pttBtn
                        width: parent.width
                        height: 80
                        radius: Theme.radiusInner
                        color: pttArea.pressed ? Theme.outgoingDeep : Theme.surface1
                        border.color: pttArea.pressed ? Theme.outgoing : Theme.borderStrong
                        border.width: 1.5
                        Behavior on color { ColorAnimation { duration: Motion.dur(Motion.button) } }
                        Behavior on border.color { ColorAnimation { duration: Motion.dur(Motion.button) } }

                        // стеклянная кромка PTT-плитки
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
                            opacity: Motion.glowOn ? 0.9 : 0.35
                        }

                        Column {
                            anchors.centerIn: parent
                            spacing: 2
                            Text {
                                text: page.activeControl === "live" ? "ГОВОРИТЬ…"
                                                                    : "ЗАЖМИ И ГОВОРИ"
                                color: pttArea.pressed ? Theme.textOnAccent : Theme.textPrimary
                                font.family: Theme.fontFamilyText
                                font.pixelSize: Theme.fontBodyPx
                                font.weight: Theme.weightBold
                                anchors.horizontalCenter: parent.horizontalCenter
                            }
                            Text {
                                text: page.activeControl === "live" ? "отпусти, чтобы отправить"
                                                                    : "Push-to-Talk"
                                color: pttArea.pressed ? Theme.accentInk : Theme.textMuted
                                font.family: Theme.fontFamilyText
                                font.pixelSize: Theme.fontTinyPx
                                anchors.horizontalCenter: parent.horizontalCenter
                            }
                        }

                        MouseArea {
                            id: pttArea
                            anchors.fill: parent
                            onPressed: {
                                page.micPulse()
                                page.activeControl = "live"
                                liveEngine.pressToTalk()
                            }
                            onReleased: {
                                page.activeControl = ""
                                liveEngine.releaseToTalk()
                            }
                        }
                    }

                    Row {
                        width: parent.width
                        spacing: 10

                        Text {
                            text: "НЕПРЕРЫВНЫЙ"
                            color: Theme.textMuted
                            font.family: Theme.fontFamilyText
                            font.pixelSize: Theme.fontTinyPx
                            font.weight: Theme.weightBold
                            anchors.verticalCenter: parent.verticalCenter
                        }
                        AppSwitch {
                            checked: liveEngine.continuousOn
                            onToggled: (on) => liveEngine.setContinuous(on)
                        }
                        Item { width: 1; height: 1 }
                        StatusPill {
                            text: liveEngine.busy ? "перевожу…" : "готов"
                            pillState: liveEngine.busy ? "loading" : "idle"
                            pillHeight: 22
                            anchors.verticalCenter: parent.verticalCenter
                        }
                    }

                    Rectangle { width: parent.width; height: 1; color: Theme.border }

                    // последняя реплика: оригинал и перевод в обе стороны
                    Column {
                        width: parent.width
                        spacing: 2

                        Text {
                            text: "ПОСЛЕДНЯЯ РЕПЛИКА"
                            color: Theme.textMuted
                            font.family: Theme.fontFamilyText
                            font.pixelSize: Theme.fontTinyPx
                            font.weight: Theme.weightBold
                            font.letterSpacing: 1.0
                        }
                        Text {
                            width: parent.width
                            text: liveEngine.lastOutOriginal
                                  ? "Вы: " + liveEngine.lastOutOriginal : "Вы: —"
                            color: Theme.textSecondary
                            font.family: Theme.fontFamilyText
                            font.pixelSize: Theme.fontTinyPx
                            elide: Text.ElideRight
                        }
                        Text {
                            width: parent.width
                            visible: liveEngine.lastOutTranslation !== ""
                            text: "→ " + liveEngine.lastOutTranslation
                            color: Theme.outgoing
                            font.family: Theme.fontFamilyText
                            font.pixelSize: Theme.fontTinyPx
                            elide: Text.ElideRight
                        }
                        // честная пометка: перевести всю реплику не удалось
                        Text {
                            width: parent.width
                            visible: liveEngine.lastOutPartial
                            text: liveEngine.lastOutTotal > 0
                                  ? "перевод частичный — переведено "
                                    + liveEngine.lastOutTranslated
                                    + " из " + liveEngine.lastOutTotal
                                  : "перевод частичный — часть фразы не переведена"
                            color: Theme.warning
                            font.family: Theme.fontFamilyText
                            font.pixelSize: Theme.fontTinyPx
                            elide: Text.ElideRight
                        }
                        Text {
                            width: parent.width
                            visible: liveEngine.lastInOriginal !== ""
                            text: "Собеседник: " + liveEngine.lastInOriginal
                            color: Theme.textSecondary
                            font.family: Theme.fontFamilyText
                            font.pixelSize: Theme.fontTinyPx
                            elide: Text.ElideRight
                        }
                        Text {
                            width: parent.width
                            visible: liveEngine.lastInTranslation !== ""
                            text: "→ " + liveEngine.lastInTranslation
                            color: Theme.incoming
                            font.family: Theme.fontFamilyText
                            font.pixelSize: Theme.fontTinyPx
                            elide: Text.ElideRight
                        }
                        // промежуточное распознавание: показ, без перевода
                        Text {
                            width: parent.width
                            visible: liveEngine.peerPartial !== ""
                            text: "слышу: " + liveEngine.peerPartial
                            color: Theme.textMuted
                            font.family: Theme.fontFamilyText
                            font.pixelSize: Theme.fontTinyPx
                            font.italic: true
                            elide: Text.ElideRight
                        }
                    }

                    Item {
                        width: parent.width
                        height: 15

                        Text {
                            text: "ПОСЛЕДНИЕ ПЕРЕВОДЫ"
                            color: Theme.textMuted
                            font.family: Theme.fontFamilyText
                            font.pixelSize: Theme.fontTinyPx
                            font.weight: Theme.weightBold
                            font.letterSpacing: 1.0
                            anchors.left: parent.left
                            anchors.verticalCenter: parent.verticalCenter
                        }
                        Text {
                            text: "свежие сверху · "
                                  + historyModel.retentionDays() + " дн."
                            color: Theme.textMuted
                            font.family: Theme.fontFamilyText
                            font.pixelSize: 10
                            anchors.right: parent.right
                            anchors.verticalCenter: parent.verticalCenter
                        }
                    }

                    ListView {
                        id: recentList
                        width: parent.width
                        height: parent.height - 300
                        clip: true
                        model: historyModel
                        delegate: Item {
                            width: ListView.view.width
                            height: 30
                            Row {
                                anchors.fill: parent
                                anchors.leftMargin: Theme.spaceSM
                                anchors.rightMargin: Theme.spaceSM
                                spacing: Theme.spaceSM
                                Rectangle {
                                    width: 3; height: 18; radius: 1
                                    anchors.verticalCenter: parent.verticalCenter
                                    color: model.dir === "out" ? Theme.outgoing : Theme.incoming
                                }
                                Text {
                                    text: model.dir === "out"
                                          ? model.ru + " → " + model.es
                                          : model.es + " → " + model.ru
                                    color: Theme.textPrimary
                                    font.family: Theme.fontFamilyText
                                    font.pixelSize: Theme.fontTinyPx
                                    elide: Text.ElideRight
                                    width: parent.width - 10
                                    anchors.verticalCenter: parent.verticalCenter
                                }
                            }
                        }
                    }
                }
            }

            // ----- справа: уровень и входящий перевод -----
            Column {
                width: parent.width * 0.38 - 16
                height: parent.height
                spacing: 16

                // «Уровень»: та же живая орба, что на Главной, плюс
                // полоса-индикатор. Раньше здесь стоял вертикальный
                // светофорный LevelMeter, который не влезал в карточку.
                Card {
                    width: parent.width
                    height: 176
                    padding: 16

                    Column {
                        anchors.fill: parent
                        spacing: 10

                        Text {
                            text: "УРОВЕНЬ"
                            color: Theme.accentBright
                            font.family: Theme.fontFamilyText
                            font.pixelSize: Theme.fontTinyPx
                            font.weight: Theme.weightBold
                            font.letterSpacing: 1.2
                        }

                        Row {
                            width: parent.width
                            spacing: 14

                            MicOrb {
                                width: 96
                                height: 96
                                level: page.micLevel
                                active: micWave.active
                                pressBoost: page.pressBoost
                            }

                            Column {
                                width: parent.width - 110
                                spacing: 4

                                Text {
                                    text: "Микрофон"
                                    color: Theme.textSecondary
                                    font.family: Theme.fontFamilyText
                                    font.pixelSize: Theme.fontTinyPx
                                }
                                Text {
                                    text: Math.round(Math.min(1, page.micLevel) * 100) + "%"
                                    color: Theme.textPrimary
                                    font.family: Theme.fontFamilyMono
                                    font.pixelSize: 20
                                    font.weight: Theme.weightSemiBold
                                }
                                Rectangle {
                                    width: parent.width
                                    height: 6
                                    radius: 3
                                    color: Theme.surface2

                                    Rectangle {
                                        width: parent.width
                                        height: 6
                                        radius: 3
                                        gradient: Theme.gradAccent
                                        // Масштаб вместо ширины: уровень приходит часто,
                                        // геометрия не пересчитывается.
                                        scale: Math.min(1, page.micLevel)
                                        transformOrigin: Item.Left
                                        opacity: page.micLevel > 0.01 ? 1 : 0.35
                                        Behavior on scale {
                                            NumberAnimation { duration: Motion.dur(Motion.fast); easing.type: Easing.OutQuad }
                                        }
                                        Behavior on opacity {
                                            NumberAnimation { duration: Motion.dur(Motion.fast) }
                                        }
                                    }
                                }
                                Text {
                                    text: micWave.active ? "вижу звук" : "тишина"
                                    color: micWave.active ? Theme.accentCyan
                                                          : Theme.textMuted
                                    font.family: Theme.fontFamilyText
                                    font.pixelSize: Theme.fontTinyPx
                                }
                            }
                        }
                    }
                }

                Card {
                    width: parent.width
                    height: parent.height - 176 - 16
                    padding: 16

                    Column {
                        anchors.fill: parent
                        spacing: 10

                        Text {
                            text: "ВХОДЯЩИЙ ПЕРЕВОД"
                            color: Theme.accentBright
                            font.family: Theme.fontFamilyText
                            font.pixelSize: Theme.fontTinyPx
                            font.weight: Theme.weightBold
                            font.letterSpacing: 1.2
                        }
                        Text {
                            text: "Речь собеседника → "
                                  + appState.incomingLangItems[page.incomingIndex()].label
                                  + " → наушники"
                            color: Theme.textMuted
                            font.family: Theme.fontFamilyText
                            font.pixelSize: Theme.fontTinyPx
                        }

                        AppSwitch {
                            label: "Переводить речь собеседника"
                            checked: appState.incomingOn
                            onToggled: (on) => appState.setIncoming(on)
                        }

                        AppCombo {
                            label: "Язык собеседника"
                            width: parent.width
                            model: appState.peerLangItems
                            currentIndex: page.peerIndex()
                            currentText: appState.peerLangItems[page.peerIndex()].label
                            onActivated: (i) => appState.setPeerLang(
                                appState.peerLangItems[i].value)
                        }

                        AppCombo {
                            label: "Переводить речь собеседника на"
                            width: parent.width
                            model: appState.incomingLangItems
                            currentIndex: page.incomingIndex()
                            currentText: appState.incomingLangItems[page.incomingIndex()].label
                            onActivated: (i) => appState.setIncomingLang(
                                appState.incomingLangItems[i].value)
                        }

                        AppSlider {
                            label: "Громкость в наушниках"
                            width: parent.width
                            from: 0; to: 150
                            value: appState.incomingVolume
                            decimals: 0; suffix: "%"
                            onMoved: (v) => appState.setIncomingVolume(Math.round(v))
                            onCommitted: appState.flushSettings()
                        }

                        StatusPill {
                            text: liveEngine.incomingActive
                                  ? "озвучиваю"
                                  : (liveEngine.captureOn ? "слушаю игру" : "выключено")
                            pillState: liveEngine.incomingActive ? "ready"
                                   : (liveEngine.captureOn ? "loading" : "idle")
                            pillHeight: 22
                        }

                        Text {
                            text: liveEngine.mtSummary()
                            width: parent.width
                            wrapMode: Text.WordWrap
                            color: Theme.textMuted
                            font.family: Theme.fontFamilyText
                            font.pixelSize: Theme.fontTinyPx
                        }
                    }
                }
            }
        }
    }

    Connections {
        target: liveEngine
        function onLevelChanged(v) { page.micLevel = v }
        function onPeerLevelChanged(v) { page.micPeak = v }
        function onTranslationStarted() { page.micPulse() }
        function onTranslationFinished() { page.micPulse() }
        function onCaptureChanged(on) { if (on) page.micPulse() }
    }
}
