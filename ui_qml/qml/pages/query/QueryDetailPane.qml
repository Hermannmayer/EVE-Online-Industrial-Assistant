import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../components"

/* 详情面板 —— 查询有结果时占据主工作区，横纵四宫格均可自由推拉并持久化比例。 */
Item {
    id: root

    //: `bridge.detail`
    property var detail: null

    readonly property real defaultLeftRatio: 0.30
    readonly property real defaultLeftTopRatio: 0.56
    readonly property real defaultRightTopRatio: 0.56

    property real leftRatio: hSplit.loadRatio("left", defaultLeftRatio)
    property real leftTopRatio: leftVSplit.loadRatio("left_top", defaultLeftTopRatio)
    property real rightTopRatio: rightVSplit.loadRatio("right_top", defaultRightTopRatio)

    Timer {
        id: saveTimer
        interval: 300
        repeat: false
        onTriggered: {
            if (root.width > 300)
                hSplit.saveRatio("left", leftVSplit.width / root.width)
            if (root.height > 200) {
                leftVSplit.saveRatio("left_top", hubPane.height / root.height)
                rightVSplit.saveRatio("right_top", orderPane.height / root.height)
            }
        }
    }

    FSplitView {
        id: hSplit
        anchors.fill: parent
        orientation: Qt.Horizontal
        persistKey: "query_detail"

        onResetRequested: {
            root.leftRatio = root.defaultLeftRatio
            leftVSplit.SplitView.preferredWidth = Math.round(root.width * root.defaultLeftRatio)
            saveTimer.restart()
        }

        // ══ 左列（上下可拖拽）════════════════════════════════════
        FSplitView {
            id: leftVSplit
            orientation: Qt.Vertical
            persistKey: "query_detail"
            SplitView.preferredWidth: Math.max(220, Math.round(root.width * root.leftRatio))
            SplitView.minimumWidth: 200
            SplitView.maximumWidth: Math.max(300, Math.round(root.width * 0.55))
            SplitView.fillHeight: true
            onWidthChanged: if (hSplit.resizing) saveTimer.restart()

            onResetRequested: {
                root.leftTopRatio = root.defaultLeftTopRatio
                hubPane.SplitView.preferredHeight = Math.round(root.height * root.defaultLeftTopRatio)
                saveTimer.restart()
            }

            FPanel {
                id: hubPane
                title: qsTr("5 个默认贸易中心的价格")
                SplitView.preferredHeight: Math.max(140, Math.round(root.height * root.leftTopRatio))
                SplitView.minimumHeight: 120
                SplitView.fillWidth: true
                onHeightChanged: if (leftVSplit.resizing) saveTimer.restart()

                HubPricePanel {
                    anchors.fill: parent
                    detail: root.detail
                }
            }

            FPanel {
                title: qsTr("精炼产物、价格")
                SplitView.fillHeight: true
                SplitView.minimumHeight: 120
                SplitView.fillWidth: true

                RefinePanel {
                    anchors.fill: parent
                    detail: root.detail
                }
            }
        }

        // ══ 右列（上下可拖拽）════════════════════════════════════
        FSplitView {
            id: rightVSplit
            orientation: Qt.Vertical
            persistKey: "query_detail"
            SplitView.fillWidth: true
            SplitView.minimumWidth: 320
            SplitView.fillHeight: true

            onResetRequested: {
                root.rightTopRatio = root.defaultRightTopRatio
                orderPane.SplitView.preferredHeight = Math.round(root.height * root.defaultRightTopRatio)
                saveTimer.restart()
            }

            FPanel {
                id: orderPane
                title: qsTr("订单列表")
                SplitView.preferredHeight: Math.max(160, Math.round(root.height * root.rightTopRatio))
                SplitView.minimumHeight: 140
                SplitView.fillWidth: true
                onHeightChanged: if (rightVSplit.resizing) saveTimer.restart()

                OrderPanel {
                    anchors.fill: parent
                    detail: root.detail
                }
            }

            FPanel {
                title: qsTr("制造所需的材料")
                SplitView.fillHeight: true
                SplitView.minimumHeight: 140
                SplitView.fillWidth: true

                MaterialPanel {
                    anchors.fill: parent
                    detail: root.detail
                }
            }
        }
    }
}
