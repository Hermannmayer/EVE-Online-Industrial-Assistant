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

    property bool showMa5Overlay: true
    property bool showMa10Overlay: false
    property bool showMa20Overlay: true
    property bool showMa7Overlay: false
    property bool showMa30Overlay: false
    property string localChartMode: "daily_bars"
    property string roleFilter: "all"   // "all" | "product" | "material"

    readonly property string activeChartMode: {
        if (chartStage.pulse && chartStage.pulse.chartMode)
            return String(chartStage.pulse.chartMode)
        return chartStage.localChartMode
    }

    readonly property var _componentRows: {
        let base = []
        if (chartStage.pulse && chartStage.pulse.chainComponents && chartStage.pulse.chainComponents.length > 0)
            base = chartStage.pulse.chainComponents
        else if (chartStage.pulse && chartStage.pulse.chainTopMovers)
            base = chartStage.pulse.chainTopMovers
        if (chartStage.roleFilter === "all")
            return base
        const out = []
        for (let i = 0; i < base.length; ++i) {
            const r = String(base[i].role || "product")
            if (r === chartStage.roleFilter)
                out.push(base[i])
        }
        return out
    }

    readonly property var _effectiveSeries: {
        if (chartStage.mode !== "chains")
            return chartStage._series(chartStage.pulse ? chartStage.pulse.displaySeries : [])
        const p = chartStage.pulse
        if (!p) return []
        const m = chartStage.activeChartMode
        if (m === "kline") {
            const kd = p.klineData
            if (kd && kd.series && kd.series.length > 0)
                return kd.series
            return []
        }
        if (m === "daily_bars" && p.chainDailyBars && p.chainDailyBars.length > 0) {
            const pts = []
            for (let i = 0; i < p.chainDailyBars.length; ++i)
                pts.push({ x: i, y: Number(p.chainDailyBars[i] || 0) })
            return [{ label: qsTr("日涨跌%"), color: Theme.primary, points: pts }]
        }
        return p.chainChartSeries || []
    }

    readonly property var _effectiveXLabels: {
        if (chartStage.mode !== "chains")
            return chartStage.pulse ? chartStage.pulse.xLabels : []
        const p = chartStage.pulse
        if (!p) return []
        if (chartStage.activeChartMode === "kline" && p.klineData && p.klineData.dates)
            return p.klineData.dates
        return p.chainXLabels || []
    }

    readonly property var _effectiveVolumeBars: {
        if (chartStage.mode !== "chains") return []
        const p = chartStage.pulse
        if (!p) return []
        if (chartStage.activeChartMode === "kline" && p.klineData) {
            if (p.klineData.volumes && p.klineData.volumes.length > 0)
                return p.klineData.volumes
            const cs = p.klineData.candles || []
            if (cs.length > 0) {
                const vols = []
                for (let i = 0; i < cs.length; ++i)
                    vols.push(Number(cs[i].volume || 0))
                return vols
            }
            return []
        }
        return p.chainVolumeBars || []
    }

    readonly property var _effectiveRefLines: {
        if (chartStage.mode !== "chains") return []
        const p = chartStage.pulse
        if (p && chartStage.activeChartMode === "kline" && p.klineData && p.klineData.refLines)
            return p.klineData.refLines
        return []
    }

    function _setChartMode(m) {
        chartStage.localChartMode = m
        if (chartStage.pulse && typeof chartStage.pulse.setChartMode === "function")
            chartStage.pulse.setChartMode(m)
    }

    function _zoomBy(factor) {
        const total = pulseChart._pointCount
        if (total <= 1) return
        const curSpan = Math.max(7, pulseChart._to - pulseChart._from + 1)
        const nextSpan = Math.max(7, Math.min(total, Math.round(curSpan * factor)))
        const center = (pulseChart._from + pulseChart._to) / 2
        pulseChart.applyView(center - nextSpan / 2, nextSpan)
    }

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
          ? qsTr("0% 基准 = 视口起点 · Shift+拖拽框选可问 AI · Ctrl+滚轮缩放")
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

    // 顶部控制条（股票终端风格：模式切换 + 时间粒度 + MA 均线 + 缩放按钮）
    RowLayout {
        id: rangeBar
        objectName: "rangeBar"
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        height: Math.round(26 * Theme.fontScale)
        spacing: Math.round(4 * Theme.fontScale)

        // 图表模式分段按钮（chains 模式）
        Row {
            visible: chartStage.mode === "chains"
            spacing: Math.round(2 * Theme.fontScale)

            Repeater {
                model: [
                    { key: "kline", label: qsTr("单品K线") },
                    { key: "daily_bars", label: qsTr("日涨跌柱") },
                    { key: "spread", label: qsTr("剪刀差") }
                ]

                FButton {
                    required property var modelData
                    objectName: "chartMode_" + modelData.key
                    compact: true
                    primary: chartStage.activeChartMode === modelData.key
                    text: modelData.label
                    onClicked: chartStage._setChartMode(modelData.key)
                }
            }
        }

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
            visible: chartStage.mode === "chains" && chartStage.activeChartMode === "kline"
            text: qsTr("MA5")
            checked: chartStage.showMa5Overlay
            onToggled: chartStage.showMa5Overlay = checked
        }

        FCheckBox {
            visible: chartStage.mode === "chains" && chartStage.activeChartMode === "kline"
            text: qsTr("MA10")
            checked: chartStage.showMa10Overlay
            onToggled: chartStage.showMa10Overlay = checked
        }

        FCheckBox {
            visible: chartStage.mode === "chains" && chartStage.activeChartMode === "kline"
            text: qsTr("MA20")
            checked: chartStage.showMa20Overlay
            onToggled: chartStage.showMa20Overlay = checked
        }

        FCheckBox {
            visible: chartStage.mode === "chains" && chartStage.activeChartMode !== "kline"
            text: qsTr("MA7")
            checked: chartStage.showMa7Overlay
            onToggled: chartStage.showMa7Overlay = checked
        }

        FCheckBox {
            visible: chartStage.mode === "chains" && chartStage.activeChartMode !== "kline"
            text: qsTr("MA30")
            checked: chartStage.showMa30Overlay
            onToggled: chartStage.showMa30Overlay = checked
        }

        Item { Layout.fillWidth: true }

        Text {
            visible: chartStage.mode === "chains"
            text: qsTr("Ctrl+滚轮缩放")
            color: Theme.textSecondary
            font.family: Theme.fontFamily
            font.pixelSize: Math.max(9, chartStage.fntSmall - 1)
        }

        FButton {
            objectName: "chartZoomInButton"
            compact: true
            text: "+"
            onClicked: {
                if (typeof pulseChart.zoomIn === "function")
                    pulseChart.zoomIn()
                else
                    chartStage._zoomBy(0.7)
            }
        }

        FButton {
            objectName: "chartZoomOutButton"
            compact: true
            text: "-"
            onClicked: {
                if (typeof pulseChart.zoomOut === "function")
                    pulseChart.zoomOut()
                else
                    chartStage._zoomBy(1.4)
            }
        }

        FButton {
            objectName: "chartResetViewButton"
            compact: true
            text: qsTr("复位")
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

    // 主体：左图 + 右侧「成分股行情表」（chains 模式）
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
            series: chartStage._effectiveSeries
            candles: (chartStage.mode === "chains" && chartStage.activeChartMode === "kline" && chartStage.pulse && chartStage.pulse.klineData)
                     ? (chartStage.pulse.klineData.candles || []) : []
            dailyBars: (chartStage.mode === "chains" && chartStage.activeChartMode === "daily_bars" && chartStage.pulse)
                       ? (chartStage.pulse.chainDailyBars || []) : []
            showMa5: chartStage.showMa5Overlay
            showMa10: chartStage.showMa10Overlay
            showMa20: chartStage.showMa20Overlay
            xLabels: chartStage._effectiveXLabels
            normalize: chartStage.mode === "mer"
            relativePct: chartStage.mode === "chains" && chartStage.activeChartMode === "spread"
            rebaseToViewport: true
            spreadPair: (chartStage.mode === "chains" && chartStage.activeChartMode === "spread") ? [0, 1] : []
            spreadPosColor: (chartStage._activeChainCard() && chartStage._activeChainCard().spreadPosColor)
                            ? chartStage._activeChainCard().spreadPosColor : "#3322c55e"
            spreadNegColor: (chartStage._activeChainCard() && chartStage._activeChainCard().spreadNegColor)
                            ? chartStage._activeChainCard().spreadNegColor : "#33ef4444"
            volumeBars: chartStage._effectiveVolumeBars
            refLines: chartStage._effectiveRefLines
            showMa7Overlay: chartStage.mode === "chains" && chartStage.showMa7Overlay
            showMa30Overlay: chartStage.mode === "chains" && chartStage.showMa30Overlay
            baseNote: chartStage.mode === "chains" ? "" : (chartStage.pulse ? chartStage.pulse.baseNote : "")
            emptyText: chartStage.mode === "chains"
                       ? (chartStage.activeChartMode === "kline"
                          ? qsTr("请点击右侧成分股查看单品日K线（或等待后端返回历史数据）")
                          : qsTr("暂无该产业链日线 —— 请先点「刷新产业链」"))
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

        // 右侧「成分股行情表」（优先 pulse.chainComponents，回退 pulse.chainTopMovers）
        FPanel {
            objectName: "chainTopMoversPanel"
            visible: chartStage.mode === "chains"
            Layout.preferredWidth: Math.round(370 * Theme.fontScale)
            Layout.fillHeight: true
            title: qsTr("成分股行情表")

            ColumnLayout {
                anchors.fill: parent
                spacing: 2

                Row {
                    Layout.fillWidth: true
                    spacing: Math.round(4 * Theme.fontScale)

                    Repeater {
                        model: [
                            { key: "all", label: qsTr("全部") },
                            { key: "product", label: qsTr("成品") },
                            { key: "material", label: qsTr("原料") }
                        ]

                        FButton {
                            required property var modelData
                            compact: true
                            primary: chartStage.roleFilter === modelData.key
                            text: modelData.label
                            onClicked: chartStage.roleFilter = modelData.key
                        }
                    }
                }

                Row {
                    Layout.fillWidth: true
                    height: Math.round(24 * Theme.fontScale)
                    spacing: 2

                    Text { width: Math.max(80, parent.width - Math.round(268 * Theme.fontScale)); height: parent.height; text: qsTr("名称"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: chartStage.fntSmall; verticalAlignment: Text.AlignVCenter }
                    Text { width: Math.round(58 * Theme.fontScale); height: parent.height; text: qsTr("现价"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: chartStage.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                    Text { width: Math.round(46 * Theme.fontScale); height: parent.height; text: qsTr("日%"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: chartStage.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                    Text { width: Math.round(46 * Theme.fontScale); height: parent.height; text: qsTr("7日%"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: chartStage.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                    Text { width: Math.round(50 * Theme.fontScale); height: parent.height; text: qsTr("成交额"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: chartStage.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                    Text { width: Math.round(58 * Theme.fontScale); height: parent.height; text: qsTr("操作"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: chartStage.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                }

                Item {
                    Layout.fillWidth: true
                    Layout.fillHeight: true

                    ListView {
                        id: topMoversList
                        anchors.fill: parent
                        clip: true
                        boundsBehavior: Flickable.StopAtBounds
                        model: chartStage._componentRows

                        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                        delegate: Rectangle {
                            required property var modelData
                            required property int index
                            readonly property int itemTid: Number(modelData.type_id !== undefined ? modelData.type_id : (modelData.typeId || 0))
                            readonly property string itemName: String(modelData.name || itemTid)
                            width: topMoversList.width
                            height: Math.round(30 * Theme.fontScale)
                            color: index % 2 === 1 ? Theme.bgDark : "transparent"

                            Row {
                                anchors.fill: parent
                                spacing: 2

                                Row {
                                    width: Math.max(80, parent.width - Math.round(268 * Theme.fontScale))
                                    height: parent.height
                                    spacing: 3

                                    Rectangle {
                                        readonly property bool isMat: String(modelData.role || "") === "material"
                                        anchors.verticalCenter: parent.verticalCenter
                                        width: roleBadgeText.implicitWidth + Math.round(8 * Theme.fontScale)
                                        height: Math.round(16 * Theme.fontScale)
                                        radius: 3
                                        color: isMat ? Theme.bgSurfaceLight : Theme.bgHover
                                        border.width: 1
                                        border.color: isMat ? Theme.accentYellow : Theme.accentCyan

                                        Text {
                                            id: roleBadgeText
                                            anchors.centerIn: parent
                                            text: modelData.roleLabel || (parent.isMat ? qsTr("原料") : qsTr("成品"))
                                            color: parent.isMat ? Theme.accentYellow : Theme.accentCyan
                                            font.family: Theme.fontFamily
                                            font.pixelSize: Math.max(9, chartStage.fntSmall - 2)
                                        }
                                    }

                                    Text {
                                        width: Math.max(24, parent.width - Math.round(36 * Theme.fontScale))
                                        height: parent.height
                                        text: itemName
                                        color: Theme.textPrimary
                                        font.family: Theme.fontFamily
                                        font.pixelSize: chartStage.fntSmall
                                        verticalAlignment: Text.AlignVCenter
                                        elide: Text.ElideRight
                                    }
                                }
                                Text {
                                    width: Math.round(58 * Theme.fontScale)
                                    height: parent.height
                                    text: modelData.priceText || "—"
                                    color: Theme.textPrimary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: chartStage.fntSmall
                                    horizontalAlignment: Text.AlignRight
                                    verticalAlignment: Text.AlignVCenter
                                    elide: Text.ElideRight
                                }
                                Text {
                                    width: Math.round(46 * Theme.fontScale)
                                    height: parent.height
                                    text: modelData.chg1dText || modelData.chg1Text || modelData.todayChgText || "—"
                                    color: chartStage._color(modelData.chg1dToken || modelData.chg1Token || modelData.todayChgToken || "")
                                    font.family: Theme.fontFamily
                                    font.pixelSize: chartStage.fntSmall
                                    horizontalAlignment: Text.AlignRight
                                    verticalAlignment: Text.AlignVCenter
                                }
                                Text {
                                    width: Math.round(46 * Theme.fontScale)
                                    height: parent.height
                                    text: modelData.chg7dText || modelData.chg7Text || modelData.contribText || "—"
                                    color: chartStage._color(modelData.chg7dToken || modelData.chg7Token || modelData.contribToken || "")
                                    font.family: Theme.fontFamily
                                    font.pixelSize: chartStage.fntSmall
                                    font.bold: true
                                    horizontalAlignment: Text.AlignRight
                                    verticalAlignment: Text.AlignVCenter
                                }
                                Text {
                                    width: Math.round(50 * Theme.fontScale)
                                    height: parent.height
                                    text: modelData.turnoverText || modelData.dailyIskText || "—"
                                    color: Theme.textSecondary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: chartStage.fntSmall
                                    horizontalAlignment: Text.AlignRight
                                    verticalAlignment: Text.AlignVCenter
                                    elide: Text.ElideRight
                                }

                                Row {
                                    width: Math.round(58 * Theme.fontScale)
                                    height: parent.height
                                    spacing: 2

                                    FButton {
                                        anchors.verticalCenter: parent.verticalCenter
                                        compact: true
                                        text: qsTr("+")
                                        ToolTip.visible: hovered
                                        ToolTip.text: qsTr("加入关注")
                                        onClicked: {
                                            if (chartStage.pulse && itemTid > 0) {
                                                if (typeof chartStage.pulse.addToWatchlist === "function")
                                                    chartStage.pulse.addToWatchlist(itemTid)
                                                else
                                                    chartStage.pulse.openItemById(itemTid, itemName)
                                            }
                                        }
                                    }

                                    FButton {
                                        anchors.verticalCenter: parent.verticalCenter
                                        compact: true
                                        text: qsTr("AI")
                                        ToolTip.visible: hovered
                                        ToolTip.text: qsTr("问AI")
                                        onClicked: {
                                            if (chartStage.pulse && itemTid > 0)
                                                chartStage.pulse.askAiMover(itemTid, itemName)
                                        }
                                    }
                                }
                            }
                        }
                    }

                    FTableClickArea {
                        anchors.left: parent.left
                        anchors.top: parent.top
                        anchors.bottom: parent.bottom
                        anchors.right: parent.right
                        anchors.rightMargin: Math.round(62 * Theme.fontScale)
                        owner: topMoversList
                        rowHeight: Math.round(30 * Theme.fontScale)
                        cursorShape: Qt.PointingHandCursor
                        onRowClicked: (row) => {
                            const list = chartStage._componentRows
                            if (row >= 0 && row < list.length && chartStage.pulse) {
                                const item = list[row]
                                const tid = Number(item.type_id !== undefined ? item.type_id : (item.typeId || 0))
                                const name = String(item.name || tid)
                                if (typeof chartStage.pulse.selectKlineItem === "function")
                                    chartStage.pulse.selectKlineItem(tid)
                                else
                                    chartStage.pulse.openItemById(tid, name)
                            }
                        }
                    }

                    Text {
                        anchors.centerIn: parent
                        visible: topMoversList.count === 0
                        text: qsTr("暂无成分股数据")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: chartStage.fntSmall
                    }
                }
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
