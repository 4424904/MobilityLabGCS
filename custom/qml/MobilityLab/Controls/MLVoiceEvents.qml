import QtQuick

import QGroundControl

// v1.3 voice guidance — events that live in the QML side (vehicle telemetry events are watched in
// C++ by mlVoice itself): system start, ACACT on/off · clear · back to the mission, pre-flight check
// result, fleet ready, demo start/end, flight record saved. Each one is a state change the GCS has
// actually seen; nothing is announced on a guess.
Item {
    id: root
    visible: false
    readonly property bool _v: typeof mlVoice !== "undefined"
    readonly property bool _g: typeof mlGuard !== "undefined"
    function say(id, sysid) { if (_v) mlVoice.event(id, sysid || 0) }

    // demo announcements are told apart (a "데모." in front, in the pack and in the system voice)
    Binding { target: root._v ? mlVoice : null; property: "demo"; value: typeof mlDemo !== "undefined" && mlDemo.active; when: root._v }

    Timer { interval: 2500; running: true; onTriggered: root.say("sys_start") }

    // ---- ACACT --------------------------------------------------------------------------------
    property bool _guardRunning: _g && mlGuard.running
    on_GuardRunningChanged: say(_guardRunning ? "acact_on" : "acact_off")
    property int _worst: 0
    property var _phase: ({})               // sysid → last ACACT phase
    Connections {
        target: root._g ? mlGuard : null
        function onUpdated() {
            var w = mlGuard.worstLevel
            if (root._worst >= 1 && w === 0) root.say("acact_clear")     // risk raised earlier, now clear
            root._worst = w
            var ph = Object.assign({}, root._phase), ds = mlGuard.drones
            for (var i = 0; i < ds.length; i++) {
                var d = ds[i], before = ph[d.sysid]
                // avoidance → back on the mission (ACACT released the vehicle)
                if (before === "avoid" && d.phase === "return") root.say("acact_resume", d.sysid)
                ph[d.sysid] = d.phase
            }
            root._phase = ph
        }
    }

    // ---- pre-flight check result (the operator ran it) and fleet ready -------------------------------
    property string _pfKey: ""
    Connections {
        target: root._g ? mlGuard : null
        function onUpdated() {
            var pf = mlGuard.preflight
            if (!pf || pf.length === 0) { root._pfKey = ""; return }
            var ok = true, key = ""
            for (var i = 0; i < pf.length; i++) { ok = ok && !!pf[i].ok; key += pf[i].sysid + (pf[i].ok ? "+" : "-") }
            if (key !== root._pfKey) {
                root._pfKey = key
                root.say(ok ? "preflight_ok" : "preflight_fail")
            }
        }
    }
    property bool _ready: false
    Timer {
        interval: 2000; running: true; repeat: true
        onTriggered: {
            var vs = QGroundControl.multiVehicleManager.vehicles
            if (vs.count === 0) { root._ready = false; return }
            var all = true
            for (var i = 0; i < vs.count; i++) {
                var v = vs.get(i)
                if (v.armed || v.flying) { all = false; break }
                var s = MLReadiness.summary(v, root._g ? mlGuard.preflight : [], root._g ? mlGuard.missionCheck : ({}), root._g)
                if (s.level < 2) { all = false; break }
            }
            if (all && !root._ready) root.say("ready")
            root._ready = all
        }
    }

    // ---- multi-vehicle mission check finished without errors (after an upload or 재검증) ----------
    property string _mcTime: ""
    Connections {
        target: root._g ? mlGuard : null
        function onMissionCheckChanged() {
            var c = mlGuard.missionCheck
            if (!c || !c.time || c.time === root._mcTime) return
            root._mcTime = c.time
            if (c.vehicles && c.vehicles.length > 0 && c.errors === 0) root.say("mission_checked")
        }
    }

    // ---- demo, records ------------------------------------------------------------------------------
    Connections {
        target: typeof mlDemo !== "undefined" ? mlDemo : null
        function onActiveChanged() { root.say(mlDemo.active ? "demo_start" : "demo_end") }
    }
    property bool _rec: typeof mlRecords !== "undefined" && mlRecords.recording
    on_RecChanged: if (!_rec) say("record_saved")
}
