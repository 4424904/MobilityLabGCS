// MobilityLab GCS v1.3.29: 설정 tab — the integrated settings view in place of QGC's page list.
//
//   [ 설정 · search ]  [ 그룹: 화면 · 음성 · 연결 · 지도 · 기록·진단 · 고급 ]  [ content ]  [ preview ]
//
// Every QGC settings page that was available before is still here, under the group it belongs to
// (pages not named below go to 고급, so nothing can disappear). The MobilityLab settings that used
// to be in the 환경 설정 panel are shown per group (MLPrefsMenu, embedded). Nothing here commands a
// vehicle; "기본값으로" only resets the MobilityLab display / voice settings of that one group.
// Keeps QGC's entry point: showSettingsPage(nameKey) (e.g. Remote ID from its indicator).
import QtQuick
import QtQuick.Controls

import QGroundControl
import QGroundControl.Controls
import QGroundControl.AppSettings

import MobilityLab.Controls

Rectangle {
    id: view
    readonly property real u: MLTheme.u
    color: MLTheme.bg
    z: QGroundControl.zOrderTopMost

    // "ml" = the MobilityLab settings of the group, otherwise a QGC page nameKey
    property string sub: ""
    property bool   _resetArmed: false

    readonly property var groups: [
        { k: "display",  t: qsTr("화면"),      d: qsTr("테마 · 3D 효과 · 글자 크기 · 운용 모드"), ml: true,  pages: ["Fly View", "Plan View", "3D View"] },
        { k: "voice",    t: qsTr("음성"),      d: qsTr("음성 안내 · 음성팩 · 음량 · 경고"),       ml: true,  pages: [] },
        { k: "link",     t: qsTr("연결"),      d: qsTr("통신 링크 · 텔레메트리 · 기체 이름"),     ml: true,  pages: ["Comm Links", "Telemetry", "ADSB Server", "NTRIP/RTK", "Remote ID"] },
        { k: "map",      t: qsTr("지도"),      d: qsTr("지도 종류 · VWorld 키 · 오프라인 지도"),  ml: false, pages: ["Maps"] },
        { k: "logs",     t: qsTr("기록·진단"), d: qsTr("로그 · 로그 전송 · 오류 기록"),           ml: true,  pages: ["App Logging", "App Log Viewer", "PX4 Log Transfer"] },
        { k: "advanced", t: qsTr("고급"),      d: qsTr("일반 · 비디오 · 단축키 · 백업 · 버전 정보"), ml: true, pages: ["General", "Video"] }
    ]
    readonly property var _mlTitle: ({ display: qsTr("화면 · 운용 모드"), voice: qsTr("음성 안내"), link: qsTr("기체 표시 이름 · 색"),
                                       logs: qsTr("진단 · 오류 기록"), advanced: qsTr("단축키 · 백업 · 업데이트 · 정보") })

    SettingsPagesModel { id: pagesModel }

    function _avail(e) { return !!e && e.name !== "Divider" && (typeof e.pageVisible !== "function" || e.pageVisible()) }
    function _entry(key) {
        for (var i = 0; i < pagesModel.count; i++) { var e = pagesModel.get(i); if (e && e.nameKey === key) return e }
        return null
    }
    function _groupOf(key) {
        for (var g = 0; g < groups.length; g++) if (groups[g].pages.indexOf(key) >= 0) return groups[g].k
        return "advanced"
    }
    // available QGC pages of a group, in the group's order, then any unlisted page (고급)
    function pagesOf(g) {
        var out = [], known = {}
        for (var i = 0; i < groups.length; i++) for (var j = 0; j < groups[i].pages.length; j++) known[groups[i].pages[j]] = true
        var gr = groups.filter(function(x) { return x.k === g })[0]
        if (!gr) return out
        for (var k = 0; k < gr.pages.length; k++) { var e = _entry(gr.pages[k]); if (_avail(e)) out.push({ key: e.nameKey, t: e.name, url: e.url }) }
        if (g === "advanced") {
            for (var n = 0; n < pagesModel.count; n++) {
                var x = pagesModel.get(n)
                if (_avail(x) && !known[x.nameKey]) out.push({ key: x.nameKey, t: x.name, url: x.url })
            }
        }
        return out
    }
    function groupInfo(g) { return groups.filter(function(x) { return x.k === g })[0] || groups[0] }
    function select(g, s) {
        if (!mainWindow.allowViewSwitch()) return
        MLState.settingsGroup = g
        var gi = groupInfo(g)
        if (s === undefined || s === "") s = gi.ml ? "ml" : (pagesOf(g).length ? pagesOf(g)[0].key : "ml")
        sub = s
        _resetArmed = false
    }
    // QGC entry point (nameKey from SettingsPages.json)
    function showSettingsPage(settingsPage) {
        var e = _entry(settingsPage)
        if (!_avail(e)) return
        MLState.settingsQuery = ""
        select(_groupOf(settingsPage), settingsPage)
    }

    readonly property string _url: {
        if (sub === "" || sub === "ml") return ""
        var e = _entry(sub)
        return _avail(e) ? e.url : ""
    }
    readonly property bool searching: MLState.settingsQuery.trim() !== ""
    readonly property var _hits: {
        var q = MLState.settingsQuery.trim().toLowerCase()
        if (q === "") return []
        var out = []
        for (var i = 0; i < pagesModel.count; i++) {
            var e = pagesModel.get(i)
            if (!_avail(e)) continue
            var words = (e.name + " " + e.nameKey).toLowerCase()
            var secs = typeof e.sections === "function" ? e.sections() : []
            for (var j = 0; j < secs.length; j++) if (secs[j].visible) words += " " + (secs[j].name + " " + secs[j].searchTerms.join(" ")).toLowerCase()
            if (words.indexOf(q) >= 0) out.push({ key: e.nameKey, t: e.name, g: _groupOf(e.nameKey) })
        }
        return out
    }

    Component.onCompleted: {
        if (globals.commingFromRIDIndicator) {
            globals.commingFromRIDIndicator = false
            select("link", "Remote ID")
        } else {
            select(MLState.settingsGroup || "display", "")
        }
    }

    DeadMouseArea { anchors.fill: parent }

    component Card: Rectangle {
        radius: MLTheme.panelRadius
        color: MLTheme.panelSolid
        border.color: MLTheme.line
        MLPanelChrome { radius: parent.radius }
    }

    // ---- left: title · search · groups ---------------------------------------------------------
    Card {
        id: nav
        x: 16 * u; y: 16 * u
        width: 300 * u; height: parent.height - 32 * u
        Column {
            x: 16 * u; y: 18 * u; width: parent.width - 32 * u
            spacing: 4 * u
            MLText { text: qsTr("설정"); font.pixelSize: MLTheme.fsTitle; font.weight: Font.DemiBold; color: MLTheme.bright }
            MLText { text: qsTr("바꾼 값은 바로 적용되고 이 PC에 저장됩니다"); color: MLTheme.dim; font.pixelSize: MLTheme.fsLabel; width: parent.width; wrapMode: Text.WordWrap }
            Item { width: 1; height: 8 * u }
            MLTextField {
                id: search
                objectName: "settings_searchField"
                width: parent.width
                placeholderText: qsTr("설정에서 찾기 (예: 음량, VWorld)")
                text: MLState.settingsQuery
                onTextChanged: if (MLState.settingsQuery !== text) MLState.settingsQuery = text
                rightPadding: 34 * u
                MLIconButton {
                    visible: search.text !== ""
                    anchors.right: parent.right; anchors.rightMargin: 4 * u; anchors.verticalCenter: parent.verticalCenter
                    size: 26 * u; glyph: "✕"; tip: qsTr("검색 지우기")
                    onClicked: MLState.settingsQuery = ""
                }
            }
            Item { width: 1; height: 10 * u }
            Repeater {
                model: view.groups
                Column {
                    width: parent.width
                    readonly property bool on: !view.searching && MLState.settingsGroup === modelData.k
                    Rectangle {
                        objectName: "settingsGroup_" + modelData.k
                        width: parent.width; height: 58 * u; radius: 9 * u
                        color: parent.on ? MLTheme.alpha(MLTheme.accent, 0.12) : (gMa.containsMouse ? MLTheme.hover : "transparent")
                        border.color: parent.on ? MLTheme.alpha(MLTheme.accent, 0.45) : "transparent"
                        Column {
                            x: 14 * u; anchors.verticalCenter: parent.verticalCenter; width: parent.width - 28 * u
                            MLText { text: modelData.t; font.pixelSize: MLTheme.fsBody; font.weight: Font.DemiBold; color: parent.parent.parent.on ? MLTheme.bright : MLTheme.text }
                            MLText { width: parent.width; text: modelData.d; font.pixelSize: MLTheme.fsLabel; color: MLTheme.dim }
                        }
                        MouseArea { id: gMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: { MLState.settingsQuery = ""; view.select(modelData.k, "") } }
                    }
                    // the pages of the selected group
                    Column {
                        visible: parent.on
                        width: parent.width
                        topPadding: 4 * u; bottomPadding: 6 * u
                        Repeater {
                            model: parent.visible ? (modelData.ml ? [{ key: "ml", t: view._mlTitle[modelData.k] }] : []).concat(view.pagesOf(modelData.k)) : []
                            Rectangle {
                                readonly property bool cur: view.sub === modelData.key
                                objectName: "settingsButton_" + modelData.key
                                width: parent.width; height: 36 * u; radius: 7 * u
                                color: cur ? MLTheme.hover : (sMa.containsMouse ? MLTheme.alpha(MLTheme.hover, 0.6) : "transparent")
                                Rectangle { visible: parent.cur; x: 12 * u; anchors.verticalCenter: parent.verticalCenter; width: 3 * u; height: 16 * u; radius: 1.5 * u; color: MLTheme.accent }
                                MLText { x: 26 * u; width: parent.width - 34 * u; anchors.verticalCenter: parent.verticalCenter; text: modelData.t; font.pixelSize: MLTheme.fsSmall; color: parent.cur ? MLTheme.bright : MLTheme.label }
                                MouseArea { id: sMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: view.select(MLState.settingsGroup, modelData.key) }
                            }
                        }
                    }
                }
            }
        }
    }

    // ---- right: preview (화면 group only) --------------------------------------------------------
    readonly property bool _preview: !searching && MLState.settingsGroup === "display" && sub === "ml" && width > 1500 * u
    Card {
        id: preview
        visible: view._preview
        anchors.right: parent.right; anchors.rightMargin: 16 * u
        y: 16 * u
        width: 360 * u; height: pvCol.implicitHeight + 36 * u
        Column {
            id: pvCol
            x: 18 * u; y: 18 * u; width: parent.width - 36 * u
            spacing: 12 * u
            MLText { text: qsTr("미리 보기"); font.pixelSize: MLTheme.fsLabel; color: MLTheme.dim; font.letterSpacing: 1 * u }
            // a picture of the console in the current theme — no control in it does anything
            Rectangle {
                width: parent.width; height: 210 * u; radius: 10 * u; clip: true
                gradient: Gradient {
                    GradientStop { position: 0; color: MLTheme.day ? "#C9D2C3" : "#27302A" }
                    GradientStop { position: 1; color: MLTheme.day ? "#AEB9A8" : "#151A16" }
                }
                Rectangle {
                    x: 12 * u; y: 12 * u; width: 150 * u; height: 96 * u; radius: MLTheme.panelRadius
                    color: MLTheme.glass; border.color: MLTheme.glassEdge
                    MLPanelChrome { radius: parent.radius }
                    Column {
                        x: 12 * u; y: 10 * u; spacing: 2 * u
                        MLText { text: "UAV 01"; font.pixelSize: MLTheme.fsSmall; font.weight: Font.DemiBold; color: MLTheme.accent }
                        Row {
                            spacing: 4 * u
                            Text { text: "10.0"; color: MLTheme.text; font.family: typeof mlNumericFamily !== "undefined" && MLTheme.depth ? mlNumericFamily : MLTheme.sans; font.pixelSize: 26 * u; font.weight: MLTheme.depth ? Font.Light : Font.Normal }
                            MLText { anchors.bottom: parent.bottom; anchors.bottomMargin: 5 * u; text: "m"; color: MLTheme.dim; font.pixelSize: MLTheme.fsLabel }
                        }
                        MLText { text: qsTr("통신 · GNSS · 배터리 정상"); color: MLTheme.dim; font.pixelSize: MLTheme.fsLabel }
                    }
                }
                Row {
                    x: 12 * u; anchors.bottom: parent.bottom; anchors.bottomMargin: 12 * u
                    spacing: 6 * u
                    Repeater {
                        model: [qsTr("이륙"), qsTr("복귀"), qsTr("착륙")]
                        Rectangle {
                            width: 70 * u; height: 40 * u; radius: 8 * u
                            gradient: Gradient {
                                GradientStop { position: 0; color: MLTheme.depth ? MLTheme.tabOnTop : String(MLTheme.panelRaised) }
                                GradientStop { position: 1; color: MLTheme.depth ? MLTheme.tabOnBottom : String(MLTheme.panelRaised) }
                            }
                            border.color: MLTheme.depth ? MLTheme.keyEdge : MLTheme.line
                            MLText { anchors.centerIn: parent; text: modelData; font.pixelSize: MLTheme.fsSmall; color: MLTheme.text; elide: Text.ElideNone }
                        }
                    }
                }
                Rectangle {
                    anchors.right: parent.right; anchors.bottom: parent.bottom; anchors.margins: 12 * u
                    width: 84 * u; height: 40 * u; radius: 9 * u
                    color: "#B0242A"; border.color: "#E9B566"
                    MLText { anchors.centerIn: parent; text: qsTr("비상 정지"); font.pixelSize: MLTheme.fsLabel; font.weight: Font.DemiBold; color: "white"; elide: Text.ElideNone }
                }
            }
            MLText {
                width: parent.width; wrapMode: Text.WordWrap; color: MLTheme.dim; font.pixelSize: MLTheme.fsLabel
                text: qsTr("그림일 뿐 버튼은 동작하지 않습니다. 현재: %1 · 3D 효과 %2 · 성능 %3")
                      .arg(MLTheme.contrast ? qsTr("고대비") : (MLTheme.day ? qsTr("주간") : qsTr("야간")))
                      .arg(MLTheme.effects3d ? qsTr("켬") : qsTr("끔"))
                      .arg(({ auto: qsTr("자동"), lite: qsTr("경량"), low: qsTr("경량"), balanced: qsTr("균형"), high: qsTr("고품질") })[MLState.gfxQuality] || MLState.gfxQuality)
            }
        }
    }

    // ---- centre: the group's settings ----------------------------------------------------------
    Card {
        id: body
        anchors.left: nav.right; anchors.leftMargin: 16 * u
        anchors.right: view._preview ? preview.left : parent.right; anchors.rightMargin: 16 * u
        anchors.top: parent.top; anchors.topMargin: 16 * u
        anchors.bottom: parent.bottom; anchors.bottomMargin: 16 * u

        // header: where am I · group reset
        Item {
            id: bodyHead
            width: parent.width; height: 64 * u
            Column {
                x: 22 * u; anchors.verticalCenter: parent.verticalCenter
                MLText {
                    text: view.searching ? qsTr("검색 결과") : view.groupInfo(MLState.settingsGroup).t
                    font.pixelSize: MLTheme.fsTitle; font.weight: Font.DemiBold; color: MLTheme.bright
                }
                MLText {
                    text: view.searching ? qsTr("'%1' — 바로 바꿀 수 있는 항목과 관련 페이지").arg(MLState.settingsQuery.trim())
                        : qsTr("설정 › %1 › %2").arg(view.groupInfo(MLState.settingsGroup).t)
                              .arg(view.sub === "ml" ? view._mlTitle[MLState.settingsGroup] : (view._entry(view.sub) ? view._entry(view.sub).name : ""))
                    color: MLTheme.dim; font.pixelSize: MLTheme.fsLabel
                }
            }
            // reset — only the MobilityLab display or voice settings of this group (QGC pages keep theirs)
            Row {
                anchors.right: parent.right; anchors.rightMargin: 18 * u; anchors.verticalCenter: parent.verticalCenter
                spacing: 8 * u
                visible: !view.searching && view.sub === "ml" && (MLState.settingsGroup === "display" || MLState.settingsGroup === "voice")
                MLText {
                    visible: view._resetArmed
                    anchors.verticalCenter: parent.verticalCenter
                    text: MLState.settingsGroup === "display" ? qsTr("테마·3D·배율·성능·패널 표시만 되돌립니다 (언어·운용 모드 제외)") : qsTr("음성 경고·안내 종류·간격 경고만 되돌립니다 (음성팩·음량 제외)")
                    color: MLTheme.caution; font.pixelSize: MLTheme.fsLabel
                }
                MLIconButton {
                    objectName: "settings_groupReset"
                    size: 32 * u; glyph: "↶"
                    label: view._resetArmed ? qsTr("한 번 더 눌러 되돌리기") : qsTr("이 그룹 기본값으로")
                    checked: view._resetArmed; tone: MLTheme.caution
                    onClicked: {
                        if (!view._resetArmed) { view._resetArmed = true; resetDisarm.restart(); return }
                        view._resetArmed = false
                        if (MLState.settingsGroup === "display") {
                            MLTheme.setField(false); MLTheme.setContrast(false); MLTheme.setDay(false)
                            MLTheme.effects3d = true
                            MLState.introOnStart = true; MLState.acactPinned = false; MLState.flightFocus = true
                            MLState.gfxQuality = "auto"; MLState.helpTips = true
                            var sc = QGroundControl.settingsManager.appSettings.uiScalePercent
                            if (sc) sc.rawValue = sc.defaultValue      // v1.3.37 the size picked for this screen
                        } else if (MLState.settingsGroup === "voice") {
                            MLState.voiceAlerts = true; MLState.voiceMinLevel = 3
                            MLState.briefMinutes = 2; MLState.proxWarn = true; MLState.proxDist = 8
                            if (typeof mlVoice !== "undefined") mlVoice.setAllTopics(true)
                        }
                    }
                }
                Timer { id: resetDisarm; interval: 5000; onTriggered: view._resetArmed = false }
            }
            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: MLTheme.line }
        }

        // search: matching QGC pages as links above the matching MobilityLab rows
        Flow {
            id: hits
            visible: view.searching && view._hits.length > 0
            anchors.top: bodyHead.bottom; anchors.topMargin: visible ? 12 * u : 0
            x: 22 * u; width: parent.width - 44 * u
            height: visible ? implicitHeight : 0
            spacing: 6 * u
            MLText { height: 30 * u; verticalAlignment: Text.AlignVCenter; text: qsTr("관련 페이지:"); color: MLTheme.dim; font.pixelSize: MLTheme.fsLabel; elide: Text.ElideNone }
            Repeater {
                model: view._hits
                MLIconButton {
                    size: 30 * u; glyph: "›"
                    label: view.groupInfo(modelData.g).t + " › " + modelData.t
                    onClicked: { MLState.settingsQuery = ""; view.select(modelData.g, modelData.key) }
                }
            }
        }

        MLPrefsMenu {
            id: prefs
            visible: view.searching || view.sub === "ml"
            anchors.top: hits.bottom; anchors.bottom: parent.bottom
            anchors.left: parent.left; anchors.right: parent.right
            embedded: true
            group: view.searching ? "" : MLState.settingsGroup
            query: MLState.settingsQuery
            shortcuts: MLState.shortcuts
            // 시작 안내 is a fly-view overlay
            onCloseRequested: if (mainWindow.allowViewSwitch()) mainWindow.showFlyView()
        }
        MLText {
            visible: view.searching && view._hits.length === 0 && prefs.visible
            anchors.bottom: parent.bottom; anchors.bottomMargin: 18 * u; x: 22 * u
            text: qsTr("다른 페이지에는 '%1'이(가) 없습니다").arg(MLState.settingsQuery.trim())
            color: MLTheme.dim; font.pixelSize: MLTheme.fsLabel
        }

        // the map group has no MobilityLab rows: say where offline maps are kept
        Loader {
            id: page
            visible: !view.searching && view.sub !== "ml" && view._url !== ""
            anchors.top: bodyHead.bottom; anchors.bottom: parent.bottom
            anchors.left: parent.left; anchors.right: parent.right
            anchors.margins: 14 * u
            source: visible ? view._url : ""
            onLoaded: if (item && typeof item.sectionFilter !== "undefined") item.sectionFilter = -1
        }
    }
    MLText {
        visible: !view.searching && MLState.settingsGroup === "map"
        parent: body
        anchors.right: parent.right; anchors.rightMargin: 22 * u
        y: 22 * u
        width: Math.min(420 * u, parent.width * 0.45)
        horizontalAlignment: Text.AlignRight
        wrapMode: Text.WordWrap
        text: qsTr("오프라인 지도 저장·목록은 미션 탭 위쪽의 '현재 지도 저장' · '오프라인 지도'에 있습니다")
        color: MLTheme.dim; font.pixelSize: MLTheme.fsLabel
    }
}
