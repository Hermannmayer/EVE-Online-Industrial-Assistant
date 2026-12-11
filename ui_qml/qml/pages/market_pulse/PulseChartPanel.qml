import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../components"

/* 大盘页主图舞台：时间粒度切换、五指数归一化折线、钉住某日明细与区间统计。 */
FChartStage {
    id: chartStage

    objectName: "chartPanel"

    property var pulse: null
    property var tokenColorFn: null
    property var chartSeriesFn: null
    property int pad: Theme.spacingSm
    property int fntBase: Math.round(12 * Theme.fontScale)
    property int fntSmall: Math.round(11 * Theme.fontScale)
    property int viewportHeight: 600
    property int chartPanelHeight: Math.round(320 * Theme.fontScale)
    property int pinnedIndex: -1
    property var pinnedDetail: ({})
    property var rangeDetail: ({})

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

    Layout.preferredHeight: chartStage.stageHeight
    minHeight: Math.round(240 * Theme.fontScale)
    maxHeight: Math.max(chartStage.chartPanelHeight, Math.round(chartStage.viewportHeight * 0.92))
    title: chartStage.pulse && chartStage.pulse.showMa7
           ? qsTr("五大指数 · 7 日均线（基期=100）")
           : qsTr("五大指数（基期=100）")
    note: chartStage.pulse ? chartStage.pulse.baseNote : ""
    onHeightEdited: (height) => chartStage.heightCommitted(height)
    expanded: chartStage.stageHeight >= Math.round(chartStage.viewportHeight * 0.85)
    onExpandRequested: chartStage.heightCommitted(Math.round(chartStage.viewportHeight * 0.92))
    onCollapseRequested: chartStage.heightCommitted(Math.max(Math.round(320 * Theme.fontScale),
                                                             Math.round(chartStage.viewportHeight * 0.55)))

    Binding {
        target: chartStage
        property: "stageHeight"
        value: chartStage.chartPanelHeight
        restoreMode: Binding.RestoreBindingOrValue
    }

    RowLayout {
        id: rangeBar

        objectName: "rangeBar"
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        height: Math.round(24 * Theme.fontScale)
        spacing: 2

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

        Item {
            Layout.fillWidth: true
        }

        FButton {
            objectName: "chartResetViewButton"
            compact: true
            visible: pulseChart.zoomed
            text: qsTr("复位缩放")
            onClicked: pulseChart.resetView()
        }

        Text {
            objectName: "pinHintText"
            visible: chartStage.pinnedIndex >= 0
            text: chartStage.pinnedDetail.date
                  ? qsTr("已钉住 %1 · Esc 取消").arg(chartStage.pinnedDetail.date)
                  : qsTr("已钉住 · Esc 取消")
            color: Theme.textSecondary
            font.family: Theme.fontFamily
            font.pixelSize: chartStage.fntSmall
        }
    }

    FLineChart {
        id: pulseChart

        objectName: "pulseChart"
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: rangeBar.bottom
        anchors.topMargin: 4
        anchors.bottom: pinStrip.visible ? pinStrip.top : parent.bottom
        series: chartStage._series(chartStage.pulse ? chartStage.pulse.displaySeries : [])
        xLabels: chartStage.pulse ? chartStage.pulse.xLabels : []
        normalize: true
        baseNote: chartStage.pulse ? chartStage.pulse.baseNote : ""
        emptyText: qsTr("暂无指数序列 —— 先在顶栏「更新价格」补历史，再点「刷新指数」")
        interactive: true
        pinnedIndex: chartStage.pinnedIndex
        onPointClicked: (index) => chartStage.pointClicked(index)
        zoomable: true
        onRangeSelected: (from, to) => chartStage.rangeSelected(from, to)
    }

    Rectangle {
        id: pinStrip

        objectName: "pinDetailStrip"
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: visible ? pinContent.implicitHeight + 2 * chartStage.pad : 0
        visible: chartStage.pinnedIndex >= 0 || chartStage.rangeDetail.ok === true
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

                Item {
                    Layout.fillWidth: true
                }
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

                        TapHandler {
                            objectName: "pinDetailPick"
                            enabled: chartStage.pulse !== null && modelData.key !== undefined
                            cursorShape: Qt.PointingHandCursor
                            onTapped: if (chartStage.pulse)
                                chartStage.pulse.selectIndex(modelData.key)
                        }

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

                        Row {
                            spacing: 3

                            Text {
                                text: qsTr("日")
                                color: Theme.textSecondary
                                font.family: Theme.fontFamily
                                font.pixelSize: chartStage.fntSmall
                            }
                            Text {
                                text: modelData.chg1Text
                                color: chartStage._color(modelData.chg1Token)
                                font.family: Theme.fontFamily
                                font.pixelSize: chartStage.fntSmall
                            }
                            Text {
                                text: qsTr("7日")
                                color: Theme.textSecondary
                                font.family: Theme.fontFamily
                                font.pixelSize: chartStage.fntSmall
                            }
                            Text {
                                text: modelData.chg7Text
                                color: chartStage._color(modelData.chg7Token)
                                font.family: Theme.fontFamily
                                font.pixelSize: chartStage.fntSmall
                            }
                            Text {
                                text: qsTr("30日")
                                color: Theme.textSecondary
                                font.family: Theme.fontFamily
                                font.pixelSize: chartStage.fntSmall
                            }
                            Text {
                                text: modelData.chg30Text
                                color: chartStage._color(modelData.chg30Token)
                                font.family: Theme.fontFamily
                                font.pixelSize: chartStage.fntSmall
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

                            TapHandler {
                                objectName: "rangeDetailPick"
                                enabled: chartStage.pulse !== null && modelData.key !== undefined
                                cursorShape: Qt.PointingHandCursor
                                onTapped: if (chartStage.pulse)
                                    chartStage.pulse.selectIndex(modelData.key)
                            }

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

                            Text {
                                width: parent.width
                                text: qsTr("高 %1 · 低 %2 · 波 %3")
                                      .arg(modelData.highText).arg(modelData.lowText).arg(modelData.rangeText)
                                color: Theme.textSecondary
                                font.family: Theme.fontFamily
                                font.pixelSize: chartStage.fntSmall
                                elide: Text.ElideRight
                            }
                        }
                    }
                }
            }
        }
    }
}
