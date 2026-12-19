import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../components"

/* 大盘页主图舞台：
 * - mode === "chains": 升级版 FLineChart（relativePct + 剪刀差填充 + 底部成交额柱 + MA7/MA30 叠加开关 + 拖拽 AI 解读）
 *                      + 右侧「当日拉动 Top 5」紧凑列表
 * - mode === "mer":    保留原五指数归一化折线、时间粒度切换、钉住某日明细与区间统计
 * ⚠️ stageHeight 仅通过 Binding + heightCommitted 驱动，不在内部覆写 height。
 */
FChartStage {
    id: chartStage

    objectName: "chartPanel"

    property var pulse: null
    property var tokenColorFn: null
    property var chartSeriesFn: null
    property string mode: "mer"
    property int pad: Theme.spacingSm
    property int fntBase: Math.round(12 * Theme.fontScale)
    property int fntSmall: Math.round(11 * Theme.fontScale)
    property int viewportHeight: 600
    property int chartPanelHeight: Math.round(340 * Theme.fontScale)
    property int pinnedIndex: -1
    property var pinnedDetail: ({})
    property var rangeDetail: ({})

    property bool showMa7Overlay: false
    property bool showMa30Overlay: false

    signal pointClicked(int index)
    signal rangeSelected(int from, int to)
    signal heightCommitted(int newHeight)

    function clearSelection() {
        pulseChart.clearSelection()
    }

    function _color(token) {
        return chartStage.tokenColorFn ? chartStage.tokenColorFn(token) : Theme.textSecondary
    }

    function _series(rows) {
        return chartStage.chartSeriesFn ? chartStage.chartSeriesFn(rows) : []
    }

    function _activeChainCard() {
        if (!chartStage.pulse || !chartStage.pulse.dynamicChains)
            return null
        const k = chartStage.pulse.selectedChainKey
        const arr = chartStage.pulse.dynamicChains
        for (let i = 0; i < arr.length; ++i) {
            if (arr[i].key === k)
                return arr[i]
        }
        return arr.length > 0 ? arr[0] : null
    }

    Layout.preferredHeight: chartStage.stageHeight
    minHeight: Math.round(260 * Theme.fontScale)
    maxHeight: Math.max(chartStage.chartPanelHeight, Math.round(chartStage.viewportHeight * 0.92))
    title: chartStage.mode === "chains"
           ? qsTr("产业链剪刀差 · %1").arg(chartStage._activeChainCard() ? chartStage._activeChainCard().label : qsTr("未选择"))
           : (chartStage.pulse && chartStage.pulse.showMa7
              ? qsTr("五大指数 · 7 日均线（基期=100）")
              : qsTr("五大指数（基期=100）"))
    note: chartStage.mode === "chains"
          ? qsTr("0% 基准 = 视口起点 · Shift+拖拽框选可问 AI")
          : (chartStage.pulse ? chartStage.pulse.baseNote : "")
    onHeightEdited: (height) => chartStage.heightCommitted(height)
    expanded: chartStage.stageHeight >= Math.round(chartStage.viewportHeight * 0.85)
    onExpandRequested: chartStage.heightCommitted(Math.round(chartStage.viewportHeight * 0.92))
    onCollapseRequested: chartStage.heightCommitted(Math.max(Math.round(340 * Theme.fontScale),
                                                             Math.round(chartStage.viewportHeight * 0.55)))

    Binding {
        target: chartStage
        property: "stageHeight"
        value: chartStage.chartPanelHeight
        restoreMode: Binding.RestoreBindingOrValue
    }

    // 顶部控制条
    RowLayout {
        id: rangeBar
        objectName: "rangeBar"
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        height: Math.round(24 * Theme.fontScale)
        spacing: Math.round(4 * Theme.fontScale)

        Repeater {
            model: chartStage.pulse ? chartStage.pulse.rangeLabels : []

            Rectangle {
                required property var modelData
                required property int index
                readonly property bool active: chartStage.pulse && chartStage.pulse.rangeIndex === index

                Layout.preferredWidth: rangeLabel.implicitWidth + 2 * Math.round(10 * Theme.fontScale)
                Layout.fillHeight: true
                radius: Theme.radiusSmall
                color: active ? Theme.primary
                              : (rangeMouse.containsMouse ? Theme.bgHover : "transparent")
                border.width: active ? 0 : 1
                border.color: Theme.border

                Text {
                    id: rangeLabel
                    anchors.centerIn: parent
                    text: modelData
                    color: active ? Theme.textOnPrimary : Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: chartStage.fntSmall
                }

                MouseArea {
                    id: rangeMouse
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: if (chartStage.pulse)
                        chartStage.pulse.setRangeIndex(index)
                }
            }
        }

        FCheckBox {
            visible: chartStage.mode === "chains"
            text: qsTr("MA7")
            checked: chartStage.showMa7Overlay
            onToggled: chartStage.showMa7Overlay = checked
        }

        FCheckBox {
            visible: chartStage.mode === "chains"
            text: qsTr("MA30")
            checked: chartStage.showMa30Overlay
            onToggled: chartStage.showMa30Overlay = checked
        }

        Item { Layout.fillWidth: true }

        FButton {
            objectName: "chartResetViewButton"
            compact: true
            visible: pulseChart.zoomed
            text: qsTr("复位缩放")
            onClicked: pulseChart.resetView()
        }

        Text {
            objectName: "pinHintText"
            visible: chartStage.mode === "mer" && chartStage.pinnedIndex >= 0
            text: chartStage.pinnedDetail.date
                  ? qsTr("已钉住 %1 · Esc 取消").arg(chartStage.pinnedDetail.date)
                  : qsTr("已钉住 · Esc 取消")
            color: Theme.textSecondary
            font.family: Theme.fontFamily
            font.pixelSize: chartStage.fntSmall
        }
    }

    // 主体：左图 + 右侧「当日拉动 Top 5」（chains 模式）
    RowLayout {
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: rangeBar.bottom
        anchors.topMargin: Math.round(4 * Theme.fontScale)
        anchors.bottom: pinStrip.visible ? pinStrip.top : parent.bottom
        spacing: chartStage.pad

        FLineChart {
            id: pulseChart
            objectName: "pulseChart"
            Layout.fillWidth: true
            Layout.fillHeight: true
            series: chartStage.mode === "chains"
                    ? (chartStage.pulse ? chartStage.pulse.chainChartSeries : [])
                    : chartStage._series(chartStage.pulse ? chartStage.pulse.displaySeries : [])
            xLabels: chartStage.mode === "chains"
                     ? (chartStage.pulse ? chartStage.pulse.chainXLabels : [])
                     : (chartStage.pulse ? chartStage.pulse.xLabels : [])
            normalize: chartStage.mode === "mer"
            relativePct: chartStage.mode === "chains"
            rebaseToViewport: true
            spreadPair: chartStage.mode === "chains" ? [0, 1] : []
            spreadPosColor: (chartStage._activeChainCard() && chartStage._activeChainCard().spreadPosColor)
                            ? chartStage._activeChainCard().spreadPosColor : "#3322c55e"
            spreadNegColor: (chartStage._activeChainCard() && chartStage._activeChainCard().spreadNegColor)
                            ? chartStage._activeChainCard().spreadNegColor : "#33ef4444"
            volumeBars: chartStage.mode === "chains"
                        ? (chartStage.pulse ? chartStage.pulse.chainVolumeBars : [])
                        : []
            showMa7Overlay: chartStage.mode === "chains" && chartStage.showMa7Overlay
            showMa30Overlay: chartStage.mode === "chains" && chartStage.showMa30Overlay
            baseNote: chartStage.mode === "chains" ? "" : (chartStage.pulse ? chartStage.pulse.baseNote : "")
            emptyText: chartStage.mode === "chains"
                       ? qsTr("暂无该产业链日线 —— 请先点「刷新指数」")
                       : qsTr("暂无指数序列 —— 先在顶栏「更新价格」补历史，再点「刷新指数」")
            interactive: true
            pinnedIndex: chartStage.mode === "mer" ? chartStage.pinnedIndex : -1
            zoomable: true
            onPointClicked: (index) => {
                if (chartStage.mode === "mer")
                    chartStage.pointClicked(index)
            }
            onRangeSelected: (from, to) => chartStage.rangeSelected(from, to)
            onAskAiForRange: (from, to, summary) => {
                if (chartStage.pulse)
                    chartStage.pulse.askAiRange(from, to, JSON.stringify(summary || {}))
            }
        }

        // 右侧「当日拉动 Top 5」
        FPanel {
            objectName: "chainTopMoversPanel"
            visible: chartStage.mode === "chains"
            Layout.preferredWidth: Math.round(230 * Theme.fontScale)
            Layout.fillHeight: true
            title: qsTr("当日拉动 Top 5")

            ListView {
                id: topMoversList
                anchors.fill: parent
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                model: chartStage.pulse ? chartStage.pulse.chainTopMovers : []

                delegate: Rectangle {
                    required property var modelData
                    required property int index
                    width: topMoversList.width
                    height: Math.round(32 * Theme.fontScale)
                    color: index % 2 === 1 ? Theme.bgDark : "transparent"

                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 4
                        anchors.rightMargin: 4
                        spacing: 4

                        Text {
                            Layout.fillWidth: true
                            text: modelData.name
                            color: Theme.textPrimary
                            font.family: Theme.fontFamily
                            font.pixelSize: chartStage.fntSmall
                            elide: Text.ElideRight
                        }

                        Text {
                            text: modelData.contribText
                            color: chartStage._color(modelData.contribToken)
                            font.family: Theme.fontFamily
                            font.pixelSize: chartStage.fntSmall
                            font.bold: true
                        }
                    }
                }

                FTableClickArea {
                    anchors.fill: parent
                    owner: topMoversList
                    rowHeight: Math.round(32 * Theme.fontScale)
                    cursorShape: Qt.PointingHandCursor
                    onRowClicked: (row) => {
                        const list = chartStage.pulse ? chartStage.pulse.chainTopMovers : []
                        if (row >= 0 && row < list.length && chartStage.pulse)
                            chartStage.pulse.openItemById(list[row].typeId, list[row].name)
                    }
                }
            }

            Text {
                anchors.centerIn: parent
                visible: topMoversList.count === 0
                text: qsTr("暂无拉动数据")
                color: Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: chartStage.fntSmall
            }
        }
    }

    // MER 模式：钉住明细 / 区间统计条
    Rectangle {
        id: pinStrip
        objectName: "pinDetailStrip"
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: visible ? pinContent.implicitHeight + 2 * chartStage.pad : 0
        visible: chartStage.mode === "mer" && (chartStage.pinnedIndex >= 0 || chartStage.rangeDetail.ok === true)
        color: Theme.bgSurfaceLight
        border.width: 1
        border.color: Theme.border
        radius: Theme.radiusSmall
        clip: true

        Column {
            id: pinContent
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: chartStage.pad
            spacing: 2

            RowLayout {
                width: pinContent.width

                Text {
                    objectName: "pinDetailDate"
                    text: chartStage.rangeDetail.ok === true
                          ? qsTr("区间 %1 ~ %2（%3 个交易日）")
                                .arg(chartStage.rangeDetail.fromDate)
                                .arg(chartStage.rangeDetail.toDate)
                                .arg(chartStage.rangeDetail.days)
                          : (chartStage.pinnedDetail.date ? chartStage.pinnedDetail.date : "")
                    color: Theme.textBright
                    font.family: Theme.fontFamily
                    font.pixelSize: chartStage.fntSmall
                    font.bold: true
                }

                Text {
                    text: chartStage.rangeDetail.ok === true
                          ? qsTr("（区间涨跌 · 最高 / 最低 / 波动幅度 · Esc 关闭）")
                          : qsTr("（当天各指数点位 · 再点同一天或按 Esc 取消）")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: chartStage.fntSmall
                }

                Item { Layout.fillWidth: true }
            }

            Row {
                visible: chartStage.pinnedIndex >= 0
                width: pinContent.width
                spacing: chartStage.pad

                Repeater {
                    model: (chartStage.pinnedDetail && chartStage.pinnedDetail.rows) ? chartStage.pinnedDetail.rows : []

                    Column {
                        required property var modelData
                        width: Math.max(80, (pinContent.width - 4 * chartStage.pad) / 5)
                        spacing: 1

                        Text {
                            width: parent.width
                            text: modelData.label
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: chartStage.fntSmall
                            elide: Text.ElideRight
                        }

                        Text {
                            width: parent.width
                            text: modelData.valueText
                            color: chartStage._color(modelData.token)
                            font.family: Theme.fontFamily
                            font.pixelSize: chartStage.fntBase
                            font.bold: true
                        }
                    }
                }
            }

            Row {
                visible: chartStage.rangeDetail.ok === true
                width: pinContent.width
                spacing: chartStage.pad

                Repeater {
                    model: (chartStage.rangeDetail && chartStage.rangeDetail.rows) ? chartStage.rangeDetail.rows : []

                    Column {
                        required property var modelData
                        width: Math.max(80, (pinContent.width - 4 * chartStage.pad) / 5)
                        spacing: 1

                        Text {
                            width: parent.width
                            text: modelData.label
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: chartStage.fntSmall
                            elide: Text.ElideRight
                        }

                        Text {
                            width: parent.width
                            text: modelData.chgText
                            color: chartStage._color(modelData.chgToken)
                            font.family: Theme.fontFamily
                            font.pixelSize: chartStage.fntBase
                            font.bold: true
                        }
                    }
                }
            }
        }
    }
}
