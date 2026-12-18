import QtQuick

import QGroundControl

// v1.3.15 다중 기체 연결 점검 (below the vehicle cards once a vehicle is connected):
//  - which link (radio / USB / UDP) carries which vehicle, with the SiK radio's RSSI and errors when it reports them
//  - two aircraft with the same vehicle ID (the usual reason a second X500 "does not connect": both are ID 1,
//    so the GCS merges them into one vehicle) — explained, with the field fix
//  - two radio pairs on the same NETID (both ground radios hear both aircraft)
//  - 기체 ID 바꾸기: with exactly ONE aircraft connected, the operator writes a new ID and restarts the FC
Rectangle {
    id: doc
    readonly property real u: MLTheme.u
    readonly property bool _has: typeof mlLinkWatch !== "undefined" && mlLinkWatch !== null
    readonly property var _vs: QGroundControl.multiVehicleManager.vehicles
    readonly property var dups: _has ? mlLinkWatch.duplicates : []
    readonly property var links: _has ? mlLinkWatch.links : []
    readonly property string cross: _has ? mlLinkWatch.crosstalk : ""
    readonly property var swaps: _has ? mlLinkWatch.swaps : []
    // v1.3.17 connection routes and problems (MLConnInfo)
    readonly property bool _ci: typeof mlConnInfo !== "undefined" && mlConnInfo !== null
    readonly property var routes: _ci ? mlConnInfo.vehicles : []
    readonly property int connProblems: _ci ? mlConnInfo.problems.length : 0
    function kindLabel(k) {
        return ({ wifi: qsTr("와이파이"), ethernet: qsTr("유선 네트워크"), network: qsTr("네트워크(UDP)"), udp: qsTr("UDP"),
                  usb: qsTr("USB 직결"), radio: qsTr("무선 모뎀"), serial: qsTr("시리얼 장치"), tcp: "TCP",
                  local: qsTr("이 PC 안 (시뮬레이션)"), demo: qsTr("데모"), other: qsTr("기타") })[k] || k
    }
    readonly property bool problem: dups.length > 0 || cross !== ""
    property int diffCount: 0           // v1.3.16 differing safety parameters between vehicles
    property bool rcOpen: false
    Timer { interval: 5000; repeat: true; running: doc.visible && doc._vs.count > 1; triggeredOnStart: true
            onTriggered: doc.diffCount = mlLinkWatch.paramTable().diffCount }
    property bool idOpen: false
    property int newId: 2
    property string note: ""
    property color noteTone: MLTheme.dim
    property bool rebootReady: false
    readonly property var one: _vs.count === 1 ? _vs.get(0) : null
    visible: _has && _vs.count > 0
    height: dcol.implicitHeight + 20 * u
    radius: 8 * u
    color: problem ? MLTheme.alpha(MLTheme.warning, 0.10) : MLTheme.tile
    border.color: problem ? MLTheme.warning : MLTheme.line

    function linkLine(l) {
        var ids = l.sysids.length ? l.sysids.map(function(s) { return MLTheme.uavName(s) }).join(", ") : qsTr("기체 신호 없음")
        var r = l.rssi !== undefined ? qsTr("  ·  모뎀 신호 %1/%2 · 오류 %3").arg(l.rssi).arg(l.remrssi).arg(l.rxerrors) : ""
        return l.name + "  →  " + ids + r
    }

    Column {
        id: dcol
        x: 10 * doc.u; y: 10 * doc.u
        width: parent.width - 20 * doc.u
        spacing: 6 * doc.u

        Item {
            width: parent.width; height: 22 * doc.u
            MLText {
                anchors.verticalCenter: parent.verticalCenter
                text: doc.problem ? qsTr("다중 기체 연결 문제") : qsTr("연결 링크")
                color: doc.problem ? MLTheme.warning : MLTheme.label
                font.weight: Font.DemiBold; font.pixelSize: MLTheme.fsSmall
            }
            MLChip {
                visible: doc.diffCount > 0
                anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                text: qsTr("설정 차이 %1").arg(doc.diffCount); tone: MLTheme.caution
            }
        }
        // v1.3.16 tools
        Flow {
            width: parent.width; spacing: 6 * doc.u
            MLIconButton {
                size: 22 * doc.u; label: doc.connProblems > 0 ? qsTr("연결 정보 · 확인 %1").arg(doc.connProblems) : qsTr("연결 정보")
                tone: doc.connProblems > 0 ? MLTheme.caution : MLTheme.accent
                tip: qsTr("기체별 통신 경로(와이파이·USB·모뎀), FC가 보고하는 장비 상태, 연결 문제 진단")
                onClicked: MLState.connInfoOpen = true
            }
            MLIconButton { size: 22 * doc.u; label: qsTr("설정 비교"); tip: qsTr("연결된 기체들의 페일세이프·ID·배터리 파라미터를 나란히 보기 (읽기 전용)"); onClicked: MLState.paramCompareOpen = true }
            MLIconButton {
                size: 22 * doc.u; label: doc.rcOpen ? qsTr("닫기") : qsTr("조종기 점검")
                tip: qsTr("조종기를 껐다 켜서 FC가 끊김을 감지하는지 확인 (비행 전, 시동 꺼짐)")
                onClicked: { if (doc._vs.count === 1) MLState.rcCheckRequested(doc._vs.get(0).id); else doc.rcOpen = !doc.rcOpen }
            }
            MLIconButton {
                size: 22 * doc.u; label: doc.idOpen ? qsTr("닫기") : qsTr("기체 ID 바꾸기")
                onClicked: {
                    doc.idOpen = !doc.idOpen; doc.note = ""; doc.rebootReady = false
                    if (doc.one) doc.newId = mlLinkWatch.suggestId(doc.one.id)
                }
            }
        }
        Flow {
            visible: doc.rcOpen
            width: parent.width; spacing: 6 * doc.u
            MLText { text: qsTr("점검할 기체:"); font.pixelSize: MLTheme.fsLabel; color: MLTheme.dim; height: 22 * doc.u; verticalAlignment: Text.AlignVCenter }
            Repeater {
                model: doc._vs
                MLIconButton { size: 22 * doc.u; label: MLTheme.uavName(object.id); onClicked: { doc.rcOpen = false; MLState.rcCheckRequested(object.id) } }
            }
        }
        // results of the transmitter checks this session
        MLText {
            readonly property var r: MLState.rcChecks
            visible: Object.keys(r).length > 0
            width: parent.width; wrapMode: Text.WordWrap; elide: Text.ElideNone; font.pixelSize: MLTheme.fsLabel; color: MLTheme.label
            text: {
                var a = []
                for (var k in r) a.push(MLTheme.uavName(Number(k)) + (r[k].ok ? " ✓ " : " ✗ ") + Qt.formatTime(new Date(r[k].at), "HH:mm"))
                return qsTr("조종기 점검: ") + a.join("  ·  ")
            }
        }
        // links that carried another vehicle last time
        Repeater {
            model: doc.swaps
            MLText {
                width: dcol.width; wrapMode: Text.WordWrap; elide: Text.ElideNone; font.pixelSize: MLTheme.fsLabel; color: MLTheme.caution
                text: qsTr("%1: 지난번엔 %2, 지금은 %3 — 무선모뎀 위치가 바뀌었는지 확인").arg(modelData.link).arg(MLTheme.uavName(modelData.was)).arg(MLTheme.uavName(modelData.now))
            }
        }
        MLIconButton { visible: doc.swaps.length > 0; size: 20 * doc.u; label: qsTr("확인"); onClicked: mlLinkWatch.clearSwaps() }

        // v1.3.17 how each vehicle is connected
        Repeater {
            model: doc.routes
            MLText {
                width: dcol.width; elide: Text.ElideRight; font.pixelSize: MLTheme.fsSmall
                color: modelData.lost ? MLTheme.warning : MLTheme.text
                text: MLTheme.uavName(modelData.sysid) + "  ←  " + (modelData.routes.length
                      ? modelData.routes.map(function(r) { return doc.kindLabel(r.kind) + (r.addr ? " " + r.addr.split(":")[0] : (r.detail ? " " + r.detail : "")) }).join("  +  ")
                      : qsTr("경로 확인 중")) + (modelData.lost ? "  ·  " + qsTr("두절") : "")
            }
        }
        Repeater {
            model: doc.links
            MLText {
                width: dcol.width; elide: Text.ElideRight
                font.family: MLTheme.mono; font.pixelSize: MLTheme.fsLabel; color: MLTheme.label
                text: doc.linkLine(modelData)
            }
        }

        // same ID from two flight controllers
        Repeater {
            model: doc.dups
            Column {
                width: dcol.width; spacing: 3 * doc.u
                MLText {
                    width: parent.width; wrapMode: Text.WordWrap; elide: Text.ElideNone
                    color: MLTheme.warning; font.pixelSize: MLTheme.fsSmall; font.weight: Font.DemiBold
                    text: qsTr("기체 2대가 같은 ID %1을(를) 쓰고 있습니다").arg(modelData.sysid)
                }
                MLText {
                    width: parent.width; wrapMode: Text.WordWrap; elide: Text.ElideNone; color: MLTheme.label; font.pixelSize: MLTheme.fsSmall
                    text: (modelData.kind === "twoLinks"
                           ? (modelData.by === "position"
                              ? qsTr("링크 %1에 같은 ID의 기체가 서로 다른 위치(약 %2 m 차이)로 들어옵니다.").arg(modelData.links).arg(modelData.distM)
                              : qsTr("링크 %1에 서로 다른 비행제어기가 같은 ID로 들어옵니다 (부팅 시각 %2초 차이).").arg(modelData.links).arg(Number(modelData.offsetSec).toFixed(1)))
                           : qsTr("링크 %1 하나에 같은 ID의 비행제어기 2대가 섞여 들어옵니다.").arg(modelData.links))
                          + " " + qsTr("GCS는 ID로 기체를 구분하므로 두 대를 한 기체로 합쳐 보여 주고, 위치·파라미터가 섞이며 명령이 두 대 모두에 갑니다.")
                }
                MLText {
                    width: parent.width; wrapMode: Text.WordWrap; elide: Text.ElideNone; color: MLTheme.text; font.pixelSize: MLTheme.fsSmall
                    text: qsTr("해결: ① 한 대의 전원을 끕니다 ② 남은 한 대에서 [기체 ID 바꾸기]로 ID를 2로 바꾸고 FC를 재부팅합니다 ③ 두 대를 모두 켭니다. (PX4 MAV_SYS_ID · ArduPilot SYSID_THISMAV)")
                }
            }
        }

        // two radio pairs on one NETID
        MLText {
            visible: doc.cross !== ""
            width: parent.width; wrapMode: Text.WordWrap; elide: Text.ElideNone; color: MLTheme.caution; font.pixelSize: MLTheme.fsSmall
            text: qsTr("무선모뎀 간섭 의심: 링크 %1가 같은 기체들을 함께 받고 있습니다 — 모뎀 두 쌍이 같은 NETID입니다. 패킷이 충돌해 끊김·오류가 늘어납니다. 모뎀 쌍마다 NETID를 다르게 설정하세요(SiK 설정: Mission Planner › SiK Radio).").arg(doc.cross)
        }

        // operator ID change (one aircraft only)
        Column {
            visible: doc.idOpen
            width: parent.width; spacing: 6 * doc.u
            Rectangle { width: parent.width; height: 1; color: MLTheme.line }
            MLText {
                visible: !doc.one
                width: parent.width; wrapMode: Text.WordWrap; elide: Text.ElideNone; color: MLTheme.caution; font.pixelSize: MLTheme.fsSmall
                text: qsTr("기체를 한 대만 켜고 연결한 상태에서 바꾸세요. 지금 연결된 기체: %1대").arg(doc._vs.count)
            }
            Column {
                visible: !!doc.one
                width: parent.width; spacing: 6 * doc.u
                MLText {
                    width: parent.width; wrapMode: Text.WordWrap; elide: Text.ElideNone; font.pixelSize: MLTheme.fsSmall; color: MLTheme.label
                    text: doc.one ? qsTr("%1 (현재 ID %2, 파라미터 %3) — 새 ID를 고르고 두 번 눌러 바꿉니다. 시동이 꺼져 있어야 합니다.")
                                    .arg(MLTheme.uavName(doc.one.id)).arg(doc.one.id).arg(mlLinkWatch.idParamName(doc.one.id)) : ""
                }
                Row {
                    spacing: 8 * doc.u
                    MLIconButton { size: 28 * doc.u; label: "−"; onClicked: doc.newId = Math.max(1, doc.newId - 1) }
                    MLText { width: 60 * doc.u; horizontalAlignment: Text.AlignHCenter; anchors.verticalCenter: parent.verticalCenter; text: qsTr("ID %1").arg(doc.newId); font.family: MLTheme.mono; font.pixelSize: MLTheme.fsBody; font.weight: Font.DemiBold }
                    MLIconButton { size: 28 * doc.u; label: "+"; onClicked: doc.newId = Math.min(250, doc.newId + 1) }
                    MLCommandButton {
                        compact: true; twoStep: true
                        text: qsTr("ID %1로 바꾸기").arg(doc.newId)
                        available: !!doc.one && !doc.one.armed && doc.newId !== doc.one.id
                        onClicked: {
                            var e = mlLinkWatch.setVehicleId(doc.one.id, doc.newId)
                            if (e === "") {
                                doc.note = qsTr("FC에 새 ID %1을(를) 저장했습니다. FC를 재부팅하면 새 ID로 다시 연결됩니다.").arg(doc.newId)
                                doc.noteTone = MLTheme.ok; doc.rebootReady = true
                            } else { doc.note = e; doc.noteTone = MLTheme.warning }
                        }
                    }
                    MLCommandButton {
                        visible: doc.rebootReady
                        compact: true; twoStep: true
                        text: qsTr("FC 재부팅")
                        available: !!doc.one && !doc.one.armed
                        onClicked: {
                            var e = mlLinkWatch.rebootVehicle(doc.one.id)
                            doc.note = e === "" ? qsTr("재부팅 명령을 보냈습니다. 잠시 뒤 새 ID로 연결됩니다. 연결되지 않으면 기체 전원을 껐다 켜세요.") : e
                            doc.noteTone = e === "" ? MLTheme.ok : MLTheme.warning
                        }
                    }
                }
            }
            MLText { visible: doc.note !== ""; width: parent.width; wrapMode: Text.WordWrap; elide: Text.ElideNone; font.pixelSize: MLTheme.fsSmall; color: doc.noteTone; text: doc.note }
        }
    }
}
