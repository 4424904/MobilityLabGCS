import QtQuick

import QGroundControl

// v1.3.15 test hook (ML_TEST_CMDFILE, CI only): the multi-vehicle field test writes numbered commands to a file
// ("<n> select <sysid>" = the operator picks that vehicle as command target, "<n> close <sysid>" = that vehicle's
// links close, as when its radio is unplugged, "<n> rccheck <sysid>" = start the transmitter check,
// "<n> params <sysid>" = log the parameter comparison, "<n> conninfo <sysid>" = log the connection info, "<n> formgo 0" = [편대 출발],
// "<n> connpanel 1|0" = open / close the connection panel). Not created at all without the environment variable.
Item {
    id: root
    property int done: 0
    Timer {
        interval: 1000; repeat: true; running: true
        onTriggered: {
            var x = new XMLHttpRequest()
            x.open("GET", "file://" + mlTestCmdFile, false)
            try { x.send() } catch (e) { return }
            var lines = String(x.responseText || "").split("\n")
            for (var i = 0; i < lines.length; i++) {
                var p = lines[i].trim().split(/\s+/)
                if (p.length < 3 || Number(p[0]) <= root.done) continue
                root.done = Number(p[0])
                if (p[1] === "conninfo") {      // v1.3.17: log the connection info (vehicle 0 = problems / PC only)
                    mlConnInfo.refresh()
                    console.log("MLCONNINFO " + p[2] + " " + JSON.stringify({ vehicle: mlConnInfo.vehicle(Number(p[2])), problems: mlConnInfo.problems, links: mlConnInfo.links }))
                    continue
                }
                // v1.3.19: "<n> tpl <id> <sysids,> [scale] [baseAlt] [altStep]" preview log, "tplsend" send it, "tplopen 1|0",
                // "status <sysid>", "brief 0"
                if (p[1] === "tpl" || p[1] === "tplsend") {
                    var ids = p[3] ? p[3].split(",").map(Number) : []
                    var prm = { scale: p[4] ? Number(p[4]) : 1, baseAlt: p[5] ? Number(p[5]) : 12, altStep: p[6] ? Number(p[6]) : 4, speed: 3, heading: 0 }
                    if (p[1] === "tpl") console.log("MLTPL " + p[2] + " " + JSON.stringify(mlMissionTpl.preview(p[2], prm, ids)))
                    else console.log("MLTPLSEND " + p[2] + " " + mlMissionTpl.send(p[2], prm, ids))
                    continue
                }
                if (p[1] === "formgo") { console.log("MLFORMGO " + mlMissionTpl.formationGo() + " " + JSON.stringify(mlMissionTpl.formationState())); continue }
                if (p[1] === "tplopen") { MLState.missionTplOpen = Number(p[2]) > 0; continue }
                if (p[1] === "tplstart") {         // the panel's two-press "미션 시작", as the operator would
                    var sid = p[2].split(",").map(Number)
                    console.log("MLTPLSTART " + p[2])
                    for (var q = 0; q < sid.length; q++) { var vv = QGroundControl.multiVehicleManager.getVehicleById(sid[q]); if (vv && mlMissionTpl.holdsSent(sid[q])) vv.startMission() }
                    continue
                }
                if (p[1] === "pos") {              // "<n> pos 1,2": positions for the formation check
                    var pid = p[2].split(",").map(Number)
                    for (var w = 0; w < pid.length; w++) {
                        var pv = QGroundControl.multiVehicleManager.getVehicleById(pid[w])
                        if (pv) console.log("MLPOS " + pid[w] + " " + pv.coordinate.latitude.toFixed(7) + " " + pv.coordinate.longitude.toFixed(7) + " " + Number(pv.altitudeRelative.rawValue).toFixed(1))
                    }
                    continue
                }
                // v1.3.33 layout checks: demo-only faults ("<n> demobatt <sysid> <pct>", "<n> democut <sysid> 1|0")
                if (p[1] === "demobatt" && typeof mlDemo !== "undefined" && mlDemo.active) { mlDemo.setBattery(Number(p[2]), Number(p[3])); continue }
                if (p[1] === "democut" && typeof mlDemo !== "undefined" && mlDemo.active) { mlDemo.setLinkCut(Number(p[2]), Number(p[3]) > 0); continue }
                // v1.3.34: "<n> capture shot 0", "<n> capture rec 1|0" (the main window)
                if (p[1] === "capture" && typeof mlCapture !== "undefined") {
                    if (p[2] === "shot") console.log("MLCAPTURE shot " + mlCapture.screenshot(mainWindow) + " " + mlCapture.error)
                    else if (p[2] === "rec" && Number(p[3]) > 0) console.log("MLCAPTURE rec start " + mlCapture.startRecording(mainWindow) + " " + mlCapture.error)
                    else if (p[2] === "rec") mlCapture.stopRecording()
                    continue
                }
                // v1.3.42 sensor calibration: "<n> calfail 0" (demo: fail the running one), "<n> cal <gyro|accel|mag|level|airspeed>"
                // (as if the operator pressed start on the calibration screen)
                if (p[1] === "calfail" && typeof mlDemo !== "undefined" && mlDemo.active) { mlDemo.calFail(); continue }
                if (p[1] === "cal") { MLState.calTestRequested(p[2] || ""); continue }
                if (p[1] === "ledger") { MLState.ledgerTestRequested(p[2] || ""); continue }   // v1.3.40: as if a record just ended
                if (p[1] === "status") { MLState.statusRequested(Number(p[2])); continue }
                if (p[1] === "brief") { MLState.briefRequested(); continue }
                if (p[1] === "connpanel") { MLState.connInfoOpen = Number(p[2]) > 0; continue }
                var v = QGroundControl.multiVehicleManager.getVehicleById(Number(p[2]))
                console.log("MLTESTCMD " + p[1] + " " + p[2] + (v ? "" : " (no such vehicle)"))
                if (!v) continue
                if (p[1] === "select") QGroundControl.multiVehicleManager.activeVehicle = v
                else if (p[1] === "close") v.closeVehicle()
                else if (p[1] === "rccheck") MLState.rcCheckRequested(v.id)
                else if (p[1] === "params") console.log("MLPARAMS " + JSON.stringify(mlLinkWatch.paramTable()))
            }
        }
    }
}
