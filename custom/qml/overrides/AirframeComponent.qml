import QtQuick
import QtQuick.Controls

import QGroundControl
import QGroundControl.Controls
import QGroundControl.FactControls
import MobilityLab.Controls

// v1.3.45 PX4 airframe page (기체 › 기체): our own screen (MLAirframeSetup) in place of QGC's grid. The same
// AirframeComponentController sets SYS_AUTOSTART and restarts the vehicle exactly as before.
SetupPage {
    id: airframePage
    pageComponent: (controller && controller.showCustomConfigPanel) ? customFrame : pageComponent

    AirframeComponentController { id: controller }
    readonly property var _mlCtl: controller   // passed below: inside the page `controller: controller` would name its own property

    // a frame set by hand (SYS_AUTOSTART not in PX4's list): same choice QGC offered, in Korean
    Component {
        id: customFrame
        Column {
            width: availableWidth
            spacing: 18 * MLTheme.u
            topPadding: 30 * MLTheme.u
            Text {
                anchors.horizontalCenter: parent.horizontalCenter
                width: Math.min(parent.width - 40 * MLTheme.u, 620 * MLTheme.u)
                wrapMode: Text.WordWrap
                color: MLTheme.text; font.family: MLTheme.sans; font.pixelSize: MLTheme.fsBody
                text: qsTr("이 기체는 목록에 없는 직접 만든 기체 구성을 쓰고 있습니다. 이 구성은 파라미터 화면에서만 바꿀 수 있습니다.\n\n목록에서 표준 기체 형식을 고르려면 아래 [초기화]를 누르세요.")
            }
            QGCButton {
                anchors.horizontalCenter: parent.horizontalCenter
                text: qsTr("초기화")
                enabled: sys_autostart
                property Fact sys_autostart: controller.getParameterFact(-1, "SYS_AUTOSTART")
                onClicked: if (sys_autostart) sys_autostart.value = 0
            }
        }
    }

    Component {
        id: pageComponent
        MLAirframeSetup {
            width: availableWidth
            height: availableHeight
            controller: airframePage._mlCtl
        }
    }
}
