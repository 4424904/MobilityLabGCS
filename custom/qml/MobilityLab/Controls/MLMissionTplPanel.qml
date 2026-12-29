import QtQuick
import QtQuick.Controls
import QtPositioning

import QGroundControl

// v1.3.21: a step bar (① 보내기 ② 시동 ③ 미션 시작 ④ 편대 출발 ⑤ 비행) marks the button to press next; basic / detailed
// settings; empty kind filters hidden; formation status as one tile per vehicle; notes folded under [자세히].
// v1.3.19 예시 미션 — pick a ready-made mission for 1–4 vehicles, adjust it, check the paths, send it to the
// vehicles (each read back), then start it with the same two-press commands as the fleet panel.
// Every vehicle flies on its own altitude layer and comes back to land where it took off (MLMissionTemplates).
Item {
    id: root
    anchors.fill: parent
    z: 8800
    visible: MLState.missionTplOpen
    readonly property real u: MLTheme.u
    readonly property bool have: typeof mlMissionTpl !== "undefined" && mlMissionTpl !== null
    readonly property var mvm: QGroundControl.multiVehicleManager
    readonly property bool acactRunning: typeof mlAcact !== "undefined" && mlAcact && mlAcact.running

    property int count: 1
    property string kindFilter: "all"     // all | basic | formation | show
    property var chosen: []          // sysids
    property string tplId: ""
    property real scale: 1.0
    property real baseAlt: 12
    property real altStep: 4
    property real speed: 3
    property real heading: 0
    property var pv: ({})
    // v1.3.23 보기 전용: fewer vehicles chosen than the template needs → preview on stand-in launch points, no sending
    readonly property bool viewOnly: chosen.length < count
    property bool showAdv: false
    property bool showNotes: false
    property int _rev: 0

    function connectedIds() {
        var r = []
        for (var i = 0; i < mvm.vehicles.count; i++) r.push(mvm.vehicles.get(i).id)
        return r.sort(function(a, b) { return a - b })
    }
    function resetChoice() {
        var ids = connectedIds()
        chosen = ids.slice(0, count)
        if (kindFilter !== "all" && kindCount(kindFilter) === 0) { kindFilter = "all"; return }
        var l = filtered()
        if (!l.some(function(t) { return t.id === tplId })) tplId = l.length ? l[0].id : ""
        refresh()
    }
    function filtered() {
        var l = have ? mlMissionTpl.templates(count) : []
        return kindFilter === "all" ? l : l.filter(function(t) { return t.kind === kindFilter })
    }
    function kindCount(k) { return have ? mlMissionTpl.templates(count).filter(function(t) { return k === "all" || t.kind === k }).length : 0 }
    function kindLabel(k) { return k === "formation" ? qsTr("편대") : k === "show" ? qsTr("화려한") : qsTr("기본") }
    onKindFilterChanged: resetChoice()
    function params() { return { scale: scale, baseAlt: baseAlt, altStep: altStep, speed: speed, heading: heading } }
    function previewParams() {
        var p = params()
        if (!viewOnly) return p
        p.virtual = true
        // stand-in launch points around the first chosen / connected vehicle, else where the map was last
        var o = null, ids = chosen.length ? chosen : connectedIds()
        for (var i = 0; i < ids.length && !o; i++) {
            var v = mvm.getVehicleById(ids[i])
            if (v) { var c = v.homePosition && v.homePosition.isValid ? v.homePosition : v.coordinate; if (c && c.isValid) o = c }
        }
        if (!o) o = QGroundControl.flightMapPosition
        if (o && o.isValid) { p.originLat = o.latitude; p.originLon = o.longitude }
        return p
    }
    function refresh() {
        pv = have && tplId !== "" ? mlMissionTpl.preview(tplId, previewParams(), chosen) : ({})
        _rev++
        MLState.tplPreview = MLState.missionTplOpen ? pv : ({})     // v1.3.40 drawn on the map (MLTplMapPreview)
        Qt.callLater(fitMap)
    }
    function toggle(id) {
        var c = chosen.slice()
        var k = c.indexOf(id)
        if (k >= 0) c.splice(k, 1); else c.push(id)
        chosen = c.sort(function(a, b) { return a - b })
        refresh()
    }
    function forChosen(fn) {
        for (var i = 0; i < chosen.length; i++) {
            var v = mvm.getVehicleById(chosen[i])
            if (v && !v.vehicleLinkManager.communicationLost) fn(v)
        }
    }
    function anyChosen(test) {
        for (var i = 0; i < chosen.length; i++) { var v = mvm.getVehicleById(chosen[i]); if (v && test(v)) return true }
        return false
    }
    function allSent() {
        if (!have || chosen.length === 0) return false
        for (var i = 0; i < chosen.length; i++) if (!mlMissionTpl.holdsSent(chosen[i])) return false
        return true
    }
    property var form: ({})
    // where the operator is: 1 send · 2 arm · 3 start · 4 formation release (timed only) · 5 flying
    readonly property bool timed: !!(pv && pv.timed)
    readonly property int step: {
        _rev; form
        if (!allSent()) return 1
        var flying = anyChosen(function(v) { return v.flying })
        if (!flying) return anyChosen(function(v) { return !v.armed }) ? 2 : 3
        if (form.active && (form.vehicles || []).some(function(x) { return x.state !== "gone" })) return 4
        return 5
    }
    readonly property var steps: timed ? [qsTr("기체에 보내기"), qsTr("시동"), qsTr("미션 시작"), qsTr("편대 출발"), qsTr("비행 중")]
                                       : [qsTr("기체에 보내기"), qsTr("시동"), qsTr("미션 시작"), qsTr("비행 중")]
    function stepIndex(n) { return !timed && n === 5 ? 4 : n }        // step → position in the bar
    readonly property string nextHint: {
        if (viewOnly) return qsTr("보기 전용 — 이 미션은 기체 %1대가 필요합니다 (지금 %2대). 경로와 설정은 미리 볼 수 있지만 보낼 수는 없습니다").arg(count).arg(chosen.length)
        if (step === 1) return pv && pv.ok ? qsTr("경로를 확인하고 [기체에 보내기]를 두 번 누르세요") : qsTr("위의 ✗ 항목을 먼저 해결하세요")
        if (step === 2) return qsTr("기체 주변이 비었는지 확인하고 [시동]을 두 번 누르세요")
        if (step === 3) return qsTr("[미션 시작]을 두 번 누르세요 — 모든 기체가 함께 이륙합니다")
        if (step === 4) return form.ready ? qsTr("모두 모였습니다 — [편대 출발]을 두 번 누르세요")
                                          : qsTr("각 기체가 편대 시작 위치로 가는 중입니다 — 모두 도착하면 [편대 출발]이 켜집니다")
        return qsTr("비행 중 — 문제가 있으면 [일시정지]")
    }
    function stateText(st) {
        return ({ ground: qsTr("지상"), moving: qsTr("시작 위치로 가는 중"), waiting: qsTr("시작 위치에서 대기"), gone: qsTr("출발함"), missing: qsTr("미션 없음") })[st] || st
    }
    function minutes(sec) { return sec >= 60 ? qsTr("약 %1분 %2초").arg(Math.floor(sec / 60)).arg(sec % 60) : qsTr("약 %1초").arg(sec) }

    onVisibleChanged: { if (visible) { count = Math.max(1, Math.min(4, connectedIds().length || 1)); resetChoice() } else { MLState.tplPreview = ({}); if (_pausedFollow) { _pausedFollow = false; MLState.mapFollowPaused = false } } }

    // v1.3.40 the map shows the whole preview in the open part left of this panel (moves only when something is
    // outside it, so the operator's own pan/zoom is kept while the preview fits)
    property var map: null
    function _pvCoords() {
        var out = []
        if (!pv || !pv.center || !pv.vehicles) return out
        var c0 = QtPositioning.coordinate(pv.center.lat, pv.center.lon)
        if (!c0.isValid) return out
        function at(p) { var d = Math.sqrt(p.x * p.x + p.y * p.y); return d < 0.01 ? c0 : c0.atDistanceAndAzimuth(d, Math.atan2(p.x, p.y) * 180 / Math.PI) }
        for (var i = 0; i < pv.vehicles.length; i++) {
            var v = pv.vehicles[i]
            for (var j = 0; j < v.path.length; j++) out.push(at(v.path[j]))
            if (v.home) out.push(at(v.home))
        }
        return out
    }
    function fitMap() {
        if (!map || !visible) return
        var cs = _pvCoords()
        if (cs.length === 0) return
        var m = 30 * u
        var tl = root.mapToItem(map, 0, 0)
        var left = Math.max(0, tl.x) + m, right = Math.min(map.width, root.mapToItem(map, card.x, 0).x) - m
        var top = Math.max(0, tl.y) + m, bottom = Math.min(map.height, tl.y + root.height) - m
        var inside = true
        for (var i = 0; i < cs.length && inside; i++) {
            var p = map.fromCoordinate(cs[i], false)
            if (!(p.x >= left && p.x <= right && p.y >= top && p.y <= bottom)) inside = false
        }
        console.log("MLTPLFIT area " + Math.round(left) + "," + Math.round(top) + "-" + Math.round(right) + "," + Math.round(bottom) + " points " + cs.length + " inside " + inside)
        if (inside || right - left < 120 * u || bottom - top < 120 * u) return
        var minLa = 90, maxLa = -90, minLo = 180, maxLo = -180
        for (i = 0; i < cs.length; i++) { minLa = Math.min(minLa, cs[i].latitude); maxLa = Math.max(maxLa, cs[i].latitude); minLo = Math.min(minLo, cs[i].longitude); maxLo = Math.max(maxLo, cs[i].longitude) }
        var mid = QtPositioning.coordinate((minLa + maxLa) / 2, (minLo + maxLo) / 2)
        var ew = QtPositioning.coordinate(mid.latitude, minLo).distanceTo(QtPositioning.coordinate(mid.latitude, maxLo))
        var ns = QtPositioning.coordinate(minLa, mid.longitude).distanceTo(QtPositioning.coordinate(maxLa, mid.longitude))
        // looking at the preview: vehicle follow waits (it pulled the map straight back); resumes when this closes
        if (MLState.mapFollow && !MLState.mapFollowPaused) { MLState.mapFollowPaused = true; _pausedFollow = true }
        var mpp = Math.max(Math.max(ew, 20) * 1.2 / (right - left), Math.max(ns, 20) * 1.2 / (bottom - top))
        var z = Math.log(156543.03392 * Math.cos(mid.latitude * Math.PI / 180) / mpp) / Math.LN2
        map.zoomLevel = Math.max(3, Math.min(20, z))
        map.center = mid
        // put the preview's middle in the middle of the open part
        var want = Qt.point((left + right) / 2, (top + bottom) / 2)
        var c = map.toCoordinate(Qt.point(map.width - want.x, map.height - want.y), false)
        if (c.isValid) map.center = c
        console.log("MLTPLFIT zoom " + map.zoomLevel.toFixed(2) + " centre " + map.center.latitude.toFixed(6) + "," + map.center.longitude.toFixed(6))
    }
    property bool _pausedFollow: false
    onCountChanged: resetChoice()
    Connections {
        target: root.have ? mlMissionTpl : null
        function onChanged() { root._rev++ }
        function onAllSent(ok) {
            if (typeof mlVoice !== "undefined") mlVoice.event(ok ? "tpl_ready" : "tpl_fail", 0)
            root.refresh()
        }
    }
    Timer { interval: 2000; running: root.visible; repeat: true; onTriggered: root.refresh() }
    Timer { interval: 500; running: root.visible && root.have; repeat: true; onTriggered: root.form = mlMissionTpl.formationState() }

    // v1.3.40 a side panel on the right of the map (it covered the whole screen at 1280×720); the routes are
    // drawn on the map itself (MLTplMapPreview) and the map moves to show them in the open part on the left
    Rectangle {
        id: card
        anchors.right: parent.right; anchors.rightMargin: 66 * root.u     // the map tools (zoom, 3D …) stay usable
        anchors.top: parent.top; anchors.topMargin: 10 * root.u
        anchors.bottom: parent.bottom; anchors.bottomMargin: 10 * root.u
        width: Math.min(560 * root.u, parent.width * 0.5)
        radius: MLTheme.panelRadius
        color: MLTheme.panelSolid      // opaque: the map buttons behind showed through
        border.color: MLTheme.lineStrong
        MouseArea { anchors.fill: parent; onWheel: (wheel) => wheel.accepted = true }     // v1.3.38 the mouse wheel stays here (it moved the map behind)
        MLPanelChrome { radius: card.radius }

        // ---- header
        Flow {
            id: head
            x: 18 * root.u; y: 14 * root.u
            width: card.width - x - 80 * root.u
            spacing: 8 * root.u
            MLText { text: qsTr("예시 미션"); font.pixelSize: MLTheme.fsTitle; font.weight: Font.DemiBold }
            MLText { height: 26 * root.u; verticalAlignment: Text.AlignVCenter; text: qsTr("기체 수"); color: MLTheme.dim; font.pixelSize: MLTheme.fsSmall }
            Repeater {
                model: [1, 2, 3, 4]
                MLIconButton { size: 26 * root.u; label: qsTr("%1대").arg(modelData); checked: root.count === modelData; onClicked: root.count = modelData }
            }
            MLText { height: 26 * root.u; verticalAlignment: Text.AlignVCenter; text: qsTr("· 기체"); color: MLTheme.dim; font.pixelSize: MLTheme.fsSmall }
            Repeater {
                model: { root._rev; return root.connectedIds() }
                MLIconButton { size: 26 * root.u; label: MLTheme.uavName(modelData); checked: root.chosen.indexOf(modelData) >= 0; onClicked: root.toggle(modelData) }
            }
        }
        MLIconButton { anchors.right: parent.right; anchors.rightMargin: 14 * root.u; y: 14 * root.u; size: 28 * root.u; label: qsTr("닫기"); onClicked: MLState.missionTplOpen = false }

        // ---- kind filter
        Row {
            id: kinds
            x: 18 * root.u; y: head.y + head.height + 10 * root.u
            spacing: 4 * root.u
            Repeater {
                model: [{ k: "all", t: qsTr("전체") }, { k: "basic", t: qsTr("기본") }, { k: "formation", t: qsTr("편대") }, { k: "show", t: qsTr("화려한") }]
                MLIconButton {
                    readonly property int n: { root._rev; return root.kindCount(modelData.k) }
                    visible: modelData.k === "all" || n > 0      // no empty filters (e.g. 화려한 is for 1 vehicle)
                    size: 24 * root.u; checked: root.kindFilter === modelData.k; onClicked: root.kindFilter = modelData.k
                    label: modelData.t + " " + n
                }
            }
        }
        // ---- template list
        ListView {
            id: list
            x: 18 * root.u; y: kinds.y + kinds.height + 8 * root.u
            width: card.width - 2 * x
            height: Math.min(contentHeight, Math.max(120 * root.u, (card.height - y) * 0.36))
            clip: true; spacing: 6 * root.u
            model: { root._rev; return root.filtered() }
            ScrollBar.vertical: ScrollBar { }
            delegate: Rectangle {
                width: list.width - 8 * root.u
                height: tcol.implicitHeight + 14 * root.u
                radius: 6 * root.u
                color: root.tplId === modelData.id ? MLTheme.alpha(MLTheme.accent, 0.18) : MLTheme.tile
                border.color: root.tplId === modelData.id ? MLTheme.accent : MLTheme.line
                Column {
                    id: tcol
                    x: 10 * root.u; y: 7 * root.u; width: parent.width - 20 * root.u; spacing: 2 * root.u
                    Row {
                        spacing: 6 * root.u
                        MLText { text: modelData.title; font.weight: Font.DemiBold }
                        MLChip { visible: modelData.kind !== "basic"; anchors.verticalCenter: parent.verticalCenter; text: root.kindLabel(modelData.kind); tone: modelData.kind === "formation" ? MLTheme.accent : MLTheme.caution }
                    }
                    MLText { width: parent.width; wrapMode: Text.WordWrap; text: modelData.desc; font.pixelSize: MLTheme.fsSmall; color: MLTheme.label }
                }
                MouseArea { anchors.fill: parent; onClicked: { root.tplId = modelData.id; root.refresh() } }
            }
            MLText { visible: list.count === 0; width: list.width; wrapMode: Text.WordWrap; text: root.count === 1 && root.kindFilter === "formation" ? qsTr("편대 비행은 2대부터입니다") : qsTr("목록 없음"); color: MLTheme.dim }
        }

        // ---- settings, vehicles, checks (scroll) · steps and buttons stay at the bottom
        Flickable {
            id: bodyFl
            x: 18 * root.u; y: list.y + list.height + 10 * root.u
            width: card.width - 2 * x
            height: Math.max(0, bottomCol.y - y - 8 * root.u)
            contentHeight: rightCol.implicitHeight
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar { }
        Column {
            id: rightCol
            width: bodyFl.width - 10 * root.u
            spacing: 8 * root.u

            // parameters
            component Choice: Row {
                property string title
                property var options: []
                property real value
                signal picked(real v)
                spacing: 4 * root.u
                MLText { width: 70 * root.u; anchors.verticalCenter: parent.verticalCenter; text: parent.title; font.pixelSize: MLTheme.fsSmall; color: MLTheme.dim }
                Repeater {
                    model: parent.options
                    MLIconButton { size: 24 * root.u; label: modelData.t; checked: Math.abs(modelData.v - parent.value) < 0.001; onClicked: parent.picked(modelData.v) }
                }
            }
            Flow {
                width: rightCol.width; spacing: 6 * root.u
                Choice { title: qsTr("크기"); value: root.scale; options: [{ v: 0.5, t: "×0.5" }, { v: 0.75, t: "×0.75" }, { v: 1, t: "×1" }, { v: 1.5, t: "×1.5" }, { v: 2, t: "×2" }]; onPicked: (v) => { root.scale = v; root.refresh() } }
                Choice { title: qsTr("기준 고도"); value: root.baseAlt; options: [{ v: 5, t: "5 m" }, { v: 8, t: "8 m" }, { v: 10, t: "10 m" }, { v: 12, t: "12 m" }, { v: 15, t: "15 m" }, { v: 20, t: "20 m" }]; onPicked: (v) => { root.baseAlt = v; root.refresh() } }
                MLIconButton {
                    size: 24 * root.u; checked: root.showAdv; onClicked: root.showAdv = !root.showAdv
                    label: root.showAdv ? qsTr("상세 설정 ▾") : qsTr("상세 설정 ▸")
                }
                MLText {
                    visible: !root.showAdv
                    height: 24 * root.u; verticalAlignment: Text.AlignVCenter
                    color: MLTheme.dim; font.pixelSize: MLTheme.fsSmall
                    text: (root.count > 1 ? qsTr("고도 간격 %1 m · ").arg(root.altStep) : "") + qsTr("속도 %1 m/s · 방향 %2").arg(root.speed)
                          .arg(({ 0: qsTr("북"), 45: qsTr("북동"), 90: qsTr("동"), 135: qsTr("남동"), 180: qsTr("남"), 225: qsTr("남서"), 270: qsTr("서"), 315: qsTr("북서") })[root.heading])
                }
                Choice { visible: root.showAdv && root.count > 1; title: qsTr("고도 간격"); value: root.altStep; options: [{ v: 3, t: "3 m" }, { v: 4, t: "4 m" }, { v: 5, t: "5 m" }, { v: 6, t: "6 m" }]; onPicked: (v) => { root.altStep = v; root.refresh() } }
                Choice { visible: root.showAdv; title: qsTr("속도"); value: root.speed; options: [{ v: 2, t: "2 m/s" }, { v: 3, t: "3 m/s" }, { v: 5, t: "5 m/s" }, { v: 8, t: "8 m/s" }]; onPicked: (v) => { root.speed = v; root.refresh() } }
                Choice { visible: root.showAdv; title: qsTr("방향"); value: root.heading; options: [{ v: 0, t: qsTr("북") }, { v: 45, t: qsTr("북동") }, { v: 90, t: qsTr("동") }, { v: 135, t: qsTr("남동") }, { v: 180, t: qsTr("남") }, { v: 225, t: qsTr("남서") }, { v: 270, t: qsTr("서") }, { v: 315, t: qsTr("북서") }]; onPicked: (v) => { root.heading = v; root.refresh() } }
            }

            // per vehicle
            Column {
                id: legend
                width: rightCol.width; spacing: 2 * root.u
                Repeater {
                    model: root.pv && root.pv.vehicles ? root.pv.vehicles : []
                    Row {
                        spacing: 8 * root.u
                        Rectangle { width: 12 * root.u; height: 12 * root.u; radius: 2 * root.u; color: MLTheme.vehicleColor(modelData.sysid); anchors.verticalCenter: parent.verticalCenter }
                        MLText {
                            font.pixelSize: MLTheme.fsSmall
                            text: { root._rev; var s = root.have ? mlMissionTpl.sent.filter(function(x) { return x.sysid === modelData.sysid }) : []
                                    return qsTr("%1 · 고도 %2 m · 거리 %3 m · %4 · 경로점 %5개").arg(root.pv.virtual ? qsTr("가상 %1번").arg(modelData.sysid) : MLTheme.uavName(modelData.sysid)).arg(modelData.alt).arg(modelData.lengthM).arg(root.minutes(modelData.seconds)).arg(modelData.items)
                                           + (s.length ? "  ·  " + (s[s.length - 1].ok ? "✓ " : "✗ ") + s[s.length - 1].message : "") }
                            color: { root._rev; var s = root.have ? mlMissionTpl.sent.filter(function(x) { return x.sysid === modelData.sysid }) : []
                                     return s.length ? (s[s.length - 1].ok ? MLTheme.ok : MLTheme.warning) : MLTheme.text }
                        }
                    }
                }
            }
            // checks
            Column {
                id: checks
                width: rightCol.width; spacing: 2 * root.u
                Repeater {
                    model: root.pv && root.pv.errors ? root.pv.errors : []
                    MLText { width: checks.width; wrapMode: Text.WordWrap; text: "✗ " + modelData; color: MLTheme.warning; font.pixelSize: MLTheme.fsSmall }
                }
                Repeater {
                    model: root.pv && root.pv.warnings ? root.pv.warnings : []
                    MLText { width: checks.width; wrapMode: Text.WordWrap; text: "! " + modelData; color: MLTheme.caution; font.pixelSize: MLTheme.fsSmall }
                }
                MLIconButton {
                    visible: true
                    size: 22 * root.u; checked: root.showNotes; onClicked: root.showNotes = !root.showNotes
                    label: (root.showNotes ? qsTr("자세히 ▾") : qsTr("자세히 ▸")) + (root.pv && root.pv.notes && root.pv.notes.length ? qsTr(" · 참고 %1개").arg(root.pv.notes.length) : "")
                }
                Repeater {
                    model: root.showNotes && root.pv && root.pv.notes ? root.pv.notes : []
                    MLText { width: checks.width; wrapMode: Text.WordWrap; text: "· " + modelData; color: MLTheme.label; font.pixelSize: MLTheme.fsSmall }
                }
                MLText {
                    visible: root.acactRunning
                    width: checks.width; wrapMode: Text.WordWrap; color: MLTheme.caution; font.pixelSize: MLTheme.fsSmall
                    text: qsTr("ACACT 실행 중에는 예시 미션을 보낼 수 없습니다 (ACACT가 미션을 관리)")
                }
                MLText {
                    visible: root.showNotes
                    width: checks.width; wrapMode: Text.WordWrap; color: MLTheme.dim; font.pixelSize: MLTheme.fsSmall
                    text: qsTr("기체마다 고도 층을 따로 씁니다(낮은 ID가 아래). 각자 이륙 지점 위에서 이륙 → 경로 → 이륙 지점 위로 돌아와 그 자리에 착륙합니다. 지오펜스·파라미터는 바꾸지 않습니다. 실제 비행 전 지도에서 경로와 주변 장애물을 확인하세요.")
                }
            }
        }
        }
        Column {
            id: bottomCol
            x: 18 * root.u
            width: card.width - 2 * x
            anchors.bottom: parent.bottom; anchors.bottomMargin: 14 * root.u
            spacing: 8 * root.u
            component NextMark: Rectangle {
                anchors.fill: parent; anchors.margins: -4 * root.u
                color: "transparent"; radius: 8 * root.u; border.width: 2; border.color: MLTheme.accent
                opacity: MLTheme.tick % 3 === 0 ? 0.4 : 1      // v1.3.32 stepped (was a never-stopping animation)
            }
            // step bar
            Column {
                id: stepCol
                width: bottomCol.width; spacing: 4 * root.u
                Flow {
                    width: bottomCol.width
                    spacing: 4 * root.u
                    Repeater {
                        model: root.steps
                        Rectangle {
                            readonly property int pos: index + 1
                            readonly property int cur: root.stepIndex(root.step)
                            height: 24 * root.u; width: stxt.implicitWidth + 18 * root.u; radius: 12 * root.u
                            color: pos === cur ? MLTheme.accent : (pos < cur ? MLTheme.alpha(MLTheme.ok, 0.18) : MLTheme.tile)
                            border.color: pos === cur ? MLTheme.accent : (pos < cur ? MLTheme.ok : MLTheme.line)
                            MLText {
                                id: stxt; anchors.centerIn: parent; font.pixelSize: MLTheme.fsSmall
                                font.weight: parent.pos === parent.cur ? Font.DemiBold : Font.Normal
                                color: parent.pos === parent.cur ? "white" : (parent.pos < parent.cur ? MLTheme.ok : MLTheme.dim)
                                text: (parent.pos < parent.cur ? "✓ " : parent.pos + " ") + modelData
                            }
                        }
                    }
                }
                MLText { width: bottomCol.width; wrapMode: Text.WordWrap; text: root.nextHint; font.weight: Font.DemiBold; color: MLTheme.text }
                MLText {
                    width: bottomCol.width; wrapMode: Text.WordWrap; color: MLTheme.dim; font.pixelSize: MLTheme.fsSmall
                    text: qsTr("예시 미션은 이 창의 버튼으로 진행하세요 — 화면 아래 명령 바는 선택한 한 대에만 명령합니다.")
                }
            }
            // formation: one tile per vehicle
            Flow {
                id: formRow
                width: bottomCol.width
                visible: !!root.form.active
                spacing: 6 * root.u
                Repeater {
                    model: root.form.vehicles || []
                    Rectangle {
                        readonly property bool ok: modelData.state === "waiting" || modelData.state === "gone"
                        width: 128 * root.u; height: 46 * root.u; radius: 6 * root.u
                        color: ok ? MLTheme.alpha(MLTheme.ok, 0.16) : MLTheme.tile
                        border.color: ok ? MLTheme.ok : MLTheme.line
                        Rectangle { x: 0; width: 4 * root.u; height: parent.height; radius: 2 * root.u; color: MLTheme.vehicleColor(modelData.sysid) }
                        Column {
                            x: 12 * root.u; anchors.verticalCenter: parent.verticalCenter; spacing: 1 * root.u
                            MLText { text: MLTheme.uavName(modelData.sysid); font.weight: Font.DemiBold; font.pixelSize: MLTheme.fsSmall }
                            MLText {
                                font.pixelSize: MLTheme.fsSmall
                                color: modelData.state === "waiting" ? MLTheme.ok : MLTheme.label
                                text: modelData.state === "waiting" ? qsTr("✓ 도착 · 대기")
                                    : modelData.state === "moving" && modelData.dist >= 0 ? qsTr("이동 중 · %1 m 남음").arg(Math.round(modelData.dist))
                                    : root.stateText(modelData.state)
                            }
                        }
                    }
                }
            }
            // actions
            Flow {
                id: actions
                width: bottomCol.width; spacing: 8 * root.u
                MLCommandButton {
                    compact: true
                    text: root.have && mlMissionTpl.busy !== "" ? mlMissionTpl.busy : qsTr("기체에 보내기")
                    NextMark { visible: root.step === 1 && !root.viewOnly }
                    tone: "normal"
                    available: root.have && mlMissionTpl.busy === "" && !!root.pv.ok && !root.acactRunning && !root.viewOnly
                    disabledReason: root.viewOnly ? qsTr("보기 전용 — 기체 %1대 필요").arg(root.count) : root.acactRunning ? qsTr("ACACT 실행 중") : (root.pv.ok ? qsTr("보내는 중") : qsTr("위의 ✗ 항목을 먼저 해결하세요"))
                    onClicked: mlMissionTpl.send(root.tplId, root.params(), root.chosen)
                }
                MLCommandButton {
                    compact: true
                    text: qsTr("시동")
                    NextMark { visible: root.step === 2 }
                    tone: "normal"
                    available: { root._rev; return root.allSent() && root.anyChosen(function(v) { return !v.armed && !v.flying }) }
                    disabledReason: qsTr("미션을 보낸 뒤, 지상에서 시동이 꺼진 기체가 있을 때")
                    onClicked: root.forChosen(function(v) { if (!v.armed && !v.flying) v.armed = true })
                }
                MLCommandButton {
                    compact: true
                    text: qsTr("미션 시작")
                    NextMark { visible: root.step === 3 }
                    tone: "go"
                    available: { root._rev; return root.allSent() }
                    disabledReason: qsTr("고른 기체 모두에 이 예시 미션을 보낸 뒤 시작할 수 있습니다")
                    onClicked: root.forChosen(function(v) { v.startMission() })
                }
                MLCommandButton {
                    compact: true
                    visible: !!root.form.active
                    text: qsTr("편대 출발")
                    NextMark { visible: root.step === 4 }
                    tone: "go"
                    available: !!root.form.ready
                    disabledReason: qsTr("모든 기체가 편대 시작 위치에서 대기 중일 때 누를 수 있습니다")
                    onClicked: mlMissionTpl.formationGo()
                }
                MLCommandButton {
                    compact: true
                    text: qsTr("일시정지")
                    tone: "caution"
                    available: root.anyChosen(function(v) { return v.flying })
                    disabledReason: qsTr("비행 중인 기체가 없습니다")
                    onClicked: root.forChosen(function(v) { if (v.flying) v.pauseVehicle() })
                }
                MLText {
                    text: root.pv && root.pv.seconds ? qsTr("전체 %1 · 중심에서 최대 %2 m").arg(root.minutes(root.pv.seconds)).arg(root.pv.extent) : ""
                    color: MLTheme.dim; font.pixelSize: MLTheme.fsSmall
                }
            }
        }
    }
}
