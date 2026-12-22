import QtQuick
import QtQuick.Controls

// STANDARD mode: ACACT at a glance, over the top of the map.
//   ● 회피 기동 중 · D2      D1 미션 · FC   D2 ACACT 제어          [상세 ▾]
//   ACACT가 제어 중입니다. 위험하면 HOLD 또는 조종기로 개입하세요 — 운용자 조작이 우선합니다.
// State and colours come from MLAcactStatus (the guard's own published phases); the closest
// separation is the guard's value. "상세" opens the full ACACT panel.
Rectangle {
    id: root
    readonly property real u:       MLTheme.u
    readonly property bool _g:      typeof mlGuard !== "undefined"
    readonly property var  st:      MLAcactStatus.evaluate(_g ? mlGuard : null)
    readonly property color tone:   MLAcactStatus.color(st.key)
    readonly property bool  alarm:  st.level >= 3

    implicitWidth:  Math.max(headProbe.implicitWidth + 16 * u, 420 * u) + 150 * u
    implicitHeight: col.implicitHeight + 20 * u
    // v1.3.3: never taller than the map leaves (FlyView); the guidance line is the first to shorten
    property real maxHeight: 1e6
    height: Math.min(implicitHeight, Math.max(46 * u, maxHeight))
    clip: true
    radius:         MLTheme.panelRadius
    color:          alarm ? MLTheme.warningFill : MLTheme.glassStrong
    border.color:   st.key === "off" ? MLTheme.glassEdge : MLTheme.alpha(tone, 0.8)
    border.width:   alarm ? 2 : 1
    Behavior on color { ColorAnimation { duration: MLTheme.anim } }

    // v1.3.3: on a narrow map the vehicle chips wrap onto further lines instead of running out of the
    // strip; the 상세 button keeps only its icon. The wanted width is measured on a copy of the head
    // line laid out in one row (clipped away), so the strip's width never depends on its own wrapping.
    readonly property bool _narrow: width < 470 * u
    readonly property real _btnW: _narrow ? 56 * u : 150 * u
    component Dot: Item {
        width: 12 * u; height: 26 * u
        // v1.3.26 lamp: halo ring that breathes while ACACT watches (night theme)
        Rectangle {
            visible: MLTheme.depth && root.st.key !== "off"
            anchors.centerIn: parent
            width: 22 * u; height: width; radius: width / 2
            color: MLTheme.alpha(root.tone, 0.18); border.color: MLTheme.alpha(root.tone, 0.45)
            SequentialAnimation on scale {
                running: parent.visible; loops: Animation.Infinite
                NumberAnimation { to: 1.25; duration: 1100; easing.type: Easing.InOutSine }
                NumberAnimation { to: 0.9; duration: 1100; easing.type: Easing.InOutSine }
            }
        }
        Rectangle {
            anchors.centerIn: parent
            width: 12 * u; height: width; radius: width / 2
            color: root.tone
            gradient: MLTheme.depth ? lampGrad : null
            Gradient { id: lampGrad; GradientStop { position: 0.0; color: Qt.lighter(root.tone, 1.7) } GradientStop { position: 0.65; color: root.tone } }
            SequentialAnimation on opacity {
                running: root.alarm; loops: Animation.Infinite
                onStopped: parent.opacity = 1
                NumberAnimation { to: 0.3; duration: 380 } NumberAnimation { to: 1; duration: 380 }
            }
        }
    }
    component Tag: Text {
        height: 26 * u; verticalAlignment: Text.AlignVCenter
        text: "ACACT"
        color: MLTheme.dim
        font.family: MLTheme.mono; font.pixelSize: MLTheme.fsLabel; font.letterSpacing: 1.2 * u
    }
    component StateName: MLText {
        height: 26 * u; verticalAlignment: Text.AlignVCenter
        elide: Text.ElideNone
        text: root.st.name
        color: root.st.key === "off" ? MLTheme.label : (root.alarm ? MLTheme.warning : MLTheme.bright)
        font.pixelSize: MLTheme.fsTitle; font.weight: Font.DemiBold
    }
    // closest separation (guard value) while running
    component Closest: Row {
        visible: root._g && mlGuard.active && mlGuard.closest > 0
        height: 26 * u
        spacing: 4 * u
        MLText { anchors.baseline: dist.baseline; elide: Text.ElideNone; text: qsTr("최근접"); color: MLTheme.dim; font.pixelSize: MLTheme.fsLabel }
        Text {
            id: dist
            anchors.verticalCenter: parent.verticalCenter
            text: root._g && mlGuard.active ? mlGuard.closest.toFixed(1) : "—"
            color: MLTheme.riskColor(root._g ? mlGuard.worstLevel : 0)
            font.family: MLTheme.mono; font.pixelSize: MLTheme.fsValue; font.weight: Font.Medium
        }
        MLText { anchors.baseline: dist.baseline; elide: Text.ElideNone; text: "m"; color: MLTheme.dim; font.pixelSize: MLTheme.fsLabel }
    }
    // per-vehicle control: who has each vehicle right now
    // v1.3.9: one delegate per vehicle index, kept while the vehicle count stays the same — the guard
    // publishes a new list many times a second, and recreating the chips each time left them stacked
    // at the start of the line for a frame (layout check: "ACACT" over "D1 미션" on 4K 125 % / resizing)
    component Chip: Rectangle {
        required property int index
        readonly property var d: root._drones[index] || ({ id: "", phase: "", mode: "" })
        readonly property string who: d.phase === "avoid" ? qsTr("ACACT 제어") : (d.phase === "operator" ? qsTr("운용자") : (d.phase === "lost" ? qsTr("두절") : (d.phase === "return" ? qsTr("복귀") : (d.phase === "mission" ? qsTr("미션") : (d.phase === "ground" ? qsTr("지상") : d.mode)))))
        readonly property color c: d.phase === "avoid" || d.phase === "lost" ? MLTheme.warning : (d.phase === "operator" ? MLTheme.info : (d.phase === "return" ? MLTheme.caution : MLTheme.active))
        width: chipRow.implicitWidth + 16 * u; height: 26 * u; radius: 13 * u
        color: MLTheme.alpha(c, 0.14)
        border.color: MLTheme.alpha(c, 0.7)
        Row {
            id: chipRow
            anchors.centerIn: parent
            spacing: 6 * u
            Rectangle { anchors.verticalCenter: parent.verticalCenter; width: 4 * u; height: 14 * u; radius: 2 * u; color: MLTheme.vehicleColor(Number(String(d.id).replace("D", ""))) }
            Text { anchors.verticalCenter: parent.verticalCenter; text: d.id; color: MLTheme.text; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsSmall; font.weight: Font.DemiBold }
            MLText { anchors.verticalCenter: parent.verticalCenter; elide: Text.ElideNone; text: parent.parent.who; color: parent.parent.c; font.pixelSize: MLTheme.fsSmall }
        }
    }
    readonly property var _drones: _g && mlGuard.active ? mlGuard.drones : []

    // measurement copy: one line, never seen
    Item {
        width: 0; height: 0; clip: true
        Row { id: headProbe; spacing: 12 * u; Dot { } Tag { } StateName { } Closest { } Repeater { model: root._drones.length; Chip { } } }
    }

    Column {
        id: col
        x: 16 * u; y: 10 * u
        width: root.width - 16 * u - root._btnW
        spacing: 6 * u
        Flow {
            id: flowRow
            width: col.width
            spacing: 12 * u
            Dot { }
            Tag { }
            StateName { }
            Closest { }
            Repeater { model: root._drones.length; Chip { } }
        }
        MLText {
            width: col.width
            visible: text !== ""
            text: root.st.action
            wrapMode: Text.WordWrap
            maximumLineCount: root.maxHeight < 1e5 ? Math.max(1, Math.floor((root.maxHeight - 20 * u - flowRow.height - 6 * u) / (MLTheme.fsSmall * 1.4))) : 6
            elide: Text.ElideRight
            color: root.alarm ? MLTheme.text : MLTheme.label
            font.pixelSize: MLTheme.fsSmall
        }
    }

    MLIconButton {
        anchors.right: parent.right; anchors.rightMargin: 8 * u
        anchors.top: parent.top; anchors.topMargin: 8 * u
        size: 30 * u
        label: root._narrow ? "" : (MLState.acactDetailOpen ? qsTr("상세 닫기") : qsTr("상세"))
        glyph: "≡"
        checked: MLState.acactDetailOpen
        tip: qsTr("ACACT 상세 — 쌍별 이격·예측, 기체별 개입 사유, 타임라인")
        onClicked: MLState.acactDetailOpen = !MLState.acactDetailOpen
    }
    MLPanelChrome { radius: MLTheme.panelRadius; accent: root.st.key === "off" ? MLTheme.accent : root.tone }
}
