import QtQuick

import QGroundControl

// v1.3.11 connection helper (waiting screen): the serial ports this PC sees, auto-connect state, why nothing
// connects, and a manual serial connection. Shown only while no vehicle is connected.
Rectangle {
    id: helper
    readonly property real u: MLTheme.u
    property bool active: true
    height: helpCol.implicitHeight + 20 * helper.u
    radius: 6 * helper.u
    color: MLTheme.tile
    border.color: MLTheme.line
    readonly property bool _has: typeof mlSystem !== "undefined" && !!mlSystem.serialPorts
    readonly property bool _ci: typeof mlConnInfo !== "undefined" && mlConnInfo !== null
    property var ports: []
    property var ac: ({ pixhawk: true, sik: true, udp: true })
    property string note: ""
    function refresh() {
        if (!_has) return
        ports = mlSystem.serialPorts()
        ac = mlSystem.autoConnectState()
    }
    visible: _has && active
    Timer { interval: 2000; repeat: true; triggeredOnStart: true; running: helper.visible && helper.active; onTriggered: helper.refresh() }

    Column {
        id: helpCol
        x: 10 * helper.u; y: 10 * helper.u
        width: parent.width - 20 * helper.u
        spacing: 6 * helper.u
        Row {
            spacing: 8 * helper.u
            MLText { anchors.verticalCenter: parent.verticalCenter; text: qsTr("연결 도우미"); font.weight: Font.DemiBold; font.pixelSize: MLTheme.fsSmall }
            MLIconButton { visible: helper._ci; size: 22 * helper.u; label: qsTr("연결 정보"); onClicked: MLState.connInfoOpen = true }
        }

        // v1.3.17 why nothing connects (MLConnInfo): another ground-control program, a silent link, link errors
        Repeater {
            model: helper._ci ? mlConnInfo.problems : []
            Column {
                width: helpCol.width; spacing: 2 * helper.u
                MLText { width: parent.width; wrapMode: Text.WordWrap; elide: Text.ElideNone; font.pixelSize: MLTheme.fsSmall; font.weight: Font.DemiBold
                         color: modelData.level >= 3 ? MLTheme.warning : MLTheme.caution; text: modelData.title }
                MLText { width: parent.width; visible: modelData.detail !== ""; wrapMode: Text.WordWrap; elide: Text.ElideNone; font.pixelSize: MLTheme.fsSmall; text: modelData.detail }
                MLText { width: parent.width; visible: modelData.fix !== ""; wrapMode: Text.WordWrap; elide: Text.ElideNone; font.pixelSize: MLTheme.fsSmall; color: MLTheme.label; text: "→ " + modelData.fix }
            }
        }
        // this PC's networks (Wi-Fi / wired) — is the PC on the aircraft's Wi-Fi?
        MLText {
            visible: helper._ci
            width: parent.width; wrapMode: Text.WordWrap; elide: Text.ElideNone; font.pixelSize: MLTheme.fsSmall; color: MLTheme.label
            text: {
                var n = helper._ci ? mlConnInfo.network : []
                if (!n.length) return qsTr("이 PC 네트워크: 연결 없음 (와이파이 꺼짐)")
                return qsTr("이 PC 네트워크: ") + n.map(function(x) { return (x.kind === "wifi" ? qsTr("와이파이") : x.kind === "ethernet" ? qsTr("유선") : qsTr("기타")) + " " + x.ips }).join("  ·  ")
            }
        }

        // auto-connect switched off (Application Settings › General) — the usual reason a USB FC is ignored
        Column {
            width: parent.width; spacing: 4 * helper.u
            visible: !helper.ac.pixhawk || !helper.ac.sik || !helper.ac.udp
            MLText {
                width: parent.width; wrapMode: Text.WordWrap; elide: Text.ElideNone; color: MLTheme.warning; font.pixelSize: MLTheme.fsSmall
                text: qsTr("자동 연결이 꺼져 있습니다: %1").arg([helper.ac.pixhawk ? "" : qsTr("USB 비행제어기(Pixhawk)"), helper.ac.sik ? "" : qsTr("SiK 무선 모뎀"), helper.ac.udp ? "" : "UDP"].filter(function(x) { return x !== "" }).join(" · "))
            }
            MLIconButton { size: 28 * helper.u; label: qsTr("자동 연결 다시 켜기"); tone: MLTheme.warning; onClicked: { mlSystem.enableAutoConnect(); helper.refresh() } }
        }

        MLText {
            width: parent.width; wrapMode: Text.WordWrap; elide: Text.ElideNone; color: MLTheme.dim; font.pixelSize: MLTheme.fsSmall
            visible: helper.ports.length === 0
            text: qsTr("이 PC에 시리얼 장치가 보이지 않습니다 — USB 케이블(충전 전용 케이블이 아닌지)·모뎀 연결과 장치 드라이버를 확인하세요. Wi-Fi·UDP는 14550 포트로 자동 수신합니다.")
        }

        Repeater {
            model: helper.ports.slice(0, 5)
            Column {
                width: helpCol.width
                spacing: 3 * helper.u
                readonly property var p: modelData
                readonly property string stateText: p.linked ? qsTr("연결됨 — 기체 신호(Heartbeat) 기다리는 중")
                                             : p.boot ? qsTr("부트로더 — 잠시 뒤 자동 연결")
                                             : (p.kind === "fc" && helper.ac.pixhawk) || (p.kind === "radio" && helper.ac.sik) ? qsTr("자동 연결 대상 — 몇 초 안에 연결")
                                             : p.kind === "gps" ? qsTr("RTK GPS — 기체 연결 아님")
                                             : p.board !== "" ? qsTr("자동 연결 꺼짐 — 아래 버튼으로 직접 연결")
                                             : qsTr("자동 인식 안 되는 장치 — 비행제어기·모뎀이면 아래 버튼으로 연결")
                MLText {
                    width: parent.width; elide: Text.ElideRight; font.pixelSize: MLTheme.fsSmall
                    text: p.port + "  ·  " + (p.board !== "" ? p.board : (p.desc !== "" ? p.desc : qsTr("이름 없는 장치"))) + (p.vidpid !== "" ? "  (" + p.vidpid + ")" : "")
                }
                MLText { width: parent.width; wrapMode: Text.WordWrap; elide: Text.ElideNone; color: p.linked ? MLTheme.ok : MLTheme.dim; font.pixelSize: MLTheme.fsSmall; text: stateText }
                Row {
                    spacing: 6 * helper.u
                    visible: !p.linked && p.kind !== "gps"
                    MLIconButton { size: 26 * helper.u; label: qsTr("USB 연결 115200"); onClicked: helper.note = mlSystem.connectSerial(p.location, 115200) || qsTr("%1 연결 시작 — 기체 신호를 기다립니다").arg(p.port) }
                    MLIconButton { size: 26 * helper.u; label: qsTr("모뎀 연결 57600"); onClicked: helper.note = mlSystem.connectSerial(p.location, 57600) || qsTr("%1 연결 시작 — 기체 신호를 기다립니다").arg(p.port) }
                }
            }
        }
        MLText { width: parent.width; visible: helper.note !== ""; wrapMode: Text.WordWrap; elide: Text.ElideNone; font.pixelSize: MLTheme.fsSmall; color: MLTheme.accent; text: helper.note }
        MLText {
            width: parent.width; wrapMode: Text.WordWrap; elide: Text.ElideNone; color: MLTheme.faint; font.pixelSize: MLTheme.fsSmall
            text: qsTr("한 포트는 한 프로그램만 열 수 있습니다. Mission Planner·QGC를 같은 포트로 켜 두었다면 먼저 닫으세요.")
        }
    }
}
