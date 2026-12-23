import QtQuick

// Calm "waiting" mark: three dots that pulse in turn (vehicle / map / data not there yet).
Row {
    id: root
    property color tone: MLTheme.accent
    spacing: 8 * MLTheme.u
    Repeater {
        model: 3
        Rectangle {
            width: 8 * MLTheme.u; height: width; radius: width / 2
            color: root.tone
            // v1.3.32 stepped with the shared clock (was three never-ending animations)
            opacity: MLTheme.tick % 3 === index ? 1 : 0.25
        }
    }
}
