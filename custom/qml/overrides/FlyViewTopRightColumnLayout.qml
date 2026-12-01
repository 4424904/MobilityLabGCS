// MobilityLab GCS (v1.3.3): QGC's top-right map column (terrain download progress, camera /
// video control) — the same content as QGC's own file, but it starts below the console's
// position HUD (MLState.mapTopRightReserve) instead of underneath it, and reports its height
// (MLState.qgcTopRightHeight) so the map's right tool strip stays below it.
import QtQuick
import QtQuick.Layouts

import QGroundControl
import QGroundControl.Controls
import QGroundControl.FlyView
import QGroundControl.FlightMap

import MobilityLab.Controls

ColumnLayout {
    id: col
    spacing: ScreenTools.defaultFontPixelHeight / 2

    Item { Layout.preferredHeight: MLState.mapTopRightReserve; Layout.preferredWidth: 1; visible: MLState.mapTopRightReserve > 0 }

    TerrainProgress {
        Layout.fillWidth: true
    }

    // We use a Loader to load the photoVideoControlComponent only when we have an active vehicle and a camera manager.
    // This make it easier to implement PhotoVideoControl without having to check for the mavlink camera
    // to be null all over the place
    Loader {
        id:                 photoVideoControlLoader
        objectName:         "mlmap_qgcvideo"
        Layout.alignment:   Qt.AlignRight
        sourceComponent:    globals.activeVehicle && globals.activeVehicle.cameraManager ? photoVideoControlComponent : undefined

        property real rightEdgeCenterInset: visible ? parent.width - x : 0

        Component {
            id: photoVideoControlComponent

            PhotoVideoControl {
            }
        }
    }

    Binding { target: MLState; property: "qgcVideoPresent"; value: col.visible && !!photoVideoControlLoader.item }
    Binding { target: MLState; property: "qgcVideoWidth"; value: photoVideoControlLoader.item ? photoVideoControlLoader.width : 0 }
    Binding {
        target:   MLState
        property: "qgcTopRightHeight"
        value:    col.visible && photoVideoControlLoader.item ? photoVideoControlLoader.y + photoVideoControlLoader.height : 0
    }
}
