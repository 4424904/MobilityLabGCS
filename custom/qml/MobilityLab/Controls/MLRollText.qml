import QtQuick

// v1.3.27 a value that rolls when it changes: the old text slides up and fades, the new one comes in from
// below (160 ms, eased). The new value is the one shown and read out at once — the movement only
// decorates the change. With motion off (2D, 경량) it is a plain Text.
Item {
    id: root
    property string text
    property color  color: MLTheme.bright
    property alias  font: cur.font
    baselineOffset: cur.baselineOffset
    implicitWidth:  cur.implicitWidth
    implicitHeight: cur.implicitHeight
    clip: MLTheme.motion

    property string _shown: text
    property string _old: ""
    property real   _p: 1       // 0 → 1 while rolling

    property double _lastChange: 0
    onTextChanged: {
        // v1.3.32: no roll while hidden (another tab) — a hidden animation still makes the window redraw
        // v1.3.36: and no roll for a value that keeps changing (home distance in flight): it rolls only after
        // a second without change, otherwise it would animate without pause and keep the window redrawing
        const now = Date.now(), quiet = now - _lastChange > 1000
        _lastChange = now
        if (!MLTheme.motion || !root.visible || _shown === text || !quiet) { _shown = text; if (roll.running && !quiet) { roll.stop(); _p = 1 } return }
        _old = _shown; _shown = text
        roll.restart()
    }
    NumberAnimation { id: roll; target: root; property: "_p"; from: 0; to: 1; duration: 160; easing.type: Easing.OutCubic }

    Text {
        id: prev
        visible: MLTheme.motion && root._p < 1
        text: root._old
        color: root.color
        font: cur.font
        y: -root._p * root.height * 0.6
        opacity: 1 - root._p
    }
    Text {
        id: cur
        text: root._shown
        color: root.color
        y: MLTheme.motion ? (1 - root._p) * root.height * 0.6 : 0
        opacity: MLTheme.motion ? 0.3 + 0.7 * root._p : 1
    }
}
