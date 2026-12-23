import QtQuick
import QtQuick.Controls

import QGroundControl
import QGroundControl.Controls
import QGroundControl.AppSettings

// v1.3.29 통합 검색 (Ctrl+K): finds a screen, a function or a setting by name and goes there.
// It only navigates and opens panels — it has no flight command (시동 · 이륙 · 복귀 · 착륙 · 비상정지),
// changes no setting by itself and sends nothing to a vehicle.
Popup {
    id: root
    property var shortcuts: null              // MLShortcuts of the fly view (panel / theme / voice actions)
    readonly property real u: MLTheme.u

    parent: Overlay.overlay
    modal: true
    dim: true
    width: Math.min(640 * u, (parent ? parent.width : 800) - 40 * u)
    x: ((parent ? parent.width : 800) - width) / 2
    y: 84 * u
    padding: 0
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    onClosed: MLState.paletteOpen = false
    Connections {
        target: MLState
        function onPaletteOpenChanged() { if (MLState.paletteOpen && !root.opened) root.open(); else if (!MLState.paletteOpen && root.opened) root.close() }
    }
    onOpened: { field.text = ""; root._sel = 0; field.forceActiveFocus() }
    Overlay.modal: Rectangle { color: "#66000000" }

    SettingsPagesModel { id: pages }

    readonly property var _kinds: ({ nav: qsTr("화면"), act: qsTr("기능"), set: qsTr("설정"), qgc: qsTr("설정"), setup: qsTr("기체 설정") })

    // every entry: { k: kind, t: title, d: where it is, w: extra search words, run: … }
    readonly property var _static: [
        { k: "nav", t: qsTr("비행 관제"), d: qsTr("비행 탭"), w: "fly flight 비행 지도 관제", go: "fly" },
        { k: "nav", t: qsTr("미션 계획"), d: qsTr("미션 탭"), w: "plan mission 미션 경로 웨이포인트", go: "plan" },
        { k: "nav", t: qsTr("예시 미션"), d: qsTr("미션 탭 · 예시 미션"), w: "template example 예시 편대 formation", go: "plan" },
        { k: "nav", t: qsTr("기체 설정"), d: qsTr("기체 탭"), w: "vehicle setup 기체 설정 보정", go: "vehicle" },
        { k: "nav", t: qsTr("기록·분석"), d: qsTr("기록·분석 탭"), w: "analyze log 로그 분석 콘솔 비행 기록 records report 보고서 기록부 xlsx", go: "analyze" },
        { k: "nav", t: qsTr("설정"), d: qsTr("설정 탭"), w: "settings 설정 환경", go: "settings" },
        { k: "setup", t: qsTr("센서 보정"), d: qsTr("기체 탭 · 센서"), w: "sensor calibration 가속도계 자이로 나침반 수평 compass accel", comp: 2 },
        { k: "setup", t: qsTr("조종기 보정"), d: qsTr("기체 탭 · 조종기"), w: "radio rc 조종기 송신기 채널", comp: 0 },
        { k: "setup", t: qsTr("비행 모드 설정"), d: qsTr("기체 탭 · 비행 모드"), w: "flight mode 모드 스위치", comp: 1 },
        { k: "setup", t: qsTr("안전 (페일세이프 · RTL)"), d: qsTr("기체 탭 · 안전"), w: "safety failsafe rtl 귀환 고도 지오펜스 geofence", comp: 3 },
        { k: "setup", t: qsTr("전원 · 배터리"), d: qsTr("기체 탭 · 전원"), w: "power battery 배터리 전압 셀", comp: 4 },
        { k: "setup", t: qsTr("모터 · ESC"), d: qsTr("기체 탭 · ESC"), w: "esc motor 모터", comp: 6 },
        { k: "setup", t: qsTr("파라미터 전체 목록"), d: qsTr("기체 탭 · 파라미터"), w: "parameter param 파라미터", params: true },
        { k: "set", t: qsTr("테마 (야간 · 주간 · 고대비)"), d: qsTr("설정 · 화면"), w: "theme dark light night day contrast 테마 야간 주간 고대비", g: "display" },
        { k: "set", t: qsTr("3D 효과"), d: qsTr("설정 · 화면"), w: "3d 2d effects 입체 효과", g: "display" },
        { k: "set", t: qsTr("현장 모드"), d: qsTr("설정 · 화면"), w: "field 현장 큰 글씨", g: "display" },
        { k: "set", t: qsTr("UI 배율 · 글자 크기"), d: qsTr("설정 · 화면"), w: "scale font size 배율 글자 크기", g: "display" },
        { k: "set", t: qsTr("성능 모드"), d: qsTr("설정 · 화면"), w: "performance quality 성능 경량 고품질", g: "display" },
        { k: "set", t: qsTr("시작 화면"), d: qsTr("설정 · 화면"), w: "intro start 시작 로고", g: "display" },
        { k: "set", t: qsTr("ACACT 상황 패널 표시"), d: qsTr("설정 · 화면"), w: "acact panel 상황 패널 항상", g: "display" },
        { k: "set", t: qsTr("언어 (한국어 · English)"), d: qsTr("설정 · 화면"), w: "language english korean 언어 영어", g: "display" },
        { k: "set", t: qsTr("운용 모드 (STANDARD · ADVANCED)"), d: qsTr("설정 · 화면"), w: "standard advanced showcase 운용 모드", g: "display" },
        { k: "set", t: qsTr("음성 안내 · 음성팩"), d: qsTr("설정 · 음성"), w: "voice tts pack 음성 음성팩 목소리", g: "voice" },
        { k: "set", t: qsTr("음량"), d: qsTr("설정 · 음성"), w: "volume mute 음량 소리 음소거", g: "voice" },
        { k: "set", t: qsTr("음성 경고 단계"), d: qsTr("설정 · 음성"), w: "voice alert 경고 단계", g: "voice" },
        { k: "set", t: qsTr("기체 간격 경고"), d: qsTr("설정 · 음성"), w: "proximity spacing 간격 거리", g: "voice" },
        { k: "set", t: qsTr("기체 표시 이름 · 색"), d: qsTr("설정 · 연결"), w: "profile name color 기체 이름 색 프로필", g: "link" },
        { k: "set", t: qsTr("VWorld 키 · 지도 종류"), d: qsTr("설정 · 지도"), w: "vworld map 지도 위성 키", g: "map", page: "Maps" },
        { k: "set", t: qsTr("오류 기록 · 진단 보고서"), d: qsTr("설정 · 기록·진단"), w: "crash error diagnostics 오류 진단", g: "logs" },
        { k: "set", t: qsTr("단축키"), d: qsTr("설정 · 고급"), w: "shortcut key hotkey 단축키 키", g: "advanced" },
        { k: "set", t: qsTr("환경설정 백업 · 복원"), d: qsTr("설정 · 고급"), w: "backup restore 백업 복원", g: "advanced" },
        { k: "set", t: qsTr("업데이트 · 버전 정보"), d: qsTr("설정 · 고급"), w: "update version 업데이트 버전 라이선스 오픈소스 license", g: "advanced" }
    ]
    // fly-view panels and functions from the shortcut list (flight commands are not in that list)
    readonly property var _acts: {
        var a = []
        if (!shortcuts) return a
        var skip = { "close.overlay": 1, "open.search": 1, "open.prefs": 1 }
        for (var i = 0; i < shortcuts.actions.length; i++) {
            var s = shortcuts.actions[i]
            if (skip[s.id]) continue
            a.push({ k: "act", t: s.name, d: qsTr("비행 화면"), w: s.id, id: s.id, key: shortcuts.seqFor(s.id) })
        }
        return a
    }
    readonly property var _qgc: {
        var a = []
        for (var i = 0; i < pages.count; i++) {
            var e = pages.get(i)
            if (!e || e.name === "Divider" || (typeof e.pageVisible === "function" && !e.pageVisible())) continue
            var words = e.name + " " + (e.nameKey || "")
            var secs = typeof e.sections === "function" ? e.sections() : []
            for (var j = 0; j < secs.length; j++) if (secs[j].visible) words += " " + secs[j].name + " " + secs[j].searchTerms.join(" ")
            a.push({ k: "qgc", t: e.name, d: qsTr("설정 · ") + root.groupName(root.groupOfPage(e.nameKey || "")), w: words, page: e.nameKey || "" })
        }
        return a
    }
    function groupOfPage(key) {
        var m = { "Fly View": "display", "Plan View": "display", "3D View": "display",
                  "Comm Links": "link", "Telemetry": "link", "ADSB Server": "link", "NTRIP/RTK": "link", "Remote ID": "link",
                  "Maps": "map", "App Logging": "logs", "App Log Viewer": "logs", "PX4 Log Transfer": "logs" }
        return m[key] || "advanced"
    }
    function groupName(g) {
        return ({ display: qsTr("화면"), voice: qsTr("음성"), link: qsTr("연결"), map: qsTr("지도"), logs: qsTr("기록·진단"), advanced: qsTr("고급") })[g] || ""
    }

    property int _sel: 0
    readonly property var results: {
        var q = field.text.trim().toLowerCase()
        var all = _static.concat(_acts, _qgc)
        if (q === "") return _static.slice(0, 6).concat(_acts.filter(function(e) { return ["open.records", "open.preflight", "open.alerts", "panel.acact"].indexOf(e.id) >= 0 }))
        var parts = q.split(/\s+/)
        var out = []
        for (var i = 0; i < all.length; i++) {
            var hay = (all[i].t + " " + all[i].d + " " + all[i].w).toLowerCase()
            var ok = true
            for (var p = 0; p < parts.length; p++) if (hay.indexOf(parts[p]) < 0) { ok = false; break }
            if (ok) out.push(all[i])
        }
        // titles that start with the query first
        out.sort(function(a, b) { return (b.t.toLowerCase().indexOf(q) === 0) - (a.t.toLowerCase().indexOf(q) === 0) })
        return out.slice(0, 40)
    }
    onResultsChanged: _sel = 0

    function _view(where, arg) {
        if (typeof mainWindow === "undefined" || !mainWindow.allowViewSwitch()) return false
        switch (where) {
        case "fly":      mainWindow.showFlyView(); break
        case "plan":     mainWindow.showPlanView(); break
        case "vehicle":  mainWindow.showVehicleConfig(); break
        case "analyze":  mainWindow.showAnalyzeTool(); break
        case "settings": mainWindow.showSettingsTool(arg || ""); break
        }
        return true
    }
    function run(e) {
        if (!e) return
        MLState.paletteOpen = false
        switch (e.k) {
        case "nav":
            _view(e.go)
            break
        case "act":
            if (_view("fly") && shortcuts) shortcuts.run(e.id)
            break
        case "set":
            MLState.settingsGroup = e.g
            MLState.settingsQuery = e.page ? "" : e.t.split(" (")[0]
            _view("settings", e.page || "")
            break
        case "qgc":
            MLState.settingsGroup = groupOfPage(e.page)
            MLState.settingsQuery = ""
            _view("settings", e.page)
            break
        case "setup": {
            var v = QGroundControl.multiVehicleManager.activeVehicle
            if (!_view("vehicle")) break
            if (!v) break                                   // no vehicle: the setup view says so itself
            if (e.params) mainWindow.showVehicleConfigParametersPage()
            else if (v.autopilotPlugin && v.autopilotPlugin.findKnownVehicleComponent(e.comp)) mainWindow.showKnownVehicleComponentConfigPage(e.comp)
            break
        }
        }
    }

    background: Rectangle {
        radius: 14 * u
        color: MLTheme.panelSolid
        border.color: MLTheme.lineStrong
        MLPanelChrome { radius: parent.radius }
    }

    contentItem: Column {
        id: box
        width: root.width
        Item {
            width: parent.width; height: 60 * u
            QGCColoredImage {
                x: 20 * u; anchors.verticalCenter: parent.verticalCenter
                source: "/MobilityLab/ui/search.svg"; width: 18 * u; height: width; sourceSize.height: height * 2
                color: MLTheme.dim
            }
            TextField {
                id: field
                objectName: "mlpalette_field"
                x: 48 * u; width: parent.width - 130 * u; anchors.verticalCenter: parent.verticalCenter
                placeholderText: qsTr("기능 · 설정 · 기체 설정 찾기 (예: 조종기 보정, 3D 효과, 비행 기록)")
                placeholderTextColor: MLTheme.dim
                color: MLTheme.text
                font.family: MLTheme.sans; font.pixelSize: MLTheme.fsBody + 1 * u
                background: Item {}
                Keys.onPressed: (ev) => {
                    if (ev.key === Qt.Key_Down) { root._sel = Math.min(root._sel + 1, root.results.length - 1); list.positionViewAtIndex(root._sel, ListView.Contain); ev.accepted = true }
                    else if (ev.key === Qt.Key_Up) { root._sel = Math.max(root._sel - 1, 0); list.positionViewAtIndex(root._sel, ListView.Contain); ev.accepted = true }
                    else if (ev.key === Qt.Key_Return || ev.key === Qt.Key_Enter) { root.run(root.results[root._sel]); ev.accepted = true }
                    else if (ev.key === Qt.Key_Escape) { MLState.paletteOpen = false; ev.accepted = true }
                }
            }
            Rectangle {
                anchors.right: parent.right; anchors.rightMargin: 16 * u; anchors.verticalCenter: parent.verticalCenter
                width: escT.implicitWidth + 14 * u; height: 22 * u; radius: 5 * u
                color: "transparent"; border.color: MLTheme.line
                Text { id: escT; anchors.centerIn: parent; text: "Esc"; color: MLTheme.dim; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsLabel }
            }
            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: MLTheme.line }
        }
        MLText {
            visible: root.results.length === 0
            x: 20 * u; width: parent.width - 40 * u; height: 56 * u
            verticalAlignment: Text.AlignVCenter
            text: qsTr("찾는 항목이 없습니다 — 다른 낱말로 찾아 보세요")
            color: MLTheme.dim; font.pixelSize: MLTheme.fsSmall
        }
        MLText {
            visible: field.text.trim() === "" && root.results.length > 0
            x: 20 * u; topPadding: 10 * u; bottomPadding: 2 * u
            text: qsTr("자주 찾는 항목")
            color: MLTheme.dim; font.pixelSize: MLTheme.fsLabel; font.letterSpacing: 1 * u
        }
        ListView {
            id: list
            width: parent.width
            height: Math.min(count * 48 * u + topMargin + bottomMargin, 470 * u, (root.parent ? root.parent.height : 800) - 260 * u)
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            model: root.results
            topMargin: 6 * u; bottomMargin: 8 * u
            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
            delegate: Rectangle {
                id: row
                readonly property bool sel: index === root._sel
                x: 8 * u; width: list.width - 16 * u; height: 48 * u; radius: 8 * u
                color: sel ? MLTheme.alpha(MLTheme.accent, 0.14) : (rMa.containsMouse ? MLTheme.hover : "transparent")
                border.color: sel ? MLTheme.alpha(MLTheme.accent, 0.45) : "transparent"
                Rectangle {
                    x: 12 * u; anchors.verticalCenter: parent.verticalCenter
                    width: kindT.implicitWidth + 14 * u; height: 22 * u; radius: 5 * u
                    color: MLTheme.tile; border.color: MLTheme.line
                    MLText { id: kindT; anchors.centerIn: parent; text: root._kinds[modelData.k] || ""; color: MLTheme.label; font.pixelSize: MLTheme.fsLabel; elide: Text.ElideNone }
                }
                Column {
                    x: 96 * u; anchors.verticalCenter: parent.verticalCenter; width: parent.width - 200 * u
                    MLText { width: parent.width; text: modelData.t; font.pixelSize: MLTheme.fsBody; color: MLTheme.text }
                    MLText { width: parent.width; text: modelData.d; font.pixelSize: MLTheme.fsLabel; color: MLTheme.dim }
                }
                Text {
                    visible: !!modelData.key
                    anchors.right: parent.right; anchors.rightMargin: 14 * u; anchors.verticalCenter: parent.verticalCenter
                    text: modelData.key || ""
                    color: MLTheme.dim; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsLabel
                }
                MouseArea {
                    id: rMa
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onEntered: root._sel = index
                    onClicked: root.run(modelData)
                }
            }
        }
    }
}
