import QtQuick
import QtQuick.Controls
import QtQuick.Shapes

/* 通用折线图 —— 大盘指数与关注物品共用（**只画，不取数**）。

 * 为什么抽出来：`ui_qml/qml/pages/query/AssetChartPanel.qml` 已经有一套画法，
 * 大盘页与关注页都要用；两处各抄一遍就是两份会漂移的几何（克制条款：骨架第二次出现
 * 就该收敛成共享实现）。

 * **几何在这个组件里算，不在桥里**（与 `AssetChartPanel` 相反，那个的轴范围由 Python 给）：
 * 调用方只需传原始序列（`x` 是序号、`y` 是真实值），轴范围/刻度/归一化都在这里做 ——
 * 两个页面的数据形态差得远，把轴数学放桥里等于要求两个桥各写一遍。
 * ⚠️ **禁用 `Canvas`**：Qt 的 Canvas 画进离屏纹理，本仓离屏截图路径下整块是空的
 * （历史记录：原价格走势图对话框的头部注释；见 `AssetChartPanel.qml` 的说明）。这里用
 * `Shape + ShapePath + PathPolyline` 画线、`Rectangle` 画网格、`Text` 画轴。

 * 交互（调用方开关）：
 *   - `legendClickable`：点图例显示/隐藏那条线（组件内部状态）；
 *   - `interactive`：点绘图区发 `pointClicked(index)`，由调用方决定钉住哪一天；
 *   - `pinnedIndex`：钉住后十字线/圆点/读数气泡常驻，鼠标移开也不消失（Esc 取消由调用方接）。
 *   **点击/钉住只发信号、只读属性** —— 组件不自己改 `pinnedIndex`，页面才能把明细条与图对齐。
 *
 * 用法：
 *   FLineChart {
 *       series: [{ label: "矿物指数 (MPI)", color: Theme.primary,
 *                  points: [{x: 0, y: 100.0}, {x: 1, y: 101.2}] }]
 *       xLabels: ["07-27", "08-10"]     // 可选，与 points 序号对应
 *       normalize: true                 // 可选：每条线首点归一到 100（对比走势用）
 *       unit: ""                        // 可选：纵轴数值后缀
 *   }
 */
