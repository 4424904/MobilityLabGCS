// MobilityLab GCS v1.3.30: 기체 tab — readiness board in place of QGC's setup summary.
//
//   [ UAV 01 준비 상태 · PX4 1.16.2 · counts ]           [ 다음 할 일 ]
//   [ banners: 시동 · 진행 중 ]                           [ 1  센서   (먼저: …) ]
//   [ cards: 이름 · 상태 · QGC summary · 열기 › ]         [ autopilot notes     ]
//
// Every state comes from the autopilot plugin of the FC (requiresSetup, setupComplete, setupSource,
// prerequisiteSetup) and every value inside a card is QGC's own summary of the FC parameters. Nothing
// is assumed: a component whose state the plugin cannot report is shown as 미확인. The counts in the
// header are counted from the same function as the cards. Nothing here writes a parameter.
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

import QGroundControl
import QGroundControl.Controls

import MobilityLab.Controls

Rectangle {
    id: board
    anchors.fill: parent
    color: "transparent"
    readonly property real u: MLTheme.u

    readonly property var  _v:      QGroundControl.multiVehicleManager.activeVehicle
    readonly property var  _ap:     _v ? _v.autopilotPlugin : null
    readonly property var  _comps:  _ap ? _ap.vehicleComponents : []
    readonly property bool _armed:  !!_v && _v.armed
    readonly property bool _flying: !!_v && _v.flying
    readonly property string _busy: typeof globals !== "undefined" ? globals.navigationBlockedReason : ""

    // ok · todo · unknown · optional · na
    function state(c) {
        if (!c) return "unknown"
        var hasPage = c.setupSource.toString() !== ""
        if (c.requiresSetup) return hasPage ? (c.setupComplete ? "ok" : "todo") : "unknown"
        return hasPage ? "optional" : "na"
    }
    readonly property var _names: ({ ok: qsTr("완료"), todo: qsTr("확인 필요"), unknown: qsTr("미확인"), optional: qsTr("선택 설정"), na: qsTr("해당 없음") })
    function tone(s) { return s === "ok" ? MLTheme.active : (s === "todo" ? MLTheme.caution : MLTheme.dim) }
    readonly property var _count: {
        var n = { ok: 0, todo: 0, unknown: 0, optional: 0, na: 0, req: 0 }
        for (var i = 0; i < _comps.length; i++) {
            var s = state(_comps[i]); n[s]++
            if (_comps[i].requiresSetup) n.req++
        }
        return n
    }
    readonly property var _todo: _comps.filter(function(c) { return state(c) === "todo" })

    function open(c) {
        if (!c || c.setupSource.toString() === "") return
        if (typeof vehicleConfigView !== "undefined" && vehicleConfigView.showVehicleComponentPanel) vehicleConfigView.showVehicleComponentPanel(c)
        else if (typeof setupView !== "undefined" && setupView.showVehicleComponentPanel) setupView.showVehicleComponentPanel(c)
    }
    readonly property string _fw: {
        if (!_v) return ""
        var t = _v.px4Firmware ? "PX4" : (_v.apmFirmware ? "ArduPilot" : qsTr("기타 펌웨어"))
        var ver = (_v.firmwareMajorVersion >= 0) ? " " + _v.firmwareMajorVersion + "." + _v.firmwareMinorVersion + "." + _v.firmwarePatchVersion : ""
        return t + ver
    }

    component Chip: Rectangle {
        property string s
        property string label
        property color  tc: MLTheme.dim
        width: chipT.implicitWidth + 20 * MLTheme.u; height: 24 * MLTheme.u; radius: 12 * MLTheme.u
        color: MLTheme.alpha(tc, s === "ok" || s === "todo" ? 0.14 : 0.10)
        border.color: MLTheme.alpha(tc, 0.45)
        MLText { id: chipT; anchors.centerIn: parent; text: (s === "ok" ? "✓ " : "") + label; color: tc; font.pixelSize: MLTheme.fsLabel; font.weight: Font.DemiBold; elide: Text.ElideNone }
    }

    // ---- right: 다음 할 일 -------------------------------------------------------------------------
    Rectangle {
        id: guide
        visible: board.width > 1000 * u
        anchors.right: parent.right; anchors.top: parent.top; anchors.bottom: parent.bottom
        anchors.margins: 12 * u
        width: visible ? 340 * u : 0
        radius: MLTheme.panelRadius; color: MLTheme.panelSolid; border.color: MLTheme.line
        MLPanelChrome { radius: parent.radius }
        Flickable {
            anchors.fill: parent; anchors.margins: 18 * u
            contentHeight: gCol.implicitHeight; clip: true; boundsBehavior: Flickable.StopAtBounds
            Column {
                id: gCol
                width: parent.width; spacing: 10 * u
                MLText { text: qsTr("다음 할 일"); font.pixelSize: MLTheme.fsTitle; font.weight: Font.DemiBold; color: MLTheme.bright }
                MLText {
                    width: parent.width; wrapMode: Text.WordWrap; color: MLTheme.dim; font.pixelSize: MLTheme.fsSmall
                    text: board._todo.length === 0
                          ? (board._count.unknown > 0 ? qsTr("필수 항목은 모두 완료로 보고되었습니다. 미확인 항목은 기체 설정 규칙으로 판정할 수 없으니 직접 확인하세요.")
                                                      : qsTr("FC가 필수 설정을 모두 완료로 보고했습니다. 비행 전 점검은 비행 화면의 '비행 준비'에서 하세요."))
                          : qsTr("FC가 아직 완료로 보고하지 않은 필수 설정입니다. 위에서부터 차례로 여세요.")
                }
                Repeater {
                    model: board._todo
                    Rectangle {
                        readonly property string pre: board._ap ? board._ap.prerequisiteSetup(modelData) : ""
                        width: gCol.width; height: tCol.implicitHeight + 22 * u; radius: 9 * u
                        color: index === 0 ? MLTheme.alpha(MLTheme.caution, 0.10) : MLTheme.tile
                        border.color: index === 0 ? MLTheme.alpha(MLTheme.caution, 0.45) : MLTheme.line
                        Rectangle {
                            x: 12 * u; y: 12 * u; width: 24 * u; height: width; radius: width / 2
                            color: "transparent"; border.color: index === 0 ? MLTheme.caution : MLTheme.line
                            MLText { anchors.centerIn: parent; text: String(index + 1); font.pixelSize: MLTheme.fsLabel; font.weight: Font.DemiBold; color: index === 0 ? MLTheme.caution : MLTheme.label; elide: Text.ElideNone }
                        }
                        Column {
                            id: tCol
                            x: 46 * u; y: 11 * u; width: parent.width - 58 * u; spacing: 2 * u
                            MLText { width: parent.width; text: modelData.name; font.pixelSize: MLTheme.fsBody; font.weight: Font.DemiBold; color: MLTheme.text }
                            MLText { visible: parent.parent.pre !== ""; width: parent.width; wrapMode: Text.WordWrap; text: qsTr("먼저: %1").arg(parent.parent.pre); font.pixelSize: MLTheme.fsLabel; color: MLTheme.caution }
                            MLIconButton { size: 30 * u; glyph: "›"; label: qsTr("열기"); enabledState: parent.parent.pre === ""; onClicked: board.open(modelData) }
                        }
                    }
                }
                Rectangle { width: parent.width; height: 1; color: MLTheme.line }
                MLText { text: board._v && board._v.apmFirmware ? qsTr("ArduPilot 권장 순서") : qsTr("PX4 권장 순서"); font.pixelSize: MLTheme.fsSmall; font.weight: Font.DemiBold; color: MLTheme.label }
                MLText {
                    width: parent.width; wrapMode: Text.WordWrap; color: MLTheme.dim; font.pixelSize: MLTheme.fsLabel; lineHeight: 1.25
                    text: board._v && board._v.apmFirmware
                          ? qsTr("프레임 종류 → 가속도계 → 나침반 → 조종기 → 비행 모드 → 페일세이프 → 배터리 모니터. 프로펠러를 뗀 상태에서 하세요. 화면에 나오는 항목은 이 기체의 ArduPilot가 알려 준 것만입니다.")
                          : qsTr("기체 형상 → 센서(나침반 · 자이로 · 가속도계 · 수평) → 조종기 → 비행 모드 → 전원 → 안전. 프로펠러를 뗀 상태에서 하세요. 화면에 나오는 항목은 이 기체의 PX4가 알려 준 것만입니다.")
                }
                MLText {
                    width: parent.width; wrapMode: Text.WordWrap; color: MLTheme.dim; font.pixelSize: MLTheme.fsLabel
                    text: qsTr("파라미터 전체 목록 · 펌웨어 · 튜닝은 왼쪽 목록 아래 '전문 설정'에 있습니다.")
                }
            }
        }
    }

    // ---- centre: header · banners · cards ------------------------------------------------------------
    Flickable {
        anchors.left: parent.left; anchors.right: guide.left; anchors.top: parent.top; anchors.bottom: parent.bottom
        anchors.margins: 12 * u
        contentHeight: mainCol.implicitHeight + 20 * u
        clip: true; boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
        Column {
            id: mainCol
            width: parent.width; spacing: 12 * u
            Item {
                width: parent.width; height: 58 * u
                Column {
                    anchors.verticalCenter: parent.verticalCenter
                    MLText { text: board._v ? qsTr("%1 준비 상태").arg(MLTheme.uavName(board._v.id)) : qsTr("기체 준비 상태"); font.pixelSize: MLTheme.fsTitle + 2 * u; font.weight: Font.DemiBold; color: MLTheme.bright }
                    MLText { text: board._fw + (board._v ? "  ·  " + board._v.vehicleTypeString : ""); font.pixelSize: MLTheme.fsSmall; color: MLTheme.dim }
                }
                Row {
                    anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                    spacing: 6 * u
                    Chip { s: "ok"; tc: board.tone("ok"); label: qsTr("완료 %1").arg(board._count.ok) }
                    Chip { visible: board._count.todo > 0; s: "todo"; tc: board.tone("todo"); label: qsTr("확인 필요 %1").arg(board._count.todo) }
                    Chip { visible: board._count.unknown > 0; s: "unknown"; tc: board.tone("unknown"); label: qsTr("미확인 %1").arg(board._count.unknown) }
                }
            }
            // banners — the same rules as before: QGC itself refuses the pages that cannot be changed while armed
            Rectangle {
                visible: board._armed
                width: parent.width; height: armT.implicitHeight + 20 * u; radius: 9 * u
                color: MLTheme.alpha(board._flying ? MLTheme.warning : MLTheme.caution, 0.10)
                border.color: MLTheme.alpha(board._flying ? MLTheme.warning : MLTheme.caution, 0.5)
                MLText {
                    id: armT; x: 16 * u; anchors.verticalCenter: parent.verticalCenter; width: parent.width - 32 * u; wrapMode: Text.WordWrap
                    text: board._flying ? qsTr("🔒 비행 중입니다. 기체 설정은 보기만 하세요 — 시동 중에 쓸 수 없는 설정 화면은 열리지 않습니다.")
                                        : qsTr("🔒 시동이 걸려 있습니다. 시동 중에 쓸 수 없는 설정 화면은 열리지 않습니다 (시동을 끄면 열 수 있습니다).")
                    color: board._flying ? MLTheme.warning : MLTheme.caution; font.pixelSize: MLTheme.fsSmall
                }
            }
            Rectangle {
                visible: board._busy !== ""
                width: parent.width; height: busyT.implicitHeight + 20 * u; radius: 9 * u
                color: MLTheme.alpha(MLTheme.accent, 0.10); border.color: MLTheme.alpha(MLTheme.accent, 0.45)
                MLText { id: busyT; x: 16 * u; anchors.verticalCenter: parent.verticalCenter; width: parent.width - 32 * u; wrapMode: Text.WordWrap; text: qsTr("진행 중: %1").arg(board._busy); color: MLTheme.accent; font.pixelSize: MLTheme.fsSmall }
            }
            GridLayout {
                width: parent.width
                columns: Math.max(1, Math.floor(width / (430 * u)))
                columnSpacing: 12 * u; rowSpacing: 12 * u
                Repeater {
                    model: board._comps
                    Rectangle {
                        readonly property string st: board.state(modelData)
                        readonly property bool hasPage: modelData.setupSource.toString() !== ""
                        visible: hasPage || modelData.summaryQmlSource.toString() !== ""
                        Layout.fillWidth: true
                        Layout.alignment: Qt.AlignTop
                        implicitHeight: cCol.implicitHeight + 32 * u
                        radius: MLTheme.panelRadius
                        color: MLTheme.panelSolid
                        border.color: st === "todo" ? MLTheme.alpha(MLTheme.caution, 0.55) : MLTheme.line
                        MLPanelChrome { radius: parent.radius }
                        Column {
                            id: cCol
                            x: 18 * u; y: 16 * u; width: parent.width - 36 * u; spacing: 8 * u
                            Item {
                                width: parent.width; height: 26 * u
                                MLText { anchors.verticalCenter: parent.verticalCenter; width: parent.width - 120 * u; text: modelData.name; font.pixelSize: MLTheme.fsBody + 1 * u; font.weight: Font.DemiBold; color: MLTheme.text }
                                Chip { anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; s: parent.parent.parent.st; tc: board.tone(parent.parent.parent.st); label: board._names[parent.parent.parent.st] }
                            }
                            MLText { visible: modelData.description !== ""; width: parent.width; wrapMode: Text.WordWrap; maximumLineCount: 2; text: modelData.description; color: MLTheme.dim; font.pixelSize: MLTheme.fsLabel }
                            // QGC's own summary of the FC values
                            Loader {
                                width: parent.width
                                height: item ? item.implicitHeight : 0
                                source: modelData.summaryQmlSource
                                property var vehicleComponent: modelData
                                onLoaded: if (item) item.width = Qt.binding(function() { return width })
                            }
                            Item {
                                width: parent.width; height: 30 * u
                                visible: parent.parent.hasPage
                                MLIconButton {
                                    anchors.right: parent.right
                                    size: 30 * u; glyph: "›"
                                    label: parent.parent.parent.st === "todo" ? qsTr("지금 확인하기") : qsTr("열기")
                                    tone: parent.parent.parent.st === "todo" ? MLTheme.caution : MLTheme.accent
                                    checked: parent.parent.parent.st === "todo"
                                    onClicked: board.open(modelData)
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
