import QtQuick
import QtPositioning

import QGroundControl

// v1.3.2 map follow for the Fly and Plan views.
//  - first trustworthy position of a vehicle (GPS fix, not 0/0, inside the earth, still updating) → the map
//    goes there once with a field zoom; QGC's own first-position jump (which also takes a 0,0 / no-fix
//    position) is switched off
//  - follow ON: the selected vehicle is kept in view (QGC's edge re-centre, no zoom changes); the operator
//    dragging the map pauses following until "기체로" is pressed; follow OFF: the map never moves by itself
//  - untrusted position (no GPS, 0/0, stale > 5 s, link lost): no automatic movement, state shown
// Only the map view moves — Home, mission and RTL points are never touched here.
Item {
    id: root
    property var  map                         // FlyViewMap (fly) or the Plan view's FlightMap
    property bool planView: false             // Plan view: only the first-fix centring (and only on an empty plan)
    property bool planEmpty: true
    readonly property var  veh: QGroundControl.multiVehicleManager.activeVehicle
    readonly property var  coord: veh ? veh.coordinate : QtPositioning.coordinate()
    readonly property int  gpsLock: veh && veh.gps && veh.gps.lock ? veh.gps.lock.rawValue : -1
    readonly property bool commLost: !!veh && veh.vehicleLinkManager && veh.vehicleLinkManager.communicationLost
    property real lastMoveMs: 0               // when the vehicle position last changed
    property real nowMs: Date.now()
    readonly property real ageS: lastMoveMs > 0 ? (nowMs - lastMoveMs) / 1000 : -1
    readonly property bool coordOk: coord.isValid && !isNaN(coord.latitude) && Math.abs(coord.latitude) <= 90 && Math.abs(coord.longitude) <= 180
                                    && (Math.abs(coord.latitude) > 0.0001 || Math.abs(coord.longitude) > 0.0001)
    // gps fact missing (some FCs) → the position itself decides
    readonly property bool fixOk: gpsLock < 0 || gpsLock >= 2
    // a flying vehicle's position changes all the time; a parked one may not (no "stale" on the ground —
    // a dead link is caught by commLost)
    readonly property bool stale: !!veh && veh.armed && ageS > 5
    readonly property bool trusted: !!veh && coordOk && fixOk && !commLost && !stale
    readonly property string followState: !veh ? "none" : (!coordOk || !fixOk ? "nogps" : (commLost ? "lost" : (stale ? "stale"
                                    : (!MLState.mapFollow ? "off" : (MLState.mapFollowPaused ? "paused" : "on")))))
    property var _centered: ({})              // vehicle id → first fix done (this session)

    onCoordChanged: { if (coordOk) lastMoveMs = Date.now() }
    onVehChanged: lastMoveMs = 0
    Timer { interval: 1000; repeat: true; running: !!root.veh; onTriggered: root.nowMs = Date.now() }

    // QGC's first-position jump is replaced by the checked one below
    Component.onCompleted: if (map) map.firstVehiclePositionReceived = true
    onMapChanged: if (map) map.firstVehiclePositionReceived = true

    function firstFix() {
        if (!map || !trusted || _centered[veh.id]) return
        if (planView && !planEmpty) { _centered[veh.id] = true; return }
        _centered[veh.id] = true
        map.center = coord
        if (map.zoomLevel < 15 || map.zoomLevel > 19.5) map.zoomLevel = 17
        console.log("MLMAP first fix " + veh.id + " " + coord.latitude.toFixed(6) + " " + coord.longitude.toFixed(6) + " zoom " + map.zoomLevel.toFixed(1) + (planView ? " (plan)" : ""))
    }
    onTrustedChanged: Qt.callLater(function() { if (root.trusted) root.firstFix(); console.log("MLMAP position " + (root.trusted ? "trusted" : "untrusted (" + root.followState + ")")) })

    // ---- follow (Fly view): QGC's edge re-centre runs only while we allow it ---------------------------
    readonly property bool _block: !MLState.mapFollow || MLState.mapFollowPaused || !trusted
    function _apply() {
        if (planView || !map || map._disableVehicleTracking === undefined) return
        if (map._disableVehicleTracking !== _block) map._disableVehicleTracking = _block
    }
    on_BlockChanged: _apply()
    Connections {
        target: root.planView ? null : root.map
        ignoreUnknownSignals: true
        // the operator moved the map: follow pauses (QGC would resume by itself after 10 s)
        function onMapPanStart() { if (MLState.mapFollow && !MLState.mapFollowPaused) { MLState.mapFollowPaused = true; console.log("MLMAP follow paused (map moved)") } }
        function on_DisableVehicleTrackingChanged() { root._apply() }
    }
    // every connected vehicle in view (Plan view; the Fly view has its own in FlyView.qml)
    function fitVehicles() {
        var vs = QGroundControl.multiVehicleManager.vehicles, pts = []
        for (var i = 0; i < vs.count; i++) {
            var c = vs.get(i).coordinate
            if (c && c.isValid && (Math.abs(c.latitude) > 0.0001 || Math.abs(c.longitude) > 0.0001)) pts.push(c)
        }
        if (!map || pts.length === 0) return false
        if (pts.length === 1) { map.center = pts[0]; return true }
        var n = -90, s = 90, e = -180, w = 180
        for (var k = 0; k < pts.length; k++) { n = Math.max(n, pts[k].latitude); s = Math.min(s, pts[k].latitude); e = Math.max(e, pts[k].longitude); w = Math.min(w, pts[k].longitude) }
        var dLat = Math.max((n - s) * 0.25, 0.0004), dLon = Math.max((e - w) * 0.25, 0.0005)
        map.setVisibleRegion(QtPositioning.rectangle(QtPositioning.coordinate(n + dLat, w - dLon), QtPositioning.coordinate(s - dLat, e + dLon)))
        return true
    }
    // back to the vehicle: centre now and follow again
    function goToVehicle() {
        if (!map || !veh) return false
        MLState.mapFollowPaused = false
        if (coordOk) { map.center = coord; console.log("MLMAP go to vehicle " + veh.id); return true }
        return false
    }
}
