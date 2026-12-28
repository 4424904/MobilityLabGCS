import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs

import QGroundControl

// 환경 설정 (⚙ in the top bar): operating mode, display, language, help, shortcuts, graphics.
// Everything here is saved for this Windows / Linux user and restored at the next start.
Rectangle {
    id: root
    signal closeRequested()
    property var shortcuts: null            // MLShortcuts of the fly view
    readonly property real u: MLTheme.u
    readonly property var  _scale: QGroundControl.settingsManager.appSettings.uiScalePercent
    property string _capture: ""            // action id waiting for a key press
    // v1.3.29 integrated settings (설정 tab): one group at a time, filtered by the search words
    property string group: ""               // "" = everything (the overlay of earlier versions)
    property string query: ""
    property bool   embedded: false         // inside the settings view: no title bar, no frame
    function shows(g, words) {
        var gs = g.split(" ")
        if (group !== "" && gs.indexOf(group) < 0) return false
        var q = query.trim().toLowerCase()
        if (q === "") return true
        var parts = q.split(/\s+/), w = String(words).toLowerCase()
        for (var i = 0; i < parts.length; i++) if (w.indexOf(parts[i]) < 0) return false
        return true
    }
    readonly property bool searching: query.trim() !== ""

    radius: embedded ? 0 : 14 * u
    color:  embedded ? "transparent" : MLTheme.panelSolid
    border.color: embedded ? "transparent" : MLTheme.lineStrong

    component Seg: Flow {
        id: seg
        width: parent ? parent.width : 300
        property var options: []      // [{k, t}]
        property string value
        signal picked(string k)
        spacing: 4 * MLTheme.u
        Repeater {
            model: seg.options
            Rectangle {
                readonly property bool on: seg.value === modelData.k
                width: segT.implicitWidth + 26 * MLTheme.u; height: 36 * MLTheme.u; radius: 6 * MLTheme.u
                color: on ? MLTheme.alpha(MLTheme.accent, 0.16) : (sMa.containsMouse ? MLTheme.hover : MLTheme.tile)
                border.color: on ? MLTheme.accent : MLTheme.line
                MLText { id: segT; anchors.centerIn: parent; text: modelData.t; color: parent.on ? MLTheme.accent : MLTheme.text; font.pixelSize: MLTheme.fsSmall; font.weight: parent.on ? Font.DemiBold : Font.Normal }
                MouseArea { id: sMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: seg.picked(modelData.k) }
            }
        }
    }
    component RowItem: Item {
        property string title
        property string hint
        default property alias content: holder.data
        width: parent ? parent.width : 0; height: Math.max(48 * MLTheme.u, holder.childrenRect.height + 8 * MLTheme.u, tCol.implicitHeight + 8 * MLTheme.u)
        Column {
            id: tCol
            anchors.verticalCenter: parent.verticalCenter
            width: parent.width * 0.36
            MLText { text: title; font.pixelSize: MLTheme.fsBody }
            MLText { visible: hint !== ""; text: hint; width: parent.width; wrapMode: Text.WordWrap; color: MLTheme.dim; font.pixelSize: MLTheme.fsLabel }
        }
        Item { id: holder; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; width: parent.width * 0.62; height: childrenRect.height }
    }

    Item {
        id: head
        visible: !root.embedded
        width: parent.width; height: root.embedded ? 0 : 64 * u
        MLText { x: 24 * u; anchors.verticalCenter: parent.verticalCenter; text: qsTr("환경 설정"); font.pixelSize: MLTheme.fsTitle; font.weight: Font.DemiBold }
        MLText { anchors.right: closeB.left; anchors.rightMargin: 12 * u; anchors.verticalCenter: parent.verticalCenter; text: qsTr("이 PC 사용자 계정에 자동 저장됩니다"); color: MLTheme.dim; font.pixelSize: MLTheme.fsLabel }
        MLIconButton { id: closeB; anchors.right: parent.right; anchors.rightMargin: 14 * u; anchors.verticalCenter: parent.verticalCenter; glyph: "✕"; tip: qsTr("닫기 (Esc)"); onClicked: root.closeRequested() }
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: MLTheme.line }
    }

    Flickable {
        id: prefsFlick
        anchors.top: head.bottom; anchors.bottom: parent.bottom; anchors.left: parent.left; anchors.right: parent.right
        anchors.margins: 4 * u
        contentHeight: col.implicitHeight + 30 * u
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
        Column {
            id: col
            x: 22 * u; y: 14 * u; width: root.width - 52 * u
            spacing: 8 * u

            MLSectionTitle { visible: !root.searching && root.shows("display", ""); text: qsTr("운용 모드") }
            RowItem {
                visible: root.shows("display", title + " " + hint)
                title: qsTr("화면 모드"); hint: qsTr("바꿔도 비행·연결·미션·ACACT 상태는 그대로입니다")
                Seg { value: MLState.uiMode; options: [{ k: "standard", t: "STANDARD" }, { k: "advanced", t: "ADVANCED" }, { k: "showcase", t: "SHOWCASE" }]; onPicked: (k) => MLState.setUiMode(k) }
            }

            MLSectionTitle { visible: !root.searching && root.shows("display", ""); text: qsTr("화면") }
            RowItem {
                visible: root.shows("display", title + " " + hint)
                title: qsTr("테마"); hint: qsTr("고대비: 야외 직사광선용 — 검은 글씨, 진한 선, 불투명 패널")
                Seg {
                    value: MLTheme.contrast ? "hc" : (MLTheme.day ? "day" : "night")
                    options: [{ k: "night", t: qsTr("야간") }, { k: "day", t: qsTr("주간") }, { k: "hc", t: qsTr("고대비") }]
                    onPicked: (k) => { if (k === "hc") { MLTheme.setDay(true); MLTheme.setContrast(true) } else { MLTheme.setContrast(false); MLTheme.setDay(k === "day") } }
                }
            }
            RowItem {
                visible: root.shows("display", title + " " + hint)
                title: qsTr("현장 모드"); hint: qsTr("야외 비행장용 — 글자·버튼 20% 크게 + 고대비. 끄면 원래 테마로 돌아갑니다 (Ctrl+Shift+B)")
                Seg {
                    value: MLTheme.field ? "on" : "off"
                    options: [{ k: "off", t: qsTr("끔") }, { k: "on", t: qsTr("켬") }]
                    onPicked: (k) => MLTheme.setField(k === "on")
                }
            }
            RowItem {
                visible: root.shows("display", title + " " + hint)
                title: qsTr("3D 효과"); hint: qsTr("야간 테마의 유리 패널·금속 계기·입체 버튼·기체 모형. 끄면 평면(2D) 화면으로 돌아갑니다. 느린 노트북에서는 끄세요 (Ctrl+Shift+J)")
                Seg {
                    value: MLTheme.effects3d ? "on" : "off"
                    options: [{ k: "off", t: qsTr("끔 (2D)") }, { k: "on", t: qsTr("켬") }]
                    onPicked: (k) => MLTheme.effects3d = (k === "on")
                }
            }
            RowItem {
                visible: root.shows("display", title + " " + hint)
                title: qsTr("시작 화면"); hint: qsTr("켤 때 약 2.6초 로고·점검 화면 (아무 키나 누르면 건너뜀). 성능 모드 경량이면 짧은 로고만")
                Seg {
                    value: MLState.introOnStart ? "on" : "off"
                    options: [{ k: "off", t: qsTr("끔") }, { k: "on", t: qsTr("켬") }]
                    onPicked: (k) => MLState.introOnStart = (k === "on")
                }
            }
            RowItem {
                visible: root.shows("display", title + " " + hint)
                title: qsTr("ACACT 상황 패널"); hint: qsTr("지도 위 ACACT 패널을 필요할 때만 꺼냅니다. 숨겨도 충돌 예측·일시정지·회피 기동·통신 두절 때는 자동으로 나타납니다 (지도 도구 ◈, Ctrl+Shift+K)")
                Seg {
                    value: MLState.acactPinned ? "on" : "off"
                    options: [{ k: "off", t: qsTr("필요할 때만") }, { k: "on", t: qsTr("항상 표시") }]
                    onPicked: (k) => MLState.acactPinned = (k === "on")
                }
            }
            RowItem {
                visible: root.shows("display", title + " " + hint)
                title: qsTr("비행 중 집중 화면"); hint: qsTr("기체가 비행하는 동안 왼쪽 패널에 비행에 필요한 상태만 보이고, 지도 검색·위치 상자는 숨깁니다 (STANDARD)")
                Seg {
                    value: MLState.flightFocus ? "on" : "off"
                    options: [{ k: "off", t: qsTr("끔") }, { k: "on", t: qsTr("켬") }]
                    onPicked: (k) => MLState.flightFocus = (k === "on")
                }
            }
            RowItem {
                visible: root.shows("display", title + " " + hint)
                title: qsTr("UI 배율 · 글자 크기"); hint: qsTr("작은 노트북 화면(Windows 배율 125–150%)은 80–90%. 키보드 Ctrl − / Ctrl + 로 바로 바꿀 수 있습니다")
                Seg {
                    value: root._scale ? String(root._scale.rawValue) : "100"
                    options: [{ k: "75", t: "75%" }, { k: "80", t: "80%" }, { k: "85", t: "85%" }, { k: "90", t: "90%" }, { k: "100", t: "100%" }, { k: "110", t: "110%" }, { k: "120", t: "120%" }, { k: "135", t: "135%" }, { k: "150", t: "150%" }]
                    onPicked: (k) => { if (root._scale) root._scale.rawValue = Number(k) }
                }
            }
            RowItem {
                visible: root.shows("display", title + " " + hint)
                title: qsTr("언어")
                Seg {
                    value: typeof mlUi !== "undefined" ? mlUi.language : "ko"
                    options: [{ k: "ko", t: "한국어" }, { k: "en", t: "English" }]
                    onPicked: (k) => { if (typeof mlUi !== "undefined") mlUi.language = k }
                }
            }
            RowItem {
                visible: root.shows("display", title + " " + hint)
                title: qsTr("성능 모드"); hint: qsTr("지도·3D·애니메이션 부하와 초당 화면 갱신(경량 12 · 자동·균형 30 · 고품질 제한 없음, 마우스 조작 중에는 제한 없음)만 바뀝니다. 비행 통신, ACACT 계산, 경고·음성, 안전 기능은 어떤 모드에서도 같습니다")
                Seg {
                    value: MLState.gfxQuality === "low" ? "lite" : MLState.gfxQuality
                    options: [{ k: "auto", t: qsTr("자동") }, { k: "lite", t: qsTr("경량") }, { k: "balanced", t: qsTr("균형") }, { k: "high", t: qsTr("고품질") }]
                    onPicked: (k) => MLState.gfxQuality = k
                }
            }

            MLSectionTitle { visible: !root.searching && root.shows("voice", ""); id: voiceTitle; text: qsTr("음성 안내"); detail: qsTr("미리 만든 안내 음성을 GCS 상황에 맞춰 재생 · 인터넷 불필요") }
            RowItem {
                visible: root.shows("voice", title + " " + hint)
                title: qsTr("음성 안내"); hint: qsTr("끄면 음성 안내와 음성 경고를 모두 내지 않습니다 (화면 경고는 그대로)")
                Seg {
                    value: typeof mlVoice !== "undefined" && mlVoice.enabled ? "on" : "off"
                    options: [{ k: "on", t: qsTr("켬") }, { k: "off", t: qsTr("끔") }]
                    onPicked: (k) => { if (typeof mlVoice !== "undefined") mlVoice.enabled = k === "on" }
                }
            }
            RowItem {
                visible: root.shows("voice", title + " " + hint)
                title: qsTr("음성"); hint: qsTr("기본: 이 PC 의 시스템 음성(TTS). 음성팩: 등록한 WAV 안내 음성")
                Seg {
                    value: typeof mlVoice !== "undefined" ? mlVoice.pack : "system"
                    options: {
                        var o = [{ k: "system", t: qsTr("기본 (시스템 음성)") }]
                        if (typeof mlVoice !== "undefined") for (var i = 0; i < mlVoice.packs.length; i++) o.push({ k: mlVoice.packs[i].id, t: mlVoice.packs[i].name })
                        return o
                    }
                    onPicked: (k) => { if (typeof mlVoice !== "undefined") mlVoice.pack = k }
                }
            }
            RowItem {
                visible: root.shows("voice", title + " " + hint)
                title: qsTr("안내 종류"); hint: qsTr("켠 항목만 읽어 줍니다 — 경고(배터리·통신·GPS·충돌)는 아래 경고 단계도 함께 따릅니다. 실제 비행에서는 경고를 끄지 마세요")
                Column {
                    width: parent.width; spacing: 6 * MLTheme.u
                    Flow {
                        width: parent.width; spacing: 6 * MLTheme.u
                        Repeater {
                            model: typeof mlVoice !== "undefined" ? mlVoice.topics : []
                            MLIconButton {
                                size: 30 * MLTheme.u
                                objectName: "voiceTopic_" + modelData.key
                                label: (typeof mlUi !== "undefined" && mlUi.language === "en") ? modelData.en : modelData.title
                                checked: typeof mlVoice !== "undefined" && mlVoice.mutedTopics.indexOf(modelData.key) < 0
                                onClicked: mlVoice.setTopic(modelData.key, !checked)
                            }
                        }
                    }
                    Row {
                        spacing: 6 * MLTheme.u
                        MLIconButton { size: 28 * MLTheme.u; label: qsTr("모두 켜기"); onClicked: mlVoice.setAllTopics(true) }
                        MLIconButton { size: 28 * MLTheme.u; label: qsTr("모두 끄기"); onClicked: mlVoice.setAllTopics(false) }
                        MLText {
                            anchors.verticalCenter: parent.verticalCenter; font.pixelSize: MLTheme.fsSmall
                            color: MLTheme.dim
                            text: typeof mlVoice === "undefined" ? "" : qsTr("%1 / %2개 켜짐").arg(mlVoice.topics.length - mlVoice.mutedTopics.length).arg(mlVoice.topics.length)
                        }
                    }
                }
            }
            RowItem {
                visible: root.shows("voice", title + " " + hint)
                title: qsTr("음성 경고"); hint: qsTr("이 단계 이상의 경고를 읽어 줍니다 — 같은 경고는 반복하지 않음, 긴급은 다른 안내를 끊고 먼저")
                Seg {
                    value: !MLState.voiceAlerts ? "off" : String(MLState.voiceMinLevel)
                    options: [{ k: "off", t: qsTr("끔") }, { k: "4", t: qsTr("긴급만") }, { k: "3", t: qsTr("위험 이상") }, { k: "2", t: qsTr("주의 이상") }]
                    onPicked: (k) => { if (k === "off") MLState.voiceAlerts = false; else { MLState.voiceAlerts = true; MLState.voiceMinLevel = Number(k) } }
                }
            }
            RowItem {
                visible: root.shows("voice", title + " " + hint)
                title: qsTr("배터리 현황 안내"); hint: qsTr("기체가 비행 중일 때 이 간격으로 기체별 배터리를 읽어 줍니다 (F9: 지금 듣기)")
                Seg {
                    value: String(MLState.briefMinutes)
                    options: [{ k: "0", t: qsTr("끔") }, { k: "1", t: qsTr("1분") }, { k: "2", t: qsTr("2분") }, { k: "5", t: qsTr("5분") }]
                    onPicked: (k) => MLState.briefMinutes = Number(k)
                }
            }
            RowItem {
                visible: root.shows("voice", title + " " + hint)
                title: qsTr("기체 간격 경고"); hint: qsTr("비행 중인 두 기체가 이 거리보다 가깝고 높이 차가 4 m 미만이면 \"주의. 기체 간격 좁음\"과 거리를 알립니다. 알리기만 하고 기체를 움직이지 않습니다 (ACACT 실행 중에는 ACACT가 알림)")
                Seg {
                    value: !MLState.proxWarn ? "off" : String(MLState.proxDist)
                    options: [{ k: "off", t: qsTr("끔") }, { k: "5", t: "5 m" }, { k: "8", t: "8 m" }, { k: "12", t: "12 m" }, { k: "20", t: "20 m" }]
                    onPicked: (k) => { if (k === "off") MLState.proxWarn = false; else { MLState.proxWarn = true; MLState.proxDist = Number(k) } }
                }
            }
            RowItem {
                visible: root.shows("voice", title + " " + hint)
                title: qsTr("음량"); hint: qsTr("음성팩 음량 · 시스템 음성 음량(기본 설정)을 함께 바꿉니다")
                Row {
                    spacing: 10 * MLTheme.u
                    readonly property var vol: QGroundControl.settingsManager.appSettings.audioVolume
                    readonly property var mute: QGroundControl.settingsManager.appSettings.audioMuted
                    Slider {
                        width: 200 * MLTheme.u
                        from: 0; to: 100; stepSize: 5
                        value: typeof mlVoice !== "undefined" ? mlVoice.volume * 100 : (parent.vol ? Number(parent.vol.rawValue) : 100)
                        onMoved: { if (typeof mlVoice !== "undefined") mlVoice.volume = value / 100; if (parent.vol) parent.vol.rawValue = value }
                    }
                    MLText { anchors.verticalCenter: parent.verticalCenter; text: (typeof mlVoice !== "undefined" ? (mlVoice.volume * 100).toFixed(0) : "—") + "%"; font.pixelSize: MLTheme.fsSmall }
                    MLIconButton {
                        anchors.verticalCenter: parent.verticalCenter; size: 30 * MLTheme.u
                        visible: typeof mlVoice === "undefined" || mlVoice.pack === "system"
                        label: parent.mute && parent.mute.rawValue ? qsTr("음소거됨") : qsTr("음소거"); checked: parent.mute && parent.mute.rawValue
                        onClicked: if (parent.mute) parent.mute.rawValue = !parent.mute.rawValue
                    }
                }
            }
            RowItem {
                visible: (typeof mlVoice !== "undefined" && mlVoice.pack !== "system") && root.shows("voice", title + " " + hint)
                title: qsTr("기본 영문 안내"); hint: qsTr("음성팩을 쓰는 동안 기본 내장 음성(영문 비행 모드·시동 안내)을 끕니다 — 겹침 방지")
                Seg {
                    value: typeof mlVoice !== "undefined" && mlVoice.muteQgc ? "mute" : "keep"
                    options: [{ k: "mute", t: qsTr("끄기") }, { k: "keep", t: qsTr("함께 듣기") }]
                    onPicked: (k) => mlVoice.muteQgc = k === "mute"
                }
            }
            RowItem {
                visible: root.shows("voice", title + " " + hint)
                title: qsTr("미리듣기")
                Flow {
                    width: parent.width; spacing: 6 * MLTheme.u
                    Repeater {
                        model: [{ id: "sys_start", s: 0, t: qsTr("시작") }, { id: "connected", s: 1, t: qsTr("1번 연결") }, { id: "armed", s: 2, t: qsTr("2번 시동") },
                                { id: "mode_althold", s: 1, t: qsTr("비행 모드") }, { id: "acact_avoid", s: 2, t: qsTr("회피 기동") }, { id: "batt_low", s: 1, t: qsTr("배터리 주의") },
                                { id: "link_lost", s: 2, t: qsTr("통신 두절 (긴급)") }, { id: "test", s: 0, t: qsTr("시험 문장") }]
                        MLIconButton { size: 30 * MLTheme.u; glyph: "▶"; label: modelData.t; onClicked: if (typeof mlVoice !== "undefined") mlVoice.preview(modelData.id, modelData.s) }
                    }
                    MLIconButton { size: 30 * MLTheme.u; glyph: "■"; label: qsTr("멈춤"); onClicked: if (typeof mlVoice !== "undefined") mlVoice.stop() }
                }
            }
            RowItem {
                visible: root.shows("voice", title + " " + hint)
                title: qsTr("음성팩 등록"); hint: qsTr("voicepack.json 과 WAV 가 들어 있는 폴더를 고르면 이 PC 에 복사해 등록합니다")
                Column {
                    width: parent.width; spacing: 4 * MLTheme.u
                    Row {
                        spacing: 8 * MLTheme.u
                        MLIconButton { size: 30 * MLTheme.u; glyph: "+"; label: qsTr("폴더 선택…"); onClicked: packDlg.open() }
                        MLIconButton { size: 30 * MLTheme.u; glyph: "↻"; label: qsTr("다시 찾기"); onClicked: if (typeof mlVoice !== "undefined") mlVoice.rescan() }
                    }
                    MLText {
                        id: packMsg
                        width: parent.width; wrapMode: Text.WordWrap; color: MLTheme.dim; font.pixelSize: MLTheme.fsLabel
                        text: typeof mlVoice === "undefined" ? "" : qsTr("음성팩 %1개 · 위치 %2").arg(mlVoice.packs.length).arg(mlVoice.packDir)
                    }
                    Repeater {
                        model: typeof mlVoice !== "undefined" ? mlVoice.packs : []
                        MLText { width: parent.width; wrapMode: Text.WordWrap; font.pixelSize: MLTheme.fsLabel; color: MLTheme.label; text: "· " + modelData.name + qsTr(" (%1개)").arg(modelData.clips) + (modelData.note ? " — " + modelData.note : "") }
                    }
                }
            }

            MLSectionTitle { visible: !root.searching && root.shows("display", ""); text: qsTr("도움말") }
            RowItem {
                visible: root.shows("display", title + " " + hint)
                title: qsTr("버튼 설명 (툴팁)")
                Seg { value: MLState.helpTips ? "on" : "off"; options: [{ k: "on", t: qsTr("표시") }, { k: "off", t: qsTr("숨김") }]; onPicked: (k) => MLState.helpTips = (k === "on") }
            }
            RowItem {
                visible: root.shows("display", title + " " + hint)
                title: qsTr("시작 안내")
                MLCommandButton { compact: true; twoStep: false; text: qsTr("다시 열기"); onClicked: { MLState.onboardingDone = false; MLState.onboardingOpen = true; root.closeRequested() } }
            }

            // ---- vehicle profiles (v1.2): display only, never written to the FC ----------------------
            MLSectionTitle { visible: !root.searching && root.shows("link", ""); text: qsTr("기체 프로필"); detail: qsTr("이 PC 화면 표시용 — FC 파라미터는 바꾸지 않습니다") }
            Repeater {
                model: root.shows("link", qsTr("기체 프로필 이름 유형 색 profile name color")) ? QGroundControl.multiVehicleManager.vehicles : null
                Column {
                    required property var object
                    readonly property var v: object
                    readonly property var pf: { MLProfiles.map; return MLProfiles.get(v.id) }
                    width: col.width
                    spacing: 6 * MLTheme.u
                    Row {
                        spacing: 8 * MLTheme.u
                        Rectangle { width: 6 * MLTheme.u; height: 26 * MLTheme.u; radius: 2; color: MLTheme.vehicleColor(v.id); anchors.verticalCenter: parent.verticalCenter }
                        Text { text: "UAV " + ("0" + v.id).slice(-2); color: MLTheme.text; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsBody; anchors.verticalCenter: parent.verticalCenter }
                        MLTextField { width: 180 * MLTheme.u; placeholderText: qsTr("이름 (예: X500-1)"); text: parent.parent.pf.name || ""; font.pixelSize: MLTheme.fsSmall; onEditingFinished: MLProfiles.set(parent.parent.v.id, { name: text.trim() }) }
                    }
                    Seg {
                        value: parent.pf.type || "auto"
                        options: MLProfiles.types
                        onPicked: (k) => MLProfiles.set(parent.v.id, { type: k })
                    }
                    Row {
                        spacing: 4 * MLTheme.u
                        Repeater {
                            model: ["", "#5CC4F0", "#6FD394", "#F5B83A", "#C792EA", "#FF8A65", "#4DD0E1", "#F06292"]
                            Rectangle {
                                width: 26 * MLTheme.u; height: 26 * MLTheme.u; radius: 13 * MLTheme.u
                                color: modelData === "" ? "transparent" : modelData
                                border.color: (parent.parent.pf.color || "") === modelData ? MLTheme.text : MLTheme.line
                                border.width: (parent.parent.pf.color || "") === modelData ? 2 : 1
                                MLText { visible: modelData === ""; anchors.centerIn: parent; text: "A"; font.pixelSize: MLTheme.fsLabel; color: MLTheme.dim }
                                MouseArea { anchors.fill: parent; onClicked: MLProfiles.set(parent.parent.parent.v.id, { color: modelData }) }
                            }
                        }
                    }
                }
            }
            MLText { visible: QGroundControl.multiVehicleManager.vehicles.count === 0 && root.shows("link", qsTr("기체 프로필 이름 유형 색 profile name color")); text: qsTr("기체가 연결되면 여기서 이름·유형·색을 정할 수 있습니다 (시스템 ID 기준으로 저장)"); color: MLTheme.dim; font.pixelSize: MLTheme.fsLabel; width: col.width; wrapMode: Text.WordWrap }

            // ---- backup, diagnostics, update, about ----------------------------------------------------------
            MLSectionTitle { visible: !root.searching && root.shows("logs advanced", ""); text: root.group === "logs" ? qsTr("진단 · 오류 기록") : (root.group === "advanced" ? qsTr("백업 · 업데이트 · 정보") : qsTr("백업 · 진단 · 업데이트")) }
            RowItem {
                visible: root.shows("advanced", title + " " + hint)
                title: qsTr("환경설정 백업"); hint: qsTr("배치·즐겨찾기·프로필·단축키·기본 설정 전체를 .ini 파일로")
                Row {
                    spacing: 6 * MLTheme.u
                    MLIconButton { size: 32 * MLTheme.u; label: qsTr("백업"); onClicked: { var p = mlSystem.backupSettings(""); sysNote.text = p !== "" ? qsTr("저장: %1").arg(p) : qsTr("백업하지 못했습니다") } }
                    MLIconButton { size: 32 * MLTheme.u; label: qsTr("복원…"); onClicked: restoreDlg.open() }
                }
            }
            RowItem {
                visible: root.shows("logs", title + " " + hint)
                title: qsTr("진단 보고서"); hint: qsTr("버전·OS·화면·설정 목록(키·좌표 값 제거) — 문제 보고용")
                MLIconButton { size: 32 * MLTheme.u; label: qsTr("만들기"); onClicked: { var p = mlSystem.writeDiagnostics(""); sysNote.text = p !== "" ? qsTr("저장: %1").arg(p) : qsTr("만들지 못했습니다") } }
            }
            RowItem {
                visible: root.shows("logs", title + " " + hint)
                title: qsTr("오류 기록"); hint: typeof mlCrash !== "undefined" && mlCrash ? qsTr("실행 기록·비정상 종료 기록 (최근 %1개) — %2").arg(mlCrash.records.length).arg(mlCrash.logDir) : ""
                Row {
                    spacing: 6 * MLTheme.u
                    MLIconButton { size: 32 * MLTheme.u; label: qsTr("폴더 열기"); onClicked: mlCrash.openLogDir() }
                    MLIconButton {
                        size: 32 * MLTheme.u; label: qsTr("최근 오류 보기")
                        enabledState: typeof mlCrash !== "undefined" && mlCrash && mlCrash.records.some(function(r) { return r.crash })
                        onClicked: {
                            var r = mlCrash.records.filter(function(x) { return x.crash })[0]
                            sysNote.text = r ? r.time + "  " + r.name + "\n" + mlCrash.readFile(r.path, 3000) : ""
                        }
                    }
                }
            }
            RowItem {
                visible: root.shows("advanced", title + " " + hint)
                title: qsTr("업데이트"); hint: mlSystem.updateText !== "" ? mlSystem.updateText : qsTr("GitHub 릴리스에서 새 버전을 확인합니다 (자동으로 받지 않음)")
                Row {
                    spacing: 6 * MLTheme.u
                    MLIconButton { size: 32 * MLTheme.u; label: qsTr("확인"); onClicked: mlSystem.checkForUpdate() }
                    MLIconButton { visible: mlSystem.updateState === "available"; size: 32 * MLTheme.u; label: qsTr("릴리스 보기"); onClicked: Qt.openUrlExternally(mlSystem.releaseUrl) }
                    MLIconButton { visible: mlSystem.updateState === "available" && Qt.platform.os === "windows"; size: 32 * MLTheme.u; label: qsTr("받기 · 검증"); onClicked: mlSystem.downloadUpdate() }
                    MLIconButton { visible: mlSystem.updateState === "verified"; size: 32 * MLTheme.u; label: qsTr("설치 (GCS 종료)"); onClicked: sysNote.text = mlSystem.installUpdate() }
                }
            }
            RowItem {
                visible: root.shows("advanced", title + " " + hint)
                title: qsTr("버전 정보")
                MLText { text: "MobilityLab GCS " + (typeof mlVersion !== "undefined" ? mlVersion : "") + qsTr(" · 비행 기록: %1").arg(typeof mlRecords !== "undefined" ? mlRecords.baseDir : ""); color: MLTheme.label; font.pixelSize: MLTheme.fsLabel; width: parent.width; wrapMode: Text.WordWrap }
            }
            RowItem {
                visible: root.shows("advanced", title + " " + hint)
                title: qsTr("오픈소스 고지")
                MLText { text: qsTr("오픈소스 구성요소를 포함합니다: QGroundControl (Apache-2.0 / GPL-3.0), Qt (LGPL-3.0), IBM Plex (SIL OFL). 라이선스 전문은 설치 폴더에 있습니다."); color: MLTheme.faint; font.pixelSize: MLTheme.fsLabel; width: parent.width; wrapMode: Text.WordWrap }
            }
            MLText { id: sysNote; visible: text !== ""; color: MLTheme.accent; font.pixelSize: MLTheme.fsLabel; width: col.width; wrapMode: Text.WrapAnywhere }

            MLSectionTitle { visible: !root.searching && root.shows("advanced", ""); text: qsTr("단축키"); detail: qsTr("비행 명령(시동·이륙·HOLD·복귀·착륙·비상정지)에는 단축키를 두지 않습니다") }
            Repeater {
                model: root.shortcuts && root.shows("advanced", qsTr("단축키 shortcut key")) ? root.shortcuts.actions : []
                Rectangle {
                    width: col.width; height: 40 * u; radius: 6 * u
                    readonly property string seq: { MLState.shortcutsJson; return root.shortcuts.seqFor(modelData.id) }
                    readonly property bool capturing: root._capture === modelData.id
                    color: capturing ? MLTheme.alpha(MLTheme.accent, 0.12) : (index % 2 ? "transparent" : MLTheme.tile)
                    MLText { x: 12 * u; anchors.verticalCenter: parent.verticalCenter; text: modelData.name; font.pixelSize: MLTheme.fsSmall }
                    Row {
                        anchors.right: parent.right; anchors.rightMargin: 8 * u; anchors.verticalCenter: parent.verticalCenter
                        spacing: 8 * u
                        Rectangle {
                            anchors.verticalCenter: parent.verticalCenter
                            width: Math.max(90 * u, kT.implicitWidth + 20 * u); height: 28 * u; radius: 5 * u
                            color: MLTheme.panelRaised; border.color: parent.parent.capturing ? MLTheme.accent : MLTheme.line
                            Text { id: kT; anchors.centerIn: parent; text: parent.parent.parent.capturing ? qsTr("키를 누르세요…") : (parent.parent.parent.seq || "—"); color: MLTheme.text; font.family: parent.parent.parent.capturing ? MLTheme.sans : MLTheme.mono; font.pixelSize: MLTheme.fsSmall }
                        }
                        MLIconButton { anchors.verticalCenter: parent.verticalCenter; size: 28 * u; label: qsTr("변경"); onClicked: { root._capture = modelData.id; keyCatcher.forceActiveFocus() } }
                    }
                }
            }
            Row {
                visible: root.shows("advanced", qsTr("단축키 shortcut key"))
                spacing: 10 * u
                MLCommandButton { compact: true; twoStep: false; text: qsTr("단축키 기본값으로"); onClicked: if (root.shortcuts) root.shortcuts.resetAll() }
                MLText { id: conflict; anchors.verticalCenter: parent.verticalCenter; color: MLTheme.caution; font.pixelSize: MLTheme.fsLabel }
            }
        }
    }

    Connections {
        target: MLState
        function onTourSet(what, value) { if (what === "prefsScroll" && value === "voice") prefsFlick.contentY = Math.max(0, Math.min(voiceTitle.y, prefsFlick.contentHeight - prefsFlick.height)) }
    }
    FolderDialog {
        id: packDlg
        title: qsTr("음성팩 폴더 선택")
        onAccepted: {
            var r = mlVoice.registerPack(String(selectedFolder))
            packMsg.text = r === "" ? qsTr("등록했습니다 — 이 음성팩으로 바꿨습니다") : r
        }
    }
    FileDialog {
        id: restoreDlg
        nameFilters: ["MobilityLab GCS settings (*.ini)"]
        onAccepted: { var r = mlSystem.restoreSettings(selectedFile); sysNote.text = r === "" ? qsTr("복원했습니다 — 프로그램을 다시 시작하면 적용됩니다") : r }
    }

    // key capture for rebinding
    Item {
        id: keyCatcher
        focus: root._capture !== ""
        Keys.onPressed: (e) => {
            if (root._capture === "") return
            e.accepted = true
            if (e.key === Qt.Key_Escape) { root._capture = ""; return }
            if ([Qt.Key_Control, Qt.Key_Shift, Qt.Key_Alt, Qt.Key_Meta].indexOf(e.key) >= 0) return
            var parts = []
            if (e.modifiers & Qt.ControlModifier) parts.push("Ctrl")
            if (e.modifiers & Qt.AltModifier) parts.push("Alt")
            if (e.modifiers & Qt.ShiftModifier) parts.push("Shift")
            var name = e.key >= Qt.Key_F1 && e.key <= Qt.Key_F35 ? "F" + (e.key - Qt.Key_F1 + 1) : (e.text && e.text.trim() !== "" ? e.text.toUpperCase() : "")
            if (name === "") return
            parts.push(name)
            var seq = parts.join("+")
            var o = root.shortcuts.owner(seq, root._capture)
            conflict.text = o ? qsTr("%1 — '%2'에서 이 키를 빼고 여기에 지정했습니다").arg(seq).arg(o.name) : ""
            if (o) root.shortcuts.bind(o.id, "")
            root.shortcuts.bind(root._capture, seq)
            root._capture = ""
        }
    }

    MLPanelChrome { visible: !root.embedded; radius: parent.radius }   // v1.3.26 premium glass finish (flat look when 3D effects are off)
}
