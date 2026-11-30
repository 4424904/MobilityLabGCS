import QtQuick
import QtQuick.Controls
import QtPositioning

import QGroundControl

// v1.3 mouse mission editing on the Plan view map. Everything goes through QGC's MissionController
// (insert / remove / item facts) — there is no second mission model. Editing never sends anything
// to a vehicle: the plan reaches a vehicle only with QGC's Upload (with its checks).
//
//   right click on the map       웨이포인트 추가 · 중간 삽입 · 연속 추가 모드 · 좌표 복사
//   right click on a waypoint    편집 · 고도 · 속도 · 삭제
//   continuous add mode          QGC's own "click adds a waypoint" mode; Esc ends it
//   keys (Plan view only)        Delete · Ctrl+Z · Ctrl+Y · Ctrl+S · Esc
//   bar                          vehicle being edited, mode, undo/redo, fit, save/load, defaults,
//                                all-altitude change, clear, distance and time
Item {
    id: root
    property var planView                 // PlanView root (owns _addWaypointOnClick)
    property var map                      // editorMap
    property var planMasterController     // QML PlanMasterController (save/load helpers)
    property var fitFunctions             // MapFitFunctions
    readonly property real u: MLTheme.u
    readonly property var mc: planMasterController ? planMasterController.missionController : null
    readonly property var items: mc ? mc.visualItems : null
    readonly property bool continuous: planView ? planView._addWaypointOnClick : false
    readonly property var editVehicle: planMasterController && !planMasterController.offline ? planMasterController.managerVehicle : null
    readonly property color editColor: editVehicle ? MLTheme.vehicleColor(editVehicle.id) : MLTheme.accent
    readonly property bool busy: planMasterController ? planMasterController.syncInProgress : false
    readonly property var cur: mc ? mc.currentPlanViewItem : null
    readonly property bool curIsWp: !!cur && cur.isSimpleItem && cur.specifiesCoordinate && cur.sequenceNumber > 0
    readonly property var appSettings: QGroundControl.settingsManager.appSettings

    signal saved()

    // ---- helpers ------------------------------------------------------------------------------
    function toast(t) { msg.text = t; msg.opacity = 1; msgTimer.restart() }
    function roundCoord(c) {
        c.latitude = Number(c.latitude.toFixed(7)); c.longitude = Number(c.longitude.toFixed(7)); return c
    }
    // waypoint (simple item with a position, not the home/settings item) at a screen point, or -1
    function itemAt(px, py) {
        if (!items) return -1
        var best = -1, bd = 22 * u
        for (var i = 1; i < items.count; i++) {
            var it = items.get(i)
            if (!it.specifiesCoordinate || !it.coordinate.isValid) continue
            var p = map.fromCoordinate(it.coordinate, false)
            var d = Math.hypot(p.x - px, p.y - py)
            if (d < bd) { bd = d; best = i }
        }
        return best
    }
    // visual index to insert at so the new point splits the nearest leg of the flight path
    function insertIndexAt(px, py) {
        var pts = []
        for (var i = 0; i < items.count; i++) {
            var it = items.get(i)
            if (it.specifiesCoordinate && !it.isStandaloneCoordinate && it.coordinate.isValid) pts.push({ i: i, p: map.fromCoordinate(it.coordinate, false) })
        }
        if (pts.length < 2) return items.count
        var best = items.count, bd = 1e12
        for (var k = 0; k + 1 < pts.length; k++) {
            var a = pts[k].p, b = pts[k + 1].p
            var vx = b.x - a.x, vy = b.y - a.y, l2 = vx * vx + vy * vy
            var t = l2 > 0 ? Math.max(0, Math.min(1, ((px - a.x) * vx + (py - a.y) * vy) / l2)) : 0
            var d = Math.hypot(a.x + t * vx - px, a.y + t * vy - py)
            if (d < bd) { bd = d; best = pts[k + 1].i }
        }
        return best
    }
    // a mission that ends in Land / RTL keeps that ending: a point added "at the end" goes before it
    function _isEnding(it) { return it && it.isSimpleItem && (it.command === 20 || it.command === 21 || it.command === 85) }
    function addAt(coord, index) {
        if (!mc || busy) return
        if (index >= items.count && items.count > 1 && _isEnding(items.get(items.count - 1))) index = items.count - 1
        mlPlanEdit.checkpoint()
        mc.insertSimpleMissionItem(roundCoord(coord), index, true)
        // QGC copies the previous item's altitude (0 m after a Land); a new point gets the editor's default altitude
        var it = items.get(index)
        if (it && it.isSimpleItem && it.specifiesAltitude && it.altitude && appSettings)
            it.altitude.rawValue = appSettings.defaultMissionItemAltitude.rawValue
        console.log("MLPLAN add " + index + " count " + items.count + " alt " + (it && it.altitude ? it.altitude.rawValue : "-"))
    }
    function removeIndex(i) {
        if (!mc || busy || i < 1 || i >= items.count) return
        mlPlanEdit.checkpoint()
        mc.removeVisualItem(i)
        console.log("MLPLAN remove " + i + " count " + items.count)
    }
    function setAltitude(i, v) {
        var it = items.get(i)
        if (!it || !it.isSimpleItem || !it.altitude) return false
        mlPlanEdit.checkpoint()
        it.altitude.rawValue = v
        return true
    }
    function setSpeed(i, v) {
        var it = items.get(i)
        if (!it || !it.speedSection) return false
        mlPlanEdit.checkpoint()
        it.speedSection.specifyFlightSpeed = true
        it.speedSection.flightSpeed.rawValue = v
        return true
    }
    function setAllAltitudes(v) {
        if (!items) return 0
        mlPlanEdit.checkpoint()
        var n = 0
        for (var i = 1; i < items.count; i++) {
            var it = items.get(i)
            if (it.isSimpleItem && it.specifiesAltitude && it.altitude) { it.altitude.rawValue = v; n++ }
        }
        console.log("MLPLAN allalt " + v + " items " + n)
        return n
    }
    // mission-wide cruise speed (QGC's mission settings item, used for the time estimate and sent with the plan)
    readonly property var settingsItem: items && items.count > 0 ? items.get(0) : null
    readonly property real defaultSpeed: settingsItem && settingsItem.speedSection && settingsItem.speedSection.specifyFlightSpeed ? settingsItem.speedSection.flightSpeed.rawValue : NaN
    function setDefaultSpeed(v) {
        if (!settingsItem || !settingsItem.speedSection) return
        mlPlanEdit.checkpoint()
        settingsItem.speedSection.specifyFlightSpeed = true
        settingsItem.speedSection.flightSpeed.rawValue = v
    }
    function save() {
        if (!planMasterController) return
        if (planMasterController.currentPlanFile !== "") {
            if (!planMasterController.checkReadyForSaveUpload(true)) return
            if (planMasterController.saveToCurrent()) { toast(qsTr("저장했습니다: %1").arg(planMasterController.currentPlanFileName)); root.saved() }
        } else {
            planMasterController.saveToSelectedFile()
        }
    }
    function endEditMode() {
        if (menu.visible) { menu.close(); return }
        if (valueBox.visible) { valueBox.close(); return }
        if (root.continuous) { planView._addWaypointOnClick = false; toast(qsTr("연속 추가 모드를 끝냈습니다")) }
    }

    // ---- screen-capture tour (ML_TOUR): editing steps and real mouse input through xdotool -------------
    function _gpos(x, y) { var g = root.mapToGlobal(x, y); return Math.round(g.x) + " " + Math.round(g.y) }
    function _wpXY(i) { var p = map.fromCoordinate(items.get(i).coordinate, false); return p }
    // last plain waypoint (not the final Land/RTL, which sits on the takeoff point)
    function _lastWp() { for (var i = items.count - 1; i >= 1; i--) { var it = items.get(i); if (it.specifiesCoordinate && it.isSimpleItem && !_isEnding(it)) return i } return -1 }
    Connections {
        target: MLState
        enabled: typeof mlTour !== "undefined" && mlTour
        function onTourSet(what, value) {
            if (what !== "planEdit" || !root.mc) return
            var a = value.split(":"), cx = root.width / 2, cy = root.height / 2
            switch (a[0]) {
            case "count": console.log("MLPLAN count " + root.items.count + " undo " + mlPlanEdit.canUndo + " redo " + mlPlanEdit.canRedo); break
            case "menuMap": menu.target = -1; menu.coord = root.map.toCoordinate(Qt.point(cx - 220 * u, cy + 60 * u), false); menu.px = cx - 220 * u; menu.py = cy + 60 * u; menu.openAt(menu.px, menu.py); break
            case "add": menu.close(); root.menuAction("add"); break
            case "rclickWp": { var i = root._lastWp(), p = root._wpXY(i); console.log("MLTOUR mouse click " + root._gpos(p.x, p.y) + " 3"); break }
            case "dragWp": {
                var j = root._lastWp(), q = root._wpXY(j), c = root.items.get(j).coordinate
                root.mc.setCurrentPlanViewSeqNum(root.items.get(j).sequenceNumber, true)
                console.log("MLPLAN wp " + j + " before " + c.latitude.toFixed(6) + " " + c.longitude.toFixed(6))
                console.log("MLTOUR mouse drag " + root._gpos(q.x, q.y) + " " + root._gpos(q.x + 120 * u, q.y - 80 * u))
                break
            }
            case "wpWhere": { var k = root._lastWp(), cc = root.items.get(k).coordinate; console.log("MLPLAN wp " + k + " after " + cc.latitude.toFixed(6) + " " + cc.longitude.toFixed(6)); break }
            case "continuous": root.planView._addWaypointOnClick = true; break
            case "state": console.log("MLPLAN state continuous " + root.continuous + " menu " + menu.visible); break
            case "lclickMap": console.log("MLTOUR mouse click " + root._gpos(cx + Number(a[1]) * u, cy + Number(a[2]) * u) + " 1"); break
            case "selectLast": root.mc.setCurrentPlanViewSeqNum(root.items.get(root._lastWp()).sequenceNumber, true); break
            case "alt": { var n = root._lastWp(); console.log("MLPLAN alt " + root.setAltitude(n, Number(a[1])) + " " + root.items.get(n).altitude.rawValue); break }
            case "allAlt": console.log("MLPLAN allalt n " + root.setAllAltitudes(Number(a[1]))); break
            case "defaults": defaults.visible = value === "defaults:1"; break
            case "save": console.log("MLPLAN save " + root.planMasterController.saveToFile(a.slice(1).join(":")) + " " + root.planMasterController.currentPlanFile); break
            case "clear": mlPlanEdit.checkpoint(); root.planMasterController.removeAll(); console.log("MLPLAN clear count " + root.items.count); break
            case "load": root.planMasterController.loadFromFile(a.slice(1).join(":")); console.log("MLPLAN loaded count " + root.items.count); break
            case "fit": root.fitFunctions.fitMapViewportToMissionItems(); break
            }
        }
    }

    onVisibleChanged: {
        MLState.planEditing = visible
        if (visible && mc) mlPlanEdit.attach(mc); else mlPlanEdit.detach()
    }
    Component.onCompleted: { MLState.planEditing = visible; if (visible && mc) mlPlanEdit.attach(mc) }
    Component.onDestruction: MLState.planEditing = false
    Connections { target: MLState; function onPlanEscape() { root.endEditMode() } }

    // ---- right click on the map -----------------------------------------------------------------
    TapHandler {
        acceptedButtons: Qt.RightButton
        enabled: root.visible && !root.busy
        onTapped: (ev) => {
            var x = ev.position.x, y = ev.position.y
            var i = root.itemAt(x, y)
            menu.target = i
            menu.coord = root.map.toCoordinate(Qt.point(x, y), false)
            menu.px = x; menu.py = y
            if (i >= 0) root.mc.setCurrentPlanViewSeqNum(root.items.get(i).sequenceNumber, false)
            menu.openAt(x, y)
            console.log("MLPLAN menu " + (i >= 0 ? "wp " + i : "map"))
        }
    }

    // ---- edit bar (top centre, under QGC's plan toolbar) -------------------------------------------
    Rectangle {
        id: bar
        anchors.top: parent.top
        anchors.topMargin: 8 * u
        anchors.horizontalCenter: parent.horizontalCenter
        width: Math.min(barRow.implicitWidth + 20 * u, parent.width - 140 * u)
        height: barCol.implicitHeight + 14 * u
        radius: MLTheme.panelRadius
        color: MLTheme.glassStrong
        border.color: root.continuous ? root.editColor : MLTheme.glassEdge
        border.width: root.continuous ? 2 : 1
        clip: true
        Column {
            id: barCol
            x: 10 * root.u; y: 7 * root.u
            width: bar.width - 20 * root.u
            spacing: 6 * root.u
            Flickable {
                width: parent.width; height: barRow.implicitHeight
                contentWidth: barRow.implicitWidth; clip: true
                boundsBehavior: Flickable.StopAtBounds
                Row {
                    id: barRow
                    spacing: 6 * root.u
                    // vehicle being edited (QGC plans one vehicle at a time: the active one)
                    Rectangle {
                        height: 30 * root.u; width: vehLbl.implicitWidth + 24 * root.u; radius: 15 * root.u
                        color: MLTheme.alpha(root.editColor, 0.18); border.color: root.editColor
                        anchors.verticalCenter: parent.verticalCenter
                        Row {
                            anchors.centerIn: parent; spacing: 6 * root.u
                            Rectangle { width: 9 * root.u; height: 9 * root.u; radius: 4.5 * root.u; color: root.editColor; anchors.verticalCenter: parent.verticalCenter }
                            MLText {
                                id: vehLbl
                                text: root.editVehicle ? qsTr("%1 미션 편집").arg(MLTheme.uavName(root.editVehicle.id)) : qsTr("미션 편집 (기체 없음 · 파일로 작성)")
                                font.pixelSize: MLTheme.fsSmall; font.weight: Font.DemiBold
                            }
                        }
                    }
                    // switch to another connected vehicle's mission
                    Repeater {
                        model: QGroundControl.multiVehicleManager.vehicles
                        MLIconButton {
                            visible: QGroundControl.multiVehicleManager.vehicles.count > 1 && (!root.editVehicle || object.id !== root.editVehicle.id)
                            label: MLTheme.uavName(object.id); glyph: "●"; tone: MLTheme.vehicleColor(object.id); size: 30 * root.u
                            tip: qsTr("이 기체의 미션 편집으로 바꾸기")
                            onClicked: QGroundControl.multiVehicleManager.activeVehicle = object
                        }
                    }
                    Rectangle { width: 1; height: 22 * root.u; color: MLTheme.line; anchors.verticalCenter: parent.verticalCenter }
                    MLIconButton {
                        label: root.continuous ? qsTr("연속 추가 중 (Esc 종료)") : qsTr("연속 추가")
                        glyph: "+"; checked: root.continuous; tone: root.editColor; size: 30 * root.u
                        tip: qsTr("지도를 누를 때마다 경유점이 차례로 추가됩니다")
                        onClicked: { root.planView._addWaypointOnClick = !root.planView._addWaypointOnClick; console.log("MLPLAN continuous " + root.planView._addWaypointOnClick) }
                    }
                    MLIconButton { glyph: "↺"; tip: qsTr("실행 취소 (Ctrl+Z)"); size: 30 * root.u; enabledState: mlPlanEdit.canUndo && !root.busy; onClicked: mlPlanEdit.undo() }
                    MLIconButton { glyph: "↻"; tip: qsTr("다시 실행 (Ctrl+Y)"); size: 30 * root.u; enabledState: mlPlanEdit.canRedo && !root.busy; onClicked: mlPlanEdit.redo() }
                    MLIconButton { glyph: "⤢"; tip: qsTr("전체 경로 화면 맞춤"); size: 30 * root.u; onClicked: root.fitFunctions.fitMapViewportToMissionItems() }
                    MLIconButton { label: qsTr("저장"); glyph: "↓"; tip: qsTr("미션 저장 (Ctrl+S)"); size: 30 * root.u; enabledState: !root.busy; onClicked: root.save() }
                    MLIconButton { label: qsTr("불러오기"); glyph: "↑"; size: 30 * root.u; enabledState: !root.busy; onClicked: root.planMasterController.loadFromSelectedFile() }
                    MLIconButton {
                        label: qsTr("기본값·일괄"); glyph: "≡"; size: 30 * root.u; checked: defaults.visible
                        onClicked: defaults.visible = !defaults.visible
                    }
                    MLIconButton {
                        label: qsTr("전체 초기화"); glyph: "✕"; tone: MLTheme.caution; size: 30 * root.u; enabledState: !root.busy && root.items && root.items.count > 1
                        onClicked: QGroundControl.showMessageDialog(root.planView, qsTr("전체 미션 초기화"),
                                       qsTr("편집 중인 미션의 모든 항목을 지웁니다. 기체에 올라간 미션은 업로드하기 전까지 그대로입니다. Ctrl+Z 로 되돌릴 수 있습니다."),
                                       Dialog.Ok | Dialog.Cancel, function() { mlPlanEdit.checkpoint(); root.planMasterController.removeAll(); console.log("MLPLAN clear") })
                    }
                }
            }
            // status line: mode · selected waypoint · totals · not sent
            MLText {
                width: parent.width
                wrapMode: Text.WordWrap; maximumLineCount: 2; elide: Text.ElideRight
                font.pixelSize: MLTheme.fsLabel; color: MLTheme.label
                text: {
                    var s = root.continuous ? qsTr("지도를 누르면 경유점 추가 · 우클릭 메뉴") : qsTr("우클릭: 경유점 추가·삽입·편집 · 경유점 끌기: 이동 · Delete: 삭제")
                    if (root.curIsWp) {
                        var c = root.cur
                        s = qsTr("선택 #%1 · 고도 %2 m · 이전 지점에서 %3 m").arg(c.sequenceNumber)
                              .arg(c.altitude ? Number(c.altitude.rawValue).toFixed(1) : "—")
                              .arg(isFinite(c.distance) ? Number(c.distance).toFixed(0) : "—")
                              + (root.continuous ? "   " + s : "")
                    }
                    if (root.mc) s += "   ·   " + qsTr("총 %1 · 예상 %2").arg(MLTheme.distance(root.mc.missionTotalDistance).v + " " + MLTheme.distance(root.mc.missionTotalDistance).u).arg(MLTheme.duration(root.mc.missionTime))
                    if (root.planMasterController && root.planMasterController.dirtyForUpload && root.editVehicle) s += "   ·   " + qsTr("기체에 아직 보내지 않음 (업로드 필요)")
                    return s
                }
            }
            // defaults and batch change
            Row {
                id: defaults
                visible: false
                spacing: 8 * root.u
                MLText { text: qsTr("기본 고도"); font.pixelSize: MLTheme.fsLabel; color: MLTheme.dim; anchors.verticalCenter: parent.verticalCenter }
                MLTextField {
                    id: defAlt; width: 70 * root.u
                    text: root.appSettings ? Number(root.appSettings.defaultMissionItemAltitude.rawValue).toFixed(0) : ""
                    validator: DoubleValidator { bottom: 1; top: 1000 }
                    onEditingFinished: if (acceptableInput) { root.appSettings.defaultMissionItemAltitude.rawValue = Number(text); root.toast(qsTr("새 경유점 기본 고도 %1 m").arg(text)) }
                }
                MLText { text: "m"; font.pixelSize: MLTheme.fsLabel; color: MLTheme.dim; anchors.verticalCenter: parent.verticalCenter }
                MLText { text: qsTr("비행 속도"); font.pixelSize: MLTheme.fsLabel; color: MLTheme.dim; anchors.verticalCenter: parent.verticalCenter }
                MLTextField {
                    id: defSpd; width: 70 * root.u
                    text: isFinite(root.defaultSpeed) ? Number(root.defaultSpeed).toFixed(1) : ""
                    placeholderText: qsTr("기체값")
                    validator: DoubleValidator { bottom: 0.5; top: 60 }
                    onEditingFinished: if (acceptableInput) { root.setDefaultSpeed(Number(text)); root.toast(qsTr("미션 비행 속도 %1 m/s").arg(text)) }
                }
                MLText { text: "m/s"; font.pixelSize: MLTheme.fsLabel; color: MLTheme.dim; anchors.verticalCenter: parent.verticalCenter }
                Rectangle { width: 1; height: 22 * root.u; color: MLTheme.line; anchors.verticalCenter: parent.verticalCenter }
                MLText { text: qsTr("전체 고도"); font.pixelSize: MLTheme.fsLabel; color: MLTheme.dim; anchors.verticalCenter: parent.verticalCenter }
                MLTextField { id: allAlt; width: 70 * root.u; validator: DoubleValidator { bottom: 1; top: 1000 } }
                MLIconButton {
                    label: qsTr("일괄 적용"); glyph: "↕"; size: 30 * root.u; enabledState: allAlt.acceptableInput
                    onClicked: { var n = root.setAllAltitudes(Number(allAlt.text)); root.toast(qsTr("경유점 %1개 고도를 %2 m 로 바꿨습니다").arg(n).arg(allAlt.text)) }
                }
            }
        }
    }

    // short confirmation text under the bar
    MLText {
        id: msg
        anchors.top: bar.bottom; anchors.topMargin: 6 * u
        anchors.horizontalCenter: bar.horizontalCenter
        opacity: 0
        font.pixelSize: MLTheme.fsSmall; color: MLTheme.text
        Rectangle { z: -1; anchors.fill: parent; anchors.margins: -6 * root.u; radius: 6 * root.u; color: MLTheme.glassStrong; border.color: MLTheme.glassEdge }
        Behavior on opacity { NumberAnimation { duration: MLTheme.anim } }
        Timer { id: msgTimer; interval: 2500; onTriggered: msg.opacity = 0 }
    }

    // ---- context menu --------------------------------------------------------------------------
    Popup {
        id: menu
        property int target: -1
        property var coord
        property real px: 0
        property real py: 0
        function openAt(x, y) {
            x = Math.min(x + 4 * root.u, root.width - width - 8 * root.u)
            y = Math.min(y + 4 * root.u, root.height - implicitHeight - 8 * root.u)
            menu.x = Math.max(8 * root.u, x); menu.y = Math.max(8 * root.u, y)
            open()
        }
        padding: 6 * root.u
        width: 250 * root.u
        modal: false
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        background: Rectangle { radius: MLTheme.panelRadius; color: MLTheme.glassStrong; border.color: MLTheme.glassEdgeHi }
        readonly property var wp: target >= 0 && root.items && target < root.items.count ? root.items.get(target) : null
        readonly property var entries: wp ? [
                { k: "head", t: qsTr("경유점 #%1").arg(wp.sequenceNumber) + (wp.altitude ? qsTr(" · 고도 %1 m").arg(Number(wp.altitude.rawValue).toFixed(1)) : "") },
                { k: "edit", g: "✎", t: qsTr("경유점 편집 (오른쪽 패널)") },
                { k: "alt",  g: "↕", t: qsTr("고도 변경…"), en: !!wp.altitude },
                { k: "spd",  g: "»", t: qsTr("속도 변경…"), en: !!wp.speedSection },
                { k: "del",  g: "✕", t: qsTr("경유점 삭제"), danger: true }
            ] : [
                { k: "head", t: menu.coord ? menu.coord.latitude.toFixed(6) + ", " + menu.coord.longitude.toFixed(6) : "" },
                { k: "add",  g: "+", t: qsTr("여기에 경유점 추가 (끝에)") },
                { k: "ins",  g: "↘", t: qsTr("가장 가까운 구간에 중간 경유점 삽입"), en: root.items && root.items.count > 2 },
                { k: "cont", g: "⋯", t: root.continuous ? qsTr("연속 추가 모드 끝내기") : qsTr("연속 추가 모드 시작") },
                { k: "copy", g: "#", t: qsTr("이 위치 좌표 복사") }
            ]
        contentItem: Column {
            spacing: 2 * root.u
            Repeater {
                model: menu.entries
                Rectangle {
                    readonly property bool head: modelData.k === "head"
                    readonly property bool on: modelData.en === undefined || modelData.en
                    width: menu.width - 2 * menu.padding
                    height: head ? 26 * root.u : 34 * root.u
                    radius: 6 * root.u
                    color: !head && ma.containsMouse && on ? MLTheme.alpha(modelData.danger ? MLTheme.warning : root.editColor, 0.16) : "transparent"
                    Row {
                        anchors.verticalCenter: parent.verticalCenter; x: 10 * root.u; spacing: 10 * root.u
                        Text {
                            visible: !head; width: 16 * root.u; horizontalAlignment: Text.AlignHCenter
                            text: modelData.g || ""; font.pixelSize: MLTheme.fsBody
                            color: !on ? MLTheme.faint : (modelData.danger ? MLTheme.warning : root.editColor)
                        }
                        MLText {
                            text: modelData.t
                            font.pixelSize: head ? MLTheme.fsLabel : MLTheme.fsSmall
                            font.family: head ? MLTheme.mono : MLTheme.sans
                            color: head ? MLTheme.dim : (!on ? MLTheme.faint : (modelData.danger ? MLTheme.warning : MLTheme.text))
                        }
                    }
                    Rectangle { visible: head; anchors.bottom: parent.bottom; width: parent.width; height: 1; color: MLTheme.line }
                    MouseArea {
                        id: ma
                        anchors.fill: parent; hoverEnabled: true; enabled: !head && on
                        cursorShape: Qt.PointingHandCursor
                        onClicked: { var k = modelData.k; menu.close(); root.menuAction(k) }
                    }
                }
            }
        }
    }
    function menuAction(k) {
        var i = menu.target
        console.log("MLPLAN action " + k)
        switch (k) {
        case "add":  addAt(menu.coord, items.count); toast(qsTr("경유점 #%1 추가").arg(cur ? cur.sequenceNumber : "")); break
        case "ins":  addAt(menu.coord, insertIndexAt(menu.px, menu.py)); toast(qsTr("중간 경유점 #%1 삽입 · 번호가 다시 매겨졌습니다").arg(cur ? cur.sequenceNumber : "")); break
        case "cont": planView._addWaypointOnClick = !planView._addWaypointOnClick; break
        case "copy": mlPlanEdit.copyText(menu.coord.latitude.toFixed(7) + ", " + menu.coord.longitude.toFixed(7)); toast(qsTr("좌표를 복사했습니다")); break
        case "edit": mc.setCurrentPlanViewSeqNum(items.get(i).sequenceNumber, true); MLState.rightOpen = true; break
        case "alt":  valueBox.ask("alt", i, qsTr("경유점 #%1 고도 (m)").arg(items.get(i).sequenceNumber), items.get(i).altitude.rawValue); break
        case "spd":  valueBox.ask("spd", i, qsTr("경유점 #%1 이후 비행 속도 (m/s)").arg(items.get(i).sequenceNumber),
                                  items.get(i).speedSection.specifyFlightSpeed ? items.get(i).speedSection.flightSpeed.rawValue : ""); break
        case "del":  var n = items.get(i).sequenceNumber; removeIndex(i); toast(qsTr("경유점 #%1 삭제 · 경로를 다시 이었습니다").arg(n)); break
        }
    }

    // ---- small value dialog (altitude / speed) ---------------------------------------------------------
    Popup {
        id: valueBox
        property string what
        property int target: -1
        property string title
        function ask(w, i, t, v) {
            what = w; target = i; title = t
            field.text = v === "" || v === undefined ? "" : Number(v).toFixed(1)
            x = Math.max(8 * root.u, Math.min(menu.x, root.width - width - 8 * root.u)); y = Math.max(8 * root.u, Math.min(menu.y, root.height - 150 * root.u))
            open(); field.forceActiveFocus(); field.selectAll()
        }
        function apply() {
            if (!field.acceptableInput) return
            var v = Number(field.text)
            var ok = what === "alt" ? root.setAltitude(target, v) : root.setSpeed(target, v)
            if (ok) root.toast(what === "alt" ? qsTr("고도 %1 m").arg(v) : qsTr("속도 %1 m/s").arg(v))
            console.log("MLPLAN set " + what + " " + target + " " + v + " " + ok)
            close()
        }
        width: 260 * root.u
        padding: 12 * root.u
        modal: false
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        background: Rectangle { radius: MLTheme.panelRadius; color: MLTheme.glassStrong; border.color: MLTheme.glassEdgeHi }
        contentItem: Column {
            spacing: 8 * root.u
            MLText { text: valueBox.title; font.pixelSize: MLTheme.fsSmall; font.weight: Font.DemiBold }
            MLTextField {
                id: field; width: parent.width
                validator: DoubleValidator { bottom: valueBox.what === "alt" ? -100 : 0.5; top: valueBox.what === "alt" ? 2000 : 60 }
                onAccepted: valueBox.apply()
            }
            Row {
                spacing: 8 * root.u
                MLIconButton { label: qsTr("적용"); glyph: "✓"; size: 30 * root.u; enabledState: field.acceptableInput; onClicked: valueBox.apply() }
                MLIconButton { label: qsTr("취소"); glyph: "✕"; size: 30 * root.u; onClicked: valueBox.close() }
            }
        }
    }

    // ---- keys (only while the Plan view is shown; a text field with focus keeps its own keys) ---------
    Shortcut {
        sequences: [StandardKey.Delete]
        context: Qt.ApplicationShortcut
        enabled: root.visible && root.curIsWp && !root.busy
        onActivated: { var n = root.cur.sequenceNumber; root.removeIndex(root.mc.currentPlanViewVIIndex); root.toast(qsTr("경유점 #%1 삭제").arg(n)) }
    }
    Shortcut { sequence: "Ctrl+Z"; context: Qt.ApplicationShortcut; enabled: root.visible && !root.busy; onActivated: if (mlPlanEdit.undo()) root.toast(qsTr("실행 취소")) }
    Shortcut { sequences: ["Ctrl+Y", "Ctrl+Shift+Z"]; context: Qt.ApplicationShortcut; enabled: root.visible && !root.busy; onActivated: if (mlPlanEdit.redo()) root.toast(qsTr("다시 실행")) }
    Shortcut { sequence: "Ctrl+S"; context: Qt.ApplicationShortcut; enabled: root.visible && !root.busy; onActivated: root.save() }
}