Item {
    id: chart

    //: `[{label: string, color: color, points: [{x: real, y: real}]}]`；`x` 是序号（0..n-1）
    property var series: []
    //: 横轴标签（与 `points` 的序号一一对应；空则不画）
    property var xLabels: []
    //: 开启后每条线按首点归一化到 100（多物品/多指数对比必须开，否则量级差异压成一条直线）
    property bool normalize: false
    //: 纵轴数值后缀（如 " % "）
    property string unit: ""
    property bool showLegend: true
    //: 图例可否点击切换显隐（默认可以 —— 线一多就没法看，用户要求「点名字显示/隐藏那条线」）
    property bool legendClickable: true
    //: 是否响应点击（点击绘图区发 `pointClicked`；「钉住/取消」由调用方通过 `pinnedIndex` 控制）
    property bool interactive: false
    //: 钉住的 x 序号（-1 = 没钉住）。钉住后十字线与读数气泡常驻，且**优先于悬停**
    property int pinnedIndex: -1

    //: 用户点了绘图区（`index` 是该 x 的序号，与 `xLabels` 一一对应）
    signal pointClicked(int index)
    //: 可视窗口变了（滚轮缩放 / 拖拽平移）—— 页面据此显示「复位」与区间提示
    signal viewChanged(int from, int to)
    //: Shift + 拖拽选出一段区间（含端点下标）
    signal rangeSelected(int from, int to)

    //: 是否允许滚轮缩放 / 左键拖拽平移 / Shift+左键拖拽选区（大盘主图开启）
    property bool zoomable: false
    //: 可视窗口的起止下标（含端点）；默认全量。缩放与平移只改这两个值
    property int viewFrom: 0
    property int viewTo: -1
    //: 拖选区间（-1 = 没选）；松手时发 `rangeSelected`，选中态由调用方决定要不要留
    property int selectFrom: -1
    property int selectTo: -1
    //: 图表左上角的补充说明（例如「基期 2026-03-04 = 100」）；空则不画
    property string baseNote: ""
    //: 被点掉的线（存 `label`；组件内部状态，不落盘）
    property var hiddenLabels: []
    //: 鼠标悬停命中的**x 序号**（-1 = 没悬停）：竖线、圆点、数值气泡都看它
    property int hoverIndex: -1
    //: 没有任何点时显示的文案
    property string emptyText: qsTr("暂无数据")

    readonly property int fntSmall: Math.round(11 * Theme.fontScale)
    readonly property int fntBase: Math.round(12 * Theme.fontScale)
    readonly property int padL: Math.round(64 * Theme.fontScale)
    readonly property int padR: Math.round(14 * Theme.fontScale)
    readonly property int padT: Math.round(8 * Theme.fontScale)
    readonly property int padB: Math.round(22 * Theme.fontScale)
    readonly property int legendLineH: Math.max(18, fntSmall + 8)
    readonly property int legendGap: Math.round(6 * Theme.fontScale)
    //: 图例按**最多两行**预留高度（Flow 自动换行）：五条线一行放不下，会给「文字超出框」
    readonly property int legendH: showLegend ? legendLineH * 2 : 0
    readonly property int plotW: Math.max(0, width - padL - padR)
    readonly property int plotH: Math.max(0, height - padT - padB - legendH)

    //: 面板里有没有可画的点（QML 里判断用；桥不该重复算）
    readonly property bool hasData: {
        const rows = chart.series || []
        for (let i = 0; i < rows.length; ++i) {
            if (rows[i] && rows[i].points && rows[i].points.length > 0)
                return true
        }
        return false
    }

    //: 当前高亮的 x 序号：**钉住优先于悬停**（钉住后鼠标移开，竖线与读数仍要留着）
    readonly property int activeIndex: chart.pinnedIndex >= 0 ? chart.pinnedIndex : chart.hoverIndex

    //: 图例被点掉之后**实际参与绘制**的线（轴范围也跟着它走，否则隐藏的线会把尺度带偏）
    readonly property var visibleSeries: {
        const rows = chart.series || []
        const hidden = chart.hiddenLabels || []
        return rows.filter(function (row, index) {
            const key = row && row.label !== undefined ? row.label : String(index)
            return hidden.indexOf(key) < 0
        })
    }

    //: 点一下图例：显示 ↔ 隐藏（全隐藏时允许，用户自己再点回来）
    function toggleLabel(label, index) {
        if (!chart.legendClickable)
            return
        const key = (label !== undefined && label !== null && label !== "") ? label : String(index)
        const next = (chart.hiddenLabels || []).slice()
        const at = next.indexOf(key)
        if (at >= 0)
            next.splice(at, 1)
        else
            next.push(key)
        chart.hiddenLabels = next
    }

    function isHidden(label, index) {
        const key = (label !== undefined && label !== null && label !== "") ? label : String(index)
        return (chart.hiddenLabels || []).indexOf(key) >= 0
    }

    /* 一条线归一化后的纵值：`normalize` 时首点当 100，首点为 0/缺失则退回原始值。 */
    function valuesOf(row) {
        const out = []
        if (!row || !row.points)
            return out
        const base = row.points.length > 0 ? row.points[0].y : 0
        for (let i = 0; i < row.points.length; ++i) {
            const v = row.points[i].y
            out.push((chart.normalize && base) ? (v / base) * 100 : v)
        }
        return out
    }

    //: 全部**可见**线的纵值范围（空数据给 0..1，避免除零）—— 隐藏的线不该带偏尺度
    function valueRange() {
        let lo = Number.POSITIVE_INFINITY
        let hi = Number.NEGATIVE_INFINITY
        const rows = chart.visibleSeries
        for (let i = 0; i < rows.length; ++i) {
            const vs = chart.valuesOf(rows[i])
            // 只按**可视窗口内**的值定轴范围：放大某一段后，轴要跟着放大（否则细节还是压在中间）
            for (let j = chart._from; j <= chart._to && j < vs.length; ++j) {
                if (vs[j] < lo)
                    lo = vs[j]
                if (vs[j] > hi)
                    hi = vs[j]
            }
        }
        if (!isFinite(lo) || !isFinite(hi))
            return { lo: 0, hi: 1 }
        if (lo === hi)  // 全平线：给一点高度，别把它压成 0 高度
            return { lo: lo - 1, hi: hi + 1 }
        return { lo: lo, hi: hi }
    }

    /* 把 [lo,hi] 抬成"好看"的刻度：步长取 1/2/5×10^n，返回 {lo, hi, step, ticks:[{pos,label}]}。
     * `pos` 是 0..1（0 在底部），与 `AssetChartPanel` 的 `yTicks` 同语义。 */
    function axisFor(lo, hi, maxTicks) {
        const span = hi - lo
        const raw = span / Math.max(2, maxTicks || 4)
        const mag = Math.pow(10, Math.floor(Math.log(raw) / Math.LN10))
        const norm = raw / mag
        const step = (norm <= 1 ? 1 : (norm <= 2 ? 2 : (norm <= 5 ? 5 : 10))) * mag
        const niceLo = Math.floor(lo / step) * step
        const niceHi = Math.ceil(hi / step) * step
        const ticks = []
        for (let v = niceLo; v <= niceHi + step / 2; v += step) {
            ticks.push({
                pos: (v - niceLo) / Math.max(1e-9, niceHi - niceLo),
                label: chart.formatValue(v)
            })
        }
        return { lo: niceLo, hi: niceHi, step: step, ticks: ticks }
    }

    /* 数值 → 轴标签：按量级用 K/M/B（指数是 100 上下、价格可能上亿，同一套格式化）。 */
    function formatValue(v) {
        const abs = Math.abs(v)
        if (abs >= 1e9)
            return (v / 1e9).toFixed(abs >= 1e10 ? 0 : 1) + "B"
        if (abs >= 1e6)
            return (v / 1e6).toFixed(abs >= 1e7 ? 0 : 1) + "M"
        if (abs >= 1e3)
            return (v / 1e3).toFixed(abs >= 1e4 ? 0 : 1) + "K"
        if (abs >= 100)
            return v.toFixed(0)
        return v.toFixed(2)
    }

    //: 一条线在**可视窗口内**的像素点（x 序号 → 绘图区宽度均匀铺开）
    function pixelsOf(row, axis) {
        const points = []
        const vs = chart.valuesOf(row)
        if (vs.length === 0)
            return points
        for (let i = chart._from; i <= chart._to && i < vs.length; ++i) {
            const px = chart.xOf(i)
            const py = (1 - (vs[i] - axis.lo) / Math.max(1e-9, axis.hi - axis.lo)) * chart.plotH
            points.push(Qt.point(px, py))
        }
        return points
    }

    //: 采样横轴标签（最多 6 个，别把 180 个日期都画出来）；**只在可视窗口内采样**
    function xTickIndexes(count) {
        const out = []
        if (count <= 0)
            return out
        const from = chart._from
        const to = Math.min(chart._to, count - 1)
        const n = to - from + 1
        if (n <= 0)
            return out
        const want = Math.min(6, n)
        for (let k = 0; k < want; ++k)
            out.push(from + Math.round(k * (n - 1) / Math.max(1, want - 1)))
        const uniq = []
        for (let i = 0; i < out.length; ++i) {
            if (uniq.indexOf(out[i]) < 0)
                uniq.push(out[i])
        }
        return uniq
    }

    readonly property var _range: valueRange()
    readonly property var _axis: axisFor(_range.lo, _range.hi, 4)

    //: 读数气泡的锚点 y（该 x 上**最高**那条线的像素 y）—— 气泡跟着它走，
    //: 别像原实现那样固定卡在顶部：线一多，顶部气泡正好盖住最想看的峰值段。
    readonly property real _tipAnchorY: {
        const rows = chart.visibleSeries
        let best = Number.POSITIVE_INFINITY
        for (let i = 0; i < rows.length; ++i) {
            const vs = chart.valuesOf(rows[i])
            if (chart.activeIndex < chart._from || chart.activeIndex > chart._to
                || chart.activeIndex >= vs.length)
                continue
            const y = (1 - (vs[chart.activeIndex] - chart._axis.lo)
                       / Math.max(1e-9, chart._axis.hi - chart._axis.lo)) * chart.plotH
            if (y < best)
                best = y
        }
        return isFinite(best) ? best : 0
    }
    readonly property int _pointCount: {
        const rows = chart.series || []
        let n = 0
        for (let i = 0; i < rows.length; ++i) {
            if (rows[i] && rows[i].points)
                n = Math.max(n, rows[i].points.length)
        }
        return n
    }
    readonly property int _lastIndex: Math.max(0, chart._pointCount - 1)
    //: 实际生效的可视窗口：先夹到合法范围，再保证 from <= to
    readonly property int _from: Math.max(0, Math.min(chart.viewFrom, chart._lastIndex))
    readonly property int _to: chart.viewTo < 0
                                ? chart._lastIndex
                                : Math.max(chart._from, Math.min(chart.viewTo, chart._lastIndex))
    readonly property int _span: Math.max(1, chart._to - chart._from)
    //: 是否处于缩放/平移态（页面据此显示「复位」）
    readonly property bool zoomed: chart._from > 0 || chart._to < chart._lastIndex

    //: 序号 → 绘图区 x 像素（只画窗口内的点；越界给窗外坐标，由调用方 clip 兜底）
    function xOf(index) {
        return ((index - chart._from) / Math.max(1, chart._span)) * chart.plotW
    }

    //: 绘图区 x 像素 → 序号（夹在窗口内，点击/悬停共用）
    function indexAt(x) {
        const ratio = Math.max(0, Math.min(1, x / Math.max(1, chart.plotW)))
        return Math.round(chart._from + ratio * chart._span)
    }

    //: 设一个新的可视窗口（`count` 是窗口内点数）：两端夹住，最短 7 个点
    function applyView(start, count) {
        const n = Math.max(7, Math.min(Math.max(1, chart._pointCount), Math.round(count)))
        const s = Math.max(0, Math.min(chart._lastIndex - n + 1, Math.round(start)))
        chart.viewFrom = s
        chart.viewTo = s + n - 1
        chart.viewChanged(chart.viewFrom, chart.viewTo)
    }

    //: 回到全量（页面「复位」按钮调它）
    function resetView() {
        chart.viewFrom = 0
        chart.viewTo = -1
        chart.viewChanged(0, chart._lastIndex)
    }

    //: 清掉拖选高亮（页面关掉区间统计时调）
    function clearSelection() {
        chart.selectFrom = -1
        chart.selectTo = -1
    }

    Rectangle {
        anchors.fill: parent
        color: "transparent"
        border.width: 1
        border.color: Theme.border
        radius: Theme.radius
    }

    Text {
        objectName: "flineChartEmpty"
        anchors.centerIn: parent
        visible: !chart.hasData
        text: chart.emptyText
        color: Theme.textSecondary
        font.family: Theme.fontFamily
        font.pixelSize: chart.fntSmall
    }

    Item {
        id: plotBox
        objectName: "flineChart"
        anchors.fill: parent
        anchors.topMargin: chart.padT
        anchors.leftMargin: chart.padL
        anchors.rightMargin: chart.padR
        anchors.bottomMargin: chart.padB + chart.legendH
        visible: chart.hasData
        clip: true

        // 横向网格线（**只画线**：纵轴刻度文字必须画在 plotBox 之外，见下方）
        Repeater {
            model: chart.hasData ? chart._axis.ticks : []

            Item {
                required property var modelData
                x: 0
                y: (1 - modelData.pos) * plotBox.height
                width: plotBox.width
                height: 1

                Rectangle {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    height: 1
                    color: Theme.border
                    opacity: 0.5
                }
            }
        }

        // 折线：倒序声明（先声明的在下层），让列表里靠前的线压在上面；
        // 只画 `visibleSeries`（图例点掉的线不画，轴范围也跟着它）
        Repeater {
            model: chart.hasData ? chart.visibleSeries.slice().reverse() : []

            Shape {
                required property var modelData
                anchors.fill: parent
                antialiasing: true

                ShapePath {
                    strokeColor: modelData.color
                    strokeWidth: 2
                    fillColor: "transparent"
                    capStyle: ShapePath.RoundCap
                    joinStyle: ShapePath.RoundJoin
                    PathPolyline {
                        path: chart.pixelsOf(modelData, chart._axis)
                    }
                }
            }
        }

        /* ── 悬停读数：竖线 + 该 x 上每条可见线的数值 ───────────────
         * 用户口径：「希望看到具体的数值，鼠标放在这条线上可以有一个小悬浮提示」。
         * 这里不做「命中某条线」的判定（线很细、很难点中），而是**按最近的 x** 给出
         * 该日期上全部可见线的值 —— 多线对比时这才是想看的。
         * `HoverHandler` 不占布局，也不会挡住图例/分段按钮的点击。 */
        HoverHandler {
            id: plotHover
            enabled: chart.hasData
            onPointChanged: {
                if (chart._pointCount <= 1 || plotBox.width <= 0) {
                    chart.hoverIndex = -1
                    return
                }
                chart.hoverIndex = chart.indexAt(point.position.x)
            }
            onHoveredChanged: if (!hovered)
                chart.hoverIndex = -1
        }

        /* 点击 → 只发信号。**组件不自己改 `pinnedIndex`**：「再点一次取消」「明细条要跟着出现」
         * 都是页面级语义，组件替它决定就会和页面的明细状态各说各话。
         * 下标算法与上面的 HoverHandler 逐字一致 —— 否则会出现「悬停高亮 A、点击却选中 B」。 */
        TapHandler {
            objectName: "flinePlotTap"
            enabled: chart.hasData && chart.interactive
            cursorShape: chart.interactive ? Qt.PointingHandCursor : Qt.ArrowCursor
            onTapped: (eventPoint) => {
                if (chart._pointCount <= 0 || plotBox.width <= 0)
                    return
                chart.pointClicked(chart.indexAt(eventPoint.position.x))
            }
        }

        /* ── 缩放 / 平移 / 拖选（只有 `zoomable` 的图表启用）────────
         * 滚轮 = 以光标为中心缩放；左键拖 = 平移时间窗；Shift + 左键拖 = 拖选区间。
         * 两个 DragHandler 靠 `acceptedModifiers` 互斥（NoModifier / ShiftModifier 各认一种）。
         * `grabPermissions` 必须放行「从 Flickable 手里抢」：本组件常挂在整页 Flickable 里，
         * 不放行时按下稍微一动，页面就滚走了（`FChartStage` 的拖拽条踩过同一个坑）。 */

        // 拖选高亮（松手后保留，直到页面消费或下一次点击）
        Rectangle {
            objectName: "flineSelection"

            visible: chart.selectFrom >= 0 && chart.selectTo >= 0
            x: Math.min(chart.xOf(chart.selectFrom), chart.xOf(chart.selectTo))
            width: Math.max(1, Math.abs(chart.xOf(chart.selectTo) - chart.xOf(chart.selectFrom)))
            height: plotBox.height
            color: Theme.primary
            opacity: 0.15
        }

        WheelHandler {
            objectName: "flineZoomWheel"

            enabled: chart.zoomable && chart.hasData
            acceptedModifiers: Qt.NoModifier
            onWheel: (event) => {
                const count = chart._pointCount
                if (count <= 1)
                    return
                const cur = chart._to - chart._from + 1
                /* WheelEvent 没有 position 属性（只有 x / y）—— 写 event.position.x 会报
                   "Cannot read property 'x' of undefined"。拖拽类处理器（DragHandler 的
                   centroid、HoverHandler 的 point）才有 position。 */
                const ratio = Math.max(0, Math.min(1, event.x / Math.max(1, chart.plotW)))
                const target = Math.max(7, Math.min(count,
                                                 Math.round(cur * (event.angleDelta.y > 0 ? 0.8 : 1.25))))
                if (target === cur)
                    return
                // 光标下的那一天尽量不动：以它为锚缩放，别让用户想看的点跑掉
                chart.applyView(chart._from + ratio * (cur - 1) - ratio * (target - 1), target)
            }
        }

        DragHandler {
            objectName: "flinePanHandler"

            enabled: chart.zoomable && chart.hasData
            acceptedModifiers: Qt.NoModifier
            acceptedButtons: Qt.LeftButton
            grabPermissions: PointerHandler.CanTakeOverFromAnything
            property int baseFrom: 0
            property int baseSpan: 1

            onActiveChanged: {
                if (active) {
                    baseFrom = chart._from
                    baseSpan = chart._span
                } else {
                    chart.viewChanged(chart.viewFrom, chart.viewTo)
                }
            }

            onTranslationChanged: {
                if (!active || chart._pointCount <= 7)
                    return
                const dx = translation.x
                if (Math.abs(dx) < 1)
                    return
                // 按「拖动像素 / 图宽」换算成点数；从按下时的窗口算，避免累积误差
                const shift = Math.round(-dx / Math.max(1, chart.plotW) * baseSpan)
                const start = Math.max(0, Math.min(chart._lastIndex - baseSpan + 1,
                                                    baseFrom + shift))
                chart.viewFrom = start
                chart.viewTo = start + baseSpan - 1
            }
        }

        DragHandler {
            objectName: "flineSelectHandler"

            enabled: chart.zoomable && chart.hasData
            acceptedModifiers: Qt.ShiftModifier
            acceptedButtons: Qt.LeftButton
            grabPermissions: PointerHandler.CanTakeOverFromAnything
            property int anchor: -1

            onActiveChanged: {
                if (active) {
                    anchor = chart.indexAt(centroid.position.x)
                    chart.selectFrom = anchor
                    chart.selectTo = anchor
                } else if (chart.selectFrom >= 0 && chart.selectTo >= 0) {
                    chart.rangeSelected(Math.min(chart.selectFrom, chart.selectTo),
                                        Math.max(chart.selectFrom, chart.selectTo))
                }
            }

            onTranslationChanged: {
                if (!active)
                    return
                chart.selectTo = chart.indexAt(centroid.position.x)
            }
        }

        // 竖线（十字线的竖边）
        Rectangle {
            objectName: "flineCrosshair"
            // 钉住的那条更实：悬停是「看一眼」，钉住是「我正在看这一天」
            // 只在可视窗口内画：缩放到某一段后，窗口外的下标不该留下一条跑到图外的竖线
            visible: chart._pointCount > 1 && chart.activeIndex >= chart._from
                     && chart.activeIndex <= chart._to
            width: chart.pinnedIndex >= 0 ? 2 : 1
            height: plotBox.height
            color: chart.pinnedIndex >= 0 ? Theme.primary : Theme.textSecondary
            opacity: chart.pinnedIndex >= 0 ? 1.0 : 0.7
            x: chart.xOf(chart.activeIndex)
        }

        // 该 x 上的点（每条可见线一个圆点，方便看出「值落在哪」）
        Repeater {
            model: chart.activeIndex >= 0 ? chart.visibleSeries : []

            Rectangle {
                required property var modelData

                readonly property var _vals: chart.valuesOf(modelData)

                visible: chart.activeIndex >= chart._from && chart.activeIndex <= chart._to
                         && chart.activeIndex < _vals.length
                width: chart.pinnedIndex >= 0 ? Math.round(9 * Theme.fontScale) : Math.round(7 * Theme.fontScale)
                height: width
                radius: width / 2
                color: modelData.color
                border.width: chart.pinnedIndex >= 0 ? 2 : 0
                border.color: Theme.textBright
                x: chart.xOf(chart.activeIndex) - width / 2
                y: (1 - (_vals[chart.activeIndex] - chart._axis.lo) / Math.max(1e-9, chart._axis.hi - chart._axis.lo))
                   * plotBox.height - height / 2
            }
        }
    }

    /* 悬停气泡：日期 + 每条可见线的数值（原始值，归一化时同时给归一化值）。
     * 放在绘图区之外的**根 Item** 上，位置跟着竖线走，但会被左右边界夹住不越界。 */
    Rectangle {
        id: hoverTip

        objectName: "flineHoverTip"
        // 钉住时常驻（鼠标移开也不消失）；没钉住就还是悬停气泡
        visible: chart.hasData && chart.activeIndex >= chart._from
                 && chart.activeIndex <= chart._to
        z: 10
        width: Math.min(hoverCol.implicitWidth + 2 * Math.round(8 * Theme.fontScale), chart.width - 8)
        height: hoverCol.implicitHeight + 2 * Math.round(6 * Theme.fontScale)
        radius: Theme.radiusSmall
        color: Theme.bgSurfaceLight
        border.width: 1
        border.color: Theme.border
        // 贴着竖线右侧；靠近右边界时翻到左侧；上下的 4px 只是别贴边
        x: Math.max(4, Math.min(chart.padL + chart.xOf(chart.activeIndex) + 10, chart.width - width - 4))
        // 跟着最高那条线走：上方放不下就翻到锚点下方，避免被上边界夹住后压住峰值
        y: {
            const above = chart.padT + chart._tipAnchorY - height - 10
            if (above >= 4)
                return above
            return Math.min(chart.padT + chart._tipAnchorY + 12, chart.height - height - 4)
        }

        Column {
            id: hoverCol
            anchors.centerIn: parent
            spacing: 2

            Text {
                text: (chart.xLabels && chart.activeIndex >= 0 && chart.xLabels.length > chart.activeIndex)
                      ? chart.xLabels[chart.activeIndex] + (chart.pinnedIndex >= 0 ? "  " + qsTr("已钉住") : "")
                      : ""
                color: Theme.textBright
                font.family: Theme.fontFamily
                font.pixelSize: chart.fntSmall
                font.bold: true
            }

            Repeater {
                model: hoverTip.visible ? chart.visibleSeries : []

                Row {
                    required property var modelData

                    readonly property var _vals: chart.valuesOf(modelData)
                    readonly property real _shown: (chart.activeIndex >= 0 && chart.activeIndex < _vals.length)
                                                   ? _vals[chart.activeIndex] : 0
                    readonly property real _raw: (modelData.points && chart.activeIndex >= 0
                                                  && chart.activeIndex < modelData.points.length)
                                                 ? modelData.points[chart.activeIndex].y : 0

                    spacing: 4

                    Rectangle {
                        anchors.verticalCenter: parent.verticalCenter
                        width: Math.round(7 * Theme.fontScale)
                        height: width
                        radius: width / 2
                        color: modelData.color
                    }

                    Text {
                        /* 归一化模式下「指数/归一值」和原始价**都要给**：前者看相对走势，
                         * 后者才是能下单的数字。 */
                        text: modelData.label + "  " + chart.formatValue(parent._shown)
                              + (chart.normalize ? "（原值 " + chart.formatValue(parent._raw) + "）" : "")
                        color: Theme.textPrimary
                        font.family: Theme.fontFamily
                        font.pixelSize: chart.fntSmall
                    }
                }
            }
        }
    }

    /* 纵轴刻度文字：画在**根 Item** 上（绘图区左侧留白里）。
     * ⚠️ 不能写在 `plotBox` 里 —— 它 `clip: true`，`x: -padL` 的文字会被整条裁掉，
     * 表现就是「只有横轴没有纵轴」。 */
    Repeater {
        model: chart.hasData ? chart._axis.ticks : []

        Text {
            required property var modelData
            x: 0
            width: chart.padL - Theme.spacingXs
            height: Math.round(14 * Theme.fontScale)
            y: chart.padT + (1 - modelData.pos) * chart.plotH - height / 2
            verticalAlignment: Text.AlignVCenter
            horizontalAlignment: Text.AlignRight
            text: modelData.label + chart.unit
            color: Theme.textSecondary
            font.family: Theme.fontFamily
            font.pixelSize: chart.fntSmall
            elide: Text.ElideRight
        }
    }

    /* 横轴日期标签：**必须画在 `plotBox` 之外** —— `plotBox` 有 `clip: true`，
     * 标签原本写在 `y: plotBox.height + …`（即绘图区下方），会被整条裁掉，
     * 于是用户「看不到横轴的日期」。这里挪到根 Item 上，x 仍与竖线对齐。 */
    Repeater {
        // 悬停/钉住时**也保留横轴日期**：原实现一悬停整排日期就消失（用户看到的就是「日期没了」），
        // 只把当前高亮那一天加亮 —— 读数气泡本来就只有那一天，不必把整排都藏起来。
        model: chart.hasData ? chart.xTickIndexes(chart._pointCount) : []

        Text {
            required property var modelData
            required property int index
            readonly property bool _first: index === 0
            readonly property bool _last: index === (chart.xTickIndexes(chart._pointCount).length - 1)
            x: chart.padL + chart.xOf(modelData) - (_first ? 0 : (_last ? width : width / 2))
            y: chart.padT + chart.plotH + Theme.spacingXs
            text: (chart.xLabels && chart.xLabels.length > modelData) ? chart.xLabels[modelData] : ""
            color: modelData === chart.activeIndex ? Theme.textPrimary : Theme.textSecondary
            font.bold: modelData === chart.activeIndex
            font.family: Theme.fontFamily
            font.pixelSize: chart.fntSmall
        }
    }

    /* 基期/口径说明（可选）：用户问「100 是从什么日期开始的」——图上必须自己写出来，
     * 不能只把基期日期藏在小卡片里。 */
    Text {
        objectName: "flineChartBaseNote"
        anchors.left: parent.left
        anchors.leftMargin: chart.padL
        anchors.top: parent.top
        anchors.topMargin: Math.max(2, chart.padT - 2)
        text: chart.baseNote
        visible: chart.baseNote !== "" && chart.hasData
        color: Theme.textSecondary
        font.family: Theme.fontFamily
        font.pixelSize: chart.fntSmall
        elide: Text.ElideRight
    }

    // 图例：色点 + 名称 + 末值（归一化时标「=100」）；**可点击切换该线显示/隐藏**。
    // 用 `Flow` 而**不是** `Row`：五条线各带「现值 · 30 日涨跌」，一行放不下会直接画到面板外面
    // （用户报「文字超出框」）；Flow 自动换行 + clip 兜底，最多两行，超出的截断。
    Flow {
        id: legend
        anchors.left: parent.left
        anchors.leftMargin: chart.padL
        anchors.right: parent.right
        anchors.rightMargin: chart.padR
        anchors.bottom: parent.bottom
        height: chart.legendH
        spacing: chart.legendGap
        clip: true
        visible: chart.hasData && chart.showLegend

        Repeater {
            model: chart.hasData ? chart.series : []

            Row {
                id: legendItem

                required property var modelData
                required property int index

                readonly property bool off: chart.isHidden(legendItem.modelData.label, legendItem.index)

                spacing: 4
                height: legend.height
                opacity: legendItem.off ? 0.45 : 1.0

                Rectangle {
                    anchors.verticalCenter: parent.verticalCenter
                    width: Math.round(8 * Theme.fontScale)
                    height: width
                    radius: width / 2
                    color: legendItem.modelData.color
                    // 隐藏的线：色点画成空心，一眼看出这条被点掉了
                    border.width: legendItem.off ? 1 : 0
                    border.color: legendItem.modelData.color
                    opacity: legendItem.off ? 0 : 1
                }

                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    /* 图例只写名字 + 可选 `note`（现值 · 涨跌）。
                     * **不写「（基期=100）」**：基期在图上方的 `baseNote` 里已经统一说明一次
                     * （用户口径：「基期=100，就没必要每个都显示这个吧」），每条都挂既啰嗦、
                     * 又把一行占满容易溢出。 */
                    text: legendItem.modelData.label
                          + (legendItem.modelData.note ? "  " + legendItem.modelData.note : "")
                    color: legendItem.off ? Theme.textSecondary : Theme.textPrimary
                    font.family: Theme.fontFamily
                    font.pixelSize: chart.fntSmall
                    font.strikeout: legendItem.off
                }

                /* 点击切换显隐用 `TapHandler`/`HoverHandler`，**不要用 MouseArea + anchors.fill**：
                 * 图例是位置器（Flow），位置器里设 anchors 的子项会参与布局竞争 —— 实测
                 * 加了个 `anchors.fill: parent` 的 MouseArea 之后**整条图例都不见了**。
                 * 输入处理器不占布局空间，正好合适。 */
                TapHandler {
                    objectName: "flineLegendToggle"
                    enabled: chart.legendClickable
                    cursorShape: chart.legendClickable ? Qt.PointingHandCursor : Qt.ArrowCursor
                    onTapped: chart.toggleLabel(legendItem.modelData.label, legendItem.index)
                }

                HoverHandler {
                    id: legendHover
                    enabled: chart.legendClickable
                }

                /* ToolTip 必须挂在**Item**（这个 Row）上 —— 挂在 HoverHandler 上会告警
                 * 「QML HoverHandler: ToolTip attached …」（处理器不是 Item）。 */
                ToolTip.visible: legendHover.hovered && chart.legendClickable
                ToolTip.text: legendItem.off ? qsTr("点击显示这条线") : qsTr("点击隐藏这条线")
                ToolTip.delay: 400
            }
        }
    }
}
