import QtQuick
import QtQuick.Controls
import QtPositioning

import QGroundControl

// v1.3.23 미션 계획 창의 [예시 미션]: put one of the 1-vehicle example missions into the plan editor as ordinary
// mission items (takeoff → waypoints → above home → land), around the planned home position, so the operator can
// move points, change heights and upload as usual. Nothing is sent to a vehicle from here.
// An existing plan is replaced only after a second press (the button says so).
Rectangle {
    id: root

    property var missionController
    property var planMasterController
    property var map
    signal loaded()

    readonly property real u: MLTheme.u
    readonly property bool have: typeof mlMissionTpl !== "undefined" && mlMissionTpl !== null
    readonly property bool planHasItems: missionController && missionController.visualItems ? missionController.visualItems.count > 1 : false
    property string tplId: ""
    property real scale: 1
    property real baseAlt: 12
    property real speed: 3
    property real heading: 0
    property string result: ""
    property bool resultOk: true

    width: 380 * u
    height: col.implicitHeight + 24 * u
    radius: MLTheme.panelRadius
    color: MLTheme.panelSolid      // v1.3.37 opaque: the plan underneath used to show through
    border.color: MLTheme.glassEdge
    visible: false

    function open() { result = ""; var l = have ? mlMissionTpl.templates(1) : []; if (!l.some(function(t) { return t.id === tplId })) tplId = l.length ? l[0].id : ""; visible = true }
    function close() { visible = false }
    function home() {
        var h = missionController ? missionController.plannedHomePosition : null
        if (h && h.isValid) return h
        return map ? map.center : QGroundControl.flightMapPosition
    }
    function load() {
        if (!have || tplId === "") return
        // v1.3.37 a copy: the planned home read back after removeAll() was empty (NaN) and loading crashed the program
        var h0 = home()
        var h = QtPositioning.coordinate(h0.latitude, h0.longitude, h0.altitude)
        if (!h.isValid) { resultOk = false; result = qsTr("홈 위치가 없어 넣을 수 없습니다 — 지도에서 홈 위치를 정하세요"); return }
        if (planHasItems && planMasterController) planMasterController.removeAll()
        if (missionController) missionController.setHomePosition(h)
        var r = mlMissionTpl.loadToPlan(missionController, tplId, { scale: scale, baseAlt: baseAlt, speed: speed, heading: heading },
                                        h.latitude, h.longitude)
        resultOk = !!r.ok
        result = r.ok ? qsTr("계획에 %1개 항목을 넣었습니다 — 가운데 ✥ 손잡이로 옮기고 ↻ 손잡이로 방향을 돌린 뒤 [업로드]하세요").arg(r.count)
                        + ((r.warnings || []).length ? "\n⚠ " + r.warnings.join("\n⚠ ") : "")
                      : (r.errors || []).join(" · ")
        if (r.ok) loaded()
    }

    MouseArea { anchors.fill: parent; onWheel: (wheel) => wheel.accepted = true }     // v1.3.38 the mouse wheel stays here (it moved the map behind)     // keep clicks off the map

    component Seg: Row {
        id: seg
        property string title
        property var options: []
        property real value
        signal picked(real v)
        spacing: 4 * root.u
        MLText { width: 64 * root.u; anchors.verticalCenter: parent.verticalCenter; text: seg.title; color: MLTheme.dim; font.pixelSize: MLTheme.fsSmall }
        Repeater {
            model: seg.options
            MLIconButton { size: 24 * root.u; label: modelData.t; checked: seg.value === modelData.v; onClicked: seg.picked(modelData.v) }
        }
    }

    Column {
        id: col
        x: 12 * u; y: 12 * u
        width: parent.width - 24 * u
        spacing: 8 * u

        Item {
            width: parent.width; height: 26 * u
            MLText { anchors.verticalCenter: parent.verticalCenter; text: qsTr("예시 미션 — 1대"); font.pixelSize: MLTheme.fsBody; font.weight: Font.DemiBold }
            MLIconButton { anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; size: 24 * u; label: "✕"; onClicked: root.close() }
        }
        MLText {
            width: parent.width; wrapMode: Text.WordWrap; color: MLTheme.dim; font.pixelSize: MLTheme.fsSmall
            text: qsTr("계획된 홈 위치를 중심으로 계획에 넣습니다. 2~4대 편대 미션은 비행 화면의 [예시 미션]에서 보냅니다.")
        }
        ListView {
            id: list
            width: parent.width; height: Math.min(contentHeight, 220 * u); clip: true
            model: root.have && root.visible ? mlMissionTpl.templates(1) : []
            delegate: Rectangle {
                width: list.width; height: 40 * root.u; radius: 6 * root.u
                color: root.tplId === modelData.id ? MLTheme.alpha(MLTheme.accent, 0.16) : "transparent"
                border.color: root.tplId === modelData.id ? MLTheme.accent : "transparent"
                Column {
                    x: 8 * root.u; anchors.verticalCenter: parent.verticalCenter
                    MLText { text: modelData.title; font.pixelSize: MLTheme.fsSmall; font.weight: Font.DemiBold }
                    MLText { text: modelData.desc; width: list.width - 16 * root.u; elide: Text.ElideRight; color: MLTheme.dim; font.pixelSize: MLTheme.fsSmall }
                }
                MouseArea { anchors.fill: parent; onClicked: { root.tplId = modelData.id; root.result = "" } }
            }
        }
        Seg { title: qsTr("크기"); value: root.scale; options: [{ v: 0.5, t: "×0.5" }, { v: 1, t: "×1" }, { v: 1.5, t: "×1.5" }, { v: 2, t: "×2" }]; onPicked: (v) => root.scale = v }
        Seg { title: qsTr("고도"); value: root.baseAlt; options: [{ v: 5, t: "5 m" }, { v: 8, t: "8 m" }, { v: 12, t: "12 m" }, { v: 15, t: "15 m" }, { v: 20, t: "20 m" }]; onPicked: (v) => root.baseAlt = v }
        Seg { title: qsTr("속도"); value: root.speed; options: [{ v: 2, t: "2 m/s" }, { v: 3, t: "3 m/s" }, { v: 5, t: "5 m/s" }]; onPicked: (v) => root.speed = v }
        Seg { title: qsTr("방향"); value: root.heading; options: [{ v: 0, t: qsTr("북") }, { v: 90, t: qsTr("동") }, { v: 180, t: qsTr("남") }, { v: 270, t: qsTr("서") }]; onPicked: (v) => root.heading = v }
        MLCommandButton {
            width: parent.width
            compact: true
            twoStep: root.planHasItems
            tone: root.planHasItems ? "caution" : "normal"
            text: root.planHasItems ? qsTr("기존 계획 지우고 넣기") : qsTr("계획에 넣기")
            available: root.have && root.tplId !== ""
            disabledReason: qsTr("예시를 고르세요")
            onClicked: root.load()
        }
        MLText {
            visible: root.result !== ""
            width: parent.width; wrapMode: Text.WordWrap; font.pixelSize: MLTheme.fsSmall
            color: root.resultOk ? MLTheme.active : MLTheme.warning
            text: root.result
        }
    }

    MLPanelChrome { radius: parent.radius }   // v1.3.26 premium glass finish (flat look when 3D effects are off)
}
