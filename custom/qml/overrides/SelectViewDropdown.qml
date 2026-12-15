// MobilityLab GCS (v1.3.4): main menu (logo) in the MobilityLab style. Same destinations and checks as
// QGC v5.1.5's SelectViewDropdown (fly, plan, analyze, vehicle setup, app settings, close; view switches
// go through mainWindow.allowViewSwitch(); close goes through the window close checks).
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import QGroundControl
import QGroundControl.Controls

import MobilityLab.Controls

ToolIndicatorPage {
    id: root

    contentComponent: Component {
      Item {
        implicitWidth: menu.width
        implicitHeight: menu.implicitHeight
        // QGC's drawer background is 85 % opaque; the menu gets a solid one so the map does not show through
        Rectangle {
            anchors.fill: parent
            anchors.margins: -ScreenTools.defaultFontPixelHeight / 2
            radius: 8 * MLTheme.u
            color: MLTheme.panelSolid
            border.color: MLTheme.line
        }
        Column {
            id: menu
            readonly property real u: MLTheme.u
            width: 540 * u
            spacing: 10 * u

            function go(fn) {
                if (mainWindow.allowViewSwitch()) {
                    mainWindow.closeIndicatorDrawer()
                    fn()
                }
            }

            Row {
                spacing: 10 * menu.u
                Image {
                    anchors.verticalCenter: parent.verticalCenter
                    source: "/MobilityLab/logo.svg"
                    height: 20 * menu.u; width: height * 1.4
                    sourceSize.height: height * 2
                    fillMode: Image.PreserveAspectFit
                }
                MLText { anchors.verticalCenter: parent.verticalCenter; text: "MOBILITY LAB GCS"; font.pixelSize: MLTheme.fsBody; font.weight: Font.DemiBold; font.letterSpacing: 2 * menu.u; color: MLTheme.bright }
            }

            Grid {
                columns: 2
                spacing: 8 * menu.u
                Repeater {
                    model: [
                        { key: "fly",       name: "toolbar_viewFly",       t: qsTr("비행 관제"),   d: qsTr("지도 · 기체 상태 · 명령"),        icon: "/MobilityLab/ui/target.svg",  show: true },
                        { key: "plan",      name: "toolbar_viewPlan",      t: qsTr("미션 계획"),   d: qsTr("경로 만들기 · 저장 · 기체로 전송"), icon: "/MobilityLab/ui/pin.svg",     show: true },
                        { key: "configure", name: "toolbar_viewConfigure", t: qsTr("기체 설정"),   d: qsTr("센서 보정 · 비행 모드 · 모터"),   icon: "/MobilityLab/ui/cube.svg",    show: true },
                        { key: "params",    name: "toolbar_viewParams",    t: qsTr("파라미터"),    d: QGroundControl.multiVehicleManager.parameterReadyVehicleAvailable ? qsTr("FC 설정값 검색 · 변경") : qsTr("기체 연결 · 파라미터 수신 후 열림"), icon: "/MobilityLab/ui/layers.svg", show: true, on: QGroundControl.multiVehicleManager.parameterReadyVehicleAvailable },
                        { key: "console",   name: "toolbar_viewConsole",   t: qsTr("MAV 콘솔"),    d: QGroundControl.multiVehicleManager.activeVehicle ? qsTr("FC 명령 콘솔 (nsh · MAVLink)") : qsTr("기체 연결 후 열림"), icon: "/MobilityLab/ui/console.svg", show: true, on: !!QGroundControl.multiVehicleManager.activeVehicle },
                        { key: "analyze",   name: "toolbar_viewAnalyze",   t: qsTr("비행 분석"),   d: qsTr("로그 다운로드 · 진동 · 검사"),     icon: "/MobilityLab/ui/pulse.svg",   show: true },
                        { key: "settings",  name: "toolbar_viewSettings",  t: qsTr("앱 설정"),     d: qsTr("연결 · 지도 · 단위 · 화면"),       icon: "/MobilityLab/ui/gear.svg",    show: !QGroundControl.corePlugin.options.combineSettingsAndSetup },
                        { key: "close",     name: "toolbar_viewClose",     t: qsTr("프로그램 종료"), d: qsTr("저장 안 된 미션 확인 후 종료"), icon: "/MobilityLab/ui/close.svg", show: true }
                    ]
                    Rectangle {
                        objectName: modelData.name
                        visible: modelData.show
                        opacity: modelData.on === false ? 0.45 : 1
                        width: (menu.width - 8 * menu.u) / 2
                        height: 64 * menu.u
                        radius: 8 * menu.u
                        color: ma.pressed ? MLTheme.pressed : (ma.containsMouse ? MLTheme.hover : MLTheme.tile)
                        border.color: ma.containsMouse ? MLTheme.alpha(modelData.key === "close" ? MLTheme.warning : MLTheme.accent, 0.6) : MLTheme.line
                        Row {
                            x: 12 * menu.u
                            anchors.verticalCenter: parent.verticalCenter
                            spacing: 12 * menu.u
                            QGCColoredImage {
                                anchors.verticalCenter: parent.verticalCenter
                                source: modelData.icon
                                width: 24 * menu.u; height: width
                                sourceSize.height: height * 2
                                color: modelData.key === "close" ? MLTheme.warning : MLTheme.accent
                            }
                            Column {
                                anchors.verticalCenter: parent.verticalCenter
                                width: (menu.width - 8 * menu.u) / 2 - 60 * menu.u
                                MLText { text: modelData.t; font.pixelSize: MLTheme.fsBody; font.weight: Font.DemiBold; color: MLTheme.text; width: parent.width; elide: Text.ElideRight }
                                MLText { text: modelData.d; font.pixelSize: MLTheme.fsLabel; color: MLTheme.dim; width: parent.width; elide: Text.ElideRight }
                            }
                        }
                        MouseArea {
                            id: ma
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: {
                                if (modelData.on === false) return      // needs a connected vehicle (the subtitle says so)
                                switch (modelData.key) {
                                case "fly":       menu.go(function() { mainWindow.showFlyView() }); break
                                case "plan":      menu.go(function() { mainWindow.showPlanView() }); break
                                case "analyze":   menu.go(function() { mainWindow.showAnalyzeTool() }); break
                                case "configure": menu.go(function() { mainWindow.showVehicleConfig() }); break
                                case "params":    menu.go(function() { mainWindow.showVehicleConfigParametersPage() }); break
                                case "console":   menu.go(function() { if (mainWindow.showAnalyzePage) mainWindow.showAnalyzePage("MAVLinkConsole"); else mainWindow.showAnalyzeTool() }); break
                                case "settings":  menu.go(function() { mainWindow.showSettingsTool() }); break
                                case "close":     menu.go(function() { mainWindow.close() }); break
                                }
                            }
                        }
                    }
                }
            }

            Rectangle { width: parent.width; height: 1; color: MLTheme.line }

            Item {
                width: parent.width
                height: verText.implicitHeight
                MLText {
                    id: verText
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    text: "MobilityLab GCS " + (typeof mlVersion !== "undefined" ? "v" + mlVersion : "") + "  ·  QGroundControl " + QGroundControl.qgcVersion
                    font.pixelSize: MLTheme.fsLabel; color: MLTheme.faint
                    wrapMode: Text.WrapAnywhere
                }
                // as in QGC: Shift-click (or press and hold on touch screens) switches the advanced UI
                MouseArea {
                    anchors.fill: parent
                    onClicked: (mouse) => {
                        if (mouse.modifiers & Qt.ControlModifier) {
                            QGroundControl.corePlugin.showTouchAreas = !QGroundControl.corePlugin.showTouchAreas
                        } else if (mouse.modifiers & Qt.ShiftModifier) {
                            mainWindow.closeIndicatorDrawer()
                            QGroundControl.corePlugin.showAdvancedUI = !QGroundControl.corePlugin.showAdvancedUI
                        }
                    }
                }
            }
        }
      }
    }
}
