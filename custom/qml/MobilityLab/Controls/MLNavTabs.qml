import QtQuick
import QtQuick.Controls

import QGroundControl
import QGroundControl.Controls

// v1.3.29 top-level navigation: 비행 · 미션 · 기체 · 기록·분석 · 설정.
// Same destinations and the same checks as the main menu (mainWindow.allowViewSwitch()); used in the
// fly and plan top bars and in the header of the tool views, so every screen has the same tabs.
//   mode: "full" (icon + text) · "text" · "icon" — the top bar picks the widest that fits.
Item {
    id: root
    property string current: "fly"          // fly | plan | vehicle | analyze | settings
    property string mode: "full"
    readonly property real u: MLTheme.u

    readonly property var items: [
        { k: "fly",      t: qsTr("비행"),      icon: "/MobilityLab/ui/target.svg", tip: qsTr("비행 관제 — 지도 · 기체 상태 · 명령") },
        { k: "plan",     t: qsTr("미션"),      icon: "/MobilityLab/ui/pin.svg",    tip: qsTr("미션 계획 — 경로 · 예시 미션 · 기체로 전송") },
        { k: "vehicle",  t: qsTr("기체"),      icon: "/MobilityLab/ui/cube.svg",   tip: qsTr("기체 설정 — 센서 보정 · 조종기 · 비행 모드 · 파라미터") },
        { k: "analyze",  t: qsTr("기록·분석"), icon: "/MobilityLab/ui/pulse.svg",  tip: qsTr("비행 기록 · 보고서 · FC 로그 · 정비 도구") },
        { k: "settings", t: qsTr("설정"),      icon: "/MobilityLab/ui/gear.svg",   tip: qsTr("설정 — 화면 · 음성 · 연결 · 지도 · 기록 · 고급") }
    ]

    // widths from the text alone (never from what is on screen), for the top bar's planner
    readonly property real _pad: 4 * u
    readonly property real _gap: 2 * u
    function itemW(m, i) {
        var tw = _tw[i]
        if (m === "icon") return 38 * u
        if (m === "text") return Math.ceil(tw * _small + 16 * u)
        return Math.ceil(tw + 16 * u + 6 * u + 24 * u)
    }
    function widthFor(m) {
        var w = 2 * _pad + (items.length - 1) * _gap
        for (var i = 0; i < items.length; i++) w += itemW(m, i)
        return w + (m === "full" ? 16 : 8) * u          // tray margin inside the bar cell
    }
    implicitWidth: widthFor(mode)

    TextMetrics { id: tm0; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsBody; font.weight: Font.DemiBold; text: root.items[0].t }
    TextMetrics { id: tm1; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsBody; font.weight: Font.DemiBold; text: root.items[1].t }
    TextMetrics { id: tm2; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsBody; font.weight: Font.DemiBold; text: root.items[2].t }
    TextMetrics { id: tm3; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsBody; font.weight: Font.DemiBold; text: root.items[3].t }
    TextMetrics { id: tm4; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsBody; font.weight: Font.DemiBold; text: root.items[4].t }
    readonly property var _tw: [tm0.advanceWidth, tm1.advanceWidth, tm2.advanceWidth, tm3.advanceWidth, tm4.advanceWidth]
    // v1.3.30: the text-only form uses the smaller size so the labels stay on a 1920 px bar with 2–3 vehicles
    readonly property real _small: MLTheme.fsSmall / MLTheme.fsBody

    function go(k) {
        if (k === current || typeof mainWindow === "undefined") return
        if (!mainWindow.allowViewSwitch()) return
        if (typeof mainWindow.closeIndicatorDrawer === "function") mainWindow.closeIndicatorDrawer()
        MLState.closeFloating()     // v1.3.37 no floating window left over the next tab
        switch (k) {
        case "fly":      mainWindow.showFlyView(); break
        case "plan":     mainWindow.showPlanView(); break
        case "vehicle":  mainWindow.showVehicleConfig(); break
        case "analyze":  mainWindow.showAnalyzeTool(); break
        case "settings": mainWindow.showSettingsTool(); break
        }
    }

    Rectangle {
        id: tray
        anchors.centerIn: parent
        width: root.widthFor(root.mode) - (root.mode === "full" ? 16 : 8) * u
        height: 38 * u
        radius: 9 * u
        color: MLTheme.depth ? MLTheme.wellFill : MLTheme.alpha(MLTheme.tile, 0.9)
        border.color: MLTheme.depth ? MLTheme.wellEdge : MLTheme.line
        Row {
            x: root._pad; anchors.verticalCenter: parent.verticalCenter
            spacing: root._gap
            Repeater {
                model: root.items
                Rectangle {
                    id: tab
                    readonly property bool on: root.current === modelData.k
                    objectName: "mlnav_" + modelData.k
                    width: root.itemW(root.mode, index)
                    height: 30 * u
                    radius: 7 * u
                    color: on ? "transparent" : (tMa.containsMouse ? MLTheme.hover : "transparent")
                    // selected: the same satin key as the command buttons (flat accent tint without 3D)
                    Rectangle {
                        anchors.fill: parent
                        visible: tab.on
                        radius: parent.radius
                        gradient: Gradient {
                            GradientStop { position: 0; color: MLTheme.depth ? MLTheme.tabOnTop : String(MLTheme.alpha(MLTheme.accent, 0.20)) }
                            GradientStop { position: 1; color: MLTheme.depth ? MLTheme.tabOnBottom : String(MLTheme.alpha(MLTheme.accent, 0.14)) }
                        }
                        border.color: MLTheme.depth ? MLTheme.keyEdge : MLTheme.alpha(MLTheme.accent, 0.55)
                        Rectangle { visible: MLTheme.depth; x: 1; y: 1; width: parent.width - 2; height: 1; color: "#26FFFFFF"; radius: 1 }
                    }
                    Row {
                        anchors.centerIn: parent
                        spacing: 6 * u
                        QGCColoredImage {
                            visible: root.mode !== "text"
                            anchors.verticalCenter: parent.verticalCenter
                            source: modelData.icon
                            width: 16 * u; height: width
                            sourceSize.height: height * 2
                            color: tab.on ? (MLTheme.depth ? MLTheme.bright : MLTheme.accent) : MLTheme.label
                        }
                        MLText {
                            visible: root.mode !== "icon"
                            anchors.verticalCenter: parent.verticalCenter
                            text: modelData.t
                            elide: Text.ElideNone
                            font.pixelSize: root.mode === "text" ? MLTheme.fsSmall : MLTheme.fsBody
                            font.weight: tab.on ? Font.DemiBold : Font.Medium
                            color: tab.on ? (MLTheme.depth ? MLTheme.bright : MLTheme.accent) : MLTheme.label
                        }
                    }
                    property bool _clicked: false
                    MouseArea {
                        id: tMa
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: { tab._clicked = true; root.go(modelData.k) }
                        onExited: tab._clicked = false
                    }
                    // no tooltip once clicked (the view changes under the pointer) or while this bar is hidden
                    ToolTip.visible: tMa.containsMouse && !tab._clicked && tab.visible && (root.mode === "icon" || MLState.helpTips)
                    ToolTip.delay: root.mode === "icon" ? 150 : 600
                    ToolTip.timeout: 3000
                    ToolTip.text: root.mode === "icon" ? modelData.t + " — " + modelData.tip : modelData.tip
                }
            }
        }
    }
}
