import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../components"

/* 大盘页主图舞台：
 * - mode === "chains":
 *     左图合并为 2 个清晰模式：「板块走势（利润趋势）」与「单品 K 线」；
 *     单品 K 线顶部显示显眼标的条（名称/现价/日涨跌/7日涨跌/成交额 + 返回板块走势）。
 *     右侧为「板块全量行情表」：默认「成品」，次页「上游原料」，带实时搜索框与关注勾选态。
 * - mode === "mer": 保留原五指数归一化折线、时间粒度切换、钉住某日明细与区间统计。
 * ⚠️ 禁用 Canvas、Theme.fs()、FSection、delegate 内 TapHandler。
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
    property bool localShowScissorsOverlay: false
    property string localChartMode: "overview"   // "overview" | "kline"
    property string roleFilter: "product"        // 默认「成品」，可选 "material"
    property string catalogSortKey: "dailyIsk"
    property bool catalogSortDesc: true

    readonly property int colPriceW: Math.round(66 * Theme.fontScale)
    readonly property int colChg1W: Math.round(58 * Theme.fontScale)
    readonly property int colChg7W: Math.round(58 * Theme.fontScale)
    readonly property int colMarginW: Math.round(64 * Theme.fontScale)
    readonly property int colVolW: Math.round(62 * Theme.fontScale)
    readonly property int colActW: Math.round(138 * Theme.fontScale)
    readonly property int colGap: Math.round(6 * Theme.fontScale)

    function catalogFixedColsW(showMargin) {
        const gaps = showMargin ? 6 : 5
        return chartStage.colPriceW
             + chartStage.colChg1W
             + chartStage.colChg7W
             + (showMargin ? chartStage.colMarginW : 0)
             + chartStage.colVolW
             + chartStage.colActW
             + gaps * chartStage.colGap
    }

    function toggleCatalogSort(key) {
        if (chartStage.catalogSortKey === key)
            chartStage.catalogSortDesc = !chartStage.catalogSortDesc
        else {
            chartStage.catalogSortKey = key
            chartStage.catalogSortDesc = (key !== "name")
        }
    }

    function catalogSortArrow(key) {
        return chartStage.catalogSortKey === key ? (chartStage.catalogSortDesc ? " ▼" : " ▲") : ""
    }

    function _parseScaledNum(raw) {
        if (raw === null || raw === undefined)
            return NaN
        if (typeof raw === "number")
            return isNaN(raw) ? NaN : raw
        const s = String(raw || "").trim().replace(/,/g, "")
        if (!s || s === "—")
            return NaN
        const m = s.match(/(-?\d+(?:\.\d+)?)\s*([kKmMbBtT])?/)
        if (!m)
            return NaN
        let v = Number(m[1])
        if (isNaN(v))
            return NaN
        const suf = (m[2] || "").toUpperCase()
        if (suf === "T") v *= 1e12
        else if (suf === "B") v *= 1e9
        else if (suf === "M") v *= 1e6
        else if (suf === "K") v *= 1e3
        return v
    }

    readonly property string activeChartMode: {
        if (chartStage.pulse && chartStage.pulse.chartMode)
            return String(chartStage.pulse.chartMode)
        return chartStage.localChartMode
    }

    readonly property bool isKlineMode: chartStage.activeChartMode === "kline"

    readonly property bool scissorsOverlayOn: {
        if (chartStage.pulse && chartStage.pulse.showScissorsOverlay !== undefined)
            return Boolean(chartStage.pulse.showScissorsOverlay)
        return chartStage.localShowScissorsOverlay
    }

    readonly property var _focusHeader: {
        const p = chartStage.pulse
        if (!p) return null
        if (p.focusItemHeader && p.focusItemHeader.name)
            return p.focusItemHeader
        if (p.klineData && p.klineData.header)
            return p.klineData.header
        if (p.klineData && p.klineData.name) {
            return {
                "name": p.klineData.name,
                "priceText": p.klineData.priceText || "—",
                "chg1dText": p.klineData.chg1dText || "—",
                "chg1dToken": p.klineData.chg1dToken || "",
                "chg7dText": p.klineData.chg7dText || "—",
                "chg7dToken": p.klineData.chg7dToken || "",
                "turnoverText": p.klineData.turnoverText || "—"
            }
        }
        return null
    }

    readonly property var _watchedMap: {
        const m = ({})
        const ids = (chartStage.pulse && chartStage.pulse.watchedIds) ? chartStage.pulse.watchedIds : []
        for (let i = 0; i < ids.length; ++i)
            m[Number(ids[i])] = true
        return m
    }

    readonly property bool _useNativeCatalogModel: {
        const p = chartStage.pulse
        if (!p || !p.chainCatalogModel)
            return false
        const sk = chartStage.catalogSortKey
        return p.chainCatalogModel.count > 0
            && (sk === "dailyIsk" || sk === "turnover" || !sk)
            && chartStage.catalogSortDesc
    }

    function _catalogRowAt(row) {
        if (row < 0)
            return null
        if (chartStage._useNativeCatalogModel && chartStage.pulse && chartStage.pulse.chainCatalogModel)
            return chartStage.pulse.chainCatalogModel.get(row)
        const list = chartStage._componentRows
        return (list && row < list.length) ? list[row] : null
    }

    readonly property var _componentRows: {
        const p = chartStage.pulse
        if (!p) return []
        const q = catalogSearchInput.text.trim().toLowerCase()
        const sk = chartStage.catalogSortKey
        const desc = chartStage.catalogSortDesc
        let out = []
        // 优先使用 Track B 的服务端搜索结果 chainCatalogRows（后端已按 dailyIsk 降序排好，默认排序零拷贝直通）
        if (p.chainCatalogRows && p.chainCatalogRows.length > 0) {
            if ((sk === "dailyIsk" || sk === "turnover" || !sk) && desc)
                return p.chainCatalogRows
            out = p.chainCatalogRows.slice()
        } else if (p.chainCatalogRows && q !== "" && typeof p.searchChainCatalog === "function") {
            out = []
        } else {
            let base = []
            if (p.activeChainComponents && p.activeChainComponents.length > 0)
                base = p.activeChainComponents
            else if (p.chainComponents && p.chainComponents.length > 0)
                base = p.chainComponents
            else if (p.chainTopMovers)
                base = p.chainTopMovers

            for (let i = 0; i < base.length; ++i) {
                const row = base[i]
                const r = String(row.role || "product")
                if (r !== chartStage.roleFilter)
                    continue
                if (q !== "") {
                    const name = String(row.name || "").toLowerCase()
                    if (name.indexOf(q) < 0)
                        continue
                }
                out.push(row)
            }
        }

        if (sk && out.length > 1) {
            const desc = chartStage.catalogSortDesc
            out.sort(function(a, b) {
                if (sk === "name") {
                    const sa = String(a.name || "")
                    const sb = String(b.name || "")
                    return desc ? sb.localeCompare(sa) : sa.localeCompare(sb)
                }
                const getVal = function(row, k) {
                    if (k === "price")
                        return chartStage._parseScaledNum(row.priceVal !== undefined && row.priceVal !== null ? row.priceVal : (row.price !== undefined ? row.price : row.priceText))
                    if (k === "chg1d")
                        return chartStage._parseScaledNum(row.chg1dVal !== undefined && row.chg1dVal !== null ? row.chg1dVal : (row.chg1d !== undefined ? row.chg1d : (row.chg1dText || row.chg1Text || row.todayChgText)))
                    if (k === "chg7d")
                        return chartStage._parseScaledNum(row.chg7dVal !== undefined && row.chg7dVal !== null ? row.chg7dVal : (row.chg7d !== undefined ? row.chg7d : (row.chg7 !== undefined ? row.chg7 : (row.chg7dText || row.chg7Text || row.contribText))))
                    if (k === "marginPct")
                        return chartStage._parseScaledNum(row.marginPctVal !== undefined && row.marginPctVal !== null ? row.marginPctVal : (row.marginPct !== undefined ? row.marginPct : row.marginPctText))
                    if (k === "dailyIsk" || k === "turnover")
                        return chartStage._parseScaledNum(row.dailyIskVal !== undefined && row.dailyIskVal !== null ? row.dailyIskVal : (row.dailyIsk !== undefined ? row.dailyIsk : (row.turnover !== undefined ? row.turnover : (row.dailyIskText || row.turnoverText))))
                    return chartStage._parseScaledNum(row[k])
                }
                const va = getVal(a, sk)
                const vb = getVal(b, sk)
                const aBad = (va === null || va === undefined || isNaN(va))
                const bBad = (vb === null || vb === undefined || isNaN(vb))
                if (aBad && bBad) return 0
                if (aBad) return 1
                if (bBad) return -1
                return desc ? (vb - va) : (va - vb)
            })
        }
        return out
    }

    readonly property var _effectiveSeries: {
        if (chartStage.mode !== "chains")
            return chartStage._series(chartStage.pulse ? chartStage.pulse.displaySeries : [])
        const p = chartStage.pulse
        if (!p) return []
        if (chartStage.isKlineMode) {
            const kd = p.klineData
            if (kd && kd.series && kd.series.length > 0)
                return kd.series
            return []
        }
        if (chartStage.scissorsOverlayOn && p.chainChartSeries && p.chainChartSeries.length > 0)
            return p.chainChartSeries
        if (chartStage.activeChartMode === "spread" && p.chainChartSeries && p.chainChartSeries.length > 0)
            return p.chainChartSeries
        if (p.chainDailyBars && p.chainDailyBars.length > 0) {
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
        if (chartStage.isKlineMode && p.klineData && p.klineData.dates)
            return p.klineData.dates
        return p.chainXLabels || []
    }

    readonly property var _effectiveVolumeBars: {
        if (chartStage.mode !== "chains") return []
        const p = chartStage.pulse
        if (!p) return []
        if (chartStage.isKlineMode && p.klineData) {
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
        if (!p || !chartStage.isKlineMode) return []
        if (p.klineRefLines && p.klineRefLines.length > 0)
            return p.klineRefLines
        if (p.klineData && p.klineData.refLines)
            return p.klineData.refLines
        return []
    }

    function _isWatched(tid) {
        if (tid <= 0)
            return false
        return chartStage._watchedMap[Number(tid)] === true
    }

    function _setChartMode(m) {
        chartStage.localChartMode = m
        if (chartStage.pulse && typeof chartStage.pulse.setChartMode === "function")
            chartStage.pulse.setChartMode(m)
    }

    function _toggleScissorsOverlay() {
        const nextVal = !chartStage.scissorsOverlayOn
        chartStage.localShowScissorsOverlay = nextVal
        if (chartStage.pulse && typeof chartStage.pulse.setShowScissorsOverlay === "function")
            chartStage.pulse.setShowScissorsOverlay(nextVal)
    }

    function _triggerCatalogSearch() {
        if (chartStage.pulse && typeof chartStage.pulse.searchChainCatalog === "function")
            chartStage.pulse.searchChainCatalog(catalogSearchInput.text, chartStage.roleFilter)
    }

    function _spreadSummaryBannerText() {
        const card = chartStage._activeChainCard()
        if (!card)
            return qsTr("选择上方产业链卡片，查看成品价格与上游原料价格的剪刀差变化。")
        if (card.profitSummary && String(card.profitSummary).trim() !== "")
            return qsTr("成品 %1 vs 原料 %2 → %3")
                .arg(card.outputChg7Text || "—")
                .arg(card.inputChg7Text || "—")
                .arg(card.profitSummary)
        const s = String(card.spread7dText || "")
        const trend = s.indexOf("+") === 0 ? qsTr("制造毛利扩张")
                    : (s.indexOf("-") === 0 ? qsTr("制造毛利收窄") : qsTr("制造毛利基本持平"))
        return qsTr("近7日：成品 %1 vs 原料 %2（差值 %3）→ %4")
            .arg(card.outputChg7Text || "—")
            .arg(card.inputChg7Text || "—")
            .arg(s || "—")
            .arg(trend)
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
    minHeight: Math.round(296 * Theme.fontScale)
    maxHeight: Math.max(chartStage.chartPanelHeight, Math.round(chartStage.viewportHeight * 0.92))
    title: chartStage.mode === "chains"
           ? (chartStage.isKlineMode
              ? qsTr("单品 K 线 · %1").arg(chartStage._focusHeader ? chartStage._focusHeader.name : qsTr("未选择"))
              : qsTr("板块走势（利润趋势）· %1").arg(chartStage._activeChainCard() ? chartStage._activeChainCard().label : qsTr("未选择")))
           : (chartStage.pulse && chartStage.pulse.showMa7
              ? qsTr("五大指数 · 7 日均线（基期=100）")
              : qsTr("五大指数（基期=100）"))
    note: chartStage.mode === "chains"
          ? qsTr("Shift+拖拽框选可问 AI · Ctrl+滚轮缩放")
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

    // 顶部控制条（2 种清晰模式 + 时间粒度 + 叠加/均线开关 + 缩放）
    RowLayout {
        id: rangeBar
        objectName: "rangeBar"
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        height: Math.round(28 * Theme.fontScale)
        spacing: Math.round(4 * Theme.fontScale)

        Row {
            visible: chartStage.mode === "chains"
            spacing: Math.round(3 * Theme.fontScale)

            FButton {
                objectName: "chartMode_overview"
                compact: true
                primary: !chartStage.isKlineMode
                text: qsTr("板块走势（利润趋势）")
                onClicked: chartStage._setChartMode("daily_bars")
            }

            FButton {
                objectName: "chartMode_kline"
                compact: true
                primary: chartStage.isKlineMode
                text: qsTr("单品 K 线")
                onClicked: chartStage._setChartMode("kline")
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
                    onClicked: if (chartStage.pulse && typeof chartStage.pulse.setRangeIndex === "function")
                        chartStage.pulse.setRangeIndex(index)
                }
            }
        }

        FButton {
            objectName: "toggleScissorsOverlayButton"
            visible: chartStage.mode === "chains" && !chartStage.isKlineMode
            compact: true
            primary: chartStage.scissorsOverlayOn
            text: qsTr("叠加成品/原料对比线")
            onClicked: chartStage._toggleScissorsOverlay()
        }

        FCheckBox {
            visible: chartStage.mode === "chains" && chartStage.isKlineMode
            text: qsTr("均线5")
            checked: chartStage.showMa5Overlay
            onToggled: chartStage.showMa5Overlay = checked
        }

        FCheckBox {
            visible: chartStage.mode === "chains" && chartStage.isKlineMode
            text: qsTr("均线10")
            checked: chartStage.showMa10Overlay
            onToggled: chartStage.showMa10Overlay = checked
        }

        FCheckBox {
            visible: chartStage.mode === "chains" && chartStage.isKlineMode
            text: qsTr("均线20")
            checked: chartStage.showMa20Overlay
            onToggled: chartStage.showMa20Overlay = checked
        }

        FCheckBox {
            visible: chartStage.mode === "chains" && !chartStage.isKlineMode
            text: qsTr("7日均线")
            checked: chartStage.showMa7Overlay
            onToggled: chartStage.showMa7Overlay = checked
        }

        FCheckBox {
            visible: chartStage.mode === "chains" && !chartStage.isKlineMode
            text: qsTr("30日均线")
            checked: chartStage.showMa30Overlay
            onToggled: chartStage.showMa30Overlay = checked
        }

        Item { Layout.fillWidth: true }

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

    // 主体：左图（含顶部摘要条/K线标的头） + 右侧「板块全量行情表」
    RowLayout {
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: rangeBar.bottom
        anchors.topMargin: Math.round(4 * Theme.fontScale)
        anchors.bottom: pinStrip.visible ? pinStrip.top : parent.bottom
        spacing: chartStage.pad

        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: Math.round(4 * Theme.fontScale)

            // 板块走势 1 行大白话利润摘要条
            Rectangle {
                objectName: "spreadSummaryBanner"
                visible: chartStage.mode === "chains" && !chartStage.isKlineMode
                Layout.fillWidth: true
                implicitHeight: Math.round(28 * Theme.fontScale)
                radius: Theme.radiusSmall
                color: Theme.bgSurfaceLight
                border.width: 1
                border.color: Theme.border

                Text {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    anchors.leftMargin: chartStage.pad
                    anchors.rightMargin: chartStage.pad
                    text: chartStage._spreadSummaryBannerText()
                    color: Theme.textPrimary
                    font.family: Theme.fontFamily
                    font.pixelSize: chartStage.fntSmall
                    elide: Text.ElideRight
                }
            }

            // 单品 K 线显眼标的头（名称 / 现价 / 日涨跌 / 7日涨跌 / 成交额 + 一键返回板块走势）
            Rectangle {
                objectName: "focusItemHeaderStrip"
                visible: chartStage.mode === "chains" && chartStage.isKlineMode
                Layout.fillWidth: true
                implicitHeight: Math.round(32 * Theme.fontScale)
                radius: Theme.radiusSmall
                color: Theme.bgSurfaceLight
                border.width: 1
                border.color: Theme.primary

                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: chartStage.pad
                    anchors.rightMargin: chartStage.pad
                    spacing: Math.round(10 * Theme.fontScale)

                    Text {
                        text: chartStage._focusHeader ? (chartStage._focusHeader.name || qsTr("未选择物品")) : qsTr("请点击右侧列表选择物品")
                        color: Theme.textBright
                        font.family: Theme.fontFamily
                        font.pixelSize: Math.round(13 * Theme.fontScale)
                        font.bold: true
                        elide: Text.ElideRight
                        Layout.maximumWidth: Math.round(220 * Theme.fontScale)
                    }

                    Text {
                        visible: !!chartStage._focusHeader
                        text: qsTr("现价 %1").arg(chartStage._focusHeader ? (chartStage._focusHeader.priceText || "—") : "—")
                        color: Theme.textPrimary
                        font.family: Theme.fontFamily
                        font.pixelSize: chartStage.fntSmall
                    }

                    Text {
                        visible: !!chartStage._focusHeader
                        text: qsTr("日 %1").arg(chartStage._focusHeader ? (chartStage._focusHeader.chg1dText || "—") : "—")
                        color: chartStage._color(chartStage._focusHeader ? (chartStage._focusHeader.chg1dToken || "") : "")
                        font.family: Theme.fontFamily
                        font.pixelSize: chartStage.fntSmall
                        font.bold: true
                    }

                    Text {
                        visible: !!chartStage._focusHeader
                        text: qsTr("7日 %1").arg(chartStage._focusHeader ? (chartStage._focusHeader.chg7dText || "—") : "—")
                        color: chartStage._color(chartStage._focusHeader ? (chartStage._focusHeader.chg7dToken || "") : "")
                        font.family: Theme.fontFamily
                        font.pixelSize: chartStage.fntSmall
                        font.bold: true
                    }

                    Text {
                        visible: !!chartStage._focusHeader
                        text: qsTr("日均额 %1").arg(chartStage._focusHeader ? (chartStage._focusHeader.turnoverText || "—") : "—")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: chartStage.fntSmall
                    }

                    Item { Layout.fillWidth: true }

                    FButton {
                        objectName: "backToOverviewButton"
                        compact: true
                        text: qsTr("返回板块走势")
                        onClicked: chartStage._setChartMode("daily_bars")
                    }
                }
            }

            // 参考线图例胶囊（持仓均价 / BOM 造价 / 进料与止盈线）
            Flow {
                objectName: "klineRefLineLegend"
                visible: chartStage._effectiveRefLines.length > 0
                Layout.fillWidth: true
                spacing: Math.round(6 * Theme.fontScale)

                Repeater {
                    model: chartStage._effectiveRefLines

                    Rectangle {
                        required property var modelData
                        implicitWidth: refLegRow.implicitWidth + Math.round(12 * Theme.fontScale)
                        implicitHeight: Math.round(20 * Theme.fontScale)
                        radius: Math.round(10 * Theme.fontScale)
                        color: Theme.bgSurfaceLight
                        border.width: 1
                        border.color: modelData.color || Theme.border

                        Row {
                            id: refLegRow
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
                                font.pixelSize: Math.max(9, chartStage.fntSmall - 1)
                            }
                        }
                    }
                }
            }

            FLineChart {
                id: pulseChart
                objectName: "pulseChart"
                Layout.fillWidth: true
                Layout.fillHeight: true
                series: chartStage._effectiveSeries
                candles: (chartStage.mode === "chains" && chartStage.isKlineMode && chartStage.pulse && chartStage.pulse.klineData)
                         ? (chartStage.pulse.klineData.candles || []) : []
                dailyBars: (chartStage.mode === "chains" && !chartStage.isKlineMode && !chartStage.scissorsOverlayOn && chartStage.activeChartMode !== "spread" && chartStage.pulse)
                           ? (chartStage.pulse.chainDailyBars || []) : []
                showMa5: chartStage.showMa5Overlay
                showMa10: chartStage.showMa10Overlay
                showMa20: chartStage.showMa20Overlay
                xLabels: chartStage._effectiveXLabels
                normalize: chartStage.mode === "mer"
                relativePct: chartStage.mode === "chains" && !chartStage.isKlineMode && (chartStage.scissorsOverlayOn || chartStage.activeChartMode === "spread")
                rebaseToViewport: true
                spreadPair: (chartStage.mode === "chains" && !chartStage.isKlineMode && (chartStage.scissorsOverlayOn || chartStage.activeChartMode === "spread")) ? [0, 1] : []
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
                           ? (chartStage.isKlineMode
                              ? qsTr("点击右侧列表查看日K线")
                              : qsTr("暂无产业链日线，请先通过「数据同步」更新"))
                           : qsTr("暂无指数序列，请先通过「数据同步」更新")
                interactive: true
                pinnedIndex: chartStage.mode === "mer" ? chartStage.pinnedIndex : -1
                zoomable: true
                onPointClicked: (index) => {
                    if (chartStage.mode === "mer")
                        chartStage.pointClicked(index)
                }
                onRangeSelected: (from, to) => chartStage.rangeSelected(from, to)
                onAskAiForRange: (from, to, summary) => {
                    if (chartStage.pulse && typeof chartStage.pulse.askAiRange === "function")
                        chartStage.pulse.askAiRange(from, to, JSON.stringify(summary || {}))
                }
            }
        }

        // 右侧「板块全量行情表」（默认「成品」，次页「上游原料」，含实时搜索与关注状态）
        FPanel {
            objectName: "chainTopMoversPanel"
            visible: chartStage.mode === "chains"
            Layout.preferredWidth: Math.round((chartStage.roleFilter === "product" ? 596 : 526) * Theme.fontScale)
            Layout.fillHeight: true
            title: qsTr("板块全量行情表")

            ColumnLayout {
                anchors.fill: parent
                spacing: Math.round(4 * Theme.fontScale)

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Math.round(4 * Theme.fontScale)

                    FButton {
                        objectName: "roleTab_product"
                        compact: true
                        primary: chartStage.roleFilter === "product"
                        text: qsTr("成品")
                        onClicked: {
                            chartStage.roleFilter = "product"
                            chartStage._triggerCatalogSearch()
                        }
                    }

                    FButton {
                        objectName: "roleTab_material"
                        compact: true
                        primary: chartStage.roleFilter === "material"
                        text: qsTr("上游原料")
                        onClicked: {
                            chartStage.roleFilter = "material"
                            chartStage._triggerCatalogSearch()
                        }
                    }

                    Item { Layout.fillWidth: true }

                    Text {
                        text: qsTr("%1 条").arg(topMoversList.count)
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: chartStage.fntSmall
                    }
                }

                // 实时搜索框（无 TapHandler，使用 MouseArea）
                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: Math.round(28 * Theme.fontScale)
                    radius: Theme.radiusSmall
                    color: Theme.bgDark
                    border.width: 1
                    border.color: catalogSearchInput.activeFocus ? Theme.primary : Theme.border

                    TextInput {
                        id: catalogSearchInput
                        objectName: "chainCatalogSearchInput"
                        anchors.left: parent.left
                        anchors.right: clearSearchBtn.left
                        anchors.top: parent.top
                        anchors.bottom: parent.bottom
                        anchors.leftMargin: chartStage.pad
                        anchors.rightMargin: 4
                        verticalAlignment: TextInput.AlignVCenter
                        color: Theme.textPrimary
                        font.family: Theme.fontFamily
                        font.pixelSize: chartStage.fntSmall
                        clip: true
                        onTextChanged: searchDebounce.restart()

                        Text {
                            anchors.fill: parent
                            verticalAlignment: Text.AlignVCenter
                            visible: !catalogSearchInput.text
                            text: qsTr("搜舰船/装备名称…")
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: chartStage.fntSmall
                        }
                    }

                    Timer {
                        id: searchDebounce
                        interval: 180
                        repeat: false
                        onTriggered: chartStage._triggerCatalogSearch()
                    }

                    Item {
                        id: clearSearchBtn
                        visible: catalogSearchInput.text.length > 0
                        anchors.right: parent.right
                        anchors.rightMargin: 4
                        anchors.verticalCenter: parent.verticalCenter
                        width: Math.round(20 * Theme.fontScale)
                        height: width

                        Text {
                            anchors.centerIn: parent
                            text: "×"
                            color: clearSearchMouse.containsMouse ? Theme.textBright : Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: Math.round(13 * Theme.fontScale)
                            font.bold: true
                        }

                        MouseArea {
                            id: clearSearchMouse
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: {
                                catalogSearchInput.text = ""
                                chartStage._triggerCatalogSearch()
                            }
                        }
                    }
                }

                Row {
                    Layout.fillWidth: true
                    height: Math.round(24 * Theme.fontScale)
                    spacing: chartStage.colGap
                    readonly property bool showMargin: chartStage.roleFilter === "product"
                    readonly property int fixedColsW: chartStage.catalogFixedColsW(showMargin)

                    Item {
                        width: Math.max(82, parent.width - parent.fixedColsW)
                        height: parent.height
                        Text { anchors.fill: parent; text: qsTr("名称") + chartStage.catalogSortArrow("name"); color: chartStage.catalogSortKey === "name" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: chartStage.fntSmall; font.bold: chartStage.catalogSortKey === "name"; verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: chartStage.toggleCatalogSort("name") }
                    }
                    Item {
                        width: chartStage.colPriceW
                        height: parent.height
                        Text { anchors.fill: parent; text: qsTr("现价") + chartStage.catalogSortArrow("price"); color: chartStage.catalogSortKey === "price" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: chartStage.fntSmall; font.bold: chartStage.catalogSortKey === "price"; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: chartStage.toggleCatalogSort("price") }
                    }
                    Item {
                        width: chartStage.colChg1W
                        height: parent.height
                        Text { anchors.fill: parent; text: qsTr("日%") + chartStage.catalogSortArrow("chg1d"); color: chartStage.catalogSortKey === "chg1d" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: chartStage.fntSmall; font.bold: chartStage.catalogSortKey === "chg1d"; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: chartStage.toggleCatalogSort("chg1d") }
                    }
                    Item {
                        width: chartStage.colChg7W
                        height: parent.height
                        Text { anchors.fill: parent; text: qsTr("7日%") + chartStage.catalogSortArrow("chg7d"); color: chartStage.catalogSortKey === "chg7d" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: chartStage.fntSmall; font.bold: chartStage.catalogSortKey === "chg7d"; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: chartStage.toggleCatalogSort("chg7d") }
                    }
                    Item {
                        visible: parent.showMargin
                        width: chartStage.colMarginW
                        height: parent.height
                        Text { anchors.fill: parent; text: qsTr("制造毛利") + chartStage.catalogSortArrow("marginPct"); color: chartStage.catalogSortKey === "marginPct" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: chartStage.fntSmall; font.bold: chartStage.catalogSortKey === "marginPct"; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: chartStage.toggleCatalogSort("marginPct") }
                    }
                    Item {
                        width: chartStage.colVolW
                        height: parent.height
                        Text { anchors.fill: parent; text: qsTr("成交额") + chartStage.catalogSortArrow("dailyIsk"); color: chartStage.catalogSortKey === "dailyIsk" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: chartStage.fntSmall; font.bold: chartStage.catalogSortKey === "dailyIsk"; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: chartStage.toggleCatalogSort("dailyIsk") }
                    }
                    Text { width: chartStage.colActW; height: parent.height; text: qsTr("操作"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: chartStage.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                }

                Item {
                    Layout.fillWidth: true
                    Layout.fillHeight: true

                    ListView {
                        id: topMoversList
                        anchors.fill: parent
                        clip: true
                        reuseItems: true
                        boundsBehavior: Flickable.StopAtBounds
                        model: chartStage._useNativeCatalogModel ? chartStage.pulse.chainCatalogModel : chartStage._componentRows

                        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                        delegate: Rectangle {
                            required property var modelData
                            required property int index
                            readonly property int itemTid: Number(modelData.type_id !== undefined ? modelData.type_id : (modelData.typeId || 0))
                            readonly property string itemName: String(modelData.name || itemTid)
                            readonly property bool isWatched: chartStage._isWatched(itemTid)
                            readonly property bool showMargin: chartStage.roleFilter === "product"
                            readonly property string marginText: String(modelData.marginPctText || "—")
                            width: topMoversList.width
                            height: Math.round(30 * Theme.fontScale)
                            color: index % 2 === 1 ? Theme.bgDark : "transparent"

                            Row {
                                anchors.fill: parent
                                spacing: chartStage.colGap
                                readonly property int fixedColsW: chartStage.catalogFixedColsW(showMargin)

                                Text {
                                    width: Math.max(82, parent.width - parent.fixedColsW)
                                    height: parent.height
                                    text: itemName
                                    color: Theme.textPrimary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: chartStage.fntSmall
                                    verticalAlignment: Text.AlignVCenter
                                    elide: Text.ElideRight
                                }
                                Text {
                                    width: chartStage.colPriceW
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
                                    width: chartStage.colChg1W
                                    height: parent.height
                                    text: modelData.chg1dText || modelData.chg1Text || modelData.todayChgText || "—"
                                    color: chartStage._color(modelData.chg1dToken || modelData.chg1Token || modelData.todayChgToken || "")
                                    font.family: Theme.fontFamily
                                    font.pixelSize: chartStage.fntSmall
                                    horizontalAlignment: Text.AlignRight
                                    verticalAlignment: Text.AlignVCenter
                                }
                                Text {
                                    width: chartStage.colChg7W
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
                                    visible: showMargin
                                    width: chartStage.colMarginW
                                    height: parent.height
                                    text: marginText
                                    color: modelData.marginToken
                                           ? chartStage._color(modelData.marginToken)
                                           : (marginText.indexOf("+") === 0 ? Theme.accentGreen
                                              : (marginText.indexOf("-") === 0 ? Theme.accentRed : Theme.textSecondary))
                                    font.family: Theme.fontFamily
                                    font.pixelSize: chartStage.fntSmall
                                    font.bold: marginText !== "—"
                                    horizontalAlignment: Text.AlignRight
                                    verticalAlignment: Text.AlignVCenter
                                    elide: Text.ElideRight
                                }
                                Text {
                                    width: chartStage.colVolW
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
                                    width: chartStage.colActW
                                    height: parent.height
                                    layoutDirection: Qt.RightToLeft
                                    spacing: 3

                                    Rectangle {
                                        anchors.verticalCenter: parent.verticalCenter
                                        width: Math.round(36 * Theme.fontScale)
                                        height: Math.round(22 * Theme.fontScale)
                                        radius: Theme.radiusSmall
                                        color: aiActMa.containsMouse ? Theme.bgHover : Theme.bgSurfaceLight
                                        border.width: 1
                                        border.color: Theme.border
                                        Text {
                                            anchors.centerIn: parent
                                            text: qsTr("问AI")
                                            color: Theme.textPrimary
                                            font.family: Theme.fontFamily
                                            font.pixelSize: chartStage.fntSmall
                                        }
                                        MouseArea {
                                            id: aiActMa
                                            anchors.fill: parent
                                            hoverEnabled: true
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: {
                                                if (chartStage.pulse && itemTid > 0 && typeof chartStage.pulse.askAiMover === "function")
                                                    chartStage.pulse.askAiMover(itemTid, itemName)
                                            }
                                        }
                                    }

                                    Rectangle {
                                        anchors.verticalCenter: parent.verticalCenter
                                        width: Math.round(44 * Theme.fontScale)
                                        height: Math.round(22 * Theme.fontScale)
                                        radius: Theme.radiusSmall
                                        color: planActMa.containsMouse ? Theme.bgHover : Theme.bgSurfaceLight
                                        border.width: 1
                                        border.color: Theme.border
                                        Text {
                                            anchors.centerIn: parent
                                            text: qsTr("+计划")
                                            color: Theme.textPrimary
                                            font.family: Theme.fontFamily
                                            font.pixelSize: chartStage.fntSmall
                                        }
                                        MouseArea {
                                            id: planActMa
                                            anchors.fill: parent
                                            hoverEnabled: true
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: {
                                                if (chartStage.pulse && itemTid > 0 && typeof chartStage.pulse.addToPlanById === "function")
                                                    chartStage.pulse.addToPlanById(itemTid, itemName)
                                            }
                                        }
                                    }

                                    Rectangle {
                                        anchors.verticalCenter: parent.verticalCenter
                                        width: Math.round(38 * Theme.fontScale)
                                        height: Math.round(22 * Theme.fontScale)
                                        radius: Theme.radiusSmall
                                        color: watchActMa.containsMouse ? Theme.bgHover : Theme.bgSurfaceLight
                                        border.width: 1
                                        border.color: isWatched ? Theme.accentGreen : Theme.border
                                        Text {
                                            anchors.centerIn: parent
                                            text: isWatched ? qsTr("已关") : qsTr("关注")
                                            color: isWatched ? Theme.accentGreen : Theme.textPrimary
                                            font.family: Theme.fontFamily
                                            font.pixelSize: chartStage.fntSmall
                                            font.bold: isWatched
                                        }
                                        MouseArea {
                                            id: watchActMa
                                            anchors.fill: parent
                                            hoverEnabled: true
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: {
                                                if (chartStage.pulse && itemTid > 0) {
                                                    if (typeof chartStage.pulse.toggleWatchlistById === "function")
                                                        chartStage.pulse.toggleWatchlistById(itemTid, itemName)
                                                    else if (typeof chartStage.pulse.addToWatchlistById === "function")
                                                        chartStage.pulse.addToWatchlistById(itemTid, itemName)
                                                    else if (typeof chartStage.pulse.addToWatchlist === "function")
                                                        chartStage.pulse.addToWatchlist(itemTid)
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }

                    FTableClickArea {
                        id: catalogClickArea
                        anchors.left: parent.left
                        anchors.top: parent.top
                        anchors.bottom: parent.bottom
                        anchors.right: parent.right
                        anchors.rightMargin: chartStage.colActW + 4
                        owner: topMoversList
                        rowHeight: Math.round(30 * Theme.fontScale)
                        cursorShape: Qt.PointingHandCursor
                        onRowClicked: (row) => {
                            const item = chartStage._catalogRowAt(row)
                            if (item && chartStage.pulse) {
                                const tid = Number(item.type_id !== undefined ? item.type_id : (item.typeId || 0))
                                const name = String(item.name || tid)
                                if (typeof chartStage.pulse.selectKlineItem === "function") {
                                    chartStage.pulse.selectKlineItem(tid)
                                    chartStage._setChartMode("kline")
                                } else {
                                    chartStage.pulse.openItemById(tid, name)
                                }
                            }
                        }
                        onRowRightClicked: (row, _col, x, y) => {
                            const item = chartStage._catalogRowAt(row)
                            if (item) {
                                catalogRowMenu.targetTid = Number(item.type_id !== undefined ? item.type_id : (item.typeId || 0))
                                catalogRowMenu.targetName = String(item.name || catalogRowMenu.targetTid)
                                const pt = catalogClickArea.mapToItem(chartStage, x, y)
                                catalogRowMenu.x = pt.x
                                catalogRowMenu.y = pt.y
                                catalogRowMenu.popupSoon()
                            }
                        }
                    }

                    FMenu {
                        id: catalogRowMenu
                        parent: chartStage
                        property int targetTid: 0
                        property string targetName: ""
                        readonly property bool targetWatched: chartStage._isWatched(catalogRowMenu.targetTid)

                        FMenuItem {
                            text: qsTr("看 K 线")
                            onTriggered: {
                                if (chartStage.pulse && catalogRowMenu.targetTid > 0) {
                                    if (typeof chartStage.pulse.selectKlineItem === "function") {
                                        chartStage.pulse.selectKlineItem(catalogRowMenu.targetTid)
                                        chartStage._setChartMode("kline")
                                    } else {
                                        chartStage.pulse.openItemById(catalogRowMenu.targetTid, catalogRowMenu.targetName)
                                    }
                                }
                            }
                        }
                        FMenuItem {
                            text: catalogRowMenu.targetWatched ? qsTr("取消关注") : qsTr("加入关注")
                            onTriggered: {
                                if (chartStage.pulse && catalogRowMenu.targetTid > 0) {
                                    if (typeof chartStage.pulse.toggleWatchlistById === "function")
                                        chartStage.pulse.toggleWatchlistById(catalogRowMenu.targetTid, catalogRowMenu.targetName)
                                    else if (typeof chartStage.pulse.addToWatchlistById === "function")
                                        chartStage.pulse.addToWatchlistById(catalogRowMenu.targetTid, catalogRowMenu.targetName)
                                }
                            }
                        }
                        FMenuItem {
                            text: qsTr("+计划")
                            onTriggered: {
                                if (chartStage.pulse && catalogRowMenu.targetTid > 0 && typeof chartStage.pulse.addToPlanById === "function")
                                    chartStage.pulse.addToPlanById(catalogRowMenu.targetTid, catalogRowMenu.targetName)
                            }
                        }
                        FMenuItem {
                            text: qsTr("复制 Multibuy")
                            onTriggered: {
                                if (chartStage.pulse && catalogRowMenu.targetTid > 0 && typeof chartStage.pulse.copyMultibuyById === "function")
                                    chartStage.pulse.copyMultibuyById(catalogRowMenu.targetTid, 1)
                            }
                        }
                        FMenuSeparator {}
                        FMenuItem {
                            text: qsTr("问 AI")
                            onTriggered: {
                                if (chartStage.pulse && catalogRowMenu.targetTid > 0 && typeof chartStage.pulse.askAiMover === "function")
                                    chartStage.pulse.askAiMover(catalogRowMenu.targetTid, catalogRowMenu.targetName)
                            }
                        }
                    }

                    Text {
                        anchors.centerIn: parent
                        visible: topMoversList.count === 0
                        text: qsTr("未找到匹配的物品")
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
