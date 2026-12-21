import QtQuick

import QGroundControl

// v1.3.7 the map in use and whether it works offline, as a small chip:
//   "Esri World Satellite · 저장 지도: 화성시험장 · 온라인"
//   dot  green = map server reachable · amber = offline but a saved map covers this place
//        red = offline and no saved map here · grey = not checked yet
// Click: opens the offline maps panel (clicked()).
Rectangle {
    id: root
    property var map
    property bool compact: false
    signal clicked()
    readonly property real u: MLTheme.u
    readonly property var  _fm: QGroundControl.settingsManager.flightMapSettings
    readonly property string mapName: _fm.mapProvider.rawValue + " " + _fm.mapType.rawValue
    readonly property bool _svc: typeof mlMap !== "undefined"
    readonly property string net: !_svc ? "" : mlMap.status          // ok · error · checking · ""
    property string coverName: ""
    property bool   coverComplete: false

    function refresh() {
        var l = QGroundControl.mapEngineManager.tileSets
        var name = "", complete = false
        if (l && map) {
            for (var i = 0; i < l.count; i++) {
                var s = l.get(i)
                if (s.defaultSet || s.mapTypeStr !== mapName) continue
                if (!MLTheme.covers(s, map.center)) continue
                if (name === "" || (s.complete && !complete)) { name = s.name; complete = s.complete }
            }
        }
        coverName = name
        coverComplete = complete
    }
    Component.onCompleted: {
        if (!MLState.offlineSetsLoaded) { QGroundControl.mapEngineManager.loadTileSets(); MLState.offlineSetsLoaded = true }
        refresh()
    }
    Timer { interval: 2000; running: root.visible; repeat: true; onTriggered: root.refresh() }

    readonly property bool usable: coverName !== "" && coverComplete
    readonly property color dot: net === "ok" ? MLTheme.active
                               : net === "error" ? MLTheme.caution      // v1.3.22: not a flight emergency
                               : MLTheme.faint
    readonly property string netText: net === "ok" ? qsTr("온라인")
                                    : net === "error" ? (usable ? qsTr("오프라인 · 저장 지도 사용")
                                                        : (coverName !== "" ? qsTr("오프라인 · 저장 지도 받기 덜 됨") : qsTr("오프라인 · 이곳 저장 지도 없음")))
                                    : net === "checking" ? qsTr("확인 중") : ""

    implicitWidth: row.implicitWidth + 22 * u
    implicitHeight: 28 * u
    radius: height / 2
    color: ma.containsMouse ? MLTheme.hover : MLTheme.glassStrong
    border.color: net === "error" ? dot : MLTheme.glassEdge

    Row {
        id: row
        anchors.centerIn: parent
        spacing: 7 * root.u
        Rectangle { anchors.verticalCenter: parent.verticalCenter; width: 8 * root.u; height: width; radius: width / 2; color: root.dot }
        MLText {
            anchors.verticalCenter: parent.verticalCenter
            font.pixelSize: MLTheme.fsLabel
            color: MLTheme.label
            text: {
                var parts = []
                if (!root.compact) parts.push(root.mapName)
                if (root.coverName !== "") parts.push(qsTr("저장 지도: %1").arg(root.coverName) + (root.coverComplete ? "" : qsTr(" (받는 중)")))
                if (root.netText !== "") parts.push(root.netText)
                return parts.join("  ·  ")
            }
        }
    }
    MouseArea {
        id: ma
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: root.clicked()
    }
}
