import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../components"

/* 大盘页右侧详情抽屉（高低价带 + 成交量 + 买卖参考线走势 + 升级版挂单建议 + BOM 传导链）及整页放大视图。 */
Item {
    id: root

    property var pulse: null
    property var tokenColorFn: null
    property var chartSeriesFn: null
    property int pad: Theme.spacingSm
    property int fntBase: Math.round(12 * Theme.fontScale)
    property int fntSmall: Math.round(11 * Theme.fontScale)
    property int rowH: Math.max(22, Math.round(12 * Theme.fontScale) + 10)
    property int drawerW: Math.min(Math.max(280, root.width - 24), Math.round(560 * Theme.fontScale))
    property int indentW: Math.round(12 * Theme.fontScale)
    property bool itemChartExpanded: false

    readonly property int cW1: Math.round(64 * Theme.fontScale)
    readonly property int cW2: Math.round(64 * Theme.fontScale)
    readonly property int cW3: Math.round(58 * Theme.fontScale)
    readonly property int cW4: Math.round(58 * Theme.fontScale)
    readonly property int cW5: Math.round(58 * Theme.fontScale)
    readonly property int cW6: Math.round(62 * Theme.fontScale)
    readonly property int cFixed: cW1 + cW2 + cW3 + cW4 + cW5 + cW6

    readonly property var _effectiveRefLines: {
        if (root.pulse && root.pulse.detailRefLines && root.pulse.detailRefLines.length > 0)
            return root.pulse.detailRefLines
        if (root.pulse && root.pulse.itemRefLines)
            return root.pulse.itemRefLines
        return []
    }

    function _color(token) {
        return root.tokenColorFn ? root.tokenColorFn(token) : Theme.textSecondary
    }

    function _series(rows) {
        return root.chartSeriesFn ? root.chartSeriesFn(rows) : []
    }

    Rectangle {
        id: scrim
        anchors.fill: parent
        z: 4
        visible: root.pulse ? root.pulse.detailOpen : false
        color: Theme.bgDark
        opacity: 0.45

        MouseArea {
            anchors.fill: parent
            onClicked: if (root.pulse)
                root.pulse.closeDetail()
        }
    }

    Rectangle {
        id: drawer
        objectName: "detailDrawer"
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.right: parent.right
        z: 5
        width: (root.pulse && root.pulse.detailOpen) ? root.drawerW : 0
        visible: width > 0
        clip: true
        color: Theme.bgSurface
        border.width: 1
        border.color: Theme.border

        Behavior on width {
            NumberAnimation {
                duration: Theme.reducedMotion ? 0 : Theme.durationFast
                easing.type: Easing.OutCubic
            }
        }

        ColumnLayout {
            anchors.top: parent.top
            anchors.bottom: parent.bottom
            anchors.right: parent.right
            width: root.drawerW
            spacing: 0

            RowLayout {
                Layout.fillWidth: true
                Layout.margins: root.pad
                spacing: root.pad

                Text {
                    objectName: "detailTitle"
                    Layout.fillWidth: true
                    text: root.pulse ? root.pulse.detailTitle : ""
                    color: Theme.textBright
                    font.family: Theme.fontFamily
                    font.pixelSize: Math.round(14 * Theme.fontScale)
                    font.bold: true
                    elide: Text.ElideRight
                    verticalAlignment: Text.AlignVCenter
                }

                FButton {
                    objectName: "detailCopyMultibuyButton"
                    compact: true
                    text: qsTr("复制 Multibuy")
                    onClicked: {
                        const tid = (root.pulse && root.pulse.detailTypeId) ? Number(root.pulse.detailTypeId) : 0
                        if (root.pulse && tid > 0 && typeof root.pulse.copyMultibuyById === "function")
                            root.pulse.copyMultibuyById(tid, 1)
                    }
                }

                FButton {
                    compact: true
                    text: qsTr("问 AI")
                    onClicked: if (root.pulse)
                        root.pulse.askAiMover((root.pulse && root.pulse.detailTypeId) ? root.pulse.detailTypeId : 0, root.pulse.detailTitle)
                }

                FButton {
                    objectName: "detailCloseButton"
                    compact: true
                    text: qsTr("关闭")
                    onClicked: if (root.pulse)
                        root.pulse.closeDetail()
                }
            }

            Flickable {
                id: detailScroll
                objectName: "detailScroll"
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                contentWidth: width
                contentHeight: detailBody.implicitHeight
                boundsBehavior: Flickable.StopAtBounds

                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                ColumnLayout {
                    id: detailBody
                    width: detailScroll.width
                    spacing: root.pad

                    Text {
                        objectName: "detailStatus"
                        Layout.fillWidth: true
                        Layout.leftMargin: root.pad
                        Layout.rightMargin: root.pad
                        text: root.pulse ? root.pulse.detailStatus : ""
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: root.fntSmall
                        wrapMode: Text.WordWrap
                    }

                    FPanel {
                        objectName: "itemChartPanel"
                        Layout.fillWidth: true
                        Layout.leftMargin: root.pad
                        Layout.rightMargin: root.pad
                        implicitHeight: itemChartCol.implicitHeight + Math.round(38 * Theme.fontScale)
                        title: qsTr("价格走势（含高低带 / 成交量 / 买卖盘参考线）")

                        ColumnLayout {
                            id: itemChartCol
                            anchors.fill: parent
                            spacing: 4

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 2

                                Repeater {
                                    model: root.pulse ? root.pulse.itemHistoryRangeLabels : []

                                    Rectangle {
                                        required property var modelData
                                        required property int index
                                        readonly property bool active: root.pulse
                                                                     && root.pulse.itemHistoryRangeIndex === index

                                        Layout.preferredWidth: itemRangeLabel.implicitWidth
                                                               + 2 * Math.round(8 * Theme.fontScale)
                                        Layout.preferredHeight: Math.round(20 * Theme.fontScale)
                                        radius: Theme.radiusSmall
                                        color: active ? Theme.primary
                                                      : (itemRangeMouse.containsMouse ? Theme.bgHover : "transparent")
                                        border.width: active ? 0 : 1
                                        border.color: Theme.border

                                        Text {
                                            id: itemRangeLabel
                                            anchors.centerIn: parent
                                            text: modelData
                                            color: active ? Theme.textOnPrimary : Theme.textSecondary
                                            font.family: Theme.fontFamily
                                            font.pixelSize: root.fntSmall
                                        }

                                        MouseArea {
                                            id: itemRangeMouse
                                            anchors.fill: parent
                                            hoverEnabled: true
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: if (root.pulse)
                                                root.pulse.setItemHistoryRange(index)
                                        }
                                    }
                                }

                                Item { Layout.fillWidth: true }

                                FButton {
                                    objectName: "itemChartExpandButton"
                                    compact: true
                                    text: qsTr("放大")
                                    onClicked: root.itemChartExpanded = true
                                }
                            }

                            FLineChart {
                                objectName: "itemPriceChart"
                                Layout.fillWidth: true
                                Layout.preferredHeight: Math.round(190 * Theme.fontScale)
                                series: root._series(root.pulse ? root.pulse.itemHistory : [])
                                candles: (root.pulse && root.pulse.itemCandles) ? root.pulse.itemCandles : []
                                xLabels: root.pulse ? root.pulse.itemHistoryLabels : []
                                priceBand: root.pulse ? root.pulse.itemPriceBand : []
                                volumeBars: root.pulse ? root.pulse.itemVolumeBars : []
                                refLines: root._effectiveRefLines
                                baseNote: root.pulse ? root.pulse.itemHistoryNote : ""
                                emptyText: qsTr("本地没有成交历史（先在顶部「数据同步 ▾」）")
                            }

                            // 参考线图例胶囊（持仓均价 / BOM 造价 / 进料与止盈线）
                            Flow {
                                objectName: "detailRefLineLegend"
                                visible: root._effectiveRefLines.length > 0
                                Layout.fillWidth: true
                                spacing: Math.round(6 * Theme.fontScale)

                                Repeater {
                                    model: root._effectiveRefLines

                                    Rectangle {
                                        required property var modelData
                                        implicitWidth: dRefLegRow.implicitWidth + Math.round(10 * Theme.fontScale)
                                        implicitHeight: Math.round(18 * Theme.fontScale)
                                        radius: Math.round(9 * Theme.fontScale)
                                        color: Theme.bgSurfaceLight
                                        border.width: 1
                                        border.color: modelData.color || Theme.border

                                        Row {
                                            id: dRefLegRow
                                            anchors.centerIn: parent
                                            spacing: Math.round(4 * Theme.fontScale)

                                            Rectangle {
                                                anchors.verticalCenter: parent.verticalCenter
                                                width: Math.round(8 * Theme.fontScale)
                                                height: Math.round(2 * Theme.fontScale)
                                                color: modelData.color || Theme.accentCyan
                                            }

                                            Text {
                                                anchors.verticalCenter: parent.verticalCenter
                                                text: String(modelData.label || "")
                                                color: Theme.textPrimary
                                                font.family: Theme.fontFamily
                                                font.pixelSize: Math.max(9, root.fntSmall - 1)
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }

                    FPanel {
                        objectName: "advicePanel"
                        Layout.fillWidth: true
                        Layout.leftMargin: root.pad
                        Layout.rightMargin: root.pad
                        visible: root.pulse ? root.pulse.advice.verdict !== undefined
                                              && root.pulse.advice.verdict !== "" : false
                        implicitHeight: adviceCol.implicitHeight + 2 * root.pad

                        ColumnLayout {
                            id: adviceCol
                            anchors.fill: parent
                            spacing: 3

                            RowLayout {
                                Layout.fillWidth: true

                                Text {
                                    objectName: "adviceTitle"
                                    Layout.fillWidth: true
                                    text: root.pulse ? root.pulse.advice.title : ""
                                    color: root.pulse ? root._color(root.pulse.advice.token) : Theme.textPrimary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: root.fntBase
                                    font.bold: true
                                    elide: Text.ElideRight
                                }

                                Text {
                                    text: qsTr("1-Tick 挂单建议")
                                    color: Theme.textSecondary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: root.fntSmall
                                }
                            }

                            Repeater {
                                model: root.pulse ? root.pulse.advice.metrics : []

                                RowLayout {
                                    required property var modelData
                                    Layout.fillWidth: true
                                    spacing: root.pad

                                    Text {
                                        Layout.preferredWidth: Math.round(150 * Theme.fontScale)
                                        text: modelData.label
                                        color: Theme.textSecondary
                                        font.family: Theme.fontFamily
                                        font.pixelSize: root.fntSmall
                                        elide: Text.ElideRight
                                    }

                                    Text {
                                        Layout.fillWidth: true
                                        text: modelData.value
                                        color: Theme.textPrimary
                                        font.family: Theme.fontFamily
                                        font.pixelSize: root.fntSmall
                                        elide: Text.ElideRight
                                    }
                                }
                            }

                            Text {
                                objectName: "adviceBuy"
                                Layout.fillWidth: true
                                text: root.pulse ? root.pulse.advice.buyAdvice : ""
                                color: Theme.textPrimary
                                font.family: Theme.fontFamily
                                font.pixelSize: root.fntSmall
                                wrapMode: Text.WordWrap
                                lineHeight: 1.2
                            }

                            Text {
                                objectName: "adviceSell"
                                Layout.fillWidth: true
                                text: root.pulse ? root.pulse.advice.sellAdvice : ""
                                color: Theme.textPrimary
                                font.family: Theme.fontFamily
                                font.pixelSize: root.fntSmall
                                wrapMode: Text.WordWrap
                                lineHeight: 1.2
                            }

                            Repeater {
                                model: root.pulse ? root.pulse.advice.reasons : []

                                Text {
                                    required property var modelData
                                    Layout.fillWidth: true
                                    text: "· " + modelData
                                    color: Theme.textSecondary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: root.fntSmall
                                    wrapMode: Text.WordWrap
                                    lineHeight: 1.2
                                }
                            }

                            Text {
                                Layout.fillWidth: true
                                text: (root.pulse ? root.pulse.advice.caliber : "") + qsTr("　· 规则推导，不构成投资建议")
                                color: Theme.textSecondary
                                font.family: Theme.fontFamily
                                font.pixelSize: root.fntSmall
                                wrapMode: Text.WordWrap
                            }
                        }
                    }

                    // 传导链表（仅在有上游制造链时显示，避免空表占位）
                    Column {
                        id: chainTable
                        visible: !!(root.pulse && root.pulse.detailRows && root.pulse.detailRows.length > 0)
                        readonly property int nameW: Math.max(90, width - root.cFixed)
                        objectName: "chainTable"
                        Layout.fillWidth: true
                        Layout.leftMargin: root.pad
                        Layout.rightMargin: root.pad
                        spacing: 0

                        Row {
                            width: chainTable.width
                            height: root.rowH
                            Text { width: chainTable.nameW; height: parent.height; text: qsTr("传导层级（上游材料）"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight }
                            Text { width: root.cW1; height: parent.height; text: qsTr("用量"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                            Text { width: root.cW2; height: parent.height; text: qsTr("成本占比"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                            Text { width: root.cW3; height: parent.height; text: qsTr("30日"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                            Text { width: root.cW4; height: parent.height; text: qsTr("90日"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                            Text { width: root.cW5; height: parent.height; text: qsTr("180日"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                            Text { width: root.cW6; height: parent.height; text: qsTr("口径"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                        }

                        Repeater {
                            model: root.pulse ? root.pulse.detailRows : []

                            Rectangle {
                                id: chainRow
                                required property var modelData
                                required property int index
                                readonly property int indentPx: Math.max(0, modelData.level - 1) * root.indentW

                                width: chainTable.width
                                height: root.rowH
                                color: index % 2 === 1 ? Theme.bgDark : Theme.bgSurface

                                Rectangle {
                                    anchors.fill: parent
                                    visible: chainRow.modelData.notCaughtUp
                                    color: Theme.accentYellow
                                    opacity: 0.18
                                }

                                Row {
                                    anchors.fill: parent
                                    Text {
                                        width: chainTable.nameW
                                        height: parent.height
                                        leftPadding: chainRow.indentPx
                                        text: (chainRow.modelData.notCaughtUp ? "⚠ " : "")
                                              + (chainRow.modelData.level > 1 ? "└ " : "")
                                              + chainRow.modelData.name
                                        color: chainRow.modelData.notCaughtUp ? Theme.accentYellow : Theme.textPrimary
                                        font.family: Theme.fontFamily
                                        font.pixelSize: root.fntBase
                                        font.bold: chainRow.modelData.notCaughtUp
                                        verticalAlignment: Text.AlignVCenter
                                        elide: Text.ElideRight
                                    }
                                    Text { width: root.cW1; height: parent.height; text: chainRow.modelData.qtyText; color: Theme.textPrimary; font.family: Theme.fontFamily; font.pixelSize: root.fntBase; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                                    Text { width: root.cW2; height: parent.height; text: chainRow.modelData.costShareText; color: Theme.textPrimary; font.family: Theme.fontFamily; font.pixelSize: root.fntBase; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                                    Text { width: root.cW3; height: parent.height; text: chainRow.modelData.chg30Text; color: root._color(chainRow.modelData.chg30Token); font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                                    Text { width: root.cW4; height: parent.height; text: chainRow.modelData.chg90Text; color: root._color(chainRow.modelData.chg90Token); font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                                    Text { width: root.cW5; height: parent.height; text: chainRow.modelData.chg180Text; color: root._color(chainRow.modelData.chg180Token); font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                                    Text { width: root.cW6; height: parent.height; text: chainRow.modelData.sourceText; color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                                }
                            }
                        }
                    }

                    Text {
                        objectName: "chainEmpty"
                        Layout.fillWidth: true
                        Layout.margins: root.pad
                        visible: root.pulse ? root.pulse.detailRows.length === 0 : true
                        text: qsTr("（没有可展开的制造链）")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: root.fntSmall
                        wrapMode: Text.WordWrap
                    }

                    Item { Layout.fillHeight: true }
                }
            }
        }
    }

    // 物品走势放大覆盖视图
    Rectangle {
        id: itemChartOverlay
        objectName: "itemChartOverlay"
        anchors.fill: parent
        visible: root.itemChartExpanded
        z: 210
        color: Theme.bgDark

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: root.pad
            spacing: root.pad

            RowLayout {
                Layout.fillWidth: true
                spacing: root.pad

                Text {
                    Layout.fillWidth: true
                    text: root.pulse ? root.pulse.detailTitle : ""
                    color: Theme.textBright
                    font.family: Theme.fontFamily
                    font.pixelSize: Math.round(15 * Theme.fontScale)
                    font.bold: true
                    elide: Text.ElideRight
                }

                Text {
                    text: root.pulse ? root.pulse.itemHistoryNote : ""
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                }

                FButton {
                    objectName: "itemChartBackButton"
                    compact: true
                    text: qsTr("返回大盘")
                    onClicked: root.itemChartExpanded = false
                }
            }

            FLineChart {
                objectName: "itemPriceChartLarge"
                Layout.fillWidth: true
                Layout.fillHeight: true
                series: root._series(root.pulse ? root.pulse.itemHistory : [])
                                candles: (root.pulse && root.pulse.itemCandles) ? root.pulse.itemCandles : []
                xLabels: root.pulse ? root.pulse.itemHistoryLabels : []
                priceBand: root.pulse ? root.pulse.itemPriceBand : []
                volumeBars: root.pulse ? root.pulse.itemVolumeBars : []
                refLines: root._effectiveRefLines
                baseNote: root.pulse ? root.pulse.itemHistoryNote : ""
                emptyText: qsTr("本地没有成交历史（先在顶部「数据同步 ▾」）")
            }
        }
    }
}
