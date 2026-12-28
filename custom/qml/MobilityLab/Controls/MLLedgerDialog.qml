import QtQuick
import QtQuick.Controls
import QtQuick.Dialogs

import QGroundControl

// v1.3.14: 비행로그기록부 작성 확인 — shown after landing (a record closed with at least one takeoff → landing)
// and from 비행 기록 ([기록부에 추가]). Every value comes from the record (mlRecords.ledgerDraft); the user
// confirms, corrects 사업명·장소·목적·결과 etc., and saves: one row per vehicle per flight, appended to one
// .xlsx that keeps growing. Saving the same flight again updates its row (기록번호), so FC log analysis
// attached later fills the same line.
Item {
    id: root
    anchors.fill: parent
    readonly property real u: MLTheme.u
    readonly property bool have: typeof mlRecords !== "undefined" && mlRecords !== null
    property string stamp: ""
    property string kind: ""
    property var rows: []
    property var common: ({})
    property string status: ""
    property color statusTone: MLTheme.dim
    property bool done: false
    property int rev: 0                      // bumped to refresh bindings on rows[] edits
    visible: stamp !== ""
    z: 9000

    function openFor(st) {
        if (!have || st === "") return
        var d = mlRecords.ledgerDraft(st)
        if (!d.rows || d.rows.length === 0) {
            stamp = st; rows = []; common = js(d.common || {}); kind = d.kind || ""
            status = d.error ? d.error : qsTr("이 기록에는 이륙→착륙한 비행이 없습니다 (지상 시동만 있었거나 고도 1 m 이하).")
            statusTone = MLTheme.caution; done = true
            return
        }
        rows = js(d.rows); common = js(d.common); kind = d.kind; stamp = st
        // v1.3.16: the transmitter check done today for that vehicle goes into 비고 (only what was checked)
        for (var i = 0; i < rows.length; i++) {
            var c = MLState.rcChecks[rows[i].sysid]
            if (!c || new Date(c.at).toDateString() !== new Date().toDateString()) continue
            var n = rows[i].note || ""
            if (n.indexOf("조종기 점검") >= 0) continue
            var t = c.ok ? "조종기 점검 통과 " + Qt.formatTime(new Date(c.at), "HH:mm") + " (끊김 감지 " + c.offSec.toFixed(1) + "초)"
                         : "조종기 점검 실패 " + Qt.formatTime(new Date(c.at), "HH:mm")
            rows[i].note = n === "" ? t : n + " · " + t
        }
        done = false
        status = d.saved > 0 ? qsTr("이 기록의 비행 %1건이 이미 기록부에 있습니다. 저장하면 같은 줄을 갱신합니다.").arg(d.saved)
                             : (d.exists ? "" : qsTr("기록부 파일이 아직 없습니다. 저장하면 새로 만듭니다."))
        statusTone = MLTheme.dim
        rev++
    }
    // plain JS copies of what C++ returns, so edits in place persist
    function js(v) { return JSON.parse(JSON.stringify(v === undefined ? null : v)) }
    function close() { stamp = ""; rows = []; status = ""; done = false }
    function setCommon(k, v) { var c = Object.assign({}, common); c[k] = v; common = c }   // new object: QML notifies only on a new value
    function setRow(i, k, v) { var r = rows.slice(); r[i] = Object.assign({}, r[i]); r[i][k] = v; rows = r; rev++ }
    function includedCount() { var n = 0; for (var i = 0; i < rows.length; i++) if (rows[i].include) n++; return n }
    function save() {
        var r = mlRecords.ledgerSave(stamp, rows, common)
        if (r.ok) {
            status = qsTr("기록부에 저장했습니다: %1줄 추가 · %2줄 갱신 — %3").arg(r.added).arg(r.updated).arg(r.path)
            statusTone = MLTheme.ok
            done = true
            var d = mlRecords.ledgerDraft(stamp)
            if (d.rows) { rows = js(d.rows); rev++ }
        } else {
            status = r.error
            statusTone = MLTheme.warning
        }
    }
    function fmtNum(v, unit) { return (v === undefined || v === "") ? "—" : v + unit }

    Rectangle { anchors.fill: parent; color: "#80000000"; MouseArea { anchors.fill: parent; onWheel: (wheel) => wheel.accepted = true } }     // v1.3.38 the mouse wheel stays here (it moved the map behind)

    component Pick: Rectangle {
        id: pk
        property string text
        property bool selected: false
        signal picked()
        implicitWidth: pkT.implicitWidth + 16 * root.u
        implicitHeight: 26 * root.u
        radius: 4 * root.u
        color: selected ? MLTheme.accent : (pkM.containsMouse ? MLTheme.hover : MLTheme.tile)
        border.color: selected ? MLTheme.accent : MLTheme.line
        MLText { id: pkT; anchors.centerIn: parent; text: pk.text; font.pixelSize: MLTheme.fsLabel; color: pk.selected ? MLTheme.onAccent : MLTheme.label }
        MouseArea { id: pkM; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: pk.picked() }
    }
    component Field: Column {
        id: fd
        property string label
        property string key
        property var options: []
        width: parent ? (parent.width - parent.spacing) / 2 : 100
        spacing: 4 * root.u
        MLText { text: fd.label; font.pixelSize: MLTheme.fsLabel; color: MLTheme.dim }
        MLTextField {
            width: parent.width
            text: root.common[fd.key] !== undefined ? root.common[fd.key] : ""
            onTextEdited: root.setCommon(fd.key, text)
        }
        Flow {
            visible: fd.options.length > 0
            width: parent.width; spacing: 4 * root.u
            Repeater {
                model: fd.options
                Pick { text: modelData; selected: root.common[fd.key] === modelData; onPicked: root.setCommon(fd.key, modelData) }
            }
        }
    }
    component Choice: Row {
        id: ch
        property string label
        property string key
        spacing: 4 * root.u
        MLText { text: ch.label; width: 86 * root.u; font.pixelSize: MLTheme.fsLabel; color: MLTheme.dim; anchors.verticalCenter: parent.verticalCenter }
        Repeater {
            model: ch.key === "special" ? ["해당없음", "야간", "가시권 밖", "야간·가시권 밖"] : ["해당없음", "승인", "미승인"]
            Pick { text: modelData; selected: root.common[ch.key] === modelData; onPicked: root.setCommon(ch.key, modelData) }
        }
    }

    Rectangle {
        id: card
        anchors.centerIn: parent
        width: Math.min(parent.width - 40 * root.u, 940 * root.u)
        height: Math.min(parent.height - 40 * root.u, body.implicitHeight + foot.height + 40 * root.u)
        radius: MLTheme.panelRadius
        color: MLTheme.glassStrong
        border.color: MLTheme.lineStrong

        Flickable {
            id: fl
            x: 18 * root.u; y: 16 * root.u
            width: card.width - 36 * root.u
            height: card.height - foot.height - 28 * root.u
            contentHeight: body.implicitHeight
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar { }

            Column {
                id: body
                width: fl.width - 10 * root.u
                spacing: 12 * root.u

                Row {
                    spacing: 10 * root.u
                    MLText { text: qsTr("비행로그기록부 작성 확인"); font.pixelSize: MLTheme.fsTitle; font.weight: Font.DemiBold }
                    MLChip {
                        visible: root.kind === "sim" || root.kind === "demo"
                        text: root.kind === "demo" ? qsTr("데모 기록 — 실비행 아님") : qsTr("SITL 기록 — 실비행 아님")
                        tone: MLTheme.caution; anchors.verticalCenter: parent.verticalCenter
                    }
                }
                MLText {
                    width: parent.width; wrapMode: Text.WordWrap; font.pixelSize: MLTheme.fsSmall; color: MLTheme.label
                    text: qsTr("기록 %1 · 비행 %2건. 시간·좌표·거리·고도·배터리 등은 GCS가 비행 중 기록한 값이며, 기록되지 않은 값은 비워 둡니다. 아래 정보를 확인한 뒤 저장하세요.")
                          .arg(root.stamp).arg(root.rows.length)
                          + (root.kind === "sim" || root.kind === "demo" ? "\n" + qsTr("시뮬레이션 기록은 기본으로 선택 해제되어 있습니다. 실제 기록부에 넣지 않는 것을 권장합니다.") : "")
                }

                // common fields (applied to every selected flight)
                Rectangle {
                    visible: root.rows.length > 0
                    width: parent.width; height: cf.implicitHeight + 20 * root.u
                    radius: 6 * root.u; color: MLTheme.tile; border.color: MLTheme.line
                    Column {
                        id: cf
                        x: 10 * root.u; y: 10 * root.u; width: parent.width - 20 * root.u
                        spacing: 10 * root.u
                        MLText { text: qsTr("공통 항목 (선택한 비행 모두에 적용)"); font.pixelSize: MLTheme.fsSmall; font.weight: Font.DemiBold }
                        Flow {
                            width: parent.width; spacing: 12 * root.u
                            Field { label: qsTr("사업명"); key: "project"; options: ["자체 비행테스트(기체·통신 안정화)", "드론상용화"] }
                            Field { label: qsTr("대표 컨소시엄명"); key: "consortium"; options: ["모빌리티랩", "엔젤럭스"] }
                            Field { label: qsTr("비행장소"); key: "site"; options: ["화성드론비행시험장", "시흥 포동"] }
                            Field { label: qsTr("비행목적"); key: "purpose"; options: ["비행안정화", "기체 시험", "통신 시험", "자동비행 시험", "군집비행 시험"] }
                            Field { label: qsTr("조종자"); key: "pilot" }
                        }
                        Choice { label: qsTr("비행승인"); key: "approval" }
                        Choice { label: qsTr("촬영승인"); key: "photo" }
                        Choice { label: qsTr("특별비행"); key: "special" }
                    }
                }

                // one card per flight
                Repeater {
                    model: root.rows.length
                    delegate: Rectangle {
                        id: fc
                        required property int index
                        readonly property var r: { root.rev; return root.rows[index] }
                        width: body.width; height: fcol.implicitHeight + 20 * root.u
                        radius: 6 * root.u
                        color: fc.r.include ? MLTheme.tile : "transparent"
                        border.color: fc.r.include ? MLTheme.accent : MLTheme.line
                        Column {
                            id: fcol
                            x: 10 * root.u; y: 10 * root.u; width: parent.width - 20 * root.u
                            spacing: 6 * root.u
                            Row {
                                spacing: 10 * root.u
                                Pick { text: fc.r.include ? "✓ " + qsTr("저장") : qsTr("제외"); selected: fc.r.include; onPicked: root.setRow(fc.index, "include", !fc.r.include) }
                                MLText {
                                    anchors.verticalCenter: parent.verticalCenter
                                    font.pixelSize: MLTheme.fsBody; font.weight: Font.DemiBold
                                    text: qsTr("D%1 · %2차 비행  %3 → %4  (%5)").arg(fc.r.sysid).arg(fc.r.flightNo).arg(fc.r.toTime).arg(fc.r.ldTime).arg(fc.r.flightTime)
                                }
                                MLChip { visible: fc.r.saved === true; text: qsTr("기록부에 있음"); tone: MLTheme.ok; anchors.verticalCenter: parent.verticalCenter }
                                MLChip { visible: fc.r.landed === false; text: qsTr("착륙 확인 안 됨"); tone: MLTheme.caution; anchors.verticalCenter: parent.verticalCenter }
                            }
                            MLText {
                                width: parent.width; wrapMode: Text.WordWrap
                                font.family: MLTheme.mono; font.pixelSize: MLTheme.fsLabel; color: MLTheme.label
                                text: qsTr("이륙 %1, %2  착륙 %3, %4").arg(fmtNum(fc.r.toLat, "")).arg(fmtNum(fc.r.toLon, "")).arg(fmtNum(fc.r.ldLat, "")).arg(fmtNum(fc.r.ldLon, ""))
                                      + "\n" + qsTr("거리 %1 · 최대고도 %2 · 최대속도 %3 · 배터리 %4 · 최저전압 %5 · 최소위성 %6 · 통신두절 %7회")
                                      .arg(fmtNum(fc.r.dist, " m")).arg(fmtNum(fc.r.maxAlt, " m")).arg(fmtNum(fc.r.maxSpeed, " m/s"))
                                      .arg(fmtNum(fc.r.batt, " %")).arg(fmtNum(fc.r.minVolt, " V")).arg(fmtNum(fc.r.minSats, "")).arg(fc.r.linkLost)
                                      + "\n" + qsTr("경유지 %1 · 모드 %2 · %3 %4")
                                      .arg(fc.r.wp1Time ? fc.r.wp1Time + (fc.r.wp2Time ? ", " + fc.r.wp2Time : "") : qsTr("없음(수동 비행 또는 임무 미진행)"))
                                      .arg(fc.r.modes || "—").arg(fc.r.vtype || qsTr("기체 종류 미상")).arg(fc.r.vform || "")
                                      + "\n" + (fc.r.fcJudge ? qsTr("FC 로그: %1 — %2").arg(fc.r.fcJudge).arg(fc.r.fcNote)
                                                             : qsTr("FC 로그: 아직 없음 (비행 기록 화면에서 .ulg/.bin을 붙인 뒤 [기록부에 추가]하면 이 줄에 채워짐)"))
                            }
                            Row {
                                width: parent.width; spacing: 8 * root.u
                                MLText { text: qsTr("비행결과"); width: 60 * root.u; font.pixelSize: MLTheme.fsLabel; color: MLTheme.dim; anchors.verticalCenter: parent.verticalCenter }
                                MLTextField {
                                    width: (parent.width - 60 * root.u - 50 * root.u - 24 * root.u) * 0.62
                                    text: fc.r.result || ""
                                    onTextEdited: { root.rows[fc.index].result = text }   // no rebinding while typing
                                }
                                MLText { text: qsTr("비고"); width: 50 * root.u; horizontalAlignment: Text.AlignRight; font.pixelSize: MLTheme.fsLabel; color: MLTheme.dim; anchors.verticalCenter: parent.verticalCenter }
                                MLTextField {
                                    width: (parent.width - 60 * root.u - 50 * root.u - 24 * root.u) * 0.38
                                    text: fc.r.note || ""
                                    onTextEdited: { root.rows[fc.index].note = text }
                                }
                            }
                        }
                    }
                }

                // where it is written
                Row {
                    width: parent.width; spacing: 8 * root.u
                    MLText {
                        width: parent.width - pathBtns.width - 8 * root.u; anchors.verticalCenter: parent.verticalCenter
                        elide: Text.ElideMiddle; font.pixelSize: MLTheme.fsLabel; color: MLTheme.dim
                        text: qsTr("기록부 파일: %1").arg(root.have ? mlRecords.ledgerPath : "")
                    }
                    Row {
                        id: pathBtns
                        spacing: 6 * root.u
                        MLIconButton { size: 26 * root.u; label: qsTr("위치 변경"); onClicked: pathDlg.open() }
                        MLIconButton { size: 26 * root.u; label: qsTr("기록부 열기"); onClicked: { if (!mlRecords.openLedger()) { root.status = qsTr("기록부 파일이 아직 없습니다. 먼저 저장하세요."); root.statusTone = MLTheme.caution } } }
                        MLIconButton { size: 26 * root.u; label: qsTr("폴더 열기"); onClicked: mlRecords.openFolder(mlRecords.ledgerPath) }
                    }
                }
            }
        }

        // footer
        Rectangle {
            id: foot
            anchors.bottom: parent.bottom
            width: parent.width; height: 58 * root.u
            color: "transparent"
            Rectangle { width: parent.width; height: 1; color: MLTheme.line }
            MLText {
                x: 18 * root.u; anchors.verticalCenter: parent.verticalCenter
                width: parent.width - btns.width - 50 * root.u
                wrapMode: Text.WordWrap; maximumLineCount: 2; elide: Text.ElideRight
                font.pixelSize: MLTheme.fsLabel; color: root.statusTone
                text: root.status
            }
            Row {
                id: btns
                anchors.right: parent.right; anchors.rightMargin: 16 * root.u; anchors.verticalCenter: parent.verticalCenter
                spacing: 8 * root.u
                MLIconButton { label: root.done ? qsTr("닫기") : qsTr("나중에"); tone: MLTheme.dim; onClicked: root.close() }
                MLIconButton {
                    visible: root.rows.length > 0
                    label: qsTr("분석 PDF")
                    tip: qsTr("이 비행의 결과 보고서(PDF)를 기록 폴더에 저장")
                    onClicked: {
                        var p = mlRecords.reportPdfFor(root.stamp)
                        if (p !== "") { root.status = qsTr("PDF 저장: %1").arg(p); root.statusTone = MLTheme.ok; mlRecords.openFolder(p) }
                        else { root.status = qsTr("PDF를 만들지 못했습니다"); root.statusTone = MLTheme.warning }
                    }
                }
                MLIconButton {
                    visible: root.rows.length > 0
                    label: root.done ? qsTr("기록부 열기") : qsTr("기록부에 저장 (%1건)").arg((root.rev, root.includedCount()))
                    tone: MLTheme.accent
                    enabledState: root.done || (root.rev, root.includedCount() > 0)
                    onClicked: root.done ? mlRecords.openLedger() : root.save()
                }
            }
        }
    }

    FileDialog {
        id: pathDlg
        title: qsTr("비행로그기록부 파일 위치")
        fileMode: FileDialog.SaveFile
        defaultSuffix: "xlsx"
        nameFilters: [qsTr("엑셀 파일 (*.xlsx)")]
        currentFolder: {
            if (!root.have) return ""
            var d = String(mlRecords.ledgerPath).replace(/\\/g, "/").replace(/\/[^\/]*$/, "")
            return (d.charAt(0) === "/" ? "file://" : "file:///") + d
        }
        onAccepted: {
            mlRecords.ledgerPath = String(selectedFile)
            var d = mlRecords.ledgerDraft(root.stamp)
            root.status = d.exists ? qsTr("기존 기록부에 이어서 씁니다.") : qsTr("새 기록부 파일을 만듭니다.")
            root.statusTone = MLTheme.dim
            if (d.rows) { root.rows = root.js(d.rows); root.rev++ }
        }
    }
}
