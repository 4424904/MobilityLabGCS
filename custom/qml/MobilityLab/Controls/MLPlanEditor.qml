import QtQuick
import QtQuick.Controls
import QtPositioning
import QtLocation

import QGroundControl
import QGroundControl.FactControls

// v1.3 mouse mission editing on the Plan view map; v1.3.1 simple mission building:
//   이륙지점 (the vehicle's Home once GPS is fixed, set once, never moved by the vehicle afterwards)
//   [웨이포인트 추가] → click the map point by point → 이륙고도 / 비행고도 / 비행속도 / 복귀 → [미션 전송]
//   a new mission gets Takeoff (at the takeoff point) + the waypoints + RTL (or Land at the takeoff point);
//   FC parameters (Home, RTL altitude) are only shown — changed only after the operator confirms. Everything goes through QGC's MissionController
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
    // v1.3.45 small map area (laptop): one tool row; rarely used buttons in the "⋯" menu
    readonly property bool compactBar: height < 900 * u || width < 1150 * u
    readonly property var mc: planMasterController ? planMasterController.missionController : null
    readonly property var items: mc ? mc.visualItems : null
    readonly property bool continuous: planView ? planView._addWaypointOnClick : false
    readonly property var editVehicle: planMasterController && !planMasterController.offline ? planMasterController.managerVehicle : null
    readonly property color editColor: editVehicle ? MLTheme.vehicleColor(editVehicle.id) : MLTheme.accent
    readonly property bool busy: planMasterController ? planMasterController.syncInProgress : false
    readonly property var cur: mc ? mc.currentPlanViewItem : null
    readonly property bool curIsWp: !!cur && cur.isSimpleItem && cur.specifiesCoordinate && cur.sequenceNumber > 0
    readonly property var appSettings: QGroundControl.settingsManager.appSettings
    property var mapFollow: null      // MLMapFollow of the Plan view map (v1.3.2)
    // ---- v1.3.1 takeoff point · FC Home · return ---------------------------------------------------
    readonly property var  vehHome: editVehicle ? editVehicle.homePosition : QtPositioning.coordinate()
    readonly property int  gpsLock: editVehicle && editVehicle.gps && editVehicle.gps.lock ? editVehicle.gps.lock.rawValue : 0
    readonly property bool gpsReady: !!editVehicle && gpsLock >= 3 && vehHome.isValid
    readonly property var  plannedHome: mc ? mc.plannedHomePosition : QtPositioning.coordinate()
    readonly property real homeOffset: gpsReady && plannedHome.isValid ? vehHome.distanceTo(plannedHome) : -1
    property bool _homeFromVehicle: false          // the takeoff point was taken from this vehicle's Home (once)
    readonly property int takeoffIdx: { if (!items) return -1; var n = items.count; for (var i = 1; i < n; i++) if (items.get(i).isTakeoffItem) return i; return -1 }
    readonly property int endingIdx: items && items.count > 1 && _isEnding(items.get(items.count - 1)) ? items.count - 1 : -1
    readonly property string endingKind: endingIdx < 0 ? "none" : (items.get(endingIdx).command === 20 ? "rtl" : "land")
    readonly property var takeoffItem: takeoffIdx >= 0 ? items.get(takeoffIdx) : null
    readonly property int wpCount: { if (!items) return 0; var c = 0, n = items.count; for (var i = 1; i < n; i++) { var it = items.get(i); if (it.isSimpleItem && it.specifiesCoordinate && !it.isTakeoffItem && !_isEnding(it)) c++ } return c }
    // the FC's return altitude parameter (read only here)
    // the FC's return altitude parameter (read only here; FactPanelController follows the active vehicle = the one edited)
    FactPanelController { id: paramCtl }
    readonly property var rtlAltFact: {
        if (!editVehicle || !editVehicle.parameterManager || !editVehicle.parameterManager.parametersReady) return null
        var names = editVehicle.px4Firmware ? ["RTL_RETURN_ALT"] : ["RTL_ALT_M", "RTL_ALT"]
        for (var i = 0; i < names.length; i++) if (paramCtl.parameterExists(-1, names[i])) return paramCtl.getParameterFact(-1, names[i], false)
        return null
    }
    readonly property real rtlAltM: !rtlAltFact ? NaN : (rtlAltFact.name === "RTL_ALT" ? rtlAltFact.rawValue / 100 : rtlAltFact.rawValue)
    readonly property bool simple: !MLState.planAdvanced && MLState.uiMode !== "advanced"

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
        var fresh = wpCount === 0 && takeoffIdx < 0 && endingIdx < 0        // a new mission (nothing but the takeoff point)
        if (index >= items.count && items.count > 1 && _isEnding(items.get(items.count - 1))) index = items.count - 1
        if (takeoffIdx >= 0 && index <= takeoffIdx) index = takeoffIdx + 1
        if (index < 1) index = 1
        if (planMasterController) planMasterController.userSelectedManualCreation = true
        mlPlanEdit.checkpoint()
        mc.insertSimpleMissionItem(roundCoord(coord), index, true)
        // QGC copies the previous item's altitude (0 m after a Land); a new point gets the editor's default altitude
        var it = items.get(index)
        if (it && it.isSimpleItem && it.specifiesAltitude && it.altitude && appSettings)
            it.altitude.rawValue = appSettings.defaultMissionItemAltitude.rawValue
        console.log("MLPLAN add " + index + " count " + items.count + " alt " + (it && it.altitude ? it.altitude.rawValue : "-"))
        if (fresh) ensureSkeleton()
    }
    // a new mission: Takeoff at the takeoff point first, the return (RTL / Land) last
    function ensureSkeleton() {
        if (!mc || busy) return
        var home = mc.plannedHomePosition
        if (!home.isValid) return
        if (takeoffIdx < 0 && !planMasterController.controllerVehicle.rover) {
            var t = mc.insertTakeoffItem(home, 1, false)
            if (t && t.altitude) t.altitude.rawValue = MLState.planTakeoffAlt
            console.log("MLPLAN skeleton takeoff alt " + MLState.planTakeoffAlt)
        }
        if (endingIdx < 0 && MLState.planReturnMode !== "none") setReturn(MLState.planReturnMode, false)
        var last = items.count - 1
        for (var i = last; i >= 1; i--) { var w = items.get(i); if (w.isSimpleItem && w.specifiesCoordinate && !w.isTakeoffItem && !_isEnding(w)) { mc.setCurrentPlanViewSeqNum(w.sequenceNumber, false); break } }
    }
    // the end of the mission: "rtl" (return to the takeoff point), "land" (land at the takeoff point), "none"
    function setReturn(mode, checkpoint) {
        if (!mc || busy) return
        if (checkpoint) mlPlanEdit.checkpoint()
        if (endingIdx >= 0) mc.removeVisualItem(endingIdx)
        var home = mc.plannedHomePosition
        if (mode === "rtl") {
            var r = mc.insertSimpleMissionItem(home.isValid ? home : QtPositioning.coordinate(0, 0), items.count, false)
            if (r) r.command = 20                                  // MAV_CMD_NAV_RETURN_TO_LAUNCH
        } else if (mode === "land" && home.isValid) {
            mc.insertLandItem(home, items.count, false)
        }
        MLState.planReturnMode = mode
        console.log("MLPLAN return " + mode + " count " + items.count)
    }
    function setTakeoffAlt(v) {
        MLState.planTakeoffAlt = v
        if (takeoffItem && takeoffItem.altitude) { mlPlanEdit.checkpoint(); takeoffItem.altitude.rawValue = v }
    }
    // flight altitude: the default for new waypoints and (normally) every waypoint already placed
    function setFlightAlt(v, all) {
        appSettings.defaultMissionItemAltitude.rawValue = v
        if (!all || !items) return 0
        mlPlanEdit.checkpoint()
        var n = 0
        for (var i = 1; i < items.count; i++) {
            var it = items.get(i)
            if (it.isSimpleItem && it.specifiesAltitude && it.altitude && !it.isTakeoffItem && !_isEnding(it)) { it.altitude.rawValue = v; n++ }
        }
        console.log("MLPLAN flightalt " + v + " items " + n)
        return n
    }
    // takeoff point = this vehicle's Home, taken once when GPS is fixed and the plan is still empty
    function takeoffFromHome(force) {
        if (!mc || busy || !gpsReady) return false
        if (!force && (_homeFromVehicle || (items && items.count > 1))) return false
        if (force) mlPlanEdit.checkpoint()
        mc.setHomePosition(vehHome)
        if (takeoffItem && takeoffItem.launchCoordinate !== undefined) takeoffItem.launchCoordinate = vehHome
        _homeFromVehicle = true
        console.log("MLPLAN takeoff point from FC home " + vehHome.latitude.toFixed(6) + " " + vehHome.longitude.toFixed(6) + (force ? " (operator)" : ""))
        return true
    }
    function sendMission() {
        if (!planMasterController || busy) return
        if (!editVehicle) { toast(qsTr("연결된 기체가 없습니다 — 저장만 할 수 있습니다")); return }
        if (wpCount === 0) { toast(qsTr("웨이포인트가 없습니다")); return }
        root.planView._addWaypointOnClick = false
        console.log("MLPLAN send")
        planMasterController.upload()
    }
    function removeIndex(i) {
        if (!mc || busy || i < 1 || i >= items.count) return
        mlPlanEdit.checkpoint()
        mc.removeVisualItem(i)
        console.log("MLPLAN remove " + i + " count " + items.count)
        // v1.3.9: the takeoff point QGC put next to the first click goes with the last waypoint
        // (not when it comes from a connected vehicle's Home)
        if (coordWpCount() === 0 && !root.editVehicle && root.plannedHome.isValid) {
            _clearToEmpty()
            console.log("MLPLAN takeoff point cleared with the last waypoint")
        }
    }
    // v1.3.10 waypoints the operator placed — not the takeoff item or the return / land item that the
    // editor adds around them by itself
    function coordWpCount() {
        var n = 0
        if (!items) return 0
        for (var i = 1; i < items.count; i++) {
            var it = items.get(i)
            if (it.specifiesCoordinate && !it.isTakeoffItem && !_isEnding(it)) n++
        }
        return n
    }
    // nothing left but the takeoff / return frame: back to an empty plan, takeoff point included
    function _clearToEmpty() {
        if (!planMasterController || !mc) return
        planMasterController.removeAll()
        _homeFromVehicle = false
        planMasterController.userSelectedManualCreation = true
        if (mc.plannedHomePosition.isValid) mc.setHomePosition(QtPositioning.coordinate())
    }
    function homeAt(px, py) {
        if (!plannedHome.isValid || !map) return false
        var p = map.fromCoordinate(plannedHome, false)
        return Math.hypot(p.x - px, p.y - py) < 24 * u
    }
    function clearHome() {
        if (!mc || busy || !plannedHome.isValid) return
        if (coordWpCount() > 0) { toast(qsTr("경유점이 있으면 이륙지점을 지울 수 없습니다 — 끌어서 옮기거나 우클릭 › 여기를 이륙지점으로")); return }
        mlPlanEdit.checkpoint()
        _clearToEmpty()
        toast(qsTr("이륙지점을 지웠습니다 — 경유점을 추가하면 다시 생깁니다"))
        console.log("MLPLAN takeoff point cleared by operator")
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
        enabled: (typeof mlTour !== "undefined" && mlTour) || (typeof mlTestField !== "undefined" && mlTestField)
        function onTourSet(what, value) {
            if (what !== "planEdit" || !root.mc) return
            if (value.indexOf("field") === 0) { root._fieldOp(value); return }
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

    // field test operations (ML_TEST_FIELD): the same functions the buttons and menus use
    function _fieldOp(v) {
        var c = map.center, a = v.split(":"), n0 = items.count
        try {
            switch (a[0]) {
            case "fieldAdd":
                for (var k = 0; k < 3; k++) addAt(QtPositioning.coordinate(c.latitude + 0.0004 * (k + 1), c.longitude + 0.0003 * (k % 2 ? 1 : -1)), items.count)
                break
            case "fieldMove": { var j = _lastWp(); if (j > 0) { mlPlanEdit.checkpoint(); var cc = items.get(j).coordinate; items.get(j).coordinate = QtPositioning.coordinate(cc.latitude + 0.0001, cc.longitude + 0.0001, cc.altitude) } break }
            case "fieldAlt": setFlightAlt(30 + Math.round(Math.random() * 40), true); setTakeoffAlt(8 + Math.round(Math.random() * 6)); break
            case "fieldReturn": setReturn(a[1], true); break
            case "fieldUndo": mlPlanEdit.undo(); break
            case "fieldRedo": mlPlanEdit.redo(); break
            case "fieldDelete": { var d = _lastWp(); if (d > 0) removeIndex(d); break }
            case "fieldSave": planMasterController.saveToFile(a.slice(1).join(":")); break
            case "fieldClear": mlPlanEdit.checkpoint(); planMasterController.removeAll(); _homeFromVehicle = false; planMasterController.userSelectedManualCreation = true; takeoffFromHome(false); break
            case "fieldContinuous": planView._addWaypointOnClick = a[1] === "1"; break
            }
            console.log("MLFIELD op " + a[0] + " items " + n0 + " -> " + items.count + " takeoff " + takeoffIdx + " end " + endingKind + " wp " + wpCount)
        } catch (e) {
            console.log("MLFIELD op " + a[0] + " ERROR " + e)
        }
    }

    onVisibleChanged: {
        MLState.planEditing = visible
        if (visible && mc) mlPlanEdit.attach(mc, planMasterController); else mlPlanEdit.detach()
        if (visible && simple && planMasterController && planMasterController.showCreateFromTemplate) planMasterController.userSelectedManualCreation = true
    }
    Component.onCompleted: { MLState.planEditing = visible; if (visible && mc) mlPlanEdit.attach(mc, planMasterController); _addMarkers() }
    // takeoff point from the vehicle's Home (once, while the plan is empty)
    Timer { interval: 1000; repeat: true; running: root.visible && !root._homeFromVehicle && root.gpsReady; onTriggered: root.takeoffFromHome(false) }
    Connections { target: root; function onEditVehicleChanged() { root._homeFromVehicle = false } }
    Component.onDestruction: MLState.planEditing = false
    Connections { target: MLState; function onPlanEscape() { root.endEditMode() } }

    // ---- right click on the map -----------------------------------------------------------------
    TapHandler {
        acceptedButtons: Qt.RightButton
        enabled: root.visible && !root.busy
        onTapped: (ev) => {
            var x = ev.position.x, y = ev.position.y
            var i = root.itemAt(x, y)
            // v1.3.10: the takeoff point (planned home) — also when the takeoff item sits on it
            if (root.homeAt(x, y) && (i < 0 || root.items.get(i).isTakeoffItem)) i = -2
            menu.target = i
            menu.coord = root.map.toCoordinate(Qt.point(x, y), false)
            menu.px = x; menu.py = y
            if (i >= 0) root.mc.setCurrentPlanViewSeqNum(root.items.get(i).sequenceNumber, false)
            menu.openAt(x, y)
            console.log("MLPLAN menu " + (i >= 0 ? "wp " + i : (i === -2 ? "home" : "map")))
        }
    }

    // ---- "⋯" (laptop): the buttons the compact bar leaves out, same actions ----------------------------
    Popup {
        id: moreMenu
        parent: bar
        x: Math.min(moreBtn.mapToItem(bar, 0, 0).x, bar.width - width); y: bar.height + 4 * root.u
        padding: 6 * root.u
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
        background: Rectangle { color: MLTheme.panelSolid; radius: 9 * root.u; border.color: MLTheme.lineStrong }
        Column {
            spacing: 2 * root.u
            MLIconButton { size: 30 * root.u;
                label: qsTr("이륙고도 %1 m").arg(Number(root.takeoffItem && root.takeoffItem.altitude ? root.takeoffItem.altitude.rawValue : MLState.planTakeoffAlt).toFixed(0))
                glyph: "↑"; enabledState: !root.busy
                onClicked: { moreMenu.close(); valueBox.askAt("tkalt", -1, qsTr("이륙고도 (m, 이륙지점 기준)"), root.takeoffItem && root.takeoffItem.altitude ? root.takeoffItem.altitude.rawValue : MLState.planTakeoffAlt, addBtn) }
            }
            MLIconButton { size: 30 * root.u;
                label: qsTr("비행고도 %1 m").arg(root.appSettings ? Number(root.appSettings.defaultMissionItemAltitude.rawValue).toFixed(0) : "—")
                glyph: "↕"; enabledState: !root.busy
                onClicked: { moreMenu.close(); valueBox.askAt("fltalt", -1, qsTr("비행고도 (m) — 모든 웨이포인트에 적용"), root.appSettings.defaultMissionItemAltitude.rawValue, addBtn) }
            }
            MLIconButton { size: 30 * root.u;
                label: isFinite(root.defaultSpeed) ? qsTr("비행속도 %1 m/s").arg(Number(root.defaultSpeed).toFixed(1)) : qsTr("비행속도 기체값")
                glyph: "»"; enabledState: !root.busy
                onClicked: { moreMenu.close(); valueBox.askAt("dspd", -1, qsTr("비행속도 (m/s) — 미션 전체"), isFinite(root.defaultSpeed) ? root.defaultSpeed : "", addBtn) }
            }
            MLIconButton { size: 30 * root.u; label: qsTr("일괄 변경"); glyph: "≡"; onClicked: { moreMenu.close(); defaults.visible = !defaults.visible } }
            MLIconButton { size: 30 * root.u; label: qsTr("미션 저장"); glyph: "↓"; enabledState: !root.busy; onClicked: { moreMenu.close(); root.save() } }
            MLIconButton { size: 30 * root.u; label: qsTr("불러오기"); glyph: "↑"; enabledState: !root.busy; onClicked: { moreMenu.close(); root.planMasterController.loadFromSelectedFile() } }
            MLIconButton { size: 30 * root.u;
                label: qsTr("기체로"); glyph: "◎"
                enabledState: !!root.mapFollow && !!root.editVehicle && root.mapFollow.coordOk
                onClicked: { moreMenu.close(); root.mapFollow.goToVehicle() }
            }
            MLIconButton { size: 30 * root.u;
                label: qsTr("전체 기체"); glyph: "⊞"
                visible: QGroundControl.multiVehicleManager.vehicles.count > 1
                onClicked: { moreMenu.close(); root.mapFollow.fitVehicles() }
            }
            MLIconButton { size: 30 * root.u;
                label: qsTr("전체 초기화"); glyph: "✕"; tone: MLTheme.caution; enabledState: !root.busy && root.items && root.items.count > 1
                onClicked: { moreMenu.close(); QGroundControl.showMessageDialog(root.planView, qsTr("전체 경로 초기화"),
                               qsTr("편집 중인 미션의 모든 항목을 지웁니다. 기체에 올라간 미션은 전송하기 전까지 그대로입니다. Ctrl+Z 로 되돌릴 수 있습니다."),
                               Dialog.Ok | Dialog.Cancel, function() { mlPlanEdit.checkpoint(); root.planMasterController.removeAll(); root._homeFromVehicle = false; root.planMasterController.userSelectedManualCreation = true; root.takeoffFromHome(false); console.log("MLPLAN clear") }) }
            }
        }
    }

    readonly property real barBottom: bar.visible ? bar.y + bar.height : 0   // v1.3.45 for the layer buttons beside it

    // ---- edit bar (top centre, under QGC's plan toolbar) -------------------------------------------
    Rectangle {
        id: bar
        anchors.top: parent.top
        anchors.topMargin: 8 * u
        anchors.horizontalCenter: parent.horizontalCenter
        width: root.compactBar ? Math.min(stepRow.implicitWidth + barRow.implicitWidth + 6 * u + 20 * u, parent.width - 24 * u)
                               : Math.min(Math.max(stepRow.implicitWidth, barRow.implicitWidth) + 20 * u, parent.width - 40 * u)
        height: barCol.implicitHeight + 14 * u
        radius: MLTheme.panelRadius
        color: MLTheme.glassStrong
        border.color: root.continuous ? root.editColor : MLTheme.glassEdge
        border.width: root.continuous ? 2 : 1
        clip: true
        // v1.3.45 laptop: the two tool rows side by side when they fit (Flow), rarely used buttons under "⋯"
        Flow {
            id: barCol
            x: 10 * root.u; y: 7 * root.u
            width: bar.width - 20 * root.u
            spacing: 6 * root.u
            // ---- row 1: the simple mission steps (v1.3.1) ----------------------------------------------
            Flickable {
                width: root.compactBar ? Math.min(stepRow.implicitWidth, parent.width) : parent.width; height: stepRow.implicitHeight
                contentWidth: stepRow.implicitWidth; clip: true
                boundsBehavior: Flickable.StopAtBounds
                Row {
                    id: stepRow
                    spacing: 6 * root.u
                    // 1 takeoff point
                    Rectangle {
                        id: tkChip
                        readonly property bool ok: root.plannedHome.isValid && (!root.editVehicle || root.gpsReady)
                        height: 34 * root.u; width: tkCol.implicitWidth + 22 * root.u; radius: 8 * root.u
                        anchors.verticalCenter: parent.verticalCenter
                        color: MLTheme.alpha(ok ? MLTheme.active : MLTheme.caution, 0.16)
                        border.color: ok ? MLTheme.active : MLTheme.caution
                        Column {
                            id: tkCol
                            anchors.centerIn: parent
                            MLText {
                                text: qsTr("이륙지점")
                                font.pixelSize: MLTheme.fsLabel; color: MLTheme.dim
                            }
                            MLText {
                                font.pixelSize: MLTheme.fsSmall; font.weight: Font.DemiBold
                                color: tkChip.ok ? MLTheme.text : MLTheme.caution
                                text: !root.editVehicle ? (root.plannedHome.isValid ? qsTr("지정됨 (기체 없음)") : qsTr("첫 클릭 근처"))
                                      : (!root.gpsReady ? qsTr("GPS 대기 중") : (root._homeFromVehicle || (root.homeOffset >= 0 && root.homeOffset < 5) ? qsTr("기체 Home ✓") : qsTr("지정됨")))
                            }
                        }
                        MouseArea {
                            anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                            onClicked: if (root.plannedHome.isValid) root.map.center = root.plannedHome
                        }
                    }
                    MLIconButton {
                        id: addBtn
                        label: root.continuous ? qsTr("추가 중 · Esc 종료") : qsTr("웨이포인트 추가")
                        glyph: "+"; checked: root.continuous; tone: root.editColor; size: 34 * root.u
                        tip: qsTr("누른 뒤 지도를 차례로 클릭하면 웨이포인트가 순서대로 생깁니다")
                        enabledState: !root.busy
                        onClicked: {
                            root.planView._addWaypointOnClick = !root.planView._addWaypointOnClick
                            if (root.planView._addWaypointOnClick && root.planMasterController) root.planMasterController.userSelectedManualCreation = true
                            console.log("MLPLAN continuous " + root.planView._addWaypointOnClick)
                        }
                    }
                    MLIconButton {
                        visible: !root.compactBar
                        label: qsTr("이륙고도 %1 m").arg(Number(root.takeoffItem && root.takeoffItem.altitude ? root.takeoffItem.altitude.rawValue : MLState.planTakeoffAlt).toFixed(0))
                        glyph: "↑"; size: 34 * root.u; enabledState: !root.busy
                        onClicked: valueBox.askAt("tkalt", -1, qsTr("이륙고도 (m, 이륙지점 기준)"), root.takeoffItem && root.takeoffItem.altitude ? root.takeoffItem.altitude.rawValue : MLState.planTakeoffAlt, addBtn)
                    }
                    MLIconButton {
                        visible: !root.compactBar
                        label: qsTr("비행고도 %1 m").arg(root.appSettings ? Number(root.appSettings.defaultMissionItemAltitude.rawValue).toFixed(0) : "—")
                        glyph: "↕"; size: 34 * root.u; enabledState: !root.busy
                        onClicked: valueBox.askAt("fltalt", -1, qsTr("비행고도 (m) — 모든 웨이포인트에 적용"), root.appSettings.defaultMissionItemAltitude.rawValue, addBtn)
                    }
                    MLIconButton {
                        visible: !root.compactBar
                        label: isFinite(root.defaultSpeed) ? qsTr("비행속도 %1 m/s").arg(Number(root.defaultSpeed).toFixed(1)) : qsTr("비행속도 기체값")
                        glyph: "»"; size: 34 * root.u; enabledState: !root.busy
                        onClicked: valueBox.askAt("dspd", -1, qsTr("비행속도 (m/s) — 미션 전체"), isFinite(root.defaultSpeed) ? root.defaultSpeed : "", addBtn)
                    }
                    MLIconButton {
                        id: retBtn
                        label: root.endingKind === "rtl" ? qsTr("복귀: 자동 복귀") : (root.endingKind === "land" ? qsTr("복귀: 지정 착륙") : (root.wpCount > 0 ? qsTr("복귀: 없음") : qsTr("복귀 설정")))
                        glyph: "⌂"; size: 34 * root.u; checked: retBox.visible; enabledState: !root.busy
                        tone: root.wpCount > 0 && root.endingKind === "none" ? MLTheme.caution : MLTheme.accent
                        onClicked: retBox.visible ? retBox.close() : retBox.openUnder(retBtn)
                    }
                    Rectangle { width: 1; height: 24 * root.u; color: MLTheme.line; anchors.verticalCenter: parent.verticalCenter }
                    MLIconButton {
                        visible: !root.compactBar
                        label: qsTr("전체 초기화"); glyph: "✕"; tone: MLTheme.caution; size: 34 * root.u; enabledState: !root.busy && root.items && root.items.count > 1
                        onClicked: QGroundControl.showMessageDialog(root.planView, qsTr("전체 경로 초기화"),
                                       qsTr("편집 중인 미션의 모든 항목을 지웁니다. 기체에 올라간 미션은 전송하기 전까지 그대로입니다. Ctrl+Z 로 되돌릴 수 있습니다."),
                                       Dialog.Ok | Dialog.Cancel, function() { mlPlanEdit.checkpoint(); root.planMasterController.removeAll(); root._homeFromVehicle = false; root.planMasterController.userSelectedManualCreation = true; root.takeoffFromHome(false); console.log("MLPLAN clear") })
                    }
                    MLIconButton { visible: !root.compactBar; label: qsTr("미션 저장"); glyph: "↓"; tip: qsTr("파일로 저장 (Ctrl+S)"); size: 34 * root.u; enabledState: !root.busy; onClicked: root.save() }
                    MLIconButton {
                        label: root.busy ? qsTr("전송 중…") : qsTr("기체로 보내기")
                        glyph: "▶"; size: 34 * root.u
                        checked: !!root.editVehicle && root.planMasterController && root.planMasterController.dirtyForUpload && root.wpCount > 0
                        tone: MLTheme.active
                        tip: qsTr("기체로 보냅니다 (계획 검증 후, 시동 중이면 한 번 더 확인)")
                        enabledState: !root.busy && !!root.editVehicle && root.wpCount > 0
                        onClicked: root.sendMission()
                    }
                }
            }
            // ---- row 2: vehicle · tools · advanced ------------------------------------------------------
            Flickable {
                width: root.compactBar ? Math.min(barRow.implicitWidth, parent.width) : parent.width; height: barRow.implicitHeight
                contentWidth: barRow.implicitWidth; clip: true
                boundsBehavior: Flickable.StopAtBounds
                Row {
                    id: barRow
                    spacing: 6 * root.u
                    // vehicle being edited (QGC plans one vehicle at a time: the active one)
                    Rectangle {
                        height: 28 * root.u; width: vehLbl.implicitWidth + 24 * root.u; radius: 14 * root.u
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
                            label: MLTheme.uavName(object.id); glyph: "●"; tone: MLTheme.vehicleColor(object.id); size: 28 * root.u
                            tip: qsTr("이 기체의 미션 편집으로 바꾸기")
                            onClicked: QGroundControl.multiVehicleManager.activeVehicle = object
                        }
                    }
                    Rectangle { width: 1; height: 20 * root.u; color: MLTheme.line; anchors.verticalCenter: parent.verticalCenter }
                    MLIconButton { glyph: "↺"; tip: qsTr("실행 취소 (Ctrl+Z)"); size: 28 * root.u; enabledState: mlPlanEdit.canUndo && !root.busy; onClicked: mlPlanEdit.undo() }
                    MLIconButton { glyph: "↻"; tip: qsTr("다시 실행 (Ctrl+Y)"); size: 28 * root.u; enabledState: mlPlanEdit.canRedo && !root.busy; onClicked: mlPlanEdit.redo() }
                    MLIconButton { glyph: "⤢"; tip: qsTr("전체 경로 화면 맞춤"); size: 28 * root.u; onClicked: root.fitFunctions.fitMapViewportToMissionItems() }
                    MLIconButton {
                        visible: !root.compactBar
                        label: qsTr("기체로"); glyph: "◎"; size: 28 * root.u; tip: qsTr("편집 기체 위치로 지도 이동 (미션·Home 은 그대로)")
                        enabledState: !!root.mapFollow && !!root.editVehicle && root.mapFollow.coordOk
                        onClicked: root.mapFollow.goToVehicle()
                    }
                    MLIconButton {
                        label: qsTr("전체 기체"); glyph: "⊞"; size: 28 * root.u; tip: qsTr("연결된 모든 기체가 보이게")
                        visible: QGroundControl.multiVehicleManager.vehicles.count > 1 && !root.compactBar
                        onClicked: root.mapFollow.fitVehicles()
                    }
                    MLIconButton { visible: !root.compactBar; label: qsTr("불러오기"); glyph: "↑"; size: 28 * root.u; enabledState: !root.busy; onClicked: root.planMasterController.loadFromSelectedFile() }
                    MLIconButton {     // v1.3.37 drag the whole route with the ✥ handle (MLPlanMoveHandle)
                        label: qsTr("전체 이동"); glyph: "✥"; size: 28 * root.u; checked: MLState.planMoveAll
                        tip: qsTr("경로 가운데 ✥ 손잡이로 경유점 전체를 옮기고, ↻ 손잡이로 돌리기 (Shift: 15° 단위 · 이륙·착륙·Home은 그대로)")
                        enabledState: !root.busy
                        onClicked: MLState.planMoveAll = !MLState.planMoveAll
                    }
                    MLIconButton {
                        visible: !root.compactBar
                        label: qsTr("일괄 변경"); glyph: "≡"; size: 28 * root.u; checked: defaults.visible
                        onClicked: defaults.visible = !defaults.visible
                    }
                    MLIconButton {
                        label: qsTr("고급"); glyph: "⚙"; size: 28 * root.u; checked: !root.simple
                        enabledState: MLState.uiMode !== "advanced"
                        tip: qsTr("고급 미션 도구(이륙·패턴·ROI·착륙 버튼, 템플릿)를 함께 표시")
                        onClicked: MLState.planAdvanced = !MLState.planAdvanced
                    }
                    MLIconButton {
                        id: moreBtn
                        visible: root.compactBar
                        glyph: "⋯"; size: 28 * root.u; checked: moreMenu.visible
                        tip: qsTr("이륙고도 · 비행고도 · 비행속도 · 일괄 변경 · 저장 · 불러오기 · 지우기 · 지도 이동")
                        onClicked: moreMenu.visible ? moreMenu.close() : moreMenu.open()
                    }
                }
            }
            // ---- notices: GPS / Home / return altitude ----------------------------------------------------
            Column {
                width: parent.width
                spacing: 2 * root.u
                MLText {
                    visible: !!root.editVehicle && !root.gpsReady
                    width: parent.width; wrapMode: Text.WordWrap
                    font.pixelSize: MLTheme.fsLabel; color: MLTheme.caution
                    text: qsTr("GPS·Home 위치를 기다리는 중입니다 (GPS %1). 확보되면 기체 위치가 이륙지점으로 표시됩니다.").arg(root.gpsLock >= 3 ? qsTr("3D") : (root.gpsLock === 2 ? qsTr("2D") : qsTr("없음")))
                }
                Row {
                    visible: root.homeOffset >= 5
                    spacing: 8 * root.u
                    MLText {
                        anchors.verticalCenter: parent.verticalCenter
                        font.pixelSize: MLTheme.fsLabel; color: MLTheme.caution
                        text: qsTr("FC Home 과 미션 이륙지점이 %1 m 떨어져 있습니다. 실제 이륙·자동 복귀는 FC Home 기준입니다.").arg(Number(root.homeOffset).toFixed(0))
                    }
                    MLIconButton { label: qsTr("이륙지점을 FC Home 으로"); glyph: "⌖"; size: 24 * root.u; onClicked: { root.takeoffFromHome(true); root.toast(qsTr("이륙지점을 FC Home 으로 옮겼습니다 (FC 는 바뀌지 않음)")) } }
                }
            }
            // status line: mode · selected waypoint · totals · not sent
            MLText {
                visible: !root.compactBar || root.continuous || root.wpCount === 0
                width: parent.width
                wrapMode: Text.WordWrap; maximumLineCount: 2; elide: Text.ElideRight
                font.pixelSize: MLTheme.fsLabel; color: MLTheme.label
                text: {
                    var s = root.continuous ? qsTr("지도를 클릭할 때마다 웨이포인트 추가 · Esc 로 끝")
                          : (root.wpCount === 0 ? qsTr("① 이륙지점 확인 → ② [웨이포인트 추가] 후 지도 클릭 → ③ 고도·속도·복귀 → ④ [미션 전송]")
                                                : qsTr("끌기: 이동 · 우클릭: 삭제·고도·속도 · Delete: 삭제"))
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
        readonly property var entries: target === -2 ? [
                { k: "head", t: qsTr("미션 이륙지점") },
                { k: "homedel", g: "✕", t: root.coordWpCount() > 0 ? qsTr("이륙지점 지우기 (경유점을 먼저 지우세요)") : qsTr("이륙지점 지우기"),
                  en: root.coordWpCount() === 0 && !root.editVehicle, danger: true },
                { k: "copy", g: "#", t: qsTr("이 위치 좌표 복사") }
            ] : wp ? [
                { k: "head", t: qsTr("경유점 #%1").arg(wp.sequenceNumber) + (wp.altitude ? qsTr(" · 고도 %1 m").arg(Number(wp.altitude.rawValue).toFixed(1)) : "") },
                { k: "edit", g: "✎", t: qsTr("경유점 편집 (오른쪽 패널)") },
                { k: "alt",  g: "↕", t: qsTr("고도 변경…"), en: !!wp.altitude },
                { k: "spd",  g: "»", t: qsTr("속도 변경…"), en: !!wp.speedSection },
                { k: "del",  g: "✕", t: qsTr("경유점 삭제"), danger: true }
            ] : [
                { k: "head", t: menu.coord ? menu.coord.latitude.toFixed(6) + ", " + menu.coord.longitude.toFixed(6) : "" },
                { k: "add",  g: "+", t: qsTr("여기에 경유점 추가 (끝에)") },
                { k: "ins",  g: "↘", t: qsTr("가장 가까운 구간에 중간 경유점 삽입"), en: root.items && root.items.count > 2 },
                { k: "cont", g: "⋯", t: root.continuous ? qsTr("웨이포인트 추가 모드 끝내기") : qsTr("웨이포인트 추가 모드 시작") },
                { k: "home", g: "▲", t: qsTr("여기를 미션 이륙지점으로 (FC 는 바뀌지 않음)") },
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
        case "home": mlPlanEdit.checkpoint(); mc.setHomePosition(roundCoord(menu.coord)); if (takeoffItem) takeoffItem.launchCoordinate = menu.coord; toast(qsTr("미션 이륙지점을 옮겼습니다")); console.log("MLPLAN takeoff point set by operator"); break
        case "copy": mlPlanEdit.copyText(menu.coord.latitude.toFixed(7) + ", " + menu.coord.longitude.toFixed(7)); toast(qsTr("좌표를 복사했습니다")); break
        case "edit": mc.setCurrentPlanViewSeqNum(items.get(i).sequenceNumber, true); MLState.rightOpen = true; break
        case "alt":  valueBox.ask("alt", i, qsTr("경유점 #%1 고도 (m)").arg(items.get(i).sequenceNumber), items.get(i).altitude.rawValue); break
        case "spd":  valueBox.ask("spd", i, qsTr("경유점 #%1 이후 비행 속도 (m/s)").arg(items.get(i).sequenceNumber),
                                  items.get(i).speedSection.specifyFlightSpeed ? items.get(i).speedSection.flightSpeed.rawValue : ""); break
        case "del":  var n = items.get(i).sequenceNumber; removeIndex(i); toast(qsTr("경유점 #%1 삭제 · 경로를 다시 이었습니다").arg(n)); break
        case "homedel": clearHome(); break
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
        // from a bar button: below the bar
        function askAt(w, i, t, v, item) {
            what = w; target = i; title = t
            field.text = v === "" || v === undefined ? "" : Number(v).toFixed(1)
            var p = item ? item.mapToItem(root, 0, 0) : Qt.point(bar.x, 0)
            x = Math.max(8 * root.u, Math.min(p.x, root.width - width - 8 * root.u)); y = bar.y + bar.height + 6 * root.u
            open(); field.forceActiveFocus(); field.selectAll()
        }
        readonly property bool isAlt: what === "alt" || what === "tkalt" || what === "fltalt"
        function apply() {
            if (!field.acceptableInput) return
            var v = Number(field.text)
            var ok = true
            switch (what) {
            case "alt":    ok = root.setAltitude(target, v); if (ok) root.toast(qsTr("고도 %1 m").arg(v)); break
            case "spd":    ok = root.setSpeed(target, v); if (ok) root.toast(qsTr("속도 %1 m/s").arg(v)); break
            case "tkalt":  root.setTakeoffAlt(v); root.toast(qsTr("이륙고도 %1 m").arg(v)); break
            case "fltalt": { var n = root.setFlightAlt(v, true); root.toast(qsTr("비행고도 %1 m · 웨이포인트 %2개에 적용").arg(v).arg(n)); break }
            case "dspd":   root.setDefaultSpeed(v); root.toast(qsTr("미션 비행속도 %1 m/s").arg(v)); break
            }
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
                validator: DoubleValidator { bottom: valueBox.what === "alt" ? -100 : (valueBox.isAlt ? 1 : 0.5); top: valueBox.isAlt ? 2000 : 60 }
                onAccepted: valueBox.apply()
            }
            Row {
                spacing: 8 * root.u
                MLIconButton { label: qsTr("적용"); glyph: "✓"; size: 30 * root.u; enabledState: field.acceptableInput; onClicked: valueBox.apply() }
                MLIconButton { label: qsTr("취소"); glyph: "✕"; size: 30 * root.u; onClicked: valueBox.close() }
            }
        }
    }

    // ---- return / landing (v1.3.1) ---------------------------------------------------------------
    Popup {
        id: retBox
        function openUnder(item) {
            var p = item.mapToItem(root, 0, 0)
            x = Math.max(8 * root.u, Math.min(p.x, root.width - width - 8 * root.u)); y = bar.y + bar.height + 6 * root.u
            open()
        }
        width: 360 * root.u
        padding: 12 * root.u
        modal: false
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent
        background: Rectangle { radius: MLTheme.panelRadius; color: MLTheme.glassStrong; border.color: MLTheme.glassEdgeHi }
        contentItem: Column {
            spacing: 8 * root.u
            MLText { text: qsTr("복귀 및 착륙"); font.pixelSize: MLTheme.fsSmall; font.weight: Font.DemiBold }
            Repeater {
                model: [
                    { k: "rtl",  t: qsTr("자동 복귀 (RTL)"), d: qsTr("마지막 웨이포인트 뒤 FC 가 이륙 위치로 돌아와 착륙") },
                    { k: "land", t: qsTr("지정 지점 착륙"),  d: qsTr("이륙지점에 착륙 — 착륙 지점은 지도에서 끌어 옮길 수 있음") },
                    { k: "none", t: qsTr("없음"),            d: qsTr("마지막 웨이포인트에서 끝 (FC 설정에 따름)") }
                ]
                Rectangle {
                    readonly property bool on: root.endingKind === modelData.k || (root.wpCount === 0 && MLState.planReturnMode === modelData.k)
                    width: retBox.width - 2 * retBox.padding; height: retCol.implicitHeight + 12 * root.u; radius: 6 * root.u
                    color: on ? MLTheme.alpha(MLTheme.accent, 0.16) : (rma.containsMouse ? MLTheme.alpha(MLTheme.accent, 0.08) : "transparent")
                    border.color: on ? MLTheme.accent : MLTheme.line
                    Column {
                        id: retCol
                        x: 10 * root.u; anchors.verticalCenter: parent.verticalCenter; width: parent.width - 20 * root.u
                        MLText { text: (parent.parent.on ? "● " : "○ ") + modelData.t; font.pixelSize: MLTheme.fsSmall; font.weight: Font.DemiBold }
                        MLText { text: modelData.d; width: parent.width; wrapMode: Text.WordWrap; font.pixelSize: MLTheme.fsLabel; color: MLTheme.dim }
                    }
                    MouseArea {
                        id: rma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            if (root.wpCount > 0) { root.setReturn(modelData.k, true); root.toast(modelData.t) }
                            else MLState.planReturnMode = modelData.k
                        }
                    }
                }
            }
            Rectangle { width: parent.width; height: 1; color: MLTheme.line }
            MLText {
                width: parent.width; wrapMode: Text.WordWrap; font.pixelSize: MLTheme.fsLabel; color: MLTheme.label
                text: !root.editVehicle ? qsTr("기체가 연결되면 FC 의 복귀 고도와 Home 위치가 여기에 표시됩니다.")
                      : (root.rtlAltFact ? qsTr("FC 복귀 고도 (%1): %2 m · FC Home: %3").arg(root.rtlAltFact.name).arg(Number(root.rtlAltM).toFixed(1))
                                           .arg(root.vehHome.isValid ? root.vehHome.latitude.toFixed(6) + ", " + root.vehHome.longitude.toFixed(6) : qsTr("아직 없음"))
                                         : qsTr("FC 복귀 고도 파라미터를 아직 읽지 못했습니다."))
            }
            Row {
                visible: !!root.rtlAltFact
                spacing: 8 * root.u
                MLText { text: qsTr("FC 복귀 고도 변경"); font.pixelSize: MLTheme.fsLabel; color: MLTheme.dim; anchors.verticalCenter: parent.verticalCenter }
                MLTextField { id: rtlField; width: 70 * root.u; validator: DoubleValidator { bottom: 2; top: 500 } }
                MLText { text: "m"; font.pixelSize: MLTheme.fsLabel; color: MLTheme.dim; anchors.verticalCenter: parent.verticalCenter }
                MLIconButton {
                    label: qsTr("FC 에 적용…"); glyph: "!"; tone: MLTheme.caution; size: 26 * root.u; enabledState: rtlField.acceptableInput
                    // a flight-controller parameter: changed only after the operator confirms
                    onClicked: {
                        var v = Number(rtlField.text), f = root.rtlAltFact
                        QGroundControl.showMessageDialog(root.planView, qsTr("FC 파라미터 변경"),
                            qsTr("%1 의 %2 를 %3 m → %4 m 로 바꿉니다. 기체의 자동 복귀 동작이 바뀝니다. 계속할까요?")
                                .arg(MLTheme.uavName(root.editVehicle.id)).arg(f.name).arg(Number(root.rtlAltM).toFixed(1)).arg(v),
                            Dialog.Ok | Dialog.Cancel, function() {
                                f.rawValue = f.name === "RTL_ALT" ? Math.round(v * 100) : v
                                console.log("MLPLAN fc param " + f.name + " -> " + f.rawValue + " (operator confirmed)")
                                root.toast(qsTr("FC %1 = %2 m 로 보냈습니다").arg(f.name).arg(v))
                            })
                    }
                }
            }
        }
    }

    // ---- takeoff point and FC Home on the map ------------------------------------------------------
    property var _tkMarker: MapQuickItem {
        visible: root.visible && root.plannedHome.isValid
        coordinate: root.plannedHome
        z: 50
        anchorPoint.x: tkPin.width / 2
        anchorPoint.y: tkPin.height + 18 * root.u
        sourceItem: Rectangle {
            id: tkPin
            width: tkTxt.implicitWidth + 14 * root.u; height: 22 * root.u; radius: 11 * root.u
            color: MLTheme.active; border.color: "white"; border.width: 1
            Text { id: tkTxt; anchors.centerIn: parent; text: qsTr("▲ 이륙지점"); color: "white"; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel; font.weight: Font.DemiBold }
        }
    }
    property var _fcHomeMarker: MapQuickItem {
        // v1.3.2: also whenever the mission returns with RTL — the FC returns to its own Home, not to the plan
        visible: root.visible && root.vehHome.isValid && (root.homeOffset >= 5 || root.endingKind === "rtl")
        coordinate: root.vehHome
        z: 49
        anchorPoint.x: fcPin.width / 2
        anchorPoint.y: -8 * root.u
        sourceItem: Rectangle {
            id: fcPin
            width: fcTxt.implicitWidth + 14 * root.u; height: 22 * root.u; radius: 11 * root.u
            color: MLTheme.caution; border.color: "white"; border.width: 1
            Text { id: fcTxt; anchors.centerIn: parent; text: root.endingKind === "rtl" ? qsTr("⌂ RTL 복귀지점 (FC Home)") : qsTr("FC Home"); color: "black"; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel; font.weight: Font.DemiBold }
        }
    }
    // ---- v1.3.7 altitude of every waypoint right on the map (and the leg distance from the previous one)
    Instantiator {
        model: root.items
        delegate: MapQuickItem {
            id: tagItem
            required property var object
            readonly property var it: object
            readonly property bool wp: !!it && it.isSimpleItem && it.specifiesCoordinate && it.sequenceNumber > 0
                                       && !it.isTakeoffItem && !root._isEnding(it) && !!it.altitude
            visible: root.visible && wp && it.coordinate.isValid
            coordinate: wp ? it.coordinate : QtPositioning.coordinate()
            z: 48
            anchorPoint.x: altTag.width / 2
            anchorPoint.y: -16 * root.u
            sourceItem: Rectangle {
                id: altTag
                width: altTxt.implicitWidth + 10 * root.u; height: 18 * root.u; radius: 4 * root.u
                color: "#CC0B0F13"
                border.color: tagItem.it && tagItem.it === root.cur ? root.editColor : "transparent"
                Text {
                    id: altTxt
                    anchors.centerIn: parent
                    text: tagItem.wp ? Number(tagItem.it.altitude.rawValue).toFixed(0) + " m" : ""
                    color: "white"; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsLabel * 0.92
                }
            }
        }
        onObjectAdded: (i, o) => { if (root.map) root.map.addMapItem(o) }
        onObjectRemoved: (i, o) => { if (root.map) root.map.removeMapItem(o) }
    }

    property bool _markersAdded: false
    onMapChanged: _addMarkers()
    function _addMarkers() { if (map && !_markersAdded) { map.addMapItem(_tkMarker); map.addMapItem(_fcHomeMarker); _markersAdded = true } }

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
