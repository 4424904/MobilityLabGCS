import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs

import QGroundControl
import QGroundControl.Controls

// ACACT 운용 패널 — the built-in guard (MLAcactRuntime), no terminal, no external program.
//
//   운용     [가드 시작/종료] · [일괄 시작] · [다음 단계] [대기 기체만] · [자동 진행] · [전체 HOLD] [재개]
//            기체별 상태(감시/회피/양보/조종기·운용자 우선/두절) · 기체 간 거리 · 최소 이격 기록
//   사전점검  기체별 점검 결과
//   설정     시연 구역(원점·방위) · 판단/해제/회피/ACACT/통신 파라미터 (기본값 표시, 복원)
//   지원범위  ACACT 지원 범위와 안전 동작
//
// Commands that move vehicles take two presses; 전체 HOLD takes one.
Rectangle {
    id: root

    signal closeRequested()
    signal detachRequested()
    signal attachRequested()
    property bool detachable: false     // show "새 창" (open in its own window, e.g. on a second monitor)
    property bool attachable: false     // in its own window: show "주 화면으로"

    readonly property real u:       MLTheme.u
    readonly property bool _run:    typeof mlGuard !== "undefined" && mlGuard.running
    property int  tab:              0

    implicitWidth:  560 * u
    color:          MLTheme.glassStrong
    radius:         MLTheme.panelRadius
    border.color:   MLTheme.glassEdgeHi

    function stateText(d) {
        if (!d.connected) return qsTr("연결 끊김")
        if (!d.fresh) return qsTr("텔레메트리 두절")
        if (d.own) return qsTr("회피 중")
        if (d.yield) return qsTr("양보")
        if (d.lock) return qsTr("조종기/운용자 우선")
        if (!d.supported) return qsTr("장애물로 고려")
        return qsTr("감시")
    }
    function stateColor(d) {
        if (!d.connected || !d.fresh || d.own) return MLTheme.warning
        if (d.lock || d.yield) return MLTheme.caution
        if (!d.supported) return MLTheme.dim
        return MLTheme.active
    }

    component Btn: MLCommandButton { compact: true; implicitHeight: 34 * MLTheme.u }
    component Caption: MLText { color: MLTheme.dim; font.pixelSize: MLTheme.fsLabel; font.letterSpacing: 0.8 * MLTheme.u }

    ColumnLayout {
        anchors.fill:       parent
        anchors.margins:    16 * u
        spacing:            10 * u

        // ---- header ---------------------------------------------------------
        RowLayout {
            Layout.fillWidth: true
            spacing: 10 * u
            Rectangle {
                width: 8 * u; height: width; radius: width / 2
                color: !root._run ? MLTheme.faint : (mlGuard.worstLevel >= 2 ? MLTheme.warning : (mlGuard.avoiding > 0 || mlGuard.worstLevel === 1 ? MLTheme.caution : MLTheme.active))
            }
            MLText { text: qsTr("ACACT 충돌 회피"); font.pixelSize: MLTheme.fsValue; font.weight: Font.DemiBold; color: MLTheme.bright }
            MLText {
                Layout.fillWidth: true
                font.pixelSize: MLTheme.fsSmall
                color: MLTheme.dim
                elide: Text.ElideRight
                text: !root._run ? qsTr("정지") : (mlGuard.guardEnabled ? qsTr("감시 중 · %1").arg(MLTheme.duration(mlGuard.guardTime)) : qsTr("일시정지 (전체 HOLD)"))
            }
            MLCommandButton {
                visible: root.detachable || root.attachable
                compact: true; twoStep: false; implicitHeight: 30 * MLTheme.u
                text: root.attachable ? qsTr("주 화면으로") : qsTr("새 창")
                onClicked: root.attachable ? root.attachRequested() : root.detachRequested()
            }
            Rectangle {
                Layout.preferredWidth: 30 * u; Layout.preferredHeight: 30 * u
                radius: 4 * u
                color: closeMouse.containsMouse ? MLTheme.panelRaised : "transparent"
                border.color: MLTheme.line
                Text { anchors.centerIn: parent; text: "✕"; color: MLTheme.label; font.pixelSize: MLTheme.fsSmall }
                MouseArea { id: closeMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.closeRequested() }
            }
        }

        // ---- tabs -----------------------------------------------------------
        Row {
            Layout.fillWidth: true
            spacing: 2 * u
            Repeater {
                model: [qsTr("운용"), qsTr("미션 검사"), qsTr("사전 점검"), qsTr("설정"), qsTr("지원 범위")]
                Rectangle {
                    required property int index
                    required property string modelData
                    width: tabText.implicitWidth + 24 * u; height: 30 * u; radius: 4 * u
                    color: root.tab === index ? MLTheme.panelRaised : "transparent"
                    border.color: root.tab === index ? MLTheme.lineStrong : "transparent"
                    MLText { id: tabText; anchors.centerIn: parent; text: parent.modelData; font.pixelSize: MLTheme.fsSmall; color: root.tab === parent.index ? MLTheme.text : MLTheme.dim }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.tab = parent.index }
                }
            }
        }
        Rectangle { Layout.fillWidth: true; height: 1; color: MLTheme.line }

        // ================= 운용 =================
        ColumnLayout {
            visible: root.tab === 0
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 10 * u

            RowLayout {
                Layout.fillWidth: true
                spacing: 8 * u
                Btn {
                    visible: !root._run
                    text: qsTr("가드 시작"); tone: "go"; twoStep: false
                    available: QGroundControl.multiVehicleManager.vehicles.count > 0
                    disabledReason: qsTr("연결된 기체가 없습니다")
                    onClicked: { if (mlGuard.start()) MLState.command(qsTr("ACACT 가드 시작")) }
                }
                Btn {
                    visible: root._run
                    text: qsTr("가드 종료"); tone: "caution"
                    onClicked: { mlGuard.stop(); MLState.command(qsTr("ACACT 가드 종료")) }
                }
                Btn {
                    text: mlGuard.startInProgress ? qsTr("일괄 시작 중단") : qsTr("일괄 시작 (시동·이륙)")
                    tone: mlGuard.startInProgress ? "caution" : "go"
                    available: root._run && mlGuard.guardEnabled
                    disabledReason: qsTr("가드를 먼저 시작하세요")
                    // v1.3.9: a plan without a SITL record starts only after the operator has read what was
                    // and was not checked and confirmed it (same rule as before, now asked at the button)
                    onClicked: {
                        if (mlGuard.startInProgress) mlGuard.abortStart()
                        else if (mlGuard.opMode === "field" && !mlGuard.planSimVerified) unverifiedConfirm.open()
                        else mlGuard.startFlight()
                    }
                }
                Item { Layout.fillWidth: true }
                Btn { text: qsTr("전체 HOLD"); tone: "caution"; twoStep: false; onClicked: { mlGuard.holdAll(); MLState.command(qsTr("전체 HOLD")) } }
            }
            Flow {
                Layout.fillWidth: true
                spacing: 6 * u
                Btn { text: qsTr("다음 단계"); tone: "go"; available: root._run; onClicked: mlGuard.sync(false) }
                Btn { text: qsTr("대기 기체만 출발"); available: root._run; onClicked: mlGuard.sync(true) }
                Btn { text: qsTr("재개"); available: root._run && !mlGuard.guardEnabled; onClicked: mlGuard.resume() }
                Btn {
                    text: mlGuard.autoMode ? qsTr("자동 진행 켜짐") : qsTr("자동 진행 꺼짐")
                    tone: "active"; selected: mlGuard.autoMode; twoStep: false
                    onClicked: mlGuard.autoMode = !mlGuard.autoMode
                }
            }

            // ---- operating mode warnings (v1.3.9: only real conflicts; SITL state is shown below) ----
            Rectangle {
                visible: mlGuard.opModeProblem !== ""
                Layout.fillWidth: true
                Layout.preferredHeight: omRow.implicitHeight + 16 * u
                radius: 6 * u
                color: String(MLTheme.cautionFill)
                border.color: MLTheme.caution
                RowLayout {
                    id: omRow
                    anchors.fill: parent
                    anchors.margins: 8 * u
                    anchors.leftMargin: 12 * u
                    spacing: 10 * u
                    MLText {
                        Layout.fillWidth: true
                        wrapMode: Text.WordWrap
                        font.pixelSize: MLTheme.fsSmall
                        color: MLTheme.caution
                        text: mlGuard.opModeProblem
                    }
                }
            }
            // ---- v1.3.9 SITL pre-check of the current plan: optional, always visible ----
            Rectangle {
                visible: mlGuard.opModeProblem === ""
                Layout.fillWidth: true
                Layout.preferredHeight: sitlRow.implicitHeight + 12 * u
                radius: 6 * u
                color: String(MLTheme.tile)
                border.color: mlGuard.planSimVerified ? String(MLTheme.alpha(MLTheme.active, 0.6)) : MLTheme.line
                RowLayout {
                    id: sitlRow
                    anchors.fill: parent
                    anchors.margins: 6 * u
                    anchors.leftMargin: 12 * u
                    spacing: 8 * u
                    Rectangle { width: 8 * u; height: width; radius: width / 2; color: mlGuard.planSimVerified ? MLTheme.active : MLTheme.faint }
                    MLText {
                        Layout.fillWidth: true
                        wrapMode: Text.WordWrap
                        font.pixelSize: MLTheme.fsSmall
                        color: mlGuard.planSimVerified ? MLTheme.active : MLTheme.label
                        text: mlGuard.planSimVerified ? qsTr("SITL 사전 검증 완료 · '%1'").arg(mlGuard.planTitle)
                                                      : qsTr("SITL 사전 검증 없음 · '%1' — 선택 사항입니다. 실비행 일괄 시작 때 운용자 확인을 받습니다.").arg(mlGuard.planTitle)
                    }
                    Text {
                        text: mlGuard.opMode === "field" ? qsTr("실비행") : qsTr("시뮬레이션")
                        color: mlGuard.opMode === "field" ? MLTheme.warning : String(MLTheme.accent)
                        font.family: MLTheme.sans; font.pixelSize: MLTheme.fsLabel; font.weight: Font.DemiBold
                    }
                }
            }

            // ---- scenario (scenarios.py → build, upload, verify; guard.py `load`) ----
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: scCol.implicitHeight + 20 * u
                radius: 6 * u
                color: String(MLTheme.tile)
                border.color: mlGuard.scenario !== "" ? String(MLTheme.alpha(MLTheme.active, 0.45)) : MLTheme.line
                ColumnLayout {
                    id: scCol
                    anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top
                    anchors.margins: 10 * u
                    spacing: 8 * u
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8 * u
                        Caption { text: qsTr("시나리오") }
                        MLText {
                            Layout.fillWidth: true
                            elide: Text.ElideRight
                            font.pixelSize: MLTheme.fsSmall
                            color: mlGuard.busyText !== "" ? MLTheme.caution : (mlGuard.scenario !== "" ? MLTheme.active : MLTheme.dim)
                            text: mlGuard.busyText !== "" ? mlGuard.busyText
                                  : mlGuard.scenario !== "" ? qsTr("준비됨 · %1 / %2").arg(mlGuard.scenario).arg(mlGuard.scenarioMode === "demo" ? qsTr("본 시연") : qsTr("리허설"))
                                  : mlGuard.activeIds === "" ? qsTr("제어 가능한 PX4 기체 없음") : qsTr("미업로드 · 대상 %1").arg(mlGuard.activeIds)
                        }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 8 * u
                        QGCComboBox {
                            id: scCombo
                            Layout.fillWidth: true
                            model: mlGuard.scenarios
                            textRole: "title"
                            enabled: mlGuard.scenarios.length > 0
                        }
                        Btn { text: qsTr("본 시연"); tone: "active"; twoStep: false; selected: scMode.demo; onClicked: scMode.demo = true }
                        Btn { text: qsTr("리허설"); tone: "active"; twoStep: false; selected: !scMode.demo; onClicked: scMode.demo = false }
                        QtObject { id: scMode; property bool demo: mlGuard.scenarioMode !== "rehearsal" }
                        Btn {
                            text: qsTr("업로드")
                            tone: "go"
                            readonly property var _sel: scCombo.currentIndex >= 0 && scCombo.currentIndex < mlGuard.scenarios.length ? mlGuard.scenarios[scCombo.currentIndex] : null
                            available: _sel !== null && _sel.available && mlGuard.site.lat !== undefined && mlGuard.busyText === ""
                            disabledReason: mlGuard.site.lat === undefined ? qsTr("설정 탭에서 시연 구역을 먼저 정하세요")
                                           : (_sel !== null && !_sel.available) ? qsTr("이 기체 수에서는 쓸 수 없는 시나리오")
                                           : qsTr("업로드 진행 중")
                            onClicked: mlGuard.loadScenario(_sel.name, scMode.demo ? "demo" : "rehearsal")
                        }
                    }
                    MLText {
                        Layout.fillWidth: true
                        wrapMode: Text.WordWrap
                        font.pixelSize: MLTheme.fsLabel
                        color: MLTheme.faint
                        text: qsTr("리허설 = 기체별 층 고도로 수직 분리 · 본 시연 = 시나리오 공통 고도. 지상·시동 꺼짐 상태에서만 업로드됩니다.")
                    }
                }
            }

            Caption { text: qsTr("기체"); Layout.topMargin: 4 * u }
            Repeater {
                model: root._run ? mlGuard.drones : []
                Rectangle {
                    required property var modelData
                    Layout.fillWidth: true
                    Layout.preferredHeight: 44 * u
                    radius: 6 * u
                    color: modelData.own ? String(MLTheme.warningFill) : String(MLTheme.tile)
                    border.color: modelData.own ? String(MLTheme.alpha(MLTheme.warning, 0.6)) : MLTheme.line
                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 12 * u
                        anchors.rightMargin: 12 * u
                        spacing: 12 * u
                        Rectangle { Layout.preferredWidth: 3 * u; Layout.preferredHeight: 24 * u; color: MLTheme.vehicleColor(modelData.sysid) }
                        Text { text: modelData.id; color: MLTheme.vehicleColor(modelData.sysid); font.family: MLTheme.mono; font.pixelSize: MLTheme.fsBody; Layout.preferredWidth: 32 * u }
                        MLText { text: root.stateText(modelData); color: root.stateColor(modelData); font.pixelSize: MLTheme.fsSmall; font.weight: Font.DemiBold; Layout.preferredWidth: 120 * u }
                        Text { text: modelData.mode; color: MLTheme.label; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsSmall; Layout.preferredWidth: 80 * u }
                        Text { text: Number(modelData.alt).toFixed(1) + " m"; color: MLTheme.text; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsSmall; Layout.preferredWidth: 64 * u }
                        Item { Layout.fillWidth: true }
                        Text { text: qsTr("개입 %1").arg(modelData.takeovers); color: MLTheme.dim; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsLabel }
                    }
                }
            }
            MLText {
                visible: !root._run
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                color: MLTheme.dim
                font.pixelSize: MLTheme.fsSmall
                text: qsTr("가드를 시작하면 연결된 모든 기체를 감시합니다. 충돌이 예측되면 PX4 멀티콥터를 Offboard 로 잠시 넘겨받아 피하고, 위험이 사라지면 미션으로 돌려보냅니다. 조종기·운용자 명령이 항상 우선합니다.")
            }

            Caption { text: qsTr("기체 간 거리 (지금 / 최소 기록)"); visible: root._run && mlGuard.pairs.length > 0; Layout.topMargin: 4 * u }
            Repeater {
                model: root._run ? mlGuard.pairs : []
                RowLayout {
                    id: pairRow
                    required property var modelData
                    Layout.fillWidth: true
                    spacing: 10 * u
                    readonly property color c: modelData.level >= 2 ? MLTheme.warning : (modelData.level === 1 ? MLTheme.caution : MLTheme.text)
                    Text { text: pairRow.modelData.a + " – " + pairRow.modelData.b; color: MLTheme.label; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsSmall; Layout.preferredWidth: 90 * u }
                    Text { text: Number(pairRow.modelData.d).toFixed(1) + " m"; color: pairRow.c; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsBody; Layout.preferredWidth: 80 * u }
                    Text { text: "Δz " + Number(pairRow.modelData.dz).toFixed(1); color: MLTheme.dim; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsSmall; Layout.preferredWidth: 70 * u }
                    Text {
                        visible: pairRow.modelData.level > 0
                        text: qsTr("예측 %1 m · %2 s").arg(Number(pairRow.modelData.cpa).toFixed(1)).arg(Number(pairRow.modelData.tcpa).toFixed(0))
                        color: pairRow.c; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsSmall
                    }
                    Item { Layout.fillWidth: true }
                    Text {
                        text: pairRow.modelData.min !== undefined && pairRow.modelData.min !== null ? qsTr("최소 %1 m").arg(Number(pairRow.modelData.min).toFixed(1)) : ""
                        color: MLTheme.dim; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsSmall
                    }
                }
            }
            Item { Layout.fillHeight: true }
            MLText {
                visible: mlGuard.lastLogFile !== ""
                Layout.fillWidth: true
                elide: Text.ElideMiddle
                color: MLTheme.faint
                font.pixelSize: MLTheme.fsLabel
                text: qsTr("기록: %1").arg(mlGuard.lastLogFile)
            }
        }

        // ================= 미션 검사 =================
        // user-defined missions (QGC 계획 화면 or .plan files) checked per vehicle and per pair,
        // re-run on every mission / fence change. Errors block 일괄 시작; warnings do not.
        FileDialog {
            id: planDialog
            property int  sysid: 0
            property bool saving: false
            nameFilters: [qsTr("미션 계획 파일 (*.plan)")]
            fileMode: saving ? FileDialog.SaveFile : FileDialog.OpenFile
            onAccepted: saving ? mlGuard.savePlanFile(sysid, selectedFile) : mlGuard.uploadPlanFile(sysid, selectedFile)
        }
        Flickable {
            visible: root.tab === 1
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            contentHeight: mcCol.implicitHeight
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar { width: 4 * u }
            readonly property var mc: mlGuard.missionCheck
            ColumnLayout {
                id: mcCol
                width: parent.width - 8 * u
                spacing: 8 * u
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8 * u
                    Rectangle {
                        Layout.preferredHeight: 26 * u
                        Layout.preferredWidth: mcBadge.implicitWidth + 18 * u
                        radius: 13 * u
                        readonly property var mc: mlGuard.missionCheck
                        color: mc.errors > 0 ? String(MLTheme.warningFill) : (mc.warnings > 0 ? String(MLTheme.cautionFill) : String(MLTheme.alpha(MLTheme.active, 0.15)))
                        border.color: mc.errors > 0 ? MLTheme.warning : (mc.warnings > 0 ? MLTheme.caution : MLTheme.active)
                        MLText {
                            id: mcBadge
                            anchors.centerIn: parent
                            font.pixelSize: MLTheme.fsSmall; font.weight: Font.DemiBold
                            color: parent.border.color
                            text: parent.mc.vehicles === undefined ? qsTr("검사 전")
                                  : parent.mc.errors > 0 ? qsTr("오류 %1 · 주의 %2").arg(parent.mc.errors).arg(parent.mc.warnings)
                                  : parent.mc.warnings > 0 ? qsTr("비행 가능 · 주의 %1").arg(parent.mc.warnings) : qsTr("이상 없음")
                        }
                    }
                    MLText {
                        Layout.fillWidth: true
                        font.pixelSize: MLTheme.fsLabel; color: MLTheme.faint
                        text: mlGuard.missionCheck.time ? qsTr("마지막 검사 %1 · 미션·지오펜스가 바뀌면 자동으로 다시 검사").arg(mlGuard.missionCheck.time) : ""
                        elide: Text.ElideRight
                    }
                    Btn { text: qsTr("다시 검사"); twoStep: false; onClicked: mlGuard.validateMissions() }
                }
                Repeater {
                    model: mlGuard.missionCheck.vehicles || []
                    Rectangle {
                        id: mv
                        required property var modelData
                        Layout.fillWidth: true
                        Layout.preferredHeight: mvCol.implicitHeight + 18 * u
                        radius: 6 * u
                        color: String(MLTheme.tile)
                        border.color: modelData.worst >= 2 ? String(MLTheme.alpha(MLTheme.warning, 0.6)) : (modelData.worst === 1 ? String(MLTheme.alpha(MLTheme.caution, 0.55)) : MLTheme.line)
                        Rectangle { width: 3 * u; height: parent.height - 16 * u; x: 0; y: 8 * u; color: MLTheme.vehicleColor(mv.modelData.sysid) }
                        ColumnLayout {
                            id: mvCol
                            anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top
                            anchors.margins: 9 * u; anchors.leftMargin: 14 * u
                            spacing: 5 * u
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 10 * u
                                Text { text: mv.modelData.id; color: MLTheme.vehicleColor(mv.modelData.sysid); font.family: MLTheme.mono; font.pixelSize: MLTheme.fsBody; font.weight: Font.DemiBold }
                                MLText { text: mv.modelData.controlled ? qsTr("가드 제어") : qsTr("장애물로만"); color: MLTheme.dim; font.pixelSize: MLTheme.fsLabel }
                                Text {
                                    Layout.fillWidth: true
                                    elide: Text.ElideRight
                                    color: MLTheme.label; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsSmall
                                    text: mv.modelData.navItems > 0
                                          ? qsTr("%1 지점 · %2 m · %3 · 최고 %4 m").arg(mv.modelData.navItems).arg(Number(mv.modelData.length).toFixed(0)).arg(MLTheme.duration(mv.modelData.duration)).arg(Number(mv.modelData.maxAlt).toFixed(0))
                                          : qsTr("미션 없음")
                                }
                                Btn { text: qsTr("불러오기"); twoStep: false; available: mlGuard.busyText === ""; disabledReason: mlGuard.busyText; onClicked: { planDialog.sysid = mv.modelData.sysid; planDialog.saving = false; planDialog.open() } }
                                Btn { text: qsTr("저장"); twoStep: false; available: mv.modelData.navItems > 0; disabledReason: qsTr("저장할 미션 없음"); onClicked: { planDialog.sysid = mv.modelData.sysid; planDialog.saving = true; planDialog.open() } }
                            }
                            Repeater {
                                model: mv.modelData.issues
                                RowLayout {
                                    required property var modelData
                                    Layout.fillWidth: true
                                    spacing: 8 * u
                                    Rectangle { Layout.preferredWidth: 6 * u; Layout.preferredHeight: 6 * u; radius: 3 * u; Layout.alignment: Qt.AlignTop; Layout.topMargin: 5 * u
                                                color: modelData.level >= 2 ? MLTheme.warning : (modelData.level === 1 ? MLTheme.caution : MLTheme.faint) }
                                    MLText { Layout.fillWidth: true; wrapMode: Text.WordWrap; text: modelData.text; font.pixelSize: MLTheme.fsSmall
                                             color: modelData.level >= 2 ? MLTheme.text : MLTheme.label }
                                }
                            }
                        }
                    }
                }
                Caption { text: qsTr("기체 사이 (경로 최소 거리 / 동시 출발 예측 / 이착륙 간격)"); visible: (mlGuard.missionCheck.pairs || []).length > 0; Layout.topMargin: 4 * u }
                Repeater {
                    model: mlGuard.missionCheck.pairs || []
                    ColumnLayout {
                        id: mp
                        required property var modelData
                        Layout.fillWidth: true
                        spacing: 3 * u
                        readonly property color c: modelData.worst >= 2 ? MLTheme.warning : (modelData.worst === 1 ? MLTheme.caution : MLTheme.text)
                        function m(x) { return x === undefined || x === null ? "—" : Number(x).toFixed(1) + " m" }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 10 * u
                            Text { text: mp.modelData.a + " – " + mp.modelData.b; color: MLTheme.label; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsSmall; Layout.preferredWidth: 80 * u }
                            Text { text: mp.m(mp.modelData.pathMin); color: mp.c; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsBody; Layout.preferredWidth: 76 * u }
                            Text { text: mp.modelData.timedMin === undefined || mp.modelData.timedMin === null ? "—" : mp.m(mp.modelData.timedMin) + " @" + Number(mp.modelData.timedAt).toFixed(0) + "s"
                                   color: MLTheme.dim; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsSmall; Layout.preferredWidth: 110 * u }
                            Text { text: mp.m(mp.modelData.padMin); color: MLTheme.dim; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsSmall }
                            Item { Layout.fillWidth: true }
                        }
                        Repeater {
                            model: mp.modelData.issues
                            MLText { required property var modelData; Layout.fillWidth: true; wrapMode: Text.WordWrap; text: "· " + modelData.text; font.pixelSize: MLTheme.fsSmall
                                     color: modelData.level >= 2 ? MLTheme.warning : MLTheme.caution }
                        }
                    }
                }
                MLText {
                    Layout.fillWidth: true
                    Layout.topMargin: 6 * u
                    wrapMode: Text.WordWrap
                    font.pixelSize: MLTheme.fsLabel
                    color: MLTheme.faint
                    text: qsTr("경로 근접·동시 출발 근접은 ACACT 가 회피하므로 '주의'입니다. 고도·거리·지오펜스·이륙점·이착륙 간격 오류는 일괄 시작을 막습니다. 미션은 계획 화면에서 편집하거나 .plan 파일로 불러옵니다.")
                }
            }
        }

        // ================= 사전 점검 =================
        ColumnLayout {
            visible: root.tab === 2
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 8 * u
            RowLayout {
                Layout.fillWidth: true
                MLText { text: qsTr("시동 전 기체별 확인 (일괄 시작 때 다시 확인합니다)"); color: MLTheme.label; font.pixelSize: MLTheme.fsSmall; Layout.fillWidth: true }
                Btn { text: qsTr("다시 점검"); twoStep: false; onClicked: mlGuard.runPreflight() }
            }
            Repeater {
                model: mlGuard.preflight
                Rectangle {
                    id: pfItem
                    required property var modelData
                    Layout.fillWidth: true
                    Layout.preferredHeight: pfCol.implicitHeight + 16 * u
                    radius: 6 * u
                    color: String(MLTheme.tile)
                    border.color: modelData.ok ? MLTheme.line : String(MLTheme.alpha(MLTheme.caution, 0.55))
                    Column {
                        id: pfCol
                        x: 12 * u; y: 8 * u
                        width: parent.width - 24 * u
                        spacing: 3 * u
                        Row {
                            spacing: 10 * u
                            Text { text: pfItem.modelData.id; color: MLTheme.vehicleColor(pfItem.modelData.sysid); font.family: MLTheme.mono; font.pixelSize: MLTheme.fsBody }
                            MLText { text: pfItem.modelData.ok ? qsTr("이상 없음") : qsTr("확인 필요"); color: pfItem.modelData.ok ? MLTheme.active : MLTheme.caution; font.pixelSize: MLTheme.fsSmall; font.weight: Font.DemiBold }
                        }
                        Repeater {
                            model: pfItem.modelData.issues
                            MLText { required property string modelData; width: pfCol.width; wrapMode: Text.WordWrap; text: "· " + modelData; color: MLTheme.label; font.pixelSize: MLTheme.fsSmall }
                        }
                    }
                }
            }
            Item { Layout.fillHeight: true }
        }

        // ================= 설정 =================
        Flickable {
            visible: root.tab === 3
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            contentHeight: setCol.implicitHeight
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar { width: 4 * u }
            ColumnLayout {
                id: setCol
                width: parent.width - 8 * u
                spacing: 8 * u

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8 * u
                    Caption { text: qsTr("화면 언어"); Layout.fillWidth: true }
                    Btn { text: "한국어"; tone: "active"; twoStep: false; selected: typeof mlUi !== "undefined" && mlUi.language === "ko"; onClicked: mlUi.language = "ko" }
                    Btn { text: "English"; tone: "active"; twoStep: false; selected: typeof mlUi !== "undefined" && mlUi.language === "en"; onClicked: mlUi.language = "en" }
                }
                Caption { text: qsTr("바로 적용됩니다 · 기본 설정 화면의 일부 항목 이름은 프로그램을 다시 시작하면 바뀝니다"); Layout.fillWidth: true; wrapMode: Text.WordWrap; opacity: 0.7 }
                Caption { text: qsTr("운용 모드 — 연결된 기체로 자동 결정") }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8 * u
                    MLText {
                        text: mlGuard.opMode === "field" ? qsTr("실비행 (실기체)") : qsTr("시뮬레이션 (SITL·데모)")
                        color: mlGuard.opMode === "field" ? MLTheme.warning : MLTheme.accent
                        font.pixelSize: MLTheme.fsSmall; font.weight: Font.DemiBold
                    }
                    Item { Layout.fillWidth: true }
                    Repeater {
                        model: mlGuard.fleetKinds
                        Text {
                            required property var modelData
                            visible: modelData.connected
                            text: modelData.id + (modelData.sim === 2 ? " DEMO" : (modelData.sim === 1 ? " SIM" : (modelData.sim === 0 ? " REAL" : " ?")))
                            color: modelData.sim === 0 ? MLTheme.warning : (modelData.sim >= 1 ? String(MLTheme.accent) : MLTheme.faint)
                            font.family: MLTheme.mono; font.pixelSize: MLTheme.fsLabel
                        }
                    }
                }
                MLText {
                    Layout.fillWidth: true
                    wrapMode: Text.WordWrap
                    font.pixelSize: MLTheme.fsLabel
                    color: mlGuard.opModeProblem !== "" ? MLTheme.caution : MLTheme.faint
                    text: mlGuard.opModeProblem !== "" ? mlGuard.opModeProblem
                          : (mlGuard.opMode === "field" ? qsTr("실비행: 실기체만 연결되어 있습니다. 실기체와 시뮬레이션 기체가 섞이거나 종류를 아직 모르는 기체가 있으면 가드·일괄 시작을 하지 않습니다. SITL 사전 검증은 선택이며, 검증 기록이 없는 계획은 일괄 시작 때 운용자 확인을 받습니다.")
                                                         : qsTr("시뮬레이션: 시뮬레이션 기체만 연결되어 있습니다. 비행을 끝까지 마치면(최소 이격 이상, 내부 오류 없음) 그 계획의 SITL 검증 기록으로 남습니다."))
                }
                Caption { text: qsTr("SITL 검증 기록 (최근)"); visible: mlGuard.simRecords.length > 0 }
                Repeater {
                    model: mlGuard.simRecords.slice(0, 6)
                    RowLayout {
                        required property var modelData
                        Layout.fillWidth: true
                        spacing: 10 * u
                        Text { text: modelData.date; color: MLTheme.dim; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsLabel }
                        MLText { text: modelData.title; color: MLTheme.label; font.pixelSize: MLTheme.fsSmall; Layout.fillWidth: true; elide: Text.ElideRight }
                        Text { text: (modelData.minSep !== undefined && modelData.minSep !== null ? qsTr("최소 %1 m").arg(Number(modelData.minSep).toFixed(1)) : "") + qsTr(" · 개입 %1").arg(modelData.takeovers)
                               color: MLTheme.dim; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsLabel }
                    }
                }
                Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: MLTheme.line; Layout.topMargin: 4 * u }

                Caption { text: qsTr("기체 프로필 (MAVLink ID 별 · 이름, 통신, 완충 비행 시간)") }
                Repeater {
                    model: mlGuard.vehicleProfiles
                    RowLayout {
                        id: vp
                        required property var modelData
                        Layout.fillWidth: true
                        spacing: 6 * u
                        Rectangle { Layout.preferredWidth: 3 * u; Layout.preferredHeight: 22 * u; color: MLTheme.vehicleColor(vp.modelData.sysid); opacity: vp.modelData.connected ? 1 : 0.35 }
                        Text { text: vp.modelData.id; color: MLTheme.vehicleColor(vp.modelData.sysid); font.family: MLTheme.mono; font.pixelSize: MLTheme.fsSmall; Layout.preferredWidth: 28 * u }
                        QGCTextField { Layout.preferredWidth: 96 * u; placeholderText: qsTr("이름"); text: vp.modelData.name; onEditingFinished: mlGuard.setVehicleProfile(vp.modelData.sysid, "name", text) }
                        QGCTextField { Layout.fillWidth: true; placeholderText: qsTr("통신 (예: SiK 915 #1, COM5)"); text: vp.modelData.link; onEditingFinished: mlGuard.setVehicleProfile(vp.modelData.sysid, "link", text) }
                        QGCTextField {
                            Layout.preferredWidth: 60 * u
                            placeholderText: qsTr("분")
                            text: vp.modelData.endurance > 0 ? Number(vp.modelData.endurance / 60).toFixed(0) : ""
                            validator: IntValidator { bottom: 1; top: 300 }
                            onEditingFinished: mlGuard.setVehicleProfile(vp.modelData.sysid, "endurance", text === "" ? -1 : Number(text) * 60)
                        }
                        MLText { text: vp.modelData.autoType !== "" ? vp.modelData.autoType : qsTr("연결 안 됨"); color: MLTheme.faint; font.pixelSize: MLTheme.fsLabel; Layout.preferredWidth: 110 * u; elide: Text.ElideRight }
                    }
                }
                MLText {
                    Layout.fillWidth: true; wrapMode: Text.WordWrap
                    font.pixelSize: MLTheme.fsLabel; color: MLTheme.faint
                    text: qsTr("완충 비행 시간(분)을 넣으면 그 기체의 미션 배터리 검사에 씁니다. 비우면 '완충 비행 가능 시간' 설정값을 씁니다.")
                }
                Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: MLTheme.line; Layout.topMargin: 4 * u }

                Caption { text: qsTr("시연 구역 (판단 좌표계 원점 · 전방 방위)") }
                MLText {
                    Layout.fillWidth: true
                    font.pixelSize: MLTheme.fsSmall
                    color: MLTheme.text
                    text: mlGuard.site.lat !== undefined
                          ? qsTr("%1, %2 · 방위 %3°%4").arg(Number(mlGuard.site.lat).toFixed(6)).arg(Number(mlGuard.site.lon).toFixed(6)).arg(Number(mlGuard.site.bearing).toFixed(0)).arg(mlGuard.site.fixed ? "" : qsTr(" (자동)"))
                          : qsTr("미설정 — 기체를 이륙 위치에 기수를 비행 방향으로 놓고 '기수 방향으로 자동'")
                }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8 * u
                    MLText { text: qsTr("배치"); color: MLTheme.dim; font.pixelSize: MLTheme.fsSmall }
                    Repeater {
                        model: [{k: "hwaseong", t: qsTr("화성 헬리패드 2×2")}, {k: "oregon", t: qsTr("오리건 이륙선")}, {k: "oregon2", t: qsTr("오리건 2")}]
                        Btn {
                            required property var modelData
                            text: modelData.t; tone: "active"; twoStep: false
                            selected: mlGuard.profile === modelData.k
                            available: !root._run; disabledReason: qsTr("가드 정지 상태에서")
                            onClicked: mlGuard.profile = modelData.k
                        }
                    }
                    Item { Layout.fillWidth: true }
                }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8 * u
                    MLText { text: qsTr("방위"); color: MLTheme.dim; font.pixelSize: MLTheme.fsSmall }
                    QGCTextField { id: bearingField; Layout.preferredWidth: 70 * u; text: mlGuard.site.bearing !== undefined ? Number(mlGuard.site.bearing).toFixed(0) : "0"; validator: DoubleValidator { bottom: 0; top: 360 } }
                    MLText { text: "°"; color: MLTheme.dim }
                    Item { Layout.fillWidth: true }
                    Btn { text: qsTr("기수 방향으로 자동"); twoStep: false; available: !root._run; disabledReason: qsTr("가드 정지 상태에서"); onClicked: mlGuard.setSiteFromVehicles(-1) }
                    Btn { text: qsTr("입력 방위로 설정"); twoStep: false; available: !root._run; disabledReason: qsTr("가드 정지 상태에서"); onClicked: mlGuard.setSiteFromVehicles(Number(bearingField.text)) }
                    Btn { text: qsTr("지우기"); twoStep: false; available: !root._run; disabledReason: qsTr("가드 정지 상태에서"); onClicked: mlGuard.clearSite() }
                }
                Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: MLTheme.line; Layout.topMargin: 4 * u }
                RowLayout {
                    Layout.fillWidth: true
                    Caption { text: qsTr("판단·회피 파라미터 (2대일 때는 원본의 2대 전용 기본값)"); Layout.fillWidth: true }
                    Btn { text: qsTr("기본값 복원"); onClicked: mlGuard.resetParams() }
                }
                Repeater {
                    model: mlGuard.params
                    RowLayout {
                        id: prow
                        required property var modelData
                        Layout.fillWidth: true
                        spacing: 8 * u
                        MLText { text: prow.modelData.group; color: MLTheme.faint; font.pixelSize: MLTheme.fsLabel; Layout.preferredWidth: 44 * u }
                        MLText { text: prow.modelData.label; color: prow.modelData.changed ? MLTheme.target : MLTheme.label; font.pixelSize: MLTheme.fsSmall; Layout.fillWidth: true; elide: Text.ElideRight }
                        QGCTextField {
                            Layout.preferredWidth: 80 * u
                            text: Number(prow.modelData.value).toFixed(2)
                            validator: DoubleValidator { bottom: prow.modelData.min; top: prow.modelData.max }
                            onEditingFinished: { if (Number(text) !== Number(prow.modelData.value)) mlGuard.setParam(prow.modelData.key, Number(text)) }
                        }
                        Text { text: prow.modelData.unit; color: MLTheme.dim; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsLabel; Layout.preferredWidth: 28 * u }
                        Text { text: qsTr("기본 %1").arg(Number(prow.modelData["default"]).toFixed(2)); color: MLTheme.faint; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsLabel; Layout.preferredWidth: 70 * u }
                    }
                }
            }
        }

        // ================= 지원 범위 =================
        ColumnLayout {
            visible: root.tab === 4
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 8 * u
            MLText { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: MLTheme.text; font.pixelSize: MLTheme.fsSmall; text: mlGuard.supportScope }
            MLText {
                Layout.fillWidth: true; wrapMode: Text.WordWrap; color: MLTheme.label; font.pixelSize: MLTheme.fsSmall
                text: qsTr("판단 로직은 원본 ACACT Guard(core.py)를 C++로 옮긴 것이며, 빌드할 때마다 원본 시뮬레이터 기록과 판단이 같은지 자동 비교합니다.\n\nGCS 를 닫으면 가드가 회피 중이던 기체는 HOLD 로 전환됩니다. GCS 가 비정상 종료되면 속도 명령이 끊겨 PX4 가 Offboard 상실 페일세이프(COM_OF_LOSS_T 후 Hold)로 들어갑니다 — PX4 파라미터를 원본 set_params.py 값으로 맞춰 두세요.\n\n실기 운용 전 반드시 SITL → 고도 분리 리허설 순서로 확인하세요.")
            }
            Item { Layout.fillHeight: true }
        }
    }

    // ---- v1.3.9 batch start of a plan that has no SITL record -----------------------------------------
    Popup {
        id: unverifiedConfirm
        parent: Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(560 * u, parent ? parent.width - 40 * u : 560 * u)
        padding: 18 * u
        modal: true
        dim: true
        closePolicy: Popup.CloseOnEscape
        background: Rectangle { color: MLTheme.panelSolid; radius: MLTheme.panelRadius; border.color: MLTheme.warning; border.width: 2 }
        contentItem: ColumnLayout {
            spacing: 10 * u
            MLText { text: qsTr("SITL 검증 기록 없이 실비행 일괄 시작"); font.pixelSize: MLTheme.fsValue; font.weight: Font.DemiBold; color: MLTheme.warning }
            MLText {
                Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone; font.pixelSize: MLTheme.fsSmall
                text: qsTr("'%1' 은(는) 시뮬레이션으로 끝까지 비행해 본 기록이 없습니다. ACACT 회피가 이 경로에서 어떻게 움직일지는 미리 확인되지 않았습니다.").arg(mlGuard.planTitle)
            }
            MLText { text: qsTr("시작 직전에 GCS가 다시 확인하는 것"); font.pixelSize: MLTheme.fsLabel; color: MLTheme.dim }
            MLText {
                Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone; font.pixelSize: MLTheme.fsSmall; color: MLTheme.label
                text: qsTr("· 실기체만 연결 (시뮬레이션·종류 미확인 기체 없음)\n· 기체별 사전 점검: 통신, GPS(3D·위성 10개 이상), 배터리 80% 이상, 조종기, MAV_SYS_ID, FC 시동 전 점검(Pre-Arm)\n· 다기체 미션 검사 오류 없음, 기체마다 자기 미션이 올라가 있음, 이륙점 일치\n· ACACT 가드 감시 중 — 하나라도 어긋나면 시작하지 않습니다")
            }
            MLText {
                Layout.fillWidth: true; wrapMode: Text.WordWrap; elide: Text.ElideNone; font.pixelSize: MLTheme.fsSmall; color: MLTheme.caution
                text: qsTr("기체마다 조종사가 조종기를 잡고, 이상하면 즉시 HOLD 또는 조종기로 개입하세요. 미리 확인하려면 [취소] 후 같은 미션을 SITL로 비행하세요.")
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 8 * u
                Item { Layout.fillWidth: true }
                Btn { text: qsTr("취소"); tone: "normal"; twoStep: false; onClicked: unverifiedConfirm.close() }
                Btn {
                    text: qsTr("확인하고 일괄 시작")
                    tone: "danger"
                    onClicked: {
                        unverifiedConfirm.close()
                        mlGuard.allowUnverifiedOnce()
                        mlGuard.startFlight()
                        MLState.command(qsTr("일괄 시작 (SITL 기록 없음 · 운용자 확인)"))
                    }
                }
            }
        }
    }

    MLPanelChrome { radius: parent.radius }   // v1.3.26 premium glass finish (flat look when 3D effects are off)
}
