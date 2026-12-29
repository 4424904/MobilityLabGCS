import QtQuick
import QtQuick.Layouts

import QGroundControl
import QGroundControl.Controls

import MobilityLab.Controls

// MobilityLab (v1.3.41): the simple message window in plain words. QGC's raw technical parts —
// "(MAV_CMD_…)", MAV_RESULT names — move to a small "기술 정보" line instead of sitting in the sentence, and a
// window that only had the program name as its title says what it is about. Same API as QGC's.
QGCPopupDialog {
    id: dlg
    property string text
    property var    acceptFunction: null
    property var    closeFunction:  null

    readonly property var _techRe: /\(?\b(MAV_(CMD|RESULT|SEVERITY|FRAME|MODE)_[A-Z0-9_]+)\b\)?/g
    readonly property string _tech: {
        var m = String(text).match(_techRe)
        return m ? m.map(function(x) { return x.replace(/[()]/g, "") }).join(" · ") : ""
    }
    // v1.3.44 QGC sentences its Korean translation leaves half in English
    function _ko(t) {
        return t.replace(/\s*Click Ok to reboot the vehicle now\.?/i, " [확인]을 누르면 지금 재부팅합니다.")
                .replace(/^Reboot the vehicle for changes to take effect\.?/i, "변경 내용을 적용하려면 기체를 재부팅하세요.")
    }
    readonly property string _body: _ko(String(text)).replace(_techRe, "").replace(/\s{2,}/g, " ").replace(/\s+([.,:])/g, "$1").trim()
    readonly property bool _unsupported: /지원하지 않|not supported|unsupported/i.test(text)
    // a title that is only the program name says nothing: name what the window is about (set once — the caller
    // gives the title when it creates the window)
    Component.onCompleted: {
        if (title === "" || title === Qt.application.name || title === "MobilityLabGCS" || title === "QGroundControl")
            title = _tech !== "" ? qsTr("기체가 명령을 받지 않았습니다") : qsTr("알림")
    }

    onAccepted: { if (acceptFunction) acceptFunction() }
    onClosed: { if (closeFunction) closeFunction() }

    ColumnLayout {
        spacing: 8 * MLTheme.u
        MLText {
            Layout.preferredWidth:  Math.max(mainWindow.width / (ScreenTools.isMobile ? 2 : 3), headerMinWidth)
            wrapMode:               Text.WordWrap
            text:                   dlg._body
            font.pixelSize:         MLTheme.fsBody
        }
        MLText {
            visible:                dlg._unsupported
            Layout.preferredWidth:  Math.max(mainWindow.width / (ScreenTools.isMobile ? 2 : 3), headerMinWidth)
            wrapMode:               Text.WordWrap
            text:                   qsTr("데모(시뮬레이션) 기체이거나, 이 기체의 펌웨어가 이 기능을 지원하지 않습니다. 실제 기체라면 연결 상태와 펌웨어 버전을 확인하세요.")
            color:                  MLTheme.dim
            font.pixelSize:         MLTheme.fsSmall
        }
        Rectangle {
            visible:                dlg._tech !== ""
            Layout.preferredWidth:  Math.max(mainWindow.width / (ScreenTools.isMobile ? 2 : 3), headerMinWidth)
            implicitHeight:         techTxt.implicitHeight + 10 * MLTheme.u
            radius:                 5 * MLTheme.u
            color:                  MLTheme.tile
            Text {
                id: techTxt
                x: 8 * MLTheme.u; y: 5 * MLTheme.u; width: parent.width - 16 * MLTheme.u
                wrapMode: Text.WrapAnywhere
                text: qsTr("기술 정보: %1").arg(dlg._tech)
                color: MLTheme.dim; font.family: MLTheme.mono; font.pixelSize: MLTheme.fsLabel
            }
        }
    }
}
