import QtQuick
import QtQuick.Controls

import QGroundControl

// v1.3.1: shown once at start when the previous run did not end normally (crash, forced end, power loss).
// Shows the crash record if one was written, the last lines of that run's log, and offers the mission that
// was being written (autosave). Nothing is sent anywhere; the records stay in the log folder.
Item {
    id: root
    anchors.fill: parent
    readonly property real u: MLTheme.u
    readonly property bool have: typeof mlCrash !== "undefined" && mlCrash !== null
    readonly property bool show: have && mlCrash.previousAbnormal
    readonly property bool canRestore: typeof mlPlanEdit !== "undefined" && mlPlanEdit.autosaveAvailable
    property bool detail: false
    visible: show && MLState.bootDone      // v1.3.27: after the start-up screen, never under it
    z: 9000

    Rectangle { anchors.fill: parent; color: "#80000000"; MouseArea { anchors.fill: parent; onWheel: (wheel) => wheel.accepted = true } }     // v1.3.38 the mouse wheel stays here (it moved the map behind)

    Rectangle {
        id: card
        anchors.centerIn: parent
        width: Math.min(parent.width - 40 * root.u, (root.detail ? 860 : 560) * root.u)
        height: col.implicitHeight + 32 * root.u
        radius: MLTheme.panelRadius
        color: MLTheme.glassStrong
        border.color: MLTheme.caution
        Column {
            id: col
            x: 16 * root.u; y: 16 * root.u
            width: card.width - 32 * root.u
            spacing: 10 * root.u
            MLText {
                text: qsTr("이전 실행이 정상적으로 종료되지 않았습니다")
                font.pixelSize: MLTheme.fsBody; font.weight: Font.DemiBold; color: MLTheme.caution
            }
            MLText {
                width: parent.width; wrapMode: Text.WordWrap
                font.pixelSize: MLTheme.fsSmall; color: MLTheme.label
                text: root.have ? qsTr("시작: %1 · 버전 %2").arg(mlCrash.previousStart.replace("T", " ")).arg(mlCrash.previousVersion) + "\n"
                                  + (mlCrash.crashFile !== "" ? qsTr("프로그램 오류로 종료되었습니다. 오류 기록이 저장되어 있습니다.")
                                                             : qsTr("오류 기록은 없습니다 (작업 관리자 종료, 전원 차단, 강제 재부팅 등일 수 있습니다)."))
                                : ""
            }
            Rectangle {
                visible: root.have && mlCrash.crashSummary !== ""
                width: parent.width; height: sumTxt.implicitHeight + 12 * root.u; radius: 6 * root.u
                color: MLTheme.alpha(MLTheme.caution, 0.10); border.color: MLTheme.line
                MLText {
                    id: sumTxt
                    x: 8 * root.u; y: 6 * root.u; width: parent.width - 16 * root.u
                    wrapMode: Text.WrapAnywhere; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsLabel
                    text: root.have ? mlCrash.crashSummary : ""
                }
            }
            // details: crash record and the end of that run's log
            ScrollView {
                visible: root.detail
                width: parent.width; height: 300 * root.u
                clip: true
                TextArea {
                    readOnly: true; wrapMode: TextEdit.WrapAnywhere
                    font.family: MLTheme.mono; font.pixelSize: MLTheme.fsLabel
                    color: MLTheme.text
                    background: Rectangle { color: MLTheme.alpha("#000000", 0.25); radius: 4 * root.u }
                    text: !root.have || !root.detail ? "" :
                          (mlCrash.crashFile !== "" ? mlCrash.readFile(mlCrash.crashFile, 40000) + "\n\n" : "")
                          + qsTr("── 그 실행의 마지막 기록 ──") + "\n" + mlCrash.previousLogTail
                }
            }
            MLText {
                width: parent.width; wrapMode: Text.WordWrap
                font.pixelSize: MLTheme.fsLabel; color: MLTheme.dim
                text: root.have ? qsTr("기록 위치: %1").arg(mlCrash.logDir) : ""
            }
            Rectangle {
                visible: root.canRestore
                width: parent.width; height: rsCol.implicitHeight + 14 * root.u; radius: 6 * root.u
                color: MLTheme.alpha(MLTheme.active, 0.10); border.color: MLTheme.active
                Column {
                    id: rsCol
                    x: 10 * root.u; y: 7 * root.u; width: parent.width - 20 * root.u; spacing: 6 * root.u
                    MLText {
                        width: parent.width; wrapMode: Text.WordWrap; font.pixelSize: MLTheme.fsSmall
                        text: root.canRestore ? qsTr("작성 중이던 미션이 임시 저장되어 있습니다 (%1 · 항목 %2개).").arg(mlPlanEdit.autosaveTime).arg(mlPlanEdit.autosaveItems) : ""
                    }
                    MLIconButton {
                        label: qsTr("미션 복구 (미션 계획 화면에서 열기)"); glyph: "↺"; tone: MLTheme.active; size: 30 * root.u
                        onClicked: {
                            var p = mlPlanEdit.restoreCopy()
                            if (p !== "") {
                                MLState.planRestorePath = p
                                mlCrash.dismiss()
                                if (typeof mainWindow !== "undefined" && mainWindow.showPlanView) mainWindow.showPlanView()
                            }
                        }
                    }
                }
            }
            Row {
                spacing: 8 * root.u
                MLIconButton { label: root.detail ? qsTr("기록 접기") : qsTr("오류 기록 보기"); glyph: "≡"; size: 30 * root.u; onClicked: root.detail = !root.detail }
                MLIconButton { label: qsTr("기록 폴더 열기"); glyph: "↗"; size: 30 * root.u; onClicked: mlCrash.openLogDir() }
                MLIconButton { label: qsTr("닫기"); glyph: "✕"; size: 30 * root.u; onClicked: mlCrash.dismiss() }
            }
        }
    }
    Component.onCompleted: if (show) console.log("MLCRASH notice shown")
}
