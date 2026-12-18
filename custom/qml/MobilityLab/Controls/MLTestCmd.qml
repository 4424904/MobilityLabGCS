import QtQuick

import QGroundControl

// v1.3.15 test hook (ML_TEST_CMDFILE, CI only): the multi-vehicle field test writes numbered commands to a file
// ("<n> select <sysid>" = the operator picks that vehicle as command target, "<n> close <sysid>" = that vehicle's
// links close, as when its radio is unplugged, "<n> rccheck <sysid>" = start the transmitter check,
// "<n> params <sysid>" = log the parameter comparison, "<n> conninfo <sysid>" = log the connection info,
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
