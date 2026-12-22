import QtQuick
import QtQuick.Controls

import QGroundControl

// 데모 모드: choose a scenario, start / stop the built-in simulation, run the automatic
// demonstration (missions → mission check → pre-flight → ACACT → take-off), simulate a link
// loss, change the simulation speed. While the demo runs every real link is closed and refused
// (see MLDemo.h) — the banner over the map says so the whole time.
Rectangle {
    id: root
    signal closeRequested()
    readonly property real u: MLTheme.u
    readonly property bool _has: typeof mlDemo !== "undefined"
    readonly property bool _on: _has && mlDemo.active
    property string pick: "duo"
    property int autoStage: 0          // 0 idle · 1 waiting for vehicles · 2 uploading · 3 checks · 4 flying
    property string autoText: ""
    property string prevOpMode: ""      // the demo runs in SITL mode; the operator's mode comes back at the end

    // v1.3.5: never taller / wider than the space it is shown in; the title bar (✕) always stays on
    // screen and the rest scrolls (small or high-DPI laptop screens)
    property real maxHeight: 100000
    property real maxWidth: 100000
    width: Math.min(520 * u, maxWidth)
    height: Math.min(header.height + col.implicitHeight + 42 * u, maxHeight)
    radius: MLTheme.panelRadius
    color: MLTheme.panelSolid
    border.color: MLTheme.demo
    border.width: 1.5

    // CI / exhibition (MLGCS_DEMO_AUTO=1): run the automatic demonstration as soon as the demo is up
    Connections {
        target: root._has ? mlDemo : null
        function onActiveChanged() {
            if (typeof mlTestAcact !== "undefined" && mlTestAcact) console.log("MLDEMO active " + mlDemo.active + " " + mlDemo.scenario)
            if (mlDemo.active) {
                root.runCount++
                console.log("MLDEMO run " + root.runCount + " " + mlDemo.scenario)
            }
            if (mlDemo.active && ((typeof mlDemoAuto !== "undefined" && mlDemoAuto) || (root.repeatRuns && root.runCount > 1))) { root.autoStage = 1; root.autoText = qsTr("시작…") }
            if (!mlDemo.active) root.autoStage = 0
        }
    }
    Connections {
        target: MLState
        function onDemoAutoRequestedChanged() {
            if (MLState.demoAutoRequested && root._on) { root.autoStage = 1; root.autoText = qsTr("시작…") }
            MLState.demoAutoRequested = false
        }
    }
    // progress into the log (CI)
    onAutoTextChanged: if (typeof mlTestAcact !== "undefined" && mlTestAcact && autoText !== "") console.log("MLDEMO auto | " + autoText)

    function vehicleCount() { return QGroundControl.multiVehicleManager.vehicles.count }
    function allReady(n) {
        var vs = QGroundControl.multiVehicleManager.vehicles
        if (vs.count < n) return false
        for (var i = 0; i < vs.count; i++) { var v = vs.get(i); if (!(v.coordinate.isValid && v.homePosition.isValid && v.initialConnectComplete)) return false }
        return typeof mlGuard !== "undefined" && mlGuard.activeIds.split(",").length >= n
    }
    function nFor(key) { var s = _has ? mlDemo.scenarios : []; for (var i = 0; i < s.length; i++) if (s[i].key === key) return s[i].n; return 1 }

    // repeat (v1.2): when every vehicle has landed and disarmed, end the run and start the same
    // scenario again — for exhibitions and for the long soak test (MLGCS_DEMO_REPEAT=1)
    property bool repeatRuns: typeof mlDemoRepeat !== "undefined" && mlDemoRepeat
    property int  runCount: 0
    property string _repeatScenario: ""
    Timer {
        interval: 2000; repeat: true
        running: root.repeatRuns && root.autoStage === 4
        property int calm: 0
        onTriggered: {
            var vs = QGroundControl.multiVehicleManager.vehicles, busy = false
            for (var i = 0; i < vs.count; i++) if (vs.get(i).armed || vs.get(i).flying) busy = true
            calm = busy ? 0 : calm + 1
            if (calm >= 3) {
                calm = 0
                root.autoStage = 5
                root._repeatScenario = mlDemo.scenario
                if (mlGuard.running) mlGuard.stop()
                mlDemo.stop()
                restartTimer.start()
            }
        }
    }
    Timer { id: restartTimer; interval: 4000; onTriggered: if (root.repeatRuns && root._repeatScenario !== "") mlDemo.start(root._repeatScenario) }

    // automatic demonstration: the same operator workflow as with real aircraft
    Timer {
        interval: 1500; repeat: true
        running: root.autoStage > 0 && root.autoStage < 4
        property int k: 1
        onTriggered: {
            var n = root.nFor(mlDemo.scenario)
            if (root.autoStage === 1) {
                root.autoText = qsTr("기체 연결 · 파라미터 수신 대기 (%1/%2)").arg(root.vehicleCount()).arg(n)
                if (root.allReady(n)) { root.autoStage = 2; k = 1 }
            } else if (root.autoStage === 2) {
                if (mlGuard.busyText !== "") return
                if (k > n) { root.autoStage = 3; return }
                root.autoText = qsTr("D%1 미션 업로드 (사용자 계획 파일)").arg(k)
                if (mlGuard.uploadPlanFile(k, mlDemo.planDir + "/DEMO_" + mlDemo.scenario + "_D" + k + ".plan")) k++
            } else if (root.autoStage === 3) {
                if (mlGuard.busyText !== "") return
                var mc = mlGuard.validateMissions()
                if (mc.errors > 0) { root.autoText = qsTr("미션 검사 오류 %1건 — 시작 차단").arg(mc.errors); root.autoStage = 0; return }
                if (!mlGuard.running) mlGuard.start()
                var pf = mlGuard.runPreflight()
                for (var i = 0; i < pf.length; i++) if (!pf[i].ok) { root.autoText = qsTr("사전 점검 미통과: %1 %2").arg(pf[i].id).arg(pf[i].issues.join(" / ")); root.autoStage = 0; return }
                if (mlGuard.startFlight()) {
                    root.autoText = qsTr("ACACT 감시 중 일괄 이륙 — 충돌 예측 시 자동 회피")
                    root.autoStage = 4
                    MLState.applyPreset(n > 1 ? "fleet" : "single")
                    MLState.acactTimelineOpen = n > 1 && MLState.isAdvanced
                } else {
                    root.autoText = qsTr("일괄 시작 거부 — ACACT 콘솔의 이벤트를 확인하세요")
                    root.autoStage = 0
                }
            }
        }
    }

    // the map under the panel must not zoom when the list is scrolled past its end
    MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.NoButton
        onWheel: (wheel) => wheel.accepted = true
    }

    Item {
        id: header
        x: 16 * u; y: 16 * u
        width: parent.width - 32 * u; height: 30 * u
        Row {
            spacing: 10 * u; anchors.verticalCenter: parent.verticalCenter
            MLChip { text: "DEMO"; tone: MLTheme.demo; filled: true; anchors.verticalCenter: parent.verticalCenter }
            MLText { text: qsTr("데모 · 시뮬레이션 모드"); font.pixelSize: MLTheme.fsTitle; font.weight: Font.DemiBold; anchors.verticalCenter: parent.verticalCenter }
        }
        MLIconButton { objectName: "demoPanelClose"; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; glyph: "✕"; tip: qsTr("닫기"); onClicked: root.closeRequested() }
    }

    Flickable {
        id: scroller
        x: 16 * u
        anchors.top: header.bottom; anchors.topMargin: 10 * u
        anchors.bottom: parent.bottom; anchors.bottomMargin: 16 * u
        width: parent.width - 32 * u
        contentHeight: col.implicitHeight
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { policy: scroller.contentHeight > scroller.height ? ScrollBar.AlwaysOn : ScrollBar.AsNeeded }

    Column {
        id: col
        width: scroller.width - (scroller.contentHeight > scroller.height ? 10 * u : 0)
        spacing: 10 * u

        MLText {
            visible: root._on && mlDemo.altRef !== ""
            width: col.width; wrapMode: Text.WordWrap
            text: mlDemo.altRef
            color: MLTheme.dim; font.pixelSize: MLTheme.fsLabel
        }
        MLText {
            width: parent.width; wrapMode: Text.WordWrap; elide: Text.ElideNone
            color: MLTheme.label; font.pixelSize: MLTheme.fsSmall
            text: qsTr("GCS에 내장된 시뮬레이션 기체로 관제·미션·ACACT 기능을 시연합니다. 기체만 가상이고 GCS와 ACACT 계산은 실제 그대로입니다. 데모 중에는 UDP·시리얼 등 모든 실기체 링크가 닫히고 새 연결도 거부되어, 어떤 명령도 실제 기체로 나가지 않습니다. 데모 비행은 SITL 검증 기록으로 남지 않습니다.")
        }

        // scenarios
        Repeater {
            model: root._has ? mlDemo.scenarios : []
            Rectangle {
                readonly property bool on: (root._on ? mlDemo.scenario : root.pick) === modelData.key
                width: col.width; height: 58 * root.u; radius: 8 * root.u
                color: on ? MLTheme.alpha(MLTheme.demo, 0.12) : (sm.containsMouse && !root._on ? MLTheme.hover : MLTheme.tile)
                border.color: on ? MLTheme.demo : MLTheme.line
                opacity: root._on && !on ? 0.5 : 1
                Column {
                    x: 14 * root.u; anchors.verticalCenter: parent.verticalCenter; width: parent.width - 28 * root.u
                    MLText { text: modelData.title; font.pixelSize: MLTheme.fsBody; font.weight: Font.DemiBold; color: parent.parent.on ? MLTheme.demo : MLTheme.text }
                    MLText { text: modelData.text; font.pixelSize: MLTheme.fsLabel; color: MLTheme.dim; width: parent.width }
                }
                MouseArea { id: sm; anchors.fill: parent; enabled: !root._on; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.pick = modelData.key }
            }
        }

        // where the demo flies (v1.2): the default site or one of the saved test sites
        Column {
            visible: !root._on && root._has
            width: col.width
            spacing: 6 * root.u
            MLText {
                text: qsTr("시연 위치  %1, %2").arg(root._has ? Number(mlDemo.origin[0]).toFixed(5) : "").arg(root._has ? Number(mlDemo.origin[1]).toFixed(5) : "")
                color: MLTheme.dim; font.pixelSize: MLTheme.fsLabel
            }
            Flow {
                width: parent.width
                spacing: 6 * root.u
                MLIconButton { size: 28 * root.u; label: qsTr("기본 위치"); onClicked: mlDemo.resetOrigin() }
                Repeater {
                    model: typeof mlMap !== "undefined" ? mlMap.favorites.slice(0, 5) : []
                    MLIconButton { size: 28 * root.u; label: modelData.name; tip: qsTr("저장한 시험장으로 시연 위치 옮기기"); onClicked: mlDemo.setOrigin(modelData.lat, modelData.lon) }
                }
            }
        }

        MLText {
            id: blockText
            property string reason: ""
            visible: !root._on && reason !== ""
            text: "⚠ " + reason
            width: col.width; wrapMode: Text.WordWrap
            color: MLTheme.caution; font.pixelSize: MLTheme.fsSmall
            Timer { interval: 1000; repeat: true; running: root.visible && root._has && !root._on; triggeredOnStart: true; onTriggered: blockText.reason = mlDemo.startBlockReason() }
        }
        Row {
            spacing: 8 * u
            MLCommandButton {
                visible: !root._on
                enabled: blockText.reason === ""
                text: qsTr("데모 시작")
                tone: "go"; twoStep: false
                implicitHeight: 40 * root.u
                onClicked: {
                    if (mlDemo.startBlockReason() !== "") return
                    if (typeof mlGuard !== "undefined" && mlGuard.opMode === "field") { root.prevOpMode = "field"; mlGuard.setOpMode("sim") }
                    if (mlDemo.start(root.pick)) { root.autoStage = 0; root.autoText = "" }
                    else if (root.prevOpMode === "field") { mlGuard.setOpMode("field"); root.prevOpMode = "" }
                }
            }
            MLCommandButton {
                visible: root._on
                text: qsTr("자동 시연 실행")
                tone: "go"; twoStep: false
                available: root.autoStage === 0 || root.autoStage === 4
                implicitHeight: 40 * root.u
                onClicked: { root.autoStage = 1; root.autoText = qsTr("시작…") }
            }
            MLCommandButton {
                visible: root._on
                text: qsTr("데모 종료")
                tone: "caution"; twoStep: true
                implicitHeight: 40 * root.u
                onClicked: {
                    if (typeof mlGuard !== "undefined" && mlGuard.running) mlGuard.stop()
                    mlDemo.stop()
                    if (root.prevOpMode === "field") { mlGuard.setOpMode("field"); root.prevOpMode = "" }
                    root.autoStage = 0; root.autoText = ""
                }
            }
        }
        MLText {
            visible: root.autoText !== ""
            width: parent.width; wrapMode: Text.WordWrap; elide: Text.ElideNone
            text: root.autoText; color: root.autoStage === 0 ? MLTheme.caution : MLTheme.demo; font.pixelSize: MLTheme.fsSmall
        }

        // while running: speed, per-vehicle link loss
        Column {
            visible: root._on
            width: parent.width
            spacing: 8 * root.u
            MLSectionTitle { text: qsTr("시뮬레이션 제어") }
            Row {
                spacing: 6 * root.u
                MLText { text: qsTr("속도"); color: MLTheme.dim; font.pixelSize: MLTheme.fsSmall; anchors.verticalCenter: parent.verticalCenter; width: 70 * root.u }
                Repeater {
                    model: [1, 2, 4]
                    MLIconButton { size: 30 * root.u; label: modelData + "×"; checked: root._on && mlDemo.timeScale === modelData; tone: MLTheme.demo; onClicked: mlDemo.timeScale = modelData }
                }
            }
            Row {
                spacing: 6 * root.u
                MLText { text: qsTr("통신 두절"); color: MLTheme.dim; font.pixelSize: MLTheme.fsSmall; anchors.verticalCenter: parent.verticalCenter; width: 70 * root.u }
                Repeater {
                    model: root._on ? mlDemo.vehicles : []
                    MLIconButton {
                        size: 30 * root.u
                        label: "D" + modelData.sysid + (modelData.linkCut ? qsTr(" 복구") : qsTr(" 끊기"))
                        checked: modelData.linkCut
                        tone: MLTheme.warning
                        onClicked: mlDemo.setLinkCut(modelData.sysid, !modelData.linkCut)
                    }
                }
            }
            Row {
                spacing: 6 * root.u
                MLText { text: qsTr("조종기"); color: MLTheme.dim; font.pixelSize: MLTheme.fsSmall; anchors.verticalCenter: parent.verticalCenter; width: 70 * root.u }
                Repeater {
                    model: root._on ? mlDemo.vehicles : []
                    MLIconButton {
                        size: 30 * root.u
                        label: "D" + modelData.sysid + (modelData.rcLost ? qsTr(" 켜기") : qsTr(" 끄기"))
                        checked: !!modelData.rcLost
                        tone: MLTheme.warning
                        tip: qsTr("조종기 전원을 끈 상황: FC가 조종기 수신 없음을 보고합니다")
                        onClicked: mlDemo.setRcLost(modelData.sysid, !modelData.rcLost)
                    }
                }
            }
            Row {
                spacing: 6 * root.u
                MLText { text: qsTr("배터리"); color: MLTheme.dim; font.pixelSize: MLTheme.fsSmall; anchors.verticalCenter: parent.verticalCenter; width: 70 * root.u }
                Repeater {
                    model: root._on ? mlDemo.vehicles : []
                    MLIconButton {
                        size: 30 * root.u
                        label: "D" + modelData.sysid + qsTr(" 25%")
                        tone: MLTheme.caution
                        tip: qsTr("배터리 부족 훈련: 잔량을 25%로 — 계속 날면 15%에서 PX4식 복귀(RTL)")
                        onClicked: mlDemo.setBattery(modelData.sysid, 25)
                    }
                }
            }
            Row {
                spacing: 6 * root.u
                MLText { text: qsTr("배터리 고정"); color: MLTheme.dim; font.pixelSize: MLTheme.fsSmall; anchors.verticalCenter: parent.verticalCenter; width: 70 * root.u }
                MLIconButton {
                    objectName: "demoHoldBattery"
                    size: 30 * root.u; tone: MLTheme.demo
                    label: root._on && mlDemo.holdBattery ? qsTr("켜짐 — 배터리가 줄지 않음") : qsTr("꺼짐 — 비행하면 배터리 감소")
                    checked: root._on && mlDemo.holdBattery
                    tip: qsTr("오래 도는 시연용: 시뮬레이션 배터리를 지금 잔량에 고정합니다 (실기체와 무관)")
                    onClicked: mlDemo.holdBattery = !mlDemo.holdBattery
                }
            }
            Row {
                spacing: 6 * root.u
                MLText { text: qsTr("반복"); color: MLTheme.dim; font.pixelSize: MLTheme.fsSmall; anchors.verticalCenter: parent.verticalCenter; width: 70 * root.u }
                MLIconButton { size: 30 * root.u; label: root.repeatRuns ? qsTr("반복 재생 켜짐") : qsTr("반복 재생 꺼짐"); checked: root.repeatRuns; tone: MLTheme.demo; onClicked: root.repeatRuns = !root.repeatRuns }
                MLText { visible: root.runCount > 1; text: qsTr("%1회째").arg(root.runCount); color: MLTheme.dim; font.pixelSize: MLTheme.fsLabel; anchors.verticalCenter: parent.verticalCenter }
            }
            MLText {
                width: parent.width; wrapMode: Text.WordWrap; elide: Text.ElideNone
                color: MLTheme.dim; font.pixelSize: MLTheme.fsLabel
                text: qsTr("통신 두절은 해당 기체의 송수신을 모두 끊습니다. ACACT가 회피 중이던 기체는 PX4 Offboard 상실 페일세이프(1초)로 정지·HOLD 합니다.")
                    + "\n" + qsTr("직접 만든 미션을 계속 돌리려면: 계획 화면에서 미션 끝에 '항목으로 이동(Jump)'을 넣고 이동할 항목 번호와 반복 횟수(예: 999)를 정해 데모 기체에 전송하세요.")
            }
        }
    }
    }

    MLPanelChrome { radius: parent.radius }   // v1.3.26 premium glass finish (flat look when 3D effects are off)
}
