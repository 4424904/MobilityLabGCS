import QtQuick

import QGroundControl
import QGroundControl.FactControls

// v1.3.46 PX4 safety page, top: what the vehicle will do when something goes wrong, read from its own parameters
// and said in one sentence per case. Read only — the settings themselves are changed in QGC's fields below it,
// exactly as before. A parameter the vehicle does not have hides its card.
Item {
    id: root
    readonly property real u: MLTheme.u
    implicitHeight: col.implicitHeight

    FactPanelController { id: fc }
    function f(n) { return fc.parameterExists(-1, n) ? fc.getParameterFact(-1, n, false) : null }

    readonly property var lowAct: f("COM_LOW_BAT_ACT")
    readonly property var batLow: f("BAT_LOW_THR")
    readonly property var batCrit: f("BAT_CRIT_THR")
    readonly property var batEmer: f("BAT_EMERGEN_THR")
    readonly property var rcAct: f("NAV_RCL_ACT")
    readonly property var rcT: f("COM_RC_LOSS_T")
    readonly property var dlAct: f("NAV_DLL_ACT")
    readonly property var dlT: f("COM_DL_LOSS_T")
    readonly property var gfAct: f("GF_ACTION")
    readonly property var gfH: f("GF_MAX_HOR_DIST")
    readonly property var gfV: f("GF_MAX_VER_DIST")
    readonly property var rtlAlt: f("RTL_RETURN_ALT")
    readonly property var rtlDelay: f("RTL_LAND_DELAY")
    readonly property var disarmLand: f("COM_DISARM_LAND")

    // Fact.value is the displayed ("cooked") value: battery levels come as 15 (%), distances in the user's units
    function pct(x) {
        if (!x) return "?"
        var v = Number(x.value)
        return Math.round(x.units === "%" || v > 1 ? v : v * 100) + " %"
    }
    function num(x, d) { return x ? Number(x.value).toFixed(d === undefined ? 0 : d).replace(/\.0+$/, "") : "?" }
    function dist(x) { return x ? num(x) + " " + (x.units !== "" ? x.units : "m") : "?" }
    function b(t) { return "<b><font color=\"" + MLTheme.accent + "\">" + t + "</font></b>" }
    // NAV_RCL_ACT / NAV_DLL_ACT
    function lossAct(v) {
        switch (Number(v)) {
        case 0: return qsTr("아무것도 하지 않습니다")
        case 1: return b(qsTr("그 자리에 멈춥니다"))
        case 2: return b(qsTr("복귀합니다"))
        case 3: return b(qsTr("그 자리에 착륙합니다"))
        case 5: return b(qsTr("비행을 강제 종료합니다(추락)"))
        case 6: return b(qsTr("시동을 끕니다"))
        }
        return qsTr("설정값 %1 동작을 합니다").arg(v)
    }
    function gfText() {
        var a = gfAct ? Number(gfAct.value) : -1
        var act = a === 0 ? qsTr("아무것도 하지 않습니다") : a === 1 ? qsTr("경고만 합니다") : a === 2 ? b(qsTr("그 자리에 멈춥니다"))
                : a === 3 ? b(qsTr("복귀합니다")) : a === 4 ? b(qsTr("비행을 강제 종료합니다(추락)")) : a === 5 ? b(qsTr("그 자리에 착륙합니다")) : qsTr("설정값 %1 동작을 합니다").arg(a)
        var h = gfH ? Number(gfH.value) : 0, v = gfV ? Number(gfV.value) : 0
        var lim = (h > 0 || v > 0)
            ? qsTr("이륙 지점에서 %1 · 고도 %2를 넘거나 지오펜스 밖으로 나가면").arg(h > 0 ? b(dist(gfH)) : qsTr("거리 제한 없음")).arg(v > 0 ? b(dist(gfV)) : qsTr("제한 없음"))
            : qsTr("미션의 지오펜스 밖으로 나가면")
        return lim + " " + act + "."
    }
    readonly property var cards: [
        { show: !!lowAct && !!batLow && !!batCrit, icon: "/MobilityLab/ui/battery.svg", title: qsTr("배터리가 부족하면"),
          text: !lowAct ? "" : (Number(lowAct.value) === 3
                ? qsTr("배터리 %1에서 경고, %2에서 %3, %4에서 %5.").arg(b(pct(batLow))).arg(b(pct(batCrit))).arg(b(qsTr("복귀"))).arg(b(pct(batEmer))).arg(b(qsTr("그 자리에 착륙")))
                : Number(lowAct.value) === 2
                ? qsTr("배터리 %1에서 경고, %2에서 %3.").arg(b(pct(batLow))).arg(b(pct(batCrit))).arg(b(qsTr("그 자리에 착륙")))
                : qsTr("배터리 %1 · %2 · %3에서 경고만 합니다. 스스로 돌아오거나 내려오지 않습니다.").arg(b(pct(batLow))).arg(b(pct(batCrit))).arg(b(pct(batEmer)))),
          warn: !!lowAct && Number(lowAct.value) === 0 },
        { show: !!rcAct, icon: "/MobilityLab/ui/radio.svg", title: qsTr("조종기 신호가 끊기면"),
          text: rcAct ? qsTr("신호가 %1 끊기면 %2.").arg(b(qsTr("%1초").arg(num(rcT, 1)))).arg(lossAct(rcAct.value)) : "",
          warn: !!rcAct && Number(rcAct.value) === 0 },
        { show: !!dlAct, icon: "/MobilityLab/ui/link.svg", title: qsTr("GCS 연결이 끊기면"),
          text: dlAct ? (Number(dlAct.value) === 0 ? qsTr("GCS 연결이 끊겨도 아무것도 하지 않습니다. 자동 비행을 한다면 켜 두기를 권합니다.")
                                                  : qsTr("연결이 %1 끊기면 %2.").arg(b(qsTr("%1초").arg(num(dlT)))).arg(lossAct(dlAct.value))) : "",
          warn: !!dlAct && Number(dlAct.value) === 0 },
        { show: !!gfAct, icon: "/MobilityLab/ui/fence.svg", title: qsTr("비행 구역을 벗어나면"), text: gfAct ? gfText() : "", warn: false },
        { show: !!rtlAlt, icon: "/MobilityLab/icons/rtl.svg", title: qsTr("복귀할 때"),
          text: rtlAlt ? qsTr("%1 이상 높이로 올라간 뒤 이륙 지점(또는 지정한 복귀 지점)으로 돌아와 %2.").arg(b(dist(rtlAlt)))
                        .arg(!rtlDelay ? b(qsTr("착륙합니다")) : Number(rtlDelay.value) < 0 ? b(qsTr("착륙하지 않고 위에서 기다립니다"))
                             : Number(rtlDelay.value) === 0 ? b(qsTr("바로 착륙합니다")) : qsTr("%1 기다린 뒤 착륙합니다").arg(b(qsTr("%1초").arg(num(rtlDelay))))) : "",
          warn: false },
        { show: !!disarmLand, icon: "/MobilityLab/icons/land.svg", title: qsTr("착륙하면"),
          text: disarmLand ? (Number(disarmLand.value) > 0 ? qsTr("땅에 닿고 %1 뒤 시동이 꺼집니다.").arg(b(qsTr("%1초").arg(num(disarmLand, 1))))
                                                           : qsTr("착륙해도 시동이 저절로 꺼지지 않습니다.")) : "",
          warn: false }
    ]

    Column {
        id: col
        width: parent.width
        spacing: 8 * root.u
        Text {
            width: parent.width; wrapMode: Text.WordWrap
            text: qsTr("문제가 생기면 기체가 하는 일 — 기체의 지금 설정을 그대로 읽은 문장입니다. 값은 아래 칸에서 바꾸고, 바꾸면 문장도 바뀝니다.")
            color: MLTheme.label; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsSmall
        }
        Flow {
            width: parent.width
            spacing: 10 * root.u
            readonly property real cw: width >= 900 * root.u ? (width - spacing) / 2 : width
            Repeater {
                model: root.cards
                Rectangle {
                    visible: modelData.show
                    width: parent.cw
                    height: Math.max(64 * root.u, tc.implicitHeight + 24 * root.u)
                    radius: 10 * root.u
                    color: MLTheme.panel
                    border.color: modelData.warn ? MLTheme.alpha(MLTheme.caution, 0.6) : MLTheme.line
                    Rectangle {
                        id: ic
                        anchors { left: parent.left; leftMargin: 12 * root.u; verticalCenter: parent.verticalCenter }
                        width: 44 * root.u; height: width; radius: 10 * root.u
                        color: MLTheme.tile
                        Image { anchors.centerIn: parent; width: 24 * root.u; height: width; source: modelData.icon; sourceSize.width: 48; sourceSize.height: 48; smooth: true }
                    }
                    Column {
                        id: tc
                        anchors { left: ic.right; leftMargin: 12 * root.u; right: parent.right; rightMargin: 12 * root.u; verticalCenter: parent.verticalCenter }
                        spacing: 3 * root.u
                        Text { text: modelData.title + (modelData.warn ? "  ⚠" : ""); color: modelData.warn ? MLTheme.caution : MLTheme.bright; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsBody; font.weight: Font.Bold }
                        Text { width: parent.width; wrapMode: Text.WordWrap; textFormat: Text.StyledText; text: modelData.text; color: MLTheme.text; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsSmall; lineHeight: 1.15 }
                    }
                }
            }
        }
    }
}
