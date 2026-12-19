import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

/* 统一搜索框组件 —— 消除全站“有的实时搜、有的按回车、有的没清空”的割裂感。
 *
 * 约定：
 * - 输入后默认 200ms 防抖发 `debouncedTextChanged(text)`（也保留 `textEdited(text)` 即时通知）
 * - 按回车立即发 `submitted(text)`
 * - 有内容时右侧显示一键 `×` 清空按钮；按 Esc 有内容时清空，空框时不吞事件（放行弹窗关闭）
 */
Item {
    id: root

    property alias text: input.text
    property alias placeholderText: input.placeholderText
    property alias inputItem: input
    property alias fieldActiveFocus: input.activeFocus
    property int debounceMs: 200
    property bool compact: false

    signal debouncedTextChanged(string text)
    signal textEdited(string text)
    signal submitted(string text)
    signal cleared()
    signal pressed()
    signal escapePressedWhenEmpty()

    implicitWidth: 220
    implicitHeight: compact ? Math.max(26, Math.round(28 * Theme.fontScale)) : 32

    function clearText() {
        if (input.text !== "") {
            input.text = ""
            debounceTimer.stop()
            root.debouncedTextChanged("")
            root.cleared()
        }
    }

    function focusInput() {
        input.forceActiveFocus()
    }

    Timer {
        id: debounceTimer
        interval: root.debounceMs
        repeat: false
        onTriggered: root.debouncedTextChanged(input.text)
    }

    FTextField {
        id: input
        anchors.fill: parent
        rightPadding: clearBtn.visible ? Math.round(26 * Theme.fontScale) : Theme.spacingSm
        onTextChanged: {
            root.textEdited(text)
            if (root.debounceMs > 0)
                debounceTimer.restart()
            else
                root.debouncedTextChanged(text)
        }
        onAccepted: {
            debounceTimer.stop()
            root.submitted(text)
        }
        onPressed: root.pressed()
        Keys.onEscapePressed: event => {
            if (input.text !== "") {
                root.clearText()
                event.accepted = true
            } else {
                root.escapePressedWhenEmpty()
                event.accepted = false
            }
        }
    }

    Rectangle {
        id: clearBtn
        visible: input.text.length > 0
        anchors.right: parent.right
        anchors.rightMargin: Theme.spacingXs
        anchors.verticalCenter: parent.verticalCenter
        width: Math.round(18 * Theme.fontScale)
        height: width
        radius: width / 2
        color: clearHover.hovered ? Theme.bgHover : "transparent"

        Text {
            anchors.centerIn: parent
            text: "×"
            color: clearHover.hovered ? Theme.textBright : Theme.textSecondary
            font.family: Theme.fontFamily
            font.pixelSize: Math.round(13 * Theme.fontScale)
            font.bold: true
        }

        HoverHandler {
            id: clearHover
            cursorShape: Qt.PointingHandCursor
        }

        TapHandler {
            onTapped: root.clearText()
        }

        ToolTip.visible: clearHover.hovered
        ToolTip.text: qsTr("清空 (Esc)")
        ToolTip.delay: 400
    }
}
