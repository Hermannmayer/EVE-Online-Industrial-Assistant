import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../components"

/* 空闲态仪表盘 —— 查询页没有搜索/没有结果时占据整个主工作区。
 *
 * 三栏可自由推拉（产线详情 | 资产折线图 | 挂单列表）：
 * - 拖拽分隔条即时调整各栏宽度，并持久化到 settings.json (`ui_layout.query_dashboard.*`)
 * - 双击分隔条一键恢复默认比例（22% : 46% : 32%）
 */
Item {
    id: root

    //: `bridge.dashboard`
    property var dashboard: null

    readonly property real defaultLeftRatio: 0.22
    readonly property real defaultRightRatio: 0.32
    property real leftRatio: split.loadRatio("left", defaultLeftRatio)
    property real rightRatio: split.loadRatio("right", defaultRightRatio)

    //: 可见即刷新一次，之后每 60s 一次
    onVisibleChanged: if (visible && root.dashboard) {
        root.dashboard.refresh()
        pollTimer.restart()
    } else {
        pollTimer.stop()
    }

    Timer {
        id: pollTimer
        interval: 60000
        repeat: true
        running: false
        onTriggered: if (root.dashboard)
            root.dashboard.refresh()
    }

    Timer {
        id: saveTimer
        interval: 300
        repeat: false
        onTriggered: {
            if (root.width > 300) {
                split.saveRatio("left", leftPane.width / root.width)
                split.saveRatio("right", rightPane.width / root.width)
            }
        }
    }

    FSplitView {
        id: split
        anchors.fill: parent
        orientation: Qt.Horizontal
        persistKey: "query_dashboard"

        onResetRequested: {
            root.leftRatio = root.defaultLeftRatio
            root.rightRatio = root.defaultRightRatio
            leftPane.SplitView.preferredWidth = Math.round(root.width * root.defaultLeftRatio)
            rightPane.SplitView.preferredWidth = Math.round(root.width * root.defaultRightRatio)
            saveTimer.restart()
        }

        FPanel {
            id: leftPane
            title: qsTr("产线详情")
            SplitView.preferredWidth: Math.max(190, Math.round(root.width * root.leftRatio))
            SplitView.minimumWidth: 180
            SplitView.maximumWidth: Math.max(260, Math.round(root.width * 0.42))
            SplitView.fillHeight: true
            onWidthChanged: if (split.resizing) saveTimer.restart()

            OccupancyPanel {
                anchors.fill: parent
                occupancyBridge: root.dashboard
            }
        }

        FPanel {
            id: centerPane
            title: qsTr("资产折线图")
            SplitView.fillWidth: true
            SplitView.minimumWidth: 280
            SplitView.fillHeight: true

            AssetChartPanel {
                anchors.fill: parent
                dashboard: root.dashboard
            }
        }

        FPanel {
            id: rightPane
            title: qsTr("挂单列表")
            SplitView.preferredWidth: Math.max(260, Math.round(root.width * root.rightRatio))
            SplitView.minimumWidth: 240
            SplitView.maximumWidth: Math.max(360, Math.round(root.width * 0.55))
            SplitView.fillHeight: true
            onWidthChanged: if (split.resizing) saveTimer.restart()

            OpenOrdersPanel {
                anchors.fill: parent
                dashboard: root.dashboard
            }
        }
    }
}
