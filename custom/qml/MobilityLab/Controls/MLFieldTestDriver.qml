import QtQuick

import QGroundControl

// v1.3.1 CI field-style test (ML_TEST_FIELD=1, tools/ci_sitl.sh field): while SITL vehicles connect, drop
// and change modes, the operator side keeps working — Plan view ↔ Fly view, mission built, edited, undone,
// saved and cleared through the same functions the buttons use. Nothing is sent to a vehicle.
Item {
    id: root
    property int cycle: 0
    property int step: 0
    // "start-end" seconds: the operator's Disconnect (Vehicle.closeVehicle) every other cycle in that window —
    // the vehicle object is deleted and comes back through QGC's auto-connect
    readonly property var disc: typeof mlTestFieldDisconnect !== "undefined" && mlTestFieldDisconnect !== "" ? mlTestFieldDisconnect.split("-").map(Number) : []
    property real t0: Date.now()
    readonly property var ops: [
        "fieldClear", "fieldAdd", "fieldAlt", "fieldReturn:land", "fieldMove", "fieldUndo", "fieldRedo",
        "fieldReturn:rtl", "fieldAdd", "fieldDelete", "fieldContinuous:1", "fieldContinuous:0",
        "fieldSave:/tmp/ml_field_test.plan"
    ]
    Timer {
        interval: 1500; repeat: true; running: true
        onTriggered: {
            if (typeof mainWindow === "undefined") return
            // 0: Plan view; 1..n: operations; then Fly view for a while
            if (root.step === 0) {
                mainWindow.showPlanView()
                console.log("MLFIELD cycle " + root.cycle + " plan view")
            } else if (root.step <= root.ops.length) {
                MLState.tourSet("planEdit", root.ops[root.step - 1])
            } else if (root.step === root.ops.length + 1) {
                mainWindow.showFlyView()
                console.log("MLFIELD cycle " + root.cycle + " fly view")
            } else if (root.step === root.ops.length + 6 && root.disc.length === 2 && root.cycle % 2 === 0) {
                var el = (Date.now() - root.t0) / 1000
                if (el >= root.disc[0] && el <= root.disc[1]) {
                    var vs = QGroundControl.multiVehicleManager.vehicles
                    for (var i = vs.count - 1; i >= 0; i--) {
                        var v = vs.get(i)
                        console.log("MLFIELD disconnect vehicle " + v.id + " at " + el.toFixed(0) + " s")
                        v.closeVehicle()
                    }
                }
            } else if (root.step >= root.ops.length + 12) {
                root.step = -1
                root.cycle++
            }
            root.step++
        }
    }
}
