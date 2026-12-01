import QtQuick

// Always-visible demo mark over the map while the built-in demo runs, so demo data is never
// mistaken for a real flight.
Rectangle {
    id: root
    readonly property real u: MLTheme.u
    readonly property bool on: typeof mlDemo !== "undefined" && mlDemo.active
    visible: on
    // v1.3.3: on a narrow map the explanation wraps onto more lines instead of running off the map
    property real maxWidth: 1e6
    readonly property real _full: tmDemo.advanceWidth + 4 * 2 * u + 10 * u + 1 + 10 * u + tmText.advanceWidth + 28 * u
    readonly property bool _short: _full > maxWidth
    TextMetrics { id: tmDemo; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsSmall; font.weight: Font.Bold; font.letterSpacing: 2 * root.u; text: "DEMO" }
    TextMetrics { id: tmText; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsSmall; text: msg.text }
    width: Math.min(_full, Math.max(tmDemo.advanceWidth + 140 * u, maxWidth))
    height: Math.max(30 * u, row.implicitHeight + 10 * u)
    radius: Math.min(height / 2, 15 * u)
    color: MLTheme.alpha(MLTheme.demo, 0.92)
    Row {
        id: row
        anchors.centerIn: parent
        spacing: 10 * root.u
        Text { text: "DEMO"; color: "white"; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsSmall; font.weight: Font.Bold; font.letterSpacing: 2 * root.u; anchors.verticalCenter: parent.verticalCenter }
        Rectangle { width: 1; height: 14 * root.u; color: "#80FFFFFF"; anchors.verticalCenter: parent.verticalCenter }
        Text {
            id: msg
            width: root._short ? root.width - 28 * root.u - tmDemo.advanceWidth - 20 * root.u - 1 : Math.ceil(tmText.advanceWidth) + 1
            wrapMode: Text.WordWrap
            anchors.verticalCenter: parent.verticalCenter
            text: qsTr("시뮬레이션 기체 · 실기체 링크 차단됨 · 시험 기록 아님") + (root.on && mlDemo.timeScale !== 1 ? "  ·  " + mlDemo.timeScale + "×" : "")
            color: "white"; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsSmall
        }
    }
}
