// MobilityLab GCS: slim tool strip. Takeoff / Land / RTL / Pause live in the bottom command bar,
// so they are removed here to avoid two places doing the same thing. v1.3.28: no gripper button (not used).
// v1.3.35: no QGC "3D 보기" button — the 3D view opens from the map tools (3D) and closes from its own bar.
import QtQml.Models

import QGroundControl
import QGroundControl.Controls
import QGroundControl.FlyView

ToolStripActionList {
    id: _root

    signal displayPreFlightChecklist

    model: [
        PreFlightCheckListShowAction { onTriggered: displayPreFlightChecklist() },
        FlyViewAdditionalActionsButton { }
    ]
}
