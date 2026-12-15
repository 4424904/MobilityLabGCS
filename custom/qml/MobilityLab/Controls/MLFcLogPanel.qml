import QtQuick

import QGroundControl

// FC 로그 분석 결과 (v1.3.13) — mlRecords.fcLog: findings (정상 · 주의 · 문제) with the measured values,
// the reference each verdict uses, what to do, and the controller's own warnings and errors.
// Read-only; nothing here talks to a vehicle.
Flickable {
    id: root
    readonly property real u: MLTheme.u
    readonly property var fc: typeof mlRecords !== "undefined" ? mlRecords.fcLog : ({})
    readonly property bool has: !!fc && fc.ok === true
    property bool standalone: false            // no flight record loaded: the analysis stands on its own
    signal message(string text)

    contentHeight: col.implicitHeight + 40 * u
    clip: true

    function levelText(l) { return l === 2 ? qsTr("● 문제") : (l === 1 ? qsTr("▲ 주의") : qsTr("○ 정상")) }
    function levelTone(l) { return l === 2 ? MLTheme.warning : (l === 1 ? MLTheme.caution : MLTheme.ok) }
    function secs(v) { return v === undefined || v === null || isNaN(v) ? qsTr("미기록") : MLTheme.duration(Number(v)) }

    Column {
        id: col
        x: 22 * root.u; y: 16 * root.u
        width: root.width - 44 * root.u
        spacing: 10 * root.u

        MLText {
            visible: !root.has
            width: parent.width; wrapMode: Text.WordWrap; elide: Text.ElideNone
            color: MLTheme.dim; font.pixelSize: MLTheme.fsBody
            text: qsTr("FC 로그가 아직 없습니다. 위쪽 [FC 로그 분석]에서 PX4 .ulg 또는 ArduPilot .bin 파일을 고르세요.\nFC 로그는 비행 분석 › 기체 로그에서 내려받거나(USB 권장), FC의 SD 카드에서 복사합니다.")
        }

        // header: file, firmware, times, verdict counts
        Row {
            visible: root.has
            spacing: 10 * root.u
            MLText { text: root.has ? root.fc.file : ""; font.pixelSize: MLTheme.fsTitle; font.weight: Font.DemiBold; anchors.verticalCenter: parent.verticalCenter }
            MLChip { text: root.has ? root.fc.firmware : ""; tone: MLTheme.accent; anchors.verticalCenter: parent.verticalCenter }
        }
        MLText {
            visible: root.has
            width: parent.width; wrapMode: Text.WordWrap; elide: Text.ElideNone
            color: MLTheme.dim; font.pixelSize: MLTheme.fsSmall
            text: root.has ? qsTr("기록 %1 · 시동 %2 · 비행 %3%4").arg(root.secs(root.fc.duration)).arg(root.secs(root.fc.armedTime)).arg(root.secs(root.fc.flightTime))
                               .arg(root.fc.attachedTo ? qsTr(" · 비행 기록 %1에 첨부됨 — PDF 보고서에 포함").arg(root.fc.attachedTo) : "") : ""
        }
        Row {
            visible: root.has
            spacing: 6 * root.u
            MLIconButton {
                size: 32 * root.u; label: qsTr("FC 분석 PDF")
                onClicked: { var p = mlRecords.exportFcPdf(""); root.message(p !== "" ? qsTr("저장: %1").arg(p) : qsTr("PDF를 만들지 못했습니다")) }
            }
            MLIconButton {
                size: 32 * root.u; label: root.standalone ? qsTr("닫기") : qsTr("첨부 해제")
                tip: root.standalone ? "" : qsTr("이 비행 기록에서 FC 로그 분석을 뺍니다 (로그 파일은 그대로)")
                onClicked: mlRecords.clearFcLog()
            }
        }

        Repeater {
            model: root.has ? root.fc.findings : []
            Rectangle {
                width: col.width
                height: fCol.implicitHeight + 16 * root.u
                radius: 6 * root.u
                color: modelData.level === 2 ? MLTheme.warningFill : (modelData.level === 1 ? MLTheme.cautionFill : MLTheme.tile)
                border.color: MLTheme.line
                Column {
                    id: fCol
                    x: 12 * root.u; y: 8 * root.u
                    width: parent.width - 24 * root.u
                    spacing: 4 * root.u
                    Row {
                        spacing: 10 * root.u
                        MLText { text: root.levelText(modelData.level); color: root.levelTone(modelData.level); font.weight: Font.DemiBold; font.pixelSize: MLTheme.fsBody }
                        MLText { text: modelData.title; font.weight: Font.DemiBold; font.pixelSize: MLTheme.fsBody }
                    }
                    Repeater {
                        model: String(modelData.detail).split("\n")
                        MLText {
                            width: fCol.width; wrapMode: Text.WordWrap; elide: Text.ElideNone
                            text: modelData; color: index === 0 ? MLTheme.text : MLTheme.dim
                            font.pixelSize: index === 0 ? MLTheme.fsSmall : MLTheme.fsLabel
                        }
                    }
                    MLText {
                        visible: !!modelData.action
                        width: fCol.width; wrapMode: Text.WordWrap; elide: Text.ElideNone
                        text: qsTr("조치: %1").arg(modelData.action); font.weight: Font.DemiBold; font.pixelSize: MLTheme.fsSmall
                    }
                }
            }
        }

        MLSectionTitle { visible: root.has && root.fc.messages && root.fc.messages.length > 0; text: qsTr("FC 메시지 (경고 이상)"); width: parent.width }
        Repeater {
            model: root.has && root.fc.messages ? root.fc.messages.slice(0, 60) : []
            MLText {
                width: col.width; wrapMode: Text.WordWrap; elide: Text.ElideNone
                font.family: MLTheme.mono; font.pixelSize: MLTheme.fsLabel
                color: modelData.level <= 3 ? MLTheme.warning : MLTheme.text
                text: Number(modelData.t).toFixed(1) + " s  " + (modelData.level <= 3 ? qsTr("오류") : qsTr("경고")) + "  " + modelData.text
            }
        }
        MLText {
            visible: root.has
            width: parent.width; wrapMode: Text.WordWrap; elide: Text.ElideNone
            color: MLTheme.faint; font.pixelSize: MLTheme.fsLabel
            text: qsTr("값은 모두 FC 로그에서 읽었습니다. 로그에 없는 항목은 '미기록'입니다. 기준은 각 항목에 적은 출처 또는 GCS 기본값이며, 최종 판단은 시험 책임자가 합니다.")
        }
    }
}
