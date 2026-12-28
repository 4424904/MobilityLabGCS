import QtQuick
import QtQuick.Controls

import QGroundControl

// v1.3.16 기체 설정 비교 — the safety parameters of every connected vehicle side by side (read-only; the GCS
// never changes them here). Rows where the vehicles differ are marked; the vehicle ID must differ.
Item {
    id: root
    anchors.fill: parent
    z: 8800
    readonly property real u: MLTheme.u
    readonly property bool have: typeof mlLinkWatch !== "undefined" && mlLinkWatch !== null
    property var table: ({ vehicles: [], rows: [], diffCount: 0 })
    visible: MLState.paramCompareOpen
    onVisibleChanged: if (visible) refresh()
    function refresh() { if (have) table = mlLinkWatch.paramTable() }
    Timer { interval: 3000; repeat: true; running: root.visible; onTriggered: root.refresh() }

    readonly property real labelW: 190 * u
    readonly property real colW: Math.max(110 * u, Math.min(180 * u, (card.width - 36 * u - labelW - 150 * u) / Math.max(1, table.vehicles.length)))

    Rectangle { anchors.fill: parent; color: "#80000000"; MouseArea { anchors.fill: parent; onClicked: MLState.paramCompareOpen = false } }
    Rectangle {
        id: card
        anchors.centerIn: parent
        width: Math.min(parent.width - 40 * root.u, 1000 * root.u)
        height: Math.min(parent.height - 40 * root.u, body.implicitHeight + 40 * root.u)
        radius: MLTheme.panelRadius
        color: MLTheme.glassStrong
        border.color: MLTheme.lineStrong
        MouseArea { anchors.fill: parent; onWheel: (wheel) => wheel.accepted = true }     // v1.3.38 the mouse wheel stays here (it moved the map behind)
        Flickable {
            x: 18 * root.u; y: 16 * root.u; width: card.width - 36 * root.u; height: card.height - 32 * root.u
            contentHeight: body.implicitHeight; contentWidth: Math.max(width, root.labelW + 150 * root.u + root.colW * root.table.vehicles.length)
            clip: true; boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar { }
            Column {
                id: body
                width: parent.width
                spacing: 8 * root.u
                Row {
                    spacing: 10 * root.u
                    MLText { text: qsTr("기체 설정 비교"); font.pixelSize: MLTheme.fsTitle; font.weight: Font.DemiBold }
                    MLChip {
                        anchors.verticalCenter: parent.verticalCenter
                        text: root.table.diffCount > 0 ? qsTr("다른 항목 %1개").arg(root.table.diffCount) : qsTr("차이 없음")
                        tone: root.table.diffCount > 0 ? MLTheme.caution : MLTheme.ok
                    }
                    MLIconButton { size: 26 * root.u; label: qsTr("닫기"); onClicked: MLState.paramCompareOpen = false }
                }
                MLText {
                    width: card.width - 40 * root.u; wrapMode: Text.WordWrap; font.pixelSize: MLTheme.fsSmall; color: MLTheme.label
                    text: qsTr("연결된 기체의 안전 관련 파라미터를 FC에서 읽어 나란히 보여 줍니다. 여기서는 값을 바꾸지 않습니다 — 바꾸려면 기체 설정 › 파라미터에서 기체마다 확인하고 바꾸세요. '…'는 파라미터를 받는 중, 빈 칸은 다른 펌웨어라 해당 없음.")
                }
                // header
                Row {
                    MLText { width: root.labelW; text: qsTr("항목"); font.pixelSize: MLTheme.fsLabel; color: MLTheme.dim }
                    Repeater {
                        model: root.table.vehicles
                        MLText { width: root.colW; text: MLTheme.uavName(modelData.sysid) + " · " + modelData.firmware; font.pixelSize: MLTheme.fsLabel; font.weight: Font.DemiBold; elide: Text.ElideRight }
                    }
                    MLText { width: 150 * root.u; text: qsTr("확인"); font.pixelSize: MLTheme.fsLabel; color: MLTheme.dim }
                }
                Rectangle { width: root.labelW + 150 * root.u + root.colW * root.table.vehicles.length; height: 1; color: MLTheme.line }
                Repeater {
                    model: root.table.rows
                    Rectangle {
                        width: root.labelW + 150 * root.u + root.colW * root.table.vehicles.length
                        height: rr.implicitHeight + 8 * root.u
                        color: modelData.differs ? MLTheme.alpha(MLTheme.caution, 0.12) : "transparent"
                        radius: 4 * root.u
                        Row {
                            id: rr
                            y: 4 * root.u
                            Column {
                                width: root.labelW
                                MLText { text: qsTr(modelData.label); font.pixelSize: MLTheme.fsSmall; color: MLTheme.text }   // labels from MLLinkWatch, translated via en.json
                                MLText { text: modelData.name; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsLabel; color: MLTheme.dim }
                            }
                            Repeater {
                                model: modelData.values
                                MLText {
                                    width: root.colW; wrapMode: Text.WordWrap; elide: Text.ElideNone
                                    text: modelData === "" ? "" : modelData
                                    font.family: MLTheme.mono; font.pixelSize: MLTheme.fsSmall
                                    color: modelData === "…" || modelData === "없음" ? MLTheme.dim : MLTheme.bright
                                }
                            }
                            MLText { width: 150 * root.u; wrapMode: Text.WordWrap; elide: Text.ElideNone; text: modelData.note === "" ? "" : qsTr(modelData.note); font.pixelSize: MLTheme.fsLabel; color: MLTheme.caution }
                        }
                    }
                }
            }
        }
    }
}
