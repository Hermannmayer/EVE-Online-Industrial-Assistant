import QtQuick
import QtQuick.Controls

/* 通用表头列宽拖拽手柄 —— 嵌入任意 HorizontalHeaderView / Row 表头单元格右侧。
 *
 * 特性：
 * - 8px 隐形拖拽热区 + 悬停/拖拽高亮竖线 + Qt.SplitHCursor
 * - 发出 `resized(deltaX)` 由宿主更新列宽并调用 `table.forceLayout()`
 * - 拖拽结束发出 `resizeFinished()` 供宿主写入 `Theme.uiLayoutSet(...)` 持久化
 * - 双击发出 `resetRequested()` 一键恢复默认列宽
 */
Item {
    id: root

    anchors.right: parent ? parent.right : undefined
    anchors.top: parent ? parent.top : undefined
    anchors.bottom: parent ? parent.bottom : undefined
    width: 8
    z: 3

    signal resized(real deltaX)
    signal resizeFinished()
    signal resetRequested()

    Rectangle {
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.topMargin: 4
        anchors.bottomMargin: 4
        width: dragArea.containsMouse || dragArea.pressed ? 2 : 1
        color: dragArea.containsMouse || dragArea.pressed ? Theme.primary : Theme.border
        opacity: dragArea.containsMouse || dragArea.pressed ? 0.95 : 0.55
    }

    MouseArea {
        id: dragArea
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.SplitHCursor
        acceptedButtons: Qt.LeftButton
        preventStealing: true

        property real startGlobalX: 0
        property bool dragged: false

        onPressed: mouse => {
            startGlobalX = mapToGlobal(mouse.x, 0).x
            dragged = false
            mouse.accepted = true
        }
        onPositionChanged: mouse => {
            if (!pressed)
                return
            const curX = mapToGlobal(mouse.x, 0).x
            const dx = curX - startGlobalX
            if (Math.abs(dx) >= 1) {
                startGlobalX = curX
                dragged = true
                root.resized(dx)
            }
        }
        onReleased: {
            if (dragged)
                root.resizeFinished()
            dragged = false
        }
        onDoubleClicked: root.resetRequested()
    }

    ToolTip.visible: dragArea.containsMouse && !dragArea.pressed
    ToolTip.text: qsTr("拖拽调整列宽，双击恢复默认")
    ToolTip.delay: 600
}
