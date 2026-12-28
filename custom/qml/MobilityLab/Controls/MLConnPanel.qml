import QtQuick
import QtQuick.Controls

import QGroundControl

// v1.3.17 연결 정보 — what is connected and how (read-only, MLConnInfo):
//  - per vehicle: the route its data arrives on (Wi-Fi / wired network / USB / telemetry radio), the flight stack,
//    the equipment the FC itself reports (sensors, GPS, receiver, battery) and other devices on the same vehicle ID
//  - this PC's networks, and the connection problems found (another ground-control program, silent links, errors,
//    telemetry dropping again and again)
// Nothing reported is shown as "데이터 없음", never as normal.
Item {
    id: root
    anchors.fill: parent
    z: 8800
    readonly property real u: MLTheme.u
    readonly property bool have: typeof mlConnInfo !== "undefined" && mlConnInfo !== null
    readonly property var vehicles: have ? mlConnInfo.vehicles : []
    readonly property var problems: have ? mlConnInfo.problems : []
    readonly property var nets: have ? mlConnInfo.network : []
    readonly property var links: have ? mlConnInfo.links : []
    visible: MLState.connInfoOpen

    function kindLabel(k) {
        return ({ wifi: qsTr("와이파이"), ethernet: qsTr("유선 네트워크"), network: qsTr("네트워크(UDP)"), udp: qsTr("UDP"),
                  usb: qsTr("USB 직결"), radio: qsTr("무선 모뎀"), serial: qsTr("시리얼 장치"), tcp: "TCP",
                  local: qsTr("이 PC 안 (시뮬레이션)"), demo: qsTr("데모"), other: qsTr("기타") })[k] || k
    }
    function eqLabel(k) {
        return ({ gyro: qsTr("자이로"), accel: qsTr("가속도계"), mag: qsTr("지자기(나침반)"), baro: qsTr("기압계"), gps: "GPS",
                  flow: qsTr("광류 센서"), vision: qsTr("비전 위치"), laser: qsTr("레이저 거리계"), rc: qsTr("조종기 수신기"),
                  motors: qsTr("모터 출력"), gyro2: qsTr("보조 자이로"), accel2: qsTr("보조 가속도계"), mag2: qsTr("보조 지자기"),
                  ahrs: qsTr("자세 추정"), logging: qsTr("로그 기록"), battery: qsTr("배터리"), proximity: qsTr("근접(장애물) 센서"),
                  avoidance: qsTr("장애물 회피"), radio: qsTr("텔레메트리 모뎀") })[k] || k
    }
    function compLabel(k) {
        return ({ camera: qsTr("카메라"), gimbal: qsTr("짐벌"), computer: qsTr("온보드 컴퓨터"), adsb: qsTr("ADS-B 수신기"),
                  remoteid: qsTr("원격 ID"), battery: qsTr("스마트 배터리"), parachute: qsTr("낙하산"), osd: "OSD",
                  gps: qsTr("외부 GPS"), radio: qsTr("텔레메트리 모뎀"), other: qsTr("기타 장치") })[k] || k
    }
    function stateText(s) { return ({ ok: qsTr("정상"), bad: qsTr("이상"), off: qsTr("꺼짐"), nodata: qsTr("데이터 없음") })[s] || s }
    function stateTone(s) { return s === "ok" ? MLTheme.ok : s === "bad" ? MLTheme.warning : MLTheme.dim }
    function ageText(ms) { return ms < 0 ? qsTr("받은 적 없음") : ms < 1500 ? qsTr("방금") : qsTr("%1초 전").arg(Math.round(ms / 1000)) }
    function routeText(r) {
        var s = kindLabel(r.kind)
        if (r.addr) s += "  ·  " + r.addr + (r.detail ? " → " + qsTr("이 PC %1").arg(r.detail) : "")
        else if (r.detail) s += "  ·  " + r.detail
        if (r.iface) s += "  (" + r.iface + ")"
        return s + "  ·  " + ageText(r.age)
    }

    Rectangle { anchors.fill: parent; color: "#80000000"; MouseArea { anchors.fill: parent; onClicked: MLState.connInfoOpen = false } }
    Rectangle {
        id: card
        anchors.centerIn: parent
        width: Math.min(parent.width - 40 * root.u, 920 * root.u)
        height: Math.min(parent.height - 40 * root.u, body.implicitHeight + 40 * root.u)
        radius: MLTheme.panelRadius
        color: MLTheme.glassStrong
        border.color: MLTheme.lineStrong
        MouseArea { anchors.fill: parent; onWheel: (wheel) => wheel.accepted = true }     // v1.3.38 the mouse wheel stays here (it moved the map behind)
        Flickable {
            x: 18 * root.u; y: 16 * root.u; width: card.width - 36 * root.u; height: card.height - 32 * root.u
            contentHeight: body.implicitHeight
            clip: true; boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar { }
            Column {
                id: body
                width: parent.width
                spacing: 10 * root.u
                Row {
                    spacing: 10 * root.u
                    MLText { text: qsTr("연결 정보"); font.pixelSize: MLTheme.fsTitle; font.weight: Font.DemiBold }
                    MLChip {
                        anchors.verticalCenter: parent.verticalCenter
                        text: root.problems.length > 0 ? qsTr("확인할 것 %1").arg(root.problems.length) : qsTr("문제 없음")
                        tone: root.problems.length > 0 ? MLTheme.caution : MLTheme.ok
                    }
                    MLIconButton { size: 26 * root.u; label: qsTr("닫기"); onClicked: MLState.connInfoOpen = false }
                }
                MLText {
                    width: body.width; wrapMode: Text.WordWrap; font.pixelSize: MLTheme.fsSmall; color: MLTheme.label
                    text: qsTr("기체가 어떤 통신으로 붙었는지와, 비행제어기(FC)가 스스로 보고하는 장비 상태입니다. FC가 보내지 않은 항목은 '데이터 없음'으로 표시합니다. 여기서는 아무것도 바꾸지 않습니다.")
                }

                // ---- problems
                Repeater {
                    model: root.problems
                    Rectangle {
                        width: body.width; height: pc.implicitHeight + 12 * root.u; radius: 6 * root.u
                        color: MLTheme.alpha(modelData.level >= 3 ? MLTheme.warning : MLTheme.caution, 0.12)
                        border.color: modelData.level >= 3 ? MLTheme.warning : MLTheme.caution
                        Column {
                            id: pc
                            x: 8 * root.u; y: 6 * root.u; width: parent.width - 16 * root.u; spacing: 2 * root.u
                            MLText { width: parent.width; wrapMode: Text.WordWrap; text: modelData.title; font.weight: Font.DemiBold; font.pixelSize: MLTheme.fsSmall; color: modelData.level >= 3 ? MLTheme.warning : MLTheme.caution }
                            MLText { width: parent.width; wrapMode: Text.WordWrap; visible: modelData.detail !== ""; text: modelData.detail; font.pixelSize: MLTheme.fsSmall }
                            MLText { width: parent.width; wrapMode: Text.WordWrap; visible: modelData.fix !== ""; text: "→ " + modelData.fix; font.pixelSize: MLTheme.fsSmall; color: MLTheme.label }
                        }
                    }
                }

                // ---- vehicles
                MLText { visible: root.vehicles.length === 0; text: qsTr("연결된 기체가 없습니다 — 아래 링크 상태와 확인할 것을 보세요"); color: MLTheme.dim; font.pixelSize: MLTheme.fsSmall }
                Repeater {
                    model: root.vehicles
                    Rectangle {
                        readonly property var vd: modelData
                        width: body.width; height: vc.implicitHeight + 16 * root.u; radius: 6 * root.u
                        color: MLTheme.tile; border.color: vd.lost ? MLTheme.warning : MLTheme.line
                        Column {
                            id: vc
                            x: 10 * root.u; y: 8 * root.u; width: parent.width - 20 * root.u; spacing: 5 * root.u
                            Row {
                                spacing: 8 * root.u
                                MLText { text: MLTheme.uavName(vd.sysid); font.weight: Font.DemiBold }
                                MLText { anchors.verticalCenter: parent.verticalCenter; text: [vd.firmware, vd.type].filter(function(x) { return !!x }).join("  ·  "); color: MLTheme.label; font.pixelSize: MLTheme.fsSmall }
                                MLChip { anchors.verticalCenter: parent.verticalCenter; text: vd.lost ? qsTr("텔레메트리 두절") : qsTr("수신 중"); tone: vd.lost ? MLTheme.warning : MLTheme.ok }
                            }
                            MLText { text: qsTr("통신 경로"); font.pixelSize: MLTheme.fsLabel; color: MLTheme.dim }
                            Repeater {
                                model: vd.routes
                                MLText { width: vc.width; wrapMode: Text.WordWrap; font.pixelSize: MLTheme.fsSmall; text: (index === 0 ? "● " : "○ ") + root.routeText(modelData) }
                            }
                            MLText {
                                font.pixelSize: MLTheme.fsSmall; color: vd.loss >= 15 || vd.drops >= 3 ? MLTheme.caution : MLTheme.label
                                text: qsTr("메시지 손실 %1%  ·  최근 2분 끊김 %2회").arg(vd.loss).arg(vd.drops)
                            }
                            MLText { text: qsTr("FC가 보고하는 장비"); font.pixelSize: MLTheme.fsLabel; color: MLTheme.dim }
                            MLText { visible: !vd.sysData; text: qsTr("데이터 없음 — FC 상태 메시지(SYS_STATUS)를 받지 못함"); font.pixelSize: MLTheme.fsSmall; color: MLTheme.dim }
                            Flow {
                                width: vc.width; spacing: 6 * root.u
                                Repeater {
                                    model: vd.equipment
                                    Rectangle {
                                        height: 24 * root.u; width: er.implicitWidth + 14 * root.u; radius: 12 * root.u
                                        color: MLTheme.alpha(root.stateTone(modelData.state), 0.14); border.color: root.stateTone(modelData.state)
                                        Row {
                                            id: er
                                            anchors.centerIn: parent; spacing: 5 * root.u
                                            MLText { text: root.eqLabel(modelData.key); font.pixelSize: MLTheme.fsSmall }
                                            MLText { visible: modelData.detail !== ""; text: modelData.detail; font.pixelSize: MLTheme.fsSmall; color: MLTheme.label }
                                            MLText { text: root.stateText(modelData.state); font.pixelSize: MLTheme.fsSmall; font.weight: Font.DemiBold; color: root.stateTone(modelData.state) }
                                        }
                                    }
                                }
                            }
                            MLText { visible: vd.components.length > 0; text: qsTr("같은 기체 ID의 다른 장치"); font.pixelSize: MLTheme.fsLabel; color: MLTheme.dim }
                            Repeater {
                                model: vd.components
                                MLText {
                                    font.pixelSize: MLTheme.fsSmall; color: modelData.fresh ? MLTheme.text : MLTheme.dim
                                    text: qsTr("%1 (컴포넌트 %2)  ·  %3").arg(root.compLabel(modelData.kind)).arg(modelData.compid)
                                          .arg(modelData.fresh ? qsTr("신호 받는 중") : qsTr("끊김 — 마지막 %1").arg(root.ageText(modelData.age)))
                                }
                            }
                        }
                    }
                }

                // ---- links and this PC
                MLText { text: qsTr("GCS 링크"); font.pixelSize: MLTheme.fsLabel; color: MLTheme.dim }
                Repeater {
                    model: root.links
                    MLText {
                        width: body.width; wrapMode: Text.WordWrap; font.pixelSize: MLTheme.fsSmall
                        color: modelData.error !== "" ? MLTheme.warning : MLTheme.text
                        text: modelData.name + "  ·  " + root.kindLabel(modelData.kind) + (modelData.detail ? " " + modelData.detail : "")
                              + "  ·  " + (modelData.msgs > 0 ? qsTr("기체 신호 %1").arg(root.ageText(modelData.msgAge))
                                                              : modelData.bytes > 0 ? qsTr("데이터는 오지만 기체 신호 아님") : qsTr("받은 데이터 없음"))
                              + (modelData.senders.length ? "  ·  " + qsTr("보낸 곳 %1").arg(modelData.senders.map(function(s) { return s.addr + (s.sysids.length ? " (" + s.sysids.map(function(i) { return MLTheme.uavName(i) }).join(", ") + ")" : "") }).join(", ")) : "")
                              + (modelData.error !== "" ? "  ·  " + modelData.error : "")
                    }
                }
                MLText { text: qsTr("이 PC 네트워크"); font.pixelSize: MLTheme.fsLabel; color: MLTheme.dim }
                MLText { visible: root.nets.length === 0; text: qsTr("연결된 네트워크 없음 (와이파이 꺼짐)"); font.pixelSize: MLTheme.fsSmall; color: MLTheme.dim }
                Repeater {
                    model: root.nets
                    MLText { font.pixelSize: MLTheme.fsSmall; text: (modelData.kind === "wifi" ? qsTr("와이파이") : modelData.kind === "ethernet" ? qsTr("유선") : qsTr("기타")) + "  ·  " + modelData.name + "  ·  " + modelData.ips }
                }
            }
        }
    }
}
