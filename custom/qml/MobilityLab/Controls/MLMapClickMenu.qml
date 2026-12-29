import QtQuick
import QtQuick.Controls

import QGroundControl

// v1.3.41 what can be done at a clicked point of the fly-view map (replaces QGC's grey button panel; the
// actions themselves are still QGC's guided actions, run by FlyViewMap — patch 0013 — with the same
// confirmations as before). The command target is named on every line, so it is clear which vehicle moves.
Popup {
    id: root
    property var mapClickCoord
    property rect clickRect: Qt.rect(0, 0, 0, 0)
    property var guided: null
    readonly property real u: MLTheme.u
    readonly property var veh: QGroundControl.multiVehicleManager.activeVehicle
    readonly property string who: veh ? MLTheme.uavName(veh.id) : ""

    signal gotoPicked()
    signal orbitPicked()
    signal roiPicked()
    signal homePicked()
    signal originPicked()
    signal headingPicked()

    parent: Overlay.overlay
    x: Math.max(6 * u, Math.min(clickRect.x + 14 * u, (parent ? parent.width : 1000) - width - 6 * u))
    y: Math.max(6 * u, Math.min(clickRect.y - 20 * u, (parent ? parent.height : 800) - height - 6 * u))
    width: 270 * u
    padding: 6 * u
    contentHeight: col.implicitHeight     // two children (copy helper + list): the popup cannot size itself
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside
    onClosed: destroy()
    background: Rectangle { color: MLTheme.panelSolid; radius: 10 * root.u; border.color: MLTheme.lineStrong }

    component Opt: Rectangle {
        id: o
        property string glyph
        property string title
        property string sub
        property color tone: MLTheme.text
        signal picked()
        width: col.width; height: Math.max(40 * root.u, tc.implicitHeight + 12 * root.u); radius: 6 * root.u
        color: oma.containsMouse ? MLTheme.hover : "transparent"
        Rectangle {
            id: ic
            x: 8 * root.u; anchors.verticalCenter: parent.verticalCenter
            width: 26 * root.u; height: width; radius: 6 * root.u; color: MLTheme.tile
            MLText { anchors.centerIn: parent; text: o.glyph; color: o.tone; font.pixelSize: MLTheme.fsBody }
        }
        Column {
            id: tc
            anchors.left: ic.right; anchors.leftMargin: 10 * root.u; anchors.right: parent.right; anchors.rightMargin: 8 * root.u
            anchors.verticalCenter: parent.verticalCenter
            MLText { width: parent.width; text: o.title; color: o.tone; wrapMode: Text.WordWrap }
            MLText { visible: o.sub !== ""; width: parent.width; wrapMode: Text.WordWrap; text: o.sub; color: MLTheme.dim; font.pixelSize: MLTheme.fsLabel }
        }
        MouseArea { id: oma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: { root.close(); o.picked() } }
    }

    TextEdit { id: clipEdit; visible: false }
    Column {
        id: col
        width: root.availableWidth
        spacing: 1 * root.u
        Row {
            leftPadding: 8 * root.u; bottomPadding: 4 * root.u; topPadding: 2 * root.u; spacing: 8 * root.u
            Text {
                text: root.mapClickCoord ? root.mapClickCoord.latitude.toFixed(6) + ", " + root.mapClickCoord.longitude.toFixed(6) : ""
                color: MLTheme.dim; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsLabel
                anchors.verticalCenter: parent.verticalCenter
            }
            MLText {
                text: qsTr("복사"); color: MLTheme.accent; font.pixelSize: MLTheme.fsLabel
                anchors.verticalCenter: parent.verticalCenter
                MouseArea {
                    anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                    onClicked: {
                        if (!root.mapClickCoord) return
                        clipEdit.text = root.mapClickCoord.latitude.toFixed(7) + ", " + root.mapClickCoord.longitude.toFixed(7)
                        clipEdit.selectAll(); clipEdit.copy(); parent.text = qsTr("복사됨")
                    }
                }
            }
        }
        Opt { visible: !!root.guided && root.guided.showGotoLocation; glyph: "➜"; title: qsTr("여기로 이동"); sub: qsTr("%1 · 지금 고도 유지 · 확인 후 실행").arg(root.who); onPicked: root.gotoPicked() }
        Opt { visible: !!root.guided && root.guided.showOrbit; glyph: "◌"; title: qsTr("여기를 중심으로 선회"); sub: qsTr("%1 · 반지름을 정한 뒤 확인").arg(root.who); onPicked: root.orbitPicked() }
        Opt { visible: !!root.guided && root.guided.showChangeHeading; glyph: "◎"; title: qsTr("기수를 이쪽으로"); sub: root.who; onPicked: root.headingPicked() }
        Opt { visible: !!root.guided && root.guided.showROI; glyph: "⌖"; title: qsTr("관심 지점(카메라·기수가 바라볼 곳)"); sub: root.who; onPicked: root.roiPicked() }
        Rectangle { visible: !!root.guided && (root.guided.showSetHome || root.guided.showSetEstimatorOrigin); width: col.width; height: 1; color: MLTheme.line }
        Opt { visible: !!root.guided && root.guided.showSetHome; glyph: "⌂"; tone: MLTheme.caution; title: qsTr("홈 위치를 여기로"); sub: qsTr("%1 · 복귀(RTL) 목적지가 바뀝니다").arg(root.who); onPicked: root.homePicked() }
        Opt { visible: !!root.guided && root.guided.showSetEstimatorOrigin; glyph: "⊕"; tone: MLTheme.caution; title: qsTr("위치 기준점을 여기로"); sub: qsTr("GPS 없이 날 때만 — 잘못 쓰면 위치가 어긋납니다"); onPicked: root.originPicked() }
    }
}
