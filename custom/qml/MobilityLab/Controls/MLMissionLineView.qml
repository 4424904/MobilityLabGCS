import QtQuick
import QtLocation
import QtPositioning

import QGroundControl

/// MobilityLab: QGC's MissionLineView with the line in the colour of the vehicle being planned
/// (red where the leg collides with terrain, as upstream).
MapItemView {
    property bool showSpecialVisual: false
    property color lineColor: QGroundControl.globalPalette.mapMissionTrajectory
    delegate: MapPolyline {
        line.width: 4
        // Note: Special visuals for ROI are hacked out for now since they are not working correctly
        line.color: _terrainCollision ?
                        "red" :
                        (false/*showSpecialVisual*/ ? "green" : lineColor)
        z:          QGroundControl.zOrderWaypointLines
        path:       _calcMissionLinePath()

        property bool _terrainCollision:    object && object.terrainCollision
        property bool _showSpecialVisual:   Boolean(object && showSpecialVisual && object.specialVisual)

        readonly property real _maxSegmentLengthM: 50000 // 50 km

        function _calcMissionLinePath() {
            if (!object || !object.coordinate1.isValid || !object.coordinate2.isValid) {
                return []
            }

            var coord1 = object.coordinate1
            var coord2 = object.coordinate2

            var distance = coord1.distanceTo(coord2)
            if (distance <= _maxSegmentLengthM) {
                return [coord1, coord2]
            }

            // For longer distances, draw great circle path
            var pathPoints = [coord1]
            var numSegments = Math.ceil(distance / _maxSegmentLengthM)

            for (var i = 1; i < numSegments; i++) {
                var segmentDist = (i * distance) / numSegments
                var interpolatedCoord = coord1.atDistanceAndAzimuth(segmentDist, coord1.azimuthTo(coord2))
                pathPoints.push(interpolatedCoord)
            }

            pathPoints.push(coord2)
            return pathPoints
        }
    }
}
