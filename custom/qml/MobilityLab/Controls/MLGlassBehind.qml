import QtQuick
import QtQuick.Effects

// v1.3.27 frosted glass (성능 모드 고품질 only): the part of the map behind a panel, blurred and darkened,
// drawn just under the panel (which is then more see-through). Loaded on demand by FlyView, so the rest of
// the UI never depends on the effects module.
Item {
    id: root
    property Item source            // the map
    property real radius: MLTheme.panelRadius
    property int _rev: 0
    Timer { interval: 400; repeat: true; running: root.visible; onTriggered: root._rev++ }

    ShaderEffectSource {
        id: src
        anchors.fill: parent
        sourceItem: root.source
        live: true
        hideSource: false
        visible: false
        sourceRect: {
            root._rev; root.x; root.y; root.width; root.height
            if (!root.source) return Qt.rect(0, 0, 0, 0)
            var p = root.source.mapFromItem(root, 0, 0)
            return Qt.rect(p.x, p.y, root.width, root.height)
        }
    }
    MultiEffect {
        anchors.fill: parent
        source: src
        blurEnabled: true
        blur: 1.0
        blurMax: 48
        saturation: 0.1
        brightness: -0.12
        maskEnabled: true
        maskSource: mask
    }
    Item {
        id: mask
        anchors.fill: parent
        layer.enabled: true
        visible: false
        Rectangle { anchors.fill: parent; radius: root.radius; color: "black" }
    }
}
