import QtQuick

import QGroundControl
import QGroundControl.Controls
import MobilityLab.Controls

// v1.3.42 PX4 sensor setup page: our step-by-step calibration screen (MLSensorCal) instead of QGC's
// SensorsSetup. The same SensorsComponentController drives it, so the commands to the flight controller
// are unchanged.
SetupPage {
    pageComponent: pageComponent
    Component {
        id: pageComponent
        MLSensorCal {
            width:      availableWidth
            height:     availableHeight
        }
    }
}
