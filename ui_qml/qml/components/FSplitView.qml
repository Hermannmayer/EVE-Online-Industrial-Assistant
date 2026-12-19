import QtQuick
import QtQuick.Controls

/* 统一可拖拽分栏容器 —— 替代散落的固定比例 RowLayout / ColumnLayout。
 *
 * 特性：
 * - 6px 隐形拖拽热区 + 居中细线（悬停/拖动高亮为 Theme.primary）
 * - 支持双击分隔条触发 `resetRequested()` 一键复位默认比例
 * - 通过 `Theme.uiLayoutGet / uiLayoutSet` 读写 `persistKey` 比例，重启自动记忆
 */
SplitView {
    id: root

    //: 持久化键前缀（空串 = 不持久化）
    property string persistKey: ""

    signal resetRequested()

    function loadRatio(slotName, fallback) {
        if (!persistKey)
            return fallback
        const v = Number(Theme.uiLayoutGet(persistKey + "." + slotName, fallback))
        return (isFinite(v) && v > 0.05 && v < 0.92) ? v : fallback
    }

    function saveRatio(slotName, ratio) {
        if (!persistKey)
            return
        if (isFinite(ratio) && ratio > 0.05 && ratio < 0.92)
            Theme.uiLayoutSet(persistKey + "." + slotName, Math.round(ratio * 1000) / 1000)
    }

    handle: Item {
        id: hItem
        implicitWidth: root.orientation === Qt.Horizontal ? 8 : root.width
        implicitHeight: root.orientation === Qt.Vertical ? 8 : root.height

        readonly property bool active: SplitHandle.pressed || SplitHandle.hovered

        Rectangle {
            anchors.centerIn: parent
            width: root.orientation === Qt.Horizontal
                   ? (hItem.active ? 2 : 1)
                   : Math.max(24, parent.width - 16)
            height: root.orientation === Qt.Vertical
                    ? (hItem.active ? 2 : 1)
                    : Math.max(24, parent.height - 16)
            radius: 1
            color: hItem.active ? Theme.primary : Theme.border
            opacity: hItem.active ? 0.95 : (Theme.isRhine ? 0.75 : 0.6)

            Behavior on color {
                ColorAnimation { duration: Theme.reducedMotion ? 0 : Theme.durationFast }
            }
        }

        // 中央小抓手点（莱茵/暗色下提升可发现性）
        Rectangle {
            anchors.centerIn: parent
            width: root.orientation === Qt.Horizontal ? 4 : 20
            height: root.orientation === Qt.Vertical ? 4 : 20
            radius: 2
            color: hItem.active ? Theme.primary : Theme.textSecondary
            opacity: hItem.active ? 0.9 : 0.35
        }

        TapHandler {
            onDoubleTapped: root.resetRequested()
        }

        ToolTip.visible: SplitHandle.hovered && !SplitHandle.pressed
        ToolTip.text: qsTr("拖拽调整大小，双击恢复默认比例")
        ToolTip.delay: 600
    }
}
