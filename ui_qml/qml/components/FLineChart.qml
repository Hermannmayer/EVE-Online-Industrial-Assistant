import QtQuick
import QtQuick.Controls
import QtQuick.Shapes

/* 通用折线图 —— 大盘指数、产业链剪刀差、关注物品共用（**只画，不取数**）。
 *
 * 几何在本组件内计算（调用方传原始序列 `x` = 序号、`y` = 真实值）。
 * ⚠️ **禁用 `Canvas`**：只使用 `QtQuick.Shapes` (`Shape` + `ShapePath` + `PathPolyline` / `PathSvg`)
 *    + `Rectangle` + `Text`。
 * ⚠️ **禁用 `Theme.fs()`**：所有字号/间距直接乘 `Theme.fontScale`。
 */
Item {
    id: chart

    // ── 原有属性与信号（100% 向后兼容）─────────────────────────
    property var series: []
    property var xLabels: []
    property bool normalize: false
    property string unit: ""
    property bool showLegend: true
    property bool legendClickable: true
    property bool interactive: false
    property int pinnedIndex: -1

    signal pointClicked(int index)
    signal viewChanged(int from, int to)
    signal rangeSelected(int from, int to)

    property bool zoomable: false
    property int viewFrom: 0
    property int viewTo: -1
    property int selectFrom: -1
    property int selectTo: -1
    property string baseNote: ""
    property var hiddenLabels: []
    property int hoverIndex: -1
    property string emptyText: qsTr("暂无数据")

    // ── 新增 opt-in 属性与信号（Batch 2）──────────────────────
    //: 相对涨跌幅模式：在可视窗口起点 rebase 为 0.0%，画 0% 虚线，Y 轴显示 +X.X% / -X.X%
    property bool relativePct: false
    //: normalize / relativePct 时是否以当前视口起点 `points[_from].y` 为基期（而非 `points[0].y`）
    property bool rebaseToViewport: true
    //: 剪刀差填充对，例如 `[0, 1]`（在两条线之间绘制半透明红绿多边形）
    property var spreadPair: []
    property color spreadPosColor: "#3322c55e"
    property color spreadNegColor: "#33ef4444"
    //: 底部成交量/成交额柱状图数组（非空时预留绘图区底部 22%，单个 Shape/ShapePath 绘制，自动降采样 ≤90 桶）
    property var volumeBars: []
    //: 单物品每日高低价区间带：`[{hi: real, lo: real}]`
    property var priceBand: []
    //: 水平参考线：`[{value: real, label: string, color: color}]`
    property var refLines: []
    //: 叠加 7 日 / 30 日均线（虚线，不替换原始折线）
    property bool showMa7Overlay: false
    property bool showMa30Overlay: false
    //: 拖拽选区卡片点击「问 AI 解读」时触发
    signal askAiForRange(int from, int to, var summary)

    // ── 新增股票行情模式属性（纯 QtQuick.Shapes PathSvg，0 Canvas）──
    //: K 线数组：`[{date, open, close, high, low, volume, turnover, chg_pct}]`
    property var candles: []
    //: 每日涨跌幅柱状图数组（%）：`[0.0, 1.2, -0.8, ...]`（当 candles 为空时生效）
    property var dailyBars: []
    //: 红涨绿跌配色（可自定义）
    property color upColor: "#ef4444"
    property color downColor: "#22c55e"
    //: K 线叠加均线开关
    property bool showMa5: true
    property bool showMa10: false
    property bool showMa20: true

    readonly property bool isCandleMode: (chart.candles || []).length > 0
    readonly property bool isDailyBarMode: !chart.isCandleMode && (chart.dailyBars || []).length > 0

    // ── 布局度量 ──────────────────────────────────────────────
    readonly property int fntSmall: Math.round(11 * Theme.fontScale)
    readonly property int fntBase: Math.round(12 * Theme.fontScale)
    readonly property int padL: Math.round(64 * Theme.fontScale)
    readonly property int padR: Math.round(66 * Theme.fontScale)
    readonly property int padT: Math.round(10 * Theme.fontScale)
    readonly property int padB: Math.round(22 * Theme.fontScale)
    readonly property int legendLineH: Math.max(18, fntSmall + 8)
    readonly property int legendGap: Math.round(6 * Theme.fontScale)
    readonly property int legendH: showLegend ? legendLineH * 2 : 0
    readonly property int plotW: Math.max(0, width - padL - padR)
    readonly property int plotH: Math.max(0, height - padT - padB - legendH)

    readonly property bool hasCandleVolume: {
        if (!chart.isCandleMode)
            return false
        const cs = chart.candles || []
        for (let i = 0; i < cs.length; ++i) {
            if (cs[i] && Number(cs[i].volume || 0) > 0)
                return true
        }
        return false
    }
    readonly property bool hasVolume: {
        if (chart.isCandleMode)
            return chart.hasCandleVolume
        const vb = chart.volumeBars || []
        return vb.length > 0
    }
    readonly property int mainPlotH: hasVolume ? Math.max(20, Math.floor(plotH * 0.72)) : plotH
    readonly property int volGap: hasVolume ? Math.max(4, Math.round(plotH * 0.04)) : 0
    readonly property int volTop: mainPlotH + volGap
    readonly property int volH: hasVolume ? Math.max(8, plotH - volTop) : 0

    readonly property bool hasData: {
        if (chart.isCandleMode || chart.isDailyBarMode)
            return true
        const rows = chart.series || []
        for (let i = 0; i < rows.length; ++i) {
            if (rows[i] && rows[i].points && rows[i].points.length > 0)
                return true
        }
        return false
    }

    readonly property int activeIndex: chart.pinnedIndex >= 0 ? chart.pinnedIndex : chart.hoverIndex

    readonly property var visibleSeries: {
        const rows = chart.series || []
        const hidden = chart.hiddenLabels || []
        return rows.filter(function (row, index) {
            const key = row && row.label !== undefined ? row.label : String(index)
            return hidden.indexOf(key) < 0
        })
    }

    readonly property int _pointCount: {
        if (chart.isCandleMode)
            return (chart.candles || []).length
        const rows = chart.series || []
        let n = 0
        for (let i = 0; i < rows.length; ++i) {
            if (rows[i] && rows[i].points)
                n = Math.max(n, rows[i].points.length)
        }
        if (chart.isDailyBarMode)
            n = Math.max(n, (chart.dailyBars || []).length)
        return n
    }
    readonly property int _lastIndex: Math.max(0, chart._pointCount - 1)
    readonly property int _from: Math.max(0, Math.min(chart.viewFrom, chart._lastIndex))
    readonly property int _to: chart.viewTo < 0
                                ? chart._lastIndex
                                : Math.max(chart._from, Math.min(chart.viewTo, chart._lastIndex))
    readonly property int _span: Math.max(1, chart._to - chart._from)
    readonly property bool zoomed: chart._from > 0 || chart._to < chart._lastIndex

    // ── 缓存归一化数值（仅在 series/_from/normalize/relativePct/rebaseToViewport 变化时重算）──
    readonly property var _cachedValues: {
        const rows = chart.series || []
        const useRel = chart.relativePct
        const useNorm = chart.normalize && !useRel
        const fromIdx = chart.rebaseToViewport ? chart._from : 0
        const map = {}
        const arr = []
        for (let i = 0; i < rows.length; ++i) {
            const row = rows[i]
            const out = []
            if (row && row.points && row.points.length > 0) {
                const pts = row.points
                const bIdx = Math.max(0, Math.min(fromIdx, pts.length - 1))
                let base = pts[bIdx] ? Number(pts[bIdx].y) : 0
                if (!base && useNorm) {
                    base = pts[0] ? Number(pts[0].y) : 0
                }
                for (let j = 0; j < pts.length; ++j) {
                    const v = Number(pts[j].y)
                    if (useRel) {
                        out.push(base ? ((v / base - 1.0) * 100.0) : 0.0)
                    } else if (useNorm) {
                        out.push(base ? ((v / base) * 100.0) : v)
                    } else {
                        out.push(v)
                    }
                }
            }
            arr.push(out)
            const key = (row && row.label !== undefined && row.label !== "") ? row.label : String(i)
            map[key] = out
        }
        return { byIndex: arr, byLabel: map }
    }

    function _valuesForRow(row, fallbackIdx) {
        const cache = chart._cachedValues
        if (!row)
            return []
        const key = (row.label !== undefined && row.label !== "") ? row.label : String(fallbackIdx || 0)
        if (cache.byLabel && cache.byLabel[key] !== undefined)
            return cache.byLabel[key]
        if (fallbackIdx !== undefined && cache.byIndex && fallbackIdx < cache.byIndex.length)
            return cache.byIndex[fallbackIdx]
        return []
    }

    // 向后兼容旧函数名
    function valuesOf(row) {
        return chart._valuesForRow(row, undefined)
    }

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

    function _valueRange() {
        let lo = Number.POSITIVE_INFINITY
        let hi = Number.NEGATIVE_INFINITY
        if (chart.isCandleMode) {
            const cs = chart.candles || []
            for (let j = chart._from; j <= chart._to && j < cs.length; ++j) {
                const c = cs[j]
                if (!c) continue
                const cLo = Number(c.low !== undefined ? c.low : c.close)
                const cHi = Number(c.high !== undefined ? c.high : c.close)
                if (isFinite(cLo) && cLo < lo) lo = cLo
                if (isFinite(cHi) && cHi > hi) hi = cHi
            }
            if (chart.refLines && chart.refLines.length > 0) {
                const rls = chart.refLines
                for (let k = 0; k < rls.length; ++k) {
                    const rv = Number(rls[k].value)
                    if (isFinite(rv) && rv > 0) {
                        if (rv < lo) lo = rv
                        if (rv > hi) hi = rv
                    }
                }
            }
            if (!isFinite(lo) || !isFinite(hi))
                return { lo: 0, hi: 1 }
            if (lo === hi)
                return { lo: lo * 0.99, hi: hi * 1.01 }
            const pad = (hi - lo) * 0.04
            return { lo: Math.max(0, lo - pad), hi: hi + pad }
        }
        if (chart.isDailyBarMode) {
            const db = chart.dailyBars || []
            lo = 0
            hi = 0
            for (let j = chart._from; j <= chart._to && j < db.length; ++j) {
                const v = Number(db[j])
                if (!isFinite(v)) continue
                if (v < lo) lo = v
                if (v > hi) hi = v
            }
            if (lo === hi)
                return { lo: -1, hi: 1 }
            const pad = (hi - lo) * 0.08
            return { lo: lo - pad, hi: hi + pad }
        }
        const rows = chart.visibleSeries
        for (let i = 0; i < rows.length; ++i) {
            const vs = chart._valuesForRow(rows[i], i)
            for (let j = chart._from; j <= chart._to && j < vs.length; ++j) {
                const v = vs[j]
                if (!isFinite(v))
                    continue
                if (v < lo) lo = v
                if (v > hi) hi = v
            }
        }
        // 高低价带纳入范围（仅在非归一化模式下）
        if (!chart.normalize && !chart.relativePct && chart.priceBand && chart.priceBand.length > 0) {
            const pb = chart.priceBand
            for (let j = chart._from; j <= chart._to && j < pb.length; ++j) {
                const b = pb[j]
                if (!b) continue
                if (b.lo !== undefined && b.lo !== null && b.lo > 0 && b.lo < lo) lo = Number(b.lo)
                if (b.hi !== undefined && b.hi !== null && b.hi > hi) hi = Number(b.hi)
            }
        }
        // 参考线纳入范围（仅在非相对模式下，避免异常值拉偏）
        if (!chart.relativePct && !chart.normalize && chart.refLines && chart.refLines.length > 0) {
            const rls = chart.refLines
            for (let k = 0; k < rls.length; ++k) {
                const rv = Number(rls[k].value)
                if (isFinite(rv) && rv > 0) {
                    if (rv < lo) lo = rv
                    if (rv > hi) hi = rv
                }
            }
        }
        if (chart.relativePct) {
            if (isFinite(lo) && lo > 0) lo = 0
            if (isFinite(hi) && hi < 0) hi = 0
        }
        if (!isFinite(lo) || !isFinite(hi))
            return { lo: 0, hi: 1 }
        if (lo === hi)
            return { lo: lo - 1, hi: hi + 1 }
        return { lo: lo, hi: hi }
    }

    function axisFor(lo, hi, maxTicks) {
        const span = hi - lo
        const raw = span / Math.max(2, maxTicks || 4)
        const mag = Math.pow(10, Math.floor(Math.log(Math.max(1e-12, raw)) / Math.LN10))
        const norm = raw / mag
        const step = (norm <= 1 ? 1 : (norm <= 2 ? 2 : (norm <= 5 ? 5 : 10))) * mag
        const niceLo = Math.floor(lo / step) * step
        const niceHi = Math.ceil(hi / step) * step
        const asPct = (chart.relativePct || chart.isDailyBarMode) && !chart.isCandleMode
        const ticks = []
        for (let v = niceLo; v <= niceHi + step / 2; v += step) {
            ticks.push({
                raw: v,
                pos: (v - niceLo) / Math.max(1e-9, niceHi - niceLo),
                label: asPct ? ((v > 0 ? "+" : "") + v.toFixed(1) + "%") : chart.formatValue(v)
            })
        }
        return { lo: niceLo, hi: niceHi, step: step, ticks: ticks }
    }

    function formatValue(v) {
        if (!isFinite(v))
            return "—"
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

    function _fmtPct(v) {
        if (!isFinite(v))
            return "—"
        return (v >= 0 ? "+" : "") + v.toFixed(2) + "%"
    }

    function yOfValue(v) {
        const axis = chart._axis
        return (1 - (v - axis.lo) / Math.max(1e-9, axis.hi - axis.lo)) * chart.mainPlotH
    }

    function xOf(index) {
        return ((index - chart._from) / Math.max(1, chart._span)) * chart.plotW
    }

    function indexAt(x) {
        const ratio = Math.max(0, Math.min(1, x / Math.max(1, chart.plotW)))
        return Math.round(chart._from + ratio * chart._span)
    }

    function pixelsOf(row, axis) {
        const points = []
        const vs = chart._valuesForRow(row, undefined)
        if (vs.length === 0)
            return points
        for (let i = chart._from; i <= chart._to && i < vs.length; ++i) {
            const px = chart.xOf(i)
            const py = (1 - (vs[i] - axis.lo) / Math.max(1e-9, axis.hi - axis.lo)) * chart.mainPlotH
            points.push(Qt.point(px, py))
        }
        return points
    }

    function _maPixels(vs, win) {
        const pts = []
        if (!vs || vs.length === 0)
            return pts
        const axis = chart._axis
        for (let i = chart._from; i <= chart._to && i < vs.length; ++i) {
            let sum = 0
            let cnt = 0
            const s = Math.max(0, i - win + 1)
            for (let j = s; j <= i; ++j) {
                sum += vs[j]
                cnt++
            }
            const avg = cnt > 0 ? sum / cnt : vs[i]
            pts.push(Qt.point(chart.xOf(i), (1 - (avg - axis.lo) / Math.max(1e-9, axis.hi - axis.lo)) * chart.mainPlotH))
        }
        return pts
    }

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

    function applyView(start, count) {
        const n = Math.max(7, Math.min(Math.max(1, chart._pointCount), Math.round(count)))
        const s = Math.max(0, Math.min(chart._lastIndex - n + 1, Math.round(start)))
        chart.viewFrom = s
        chart.viewTo = s + n - 1
        chart.viewChanged(chart.viewFrom, chart.viewTo)
    }

    function zoomIn() {
        const count = chart._pointCount
        if (count <= 7)
            return
        const cur = chart._to - chart._from + 1
        const target = Math.max(7, Math.round(cur * 0.72))
        if (target === cur)
            return
        const center = chart._from + (cur - 1) / 2
        chart.applyView(center - (target - 1) / 2, target)
    }

    function zoomOut() {
        const count = chart._pointCount
        if (count <= 1)
            return
        const cur = chart._to - chart._from + 1
        const target = Math.min(count, Math.round(cur * 1.38))
        if (target === cur)
            return
        const center = chart._from + (cur - 1) / 2
        chart.applyView(center - (target - 1) / 2, target)
    }

    function resetView() {
        chart.viewFrom = 0
        chart.viewTo = -1
        chart.viewChanged(0, chart._lastIndex)
    }

    function clearSelection() {
        chart.selectFrom = -1
        chart.selectTo = -1
    }

    function _labelAt(idx) {
        if (idx < 0)
            return ""
        if (chart.xLabels && idx < chart.xLabels.length && chart.xLabels[idx])
            return String(chart.xLabels[idx])
        if (chart.isCandleMode) {
            const cs = chart.candles || []
            if (idx < cs.length && cs[idx] && cs[idx].date) {
                const d = String(cs[idx].date)
                return d.length >= 10 && d[4] === "-" ? d.slice(5) : d
            }
        }
        return ""
    }

    readonly property var _range: _valueRange()
    readonly property var _axis: axisFor(_range.lo, _range.hi, 4)
    readonly property var _xTicks: chart.hasData ? chart.xTickIndexes(chart._pointCount) : []

    // ── K 线收盘价数组（供 MA5 / MA10 / MA20 计算）────────────
    readonly property var _candleCloses: {
        if (!chart.isCandleMode)
            return []
        const cs = chart.candles || []
        const out = []
        for (let i = 0; i < cs.length; ++i)
            out.push(Number(cs[i] ? (cs[i].close !== undefined ? cs[i].close : 0) : 0))
        return out
    }

    // ── K 线批量 SVG Path（仅 2 个 ShapePath：红涨 + 绿跌）──────
    readonly property var _candlePaths: {
        if (!chart.isCandleMode || chart.plotW <= 0 || chart.mainPlotH <= 0)
            return { up: "", down: "" }
        const cs = chart.candles || []
        const start = chart._from
        const end = Math.min(chart._to, cs.length - 1)
        const n = end - start + 1
        if (n <= 0)
            return { up: "", down: "" }
        const slotW = chart.plotW / Math.max(1, n)
        const halfBody = Math.max(1.0, Math.min(7.0, slotW * 0.36))
        let upD = ""
        let downD = ""
        for (let i = start; i <= end; ++i) {
            const c = cs[i]
            if (!c) continue
            const op = Number(c.open !== undefined ? c.open : c.close)
            const cl = Number(c.close !== undefined ? c.close : op)
            const hi = Number(c.high !== undefined ? c.high : Math.max(op, cl))
            const lo = Number(c.low !== undefined ? c.low : Math.min(op, cl))
            if (!isFinite(op) || !isFinite(cl)) continue
            const cx = chart.xOf(i)
            const yHi = chart.yOfValue(hi)
            const yLo = chart.yOfValue(lo)
            const yOp = chart.yOfValue(op)
            const yCl = chart.yOfValue(cl)
            let yTop = Math.min(yOp, yCl)
            let yBot = Math.max(yOp, yCl)
            if (yBot - yTop < 1.5) {
                const mid = (yTop + yBot) / 2
                yTop = mid - 0.75
                yBot = mid + 0.75
            }
            const seg = "M" + cx.toFixed(1) + "," + yHi.toFixed(1)
                      + "L" + cx.toFixed(1) + "," + yLo.toFixed(1)
                      + "M" + (cx - halfBody).toFixed(1) + "," + yTop.toFixed(1)
                      + "L" + (cx + halfBody).toFixed(1) + "," + yTop.toFixed(1)
                      + "L" + (cx + halfBody).toFixed(1) + "," + yBot.toFixed(1)
                      + "L" + (cx - halfBody).toFixed(1) + "," + yBot.toFixed(1) + "Z"
            if (cl >= op) upD += seg
            else downD += seg
        }
        return { up: upD, down: downD }
    }

    // ── K 线红绿成交量副图 SVG Path（2 个 ShapePath）──────────
    readonly property var _candleVolPaths: {
        if (!chart.isCandleMode || !chart.hasCandleVolume || chart.volH <= 0 || chart.plotW <= 0)
            return { up: "", down: "", barW: 1 }
        const cs = chart.candles || []
        const start = chart._from
        const end = Math.min(chart._to, cs.length - 1)
        const n = end - start + 1
        if (n <= 0)
            return { up: "", down: "", barW: 1 }
        let maxV = 0
        for (let i = start; i <= end; ++i) {
            const v = Number(cs[i] ? (cs[i].volume || 0) : 0)
            if (isFinite(v) && v > maxV) maxV = v
        }
        if (maxV <= 0)
            return { up: "", down: "", barW: 1 }
        const slotW = chart.plotW / Math.max(1, n)
        const barW = Math.max(1.0, Math.min(10.0, slotW * 0.65))
        const yBase = chart.volTop + chart.volH
        let upD = ""
        let downD = ""
        for (let i = start; i <= end; ++i) {
            const c = cs[i]
            if (!c) continue
            const v = Number(c.volume || 0)
            if (!isFinite(v) || v <= 0) continue
            const h = Math.max(1.0, (v / maxV) * chart.volH)
            const x = chart.xOf(i)
            const seg = "M" + x.toFixed(1) + "," + yBase.toFixed(1) + "L" + x.toFixed(1) + "," + (yBase - h).toFixed(1)
            const op = Number(c.open !== undefined ? c.open : c.close)
            const cl = Number(c.close !== undefined ? c.close : op)
            if (cl >= op) upD += seg
            else downD += seg
        }
        return { up: upD, down: downD, barW: barW }
    }

    // ── 每日涨跌幅柱状图 SVG Path（2 个 ShapePath：0% 线上下）──
    readonly property var _dailyBarPaths: {
        if (!chart.isDailyBarMode || chart.plotW <= 0 || chart.mainPlotH <= 0)
            return { up: "", down: "" }
        const db = chart.dailyBars || []
        const start = chart._from
        const end = Math.min(chart._to, db.length - 1)
        const n = end - start + 1
        if (n <= 0)
            return { up: "", down: "" }
        const slotW = chart.plotW / Math.max(1, n)
        const halfW = Math.max(1.0, Math.min(8.0, slotW * 0.34))
        const y0 = chart.yOfValue(0)
        let upD = ""
        let downD = ""
        for (let i = start; i <= end; ++i) {
            const v = Number(db[i])
            if (!isFinite(v) || v === 0) continue
            const cx = chart.xOf(i)
            const y1 = chart.yOfValue(v)
            const yTop = Math.min(y0, y1)
            const yBot = Math.max(y0, y1)
            const seg = "M" + (cx - halfW).toFixed(1) + "," + yTop.toFixed(1)
                      + "L" + (cx + halfW).toFixed(1) + "," + yTop.toFixed(1)
                      + "L" + (cx + halfW).toFixed(1) + "," + yBot.toFixed(1)
                      + "L" + (cx - halfW).toFixed(1) + "," + yBot.toFixed(1) + "Z"
            if (v > 0) upD += seg
            else downD += seg
        }
        return { up: upD, down: downD }
    }

    // ── 剪刀差填充 SVG Path（分正/负两个 PathSvg，交叉点线性插值）──
    readonly property var _spreadPaths: {
        const pair = chart.spreadPair || []
        const allSeries = chart.series || []
        if (pair.length !== 2 || allSeries.length < 2)
            return { pos: "", neg: "" }
        const i0 = Number(pair[0])
        const i1 = Number(pair[1])
        if (i0 < 0 || i1 < 0 || i0 >= allSeries.length || i1 >= allSeries.length)
            return { pos: "", neg: "" }
        const s0 = allSeries[i0]
        const s1 = allSeries[i1]
        if (chart.isHidden(s0.label, i0) || chart.isHidden(s1.label, i1))
            return { pos: "", neg: "" }
        const v0 = chart._valuesForRow(s0, i0)
        const v1 = chart._valuesForRow(s1, i1)
        const start = chart._from
        const end = Math.min(chart._to, v0.length - 1, v1.length - 1)
        if (end <= start)
            return { pos: "", neg: "" }

        let posD = ""
        let negD = ""

        function addQuad(xA, y0A, y1A, xB, y0B, y1B, isPos) {
            const seg = "M" + xA.toFixed(1) + "," + y0A.toFixed(1)
                      + "L" + xB.toFixed(1) + "," + y0B.toFixed(1)
                      + "L" + xB.toFixed(1) + "," + y1B.toFixed(1)
                      + "L" + xA.toFixed(1) + "," + y1A.toFixed(1) + "Z"
            if (isPos) posD += seg
            else negD += seg
        }

        for (let i = start; i < end; ++i) {
            const xA = chart.xOf(i)
            const xB = chart.xOf(i + 1)
            const a0 = v0[i], a1 = v1[i]
            const b0 = v0[i + 1], b1 = v1[i + 1]
            const dA = a0 - a1
            const dB = b0 - b1
            if ((dA >= 0 && dB >= 0) || (dA <= 0 && dB <= 0)) {
                addQuad(xA, chart.yOfValue(a0), chart.yOfValue(a1),
                        xB, chart.yOfValue(b0), chart.yOfValue(b1), (dA + dB) >= 0)
            } else {
                const t = dA / (dA - dB)
                const xC = xA + t * (xB - xA)
                const yC = chart.yOfValue(a0 + t * (b0 - a0))
                addQuad(xA, chart.yOfValue(a0), chart.yOfValue(a1), xC, yC, yC, dA >= 0)
                addQuad(xC, yC, yC, xB, chart.yOfValue(b0), chart.yOfValue(b1), dB >= 0)
            }
        }
        return { pos: posD, neg: negD }
    }

    // ── 单物品高低价带 SVG Path ────────────────────────────────
    readonly property string _bandPath: {
        const pb = chart.priceBand || []
        if (pb.length === 0 || chart.normalize || chart.relativePct)
            return ""
        const start = chart._from
        const end = Math.min(chart._to, pb.length - 1)
        if (end <= start)
            return ""
        const hiPts = []
        const loPts = []
        for (let i = start; i <= end; ++i) {
            const b = pb[i]
            if (!b || b.hi === undefined || b.lo === undefined)
                continue
            const px = chart.xOf(i)
            hiPts.push(px.toFixed(1) + "," + chart.yOfValue(Number(b.hi)).toFixed(1))
            loPts.push(px.toFixed(1) + "," + chart.yOfValue(Number(b.lo)).toFixed(1))
        }
        if (hiPts.length < 2)
            return ""
        return "M" + hiPts.join("L") + "L" + loPts.reverse().join("L") + "Z"
    }

    // ── 底部成交量柱状图（单个 Shape/ShapePath，自动降采样 ≤90 桶）──
    readonly property var _volumeGeom: {
        const vb = chart.volumeBars || []
        if (!chart.hasVolume || chart.volH <= 0 || chart.plotW <= 0)
            return { path: "", barW: 1, maxVal: 0 }
        const start = chart._from
        const end = Math.min(chart._to, vb.length - 1)
        if (end < start)
            return { path: "", barW: 1, maxVal: 0 }
        const n = end - start + 1
        const maxBuckets = 90
        const buckets = Math.min(maxBuckets, n)
        const vals = []
        let maxV = 0
        for (let b = 0; b < buckets; ++b) {
            const i0 = start + Math.floor(b * n / buckets)
            const i1 = Math.max(i0 + 1, start + Math.floor((b + 1) * n / buckets))
            let sum = 0
            let cnt = 0
            for (let i = i0; i < i1 && i <= end; ++i) {
                const v = Number(vb[i] || 0)
                if (isFinite(v) && v > 0) sum += v
                cnt++
            }
            const avg = cnt > 0 ? sum / cnt : 0
            vals.push(avg)
            if (avg > maxV) maxV = avg
        }
        if (maxV <= 0)
            return { path: "", barW: 1, maxVal: 0 }
        const slotW = chart.plotW / Math.max(1, buckets)
        const barW = Math.max(1, Math.min(10, slotW * 0.65))
        const yBase = chart.volTop + chart.volH
        let d = ""
        for (let b = 0; b < buckets; ++b) {
            if (vals[b] <= 0)
                continue
            const h = Math.max(1, (vals[b] / maxV) * chart.volH)
            const x = (b + 0.5) * slotW
            d += "M" + x.toFixed(1) + "," + yBase.toFixed(1) + "L" + x.toFixed(1) + "," + (yBase - h).toFixed(1)
        }
        return { path: d, barW: barW, maxVal: maxV }
    }

    // ── 拖拽选区统计卡片数据 ──────────────────────────────────
    readonly property var _rangeSummary: {
        if (chart.selectFrom < 0 || chart.selectTo < 0 || !chart.hasData)
            return null
        const s = Math.max(0, Math.min(chart.selectFrom, chart.selectTo))
        const e = Math.max(s, Math.min(chart._lastIndex, Math.max(chart.selectFrom, chart.selectTo)))
        if (e <= s)
            return null
        const firstSeries = chart.visibleSeries.length > 0 ? chart.visibleSeries[0] : null
        let pctChg = 0
        let maxDD = 0
        let summaryLabel = firstSeries ? firstSeries.label : ""
        if (chart.isCandleMode && chart.candles && chart.candles.length > e) {
            const cs = chart.candles
            const cStart = cs[s]
            const cEnd = cs[e]
            const _rawOpen = cStart ? Number(cStart.open) : 0; const vStart = (isFinite(_rawOpen) && _rawOpen > 0) ? _rawOpen : Number(cStart ? cStart.close : 0)
            const vEnd = Number(cEnd && cEnd.close !== undefined ? cEnd.close : (cEnd ? cEnd.open : 0))
            pctChg = vStart > 0 ? ((vEnd / vStart - 1.0) * 100.0) : 0
            let peak = vStart
            for (let i = s; i <= e; ++i) {
                const c = cs[i]
                if (!c) continue
                const hi = Number(c.high !== undefined ? c.high : (c.close !== undefined ? c.close : c.open))
                const lo = Number(c.low !== undefined ? c.low : (c.close !== undefined ? c.close : c.open))
                if (hi > peak) peak = hi
                if (peak > 0 && lo > 0) {
                    const dd = (lo / peak - 1.0) * 100.0
                    if (dd < maxDD) maxDD = dd
                }
            }
            if (!summaryLabel) summaryLabel = qsTr("K线")
        } else if (firstSeries && firstSeries.points && firstSeries.points.length > e) {
            const pts = firstSeries.points
            const vStart = Number(pts[s].y)
            const vEnd = Number(pts[e].y)
            pctChg = vStart ? ((vEnd / vStart - 1.0) * 100.0) : 0
            let peak = vStart
            for (let i = s; i <= e; ++i) {
                const v = Number(pts[i].y)
                if (v > peak) peak = v
                if (peak > 0) {
                    const dd = (v / peak - 1.0) * 100.0
                    if (dd < maxDD) maxDD = dd
                }
            }
        }
        let avgVol = -1
        const vb = chart.volumeBars || []
        if (vb.length > 0) {
            let sum = 0, cnt = 0
            for (let i = s; i <= e && i < vb.length; ++i) {
                sum += Number(vb[i] || 0)
                cnt++
            }
            if (cnt > 0) avgVol = sum / cnt
        }
        const fromLabel = (chart.xLabels && s < chart.xLabels.length) ? chart.xLabels[s] : String(s)
        const toLabel = (chart.xLabels && e < chart.xLabels.length) ? chart.xLabels[e] : String(e)
        return {
            from: s,
            to: e,
            days: e - s + 1,
            fromLabel: fromLabel,
            toLabel: toLabel,
            label: summaryLabel,
            pctChg: pctChg,
            maxDrawdown: maxDD,
            avgVolume: avgVol
        }
    }

    // ── 右侧最新值气泡（避免过多重叠）──────────────────────────
    readonly property var _latestBadges: {
        if (chart.isCandleMode) {
            const cs = chart.candles || []
            if (cs.length === 0) return []
            const idx = Math.min(chart._to, cs.length - 1)
            const c = cs[idx]
            if (!c) return []
            const op = Number(c.open !== undefined ? c.open : c.close)
            const cl = Number(c.close !== undefined ? c.close : op)
            return [{
                label: "收盘",
                color: cl >= op ? chart.upColor : chart.downColor,
                y: chart.yOfValue(cl),
                text: chart.formatValue(cl)
            }]
        }
        if (chart.isDailyBarMode) {
            const db = chart.dailyBars || []
            if (db.length === 0) return []
            const idx = Math.min(chart._to, db.length - 1)
            const v = Number(db[idx] || 0)
            return [{
                label: "日涨跌",
                color: v >= 0 ? chart.upColor : chart.downColor,
                y: chart.yOfValue(v),
                text: (v > 0 ? "+" : "") + v.toFixed(1) + "%"
            }]
        }
        const rows = chart.visibleSeries
        const items = []
        for (let i = 0; i < rows.length; ++i) {
            const vs = chart._valuesForRow(rows[i], i)
            if (vs.length === 0) continue
            const idx = Math.min(chart._to, vs.length - 1)
            const v = vs[idx]
            items.push({
                label: rows[i].label,
                color: rows[i].color,
                y: chart.yOfValue(v),
                text: chart.relativePct ? ((v > 0 ? "+" : "") + v.toFixed(1) + "%") : chart.formatValue(v)
            })
        }
        items.sort(function (a, b) { return a.y - b.y })
        const minGap = Math.max(14, chart.fntSmall + 4)
        for (let i = 1; i < items.length; ++i) {
            if (items[i].y - items[i - 1].y < minGap)
                items[i].y = items[i - 1].y + minGap
        }
        return items
    }

    readonly property real _tipAnchorY: {
        if (chart.isCandleMode) {
            const cs = chart.candles || []
            if (chart.activeIndex >= chart._from && chart.activeIndex <= chart._to && chart.activeIndex < cs.length) {
                const c = cs[chart.activeIndex]
                if (c && c.close !== undefined)
                    return chart.yOfValue(Number(c.close))
            }
            return chart.mainPlotH / 2
        }
        if (chart.isDailyBarMode) {
            const db = chart.dailyBars || []
            if (chart.activeIndex >= chart._from && chart.activeIndex <= chart._to && chart.activeIndex < db.length)
                return chart.yOfValue(Number(db[chart.activeIndex] || 0))
            return chart.yOfValue(0)
        }
        const rows = chart.visibleSeries
        let best = Number.POSITIVE_INFINITY
        for (let i = 0; i < rows.length; ++i) {
            const vs = chart._valuesForRow(rows[i], i)
            if (chart.activeIndex < chart._from || chart.activeIndex > chart._to
                || chart.activeIndex >= vs.length)
                continue
            const y = chart.yOfValue(vs[chart.activeIndex])
            if (y < best) best = y
        }
        return isFinite(best) ? best : 0
    }

    // ── 边框背景 ──────────────────────────────────────────────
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

    // ── 主绘图层（静态网格 + 填充带 + 折线 + 成交量）──────────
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

        // 横向网格线
        Repeater {
            model: chart.hasData ? chart._axis.ticks : []

            Rectangle {
                required property var modelData
                x: 0
                y: (1 - modelData.pos) * chart.mainPlotH
                width: plotBox.width
                height: 1
                color: Theme.border
                opacity: 0.45
            }
        }

        // relativePct / dailyBarMode 0% 虚线基准线
        Shape {
            anchors.fill: parent
            visible: (chart.relativePct || chart.isDailyBarMode) && chart._axis.lo <= 0 && chart._axis.hi >= 0
            ShapePath {
                strokeColor: Theme.textSecondary
                strokeWidth: 1
                strokeStyle: ShapePath.DashLine
                fillColor: "transparent"
                startX: 0
                startY: chart.yOfValue(0)
                PathLine { x: plotBox.width; y: chart.yOfValue(0) }
            }
        }

        // 水平参考线（例如买一/卖一挂单价）
        Repeater {
            model: chart.hasData ? (chart.refLines || []) : []

            Shape {
                required property var modelData
                anchors.fill: parent
                visible: isFinite(Number(modelData.value))

                ShapePath {
                    strokeColor: modelData.color || Theme.textSecondary
                    strokeWidth: 1
                    strokeStyle: ShapePath.DashLine
                    fillColor: "transparent"
                    startX: 0
                    startY: chart.yOfValue(Number(modelData.value))
                    PathLine { x: plotBox.width; y: chart.yOfValue(Number(modelData.value)) }
                }
            }
        }

        // 单物品高低价带（单个 ShapePath）
        Shape {
            anchors.fill: parent
            visible: !chart.isCandleMode && !chart.isDailyBarMode && chart._bandPath !== ""
            ShapePath {
                strokeColor: "transparent"
                fillColor: Theme.primary
                fillRule: ShapePath.OddEvenFill
                PathSvg { path: chart._bandPath }
            }
            opacity: 0.14
        }

        // 剪刀差填充（正/负各一个 ShapePath）
        Shape {
            anchors.fill: parent
            visible: !chart.isCandleMode && !chart.isDailyBarMode
                     && (chart._spreadPaths.pos !== "" || chart._spreadPaths.neg !== "")
            ShapePath {
                strokeColor: "transparent"
                fillColor: chart.spreadPosColor
                PathSvg { path: chart._spreadPaths.pos }
            }
            ShapePath {
                strokeColor: "transparent"
                fillColor: chart.spreadNegColor
                PathSvg { path: chart._spreadPaths.neg }
            }
        }

        // 成交量柱状图（普通模式：单个 Shape / ShapePath，ZERO Repeater）
        Shape {
            objectName: "flineVolumeShape"
            anchors.fill: parent
            visible: !chart.isCandleMode && chart.hasVolume && chart._volumeGeom.path !== ""
            ShapePath {
                strokeColor: Theme.accentCyan
                strokeWidth: chart._volumeGeom.barW
                capStyle: ShapePath.FlatCap
                fillColor: "transparent"
                PathSvg { path: chart._volumeGeom.path }
            }
            opacity: 0.42
        }

        // K 线红绿成交量副图（2 个批量 ShapePath：upVolPath / downVolPath）
        Shape {
            objectName: "flineCandleVolumeShape"
            anchors.fill: parent
            visible: chart.isCandleMode && chart.hasCandleVolume
                     && (chart._candleVolPaths.up !== "" || chart._candleVolPaths.down !== "")
            opacity: 0.55
            ShapePath {
                strokeColor: chart.upColor
                strokeWidth: chart._candleVolPaths.barW
                capStyle: ShapePath.FlatCap
                fillColor: "transparent"
                PathSvg { path: chart._candleVolPaths.up }
            }
            ShapePath {
                strokeColor: chart.downColor
                strokeWidth: chart._candleVolPaths.barW
                capStyle: ShapePath.FlatCap
                fillColor: "transparent"
                PathSvg { path: chart._candleVolPaths.down }
            }
        }

        // 成交量分隔线
        Rectangle {
            visible: chart.hasVolume
            x: 0
            y: chart.mainPlotH + Math.floor(chart.volGap / 2)
            width: plotBox.width
            height: 1
            color: Theme.border
            opacity: 0.4
        }

        // 每日涨跌幅柱状图（2 个批量 ShapePath：红涨在 0% 上方，绿跌在 0% 下方）
        Shape {
            objectName: "flineDailyBarsShape"
            anchors.fill: parent
            visible: chart.isDailyBarMode
                     && (chart._dailyBarPaths.up !== "" || chart._dailyBarPaths.down !== "")
            opacity: 0.85
            ShapePath {
                strokeColor: "transparent"
                fillColor: chart.upColor
                PathSvg { path: chart._dailyBarPaths.up }
            }
            ShapePath {
                strokeColor: "transparent"
                fillColor: chart.downColor
                PathSvg { path: chart._dailyBarPaths.down }
            }
        }

        // 每日涨跌幅模式：可选 7 日均线趋势叠加
        Shape {
            anchors.fill: parent
            antialiasing: true
            visible: chart.isDailyBarMode && chart.showMa7Overlay
            opacity: 0.9
            ShapePath {
                strokeColor: "#f59e0b"
                strokeWidth: 1.5
                fillColor: "transparent"
                capStyle: ShapePath.RoundCap
                joinStyle: ShapePath.RoundJoin
                PathPolyline {
                    path: chart.isDailyBarMode ? chart._maPixels(chart.dailyBars || [], 7) : []
                }
            }
        }

        // K 线蜡烛图（2 个批量 ShapePath：红涨影线+实体，绿跌影线+实体）
        Shape {
            objectName: "flineCandleShape"
            anchors.fill: parent
            visible: chart.isCandleMode
                     && (chart._candlePaths.up !== "" || chart._candlePaths.down !== "")
            ShapePath {
                strokeColor: chart.upColor
                strokeWidth: 1
                fillColor: chart.upColor
                PathSvg { path: chart._candlePaths.up }
            }
            ShapePath {
                strokeColor: chart.downColor
                strokeWidth: 1
                fillColor: chart.downColor
                PathSvg { path: chart._candlePaths.down }
            }
        }

        // K 线 MA5 叠加
        Shape {
            anchors.fill: parent
            antialiasing: true
            visible: chart.isCandleMode && chart.showMa5
            opacity: 0.9
            ShapePath {
                strokeColor: "#f59e0b"
                strokeWidth: 1.2
                fillColor: "transparent"
                PathPolyline { path: chart.isCandleMode ? chart._maPixels(chart._candleCloses, 5) : [] }
            }
        }

        // K 线 MA10 叠加
        Shape {
            anchors.fill: parent
            antialiasing: true
            visible: chart.isCandleMode && chart.showMa10
            opacity: 0.9
            ShapePath {
                strokeColor: "#38bdf8"
                strokeWidth: 1.2
                fillColor: "transparent"
                PathPolyline { path: chart.isCandleMode ? chart._maPixels(chart._candleCloses, 10) : [] }
            }
        }

        // K 线 MA20 叠加
        Shape {
            anchors.fill: parent
            antialiasing: true
            visible: chart.isCandleMode && chart.showMa20
            opacity: 0.9
            ShapePath {
                strokeColor: "#a855f7"
                strokeWidth: 1.2
                fillColor: "transparent"
                PathPolyline { path: chart.isCandleMode ? chart._maPixels(chart._candleCloses, 20) : [] }
            }
        }

        // 原始折线（倒序声明让第一条压在最上；仅在非 K 线/非柱状图模式）
        Repeater {
            model: (chart.hasData && !chart.isCandleMode && !chart.isDailyBarMode)
                   ? chart.visibleSeries.slice().reverse() : []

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

        // MA7 虚线叠加（不替换原始线）
        Repeater {
            model: (chart.hasData && !chart.isCandleMode && !chart.isDailyBarMode && chart.showMa7Overlay)
                   ? chart.visibleSeries : []

            Shape {
                required property var modelData
                anchors.fill: parent
                antialiasing: true
                opacity: 0.72

                ShapePath {
                    strokeColor: modelData.color
                    strokeWidth: 1.2
                    strokeStyle: ShapePath.DashLine
                    dashPattern: [4, 3]
                    fillColor: "transparent"
                    PathPolyline {
                        path: chart._maPixels(chart.valuesOf(modelData), 7)
                    }
                }
            }
        }

        // MA30 虚线叠加（不替换原始线）
        Repeater {
            model: (chart.hasData && !chart.isCandleMode && !chart.isDailyBarMode && chart.showMa30Overlay)
                   ? chart.visibleSeries : []

            Shape {
                required property var modelData
                anchors.fill: parent
                antialiasing: true
                opacity: 0.65

                ShapePath {
                    strokeColor: modelData.color
                    strokeWidth: 1.2
                    strokeStyle: ShapePath.DotLine
                    fillColor: "transparent"
                    PathPolyline {
                        path: chart._maPixels(chart.valuesOf(modelData), 30)
                    }
                }
            }
        }

        // ── 指针交互处理器 ──────────────────────────────────────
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

        Rectangle {
            objectName: "flineSelection"
            visible: chart.selectFrom >= 0 && chart.selectTo >= 0
            x: Math.min(chart.xOf(chart.selectFrom), chart.xOf(chart.selectTo))
            width: Math.max(1, Math.abs(chart.xOf(chart.selectTo) - chart.xOf(chart.selectFrom)))
            height: plotBox.height
            color: Theme.primary
            opacity: 0.14
        }

        WheelHandler {
            objectName: "flineZoomWheel"
            enabled: chart.zoomable && chart.hasData
            acceptedModifiers: Qt.ControlModifier
            onWheel: (event) => {
                if (!(event.modifiers & Qt.ControlModifier)) {
                    event.accepted = false
                    return
                }
                const count = chart._pointCount
                if (count <= 1)
                    return
                const cur = chart._to - chart._from + 1
                const ratio = Math.max(0, Math.min(1, event.x / Math.max(1, chart.plotW)))
                const target = Math.max(7, Math.min(count,
                                                 Math.round(cur * (event.angleDelta.y > 0 ? 0.8 : 1.25))))
                event.accepted = true
                if (target === cur)
                    return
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
                const shift = Math.round(-dx / Math.max(1, chart.plotW) * baseSpan)
                const start = Math.max(0, Math.min(chart._lastIndex - baseSpan + 1, baseFrom + shift))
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
    }

    // ── 独立动态覆盖层（十字线、坐标徽章、最新值徽章、悬浮提示、区间卡）──
    Item {
        id: overlayLayer
        objectName: "flineOverlayLayer"
        anchors.fill: parent
        z: 10
        visible: chart.hasData

        // 竖向十字线
        Rectangle {
            objectName: "flineCrosshair"
            visible: chart._pointCount > 1 && chart.activeIndex >= chart._from
                     && chart.activeIndex <= chart._to
            x: chart.padL + chart.xOf(chart.activeIndex)
            y: chart.padT
            width: chart.pinnedIndex >= 0 ? 2 : 1
            height: chart.plotH
            color: chart.pinnedIndex >= 0 ? Theme.primary : Theme.textSecondary
            opacity: chart.pinnedIndex >= 0 ? 1.0 : 0.65
        }

        // 横向十字线
        Rectangle {
            visible: chart._pointCount > 1 && chart.activeIndex >= chart._from
                     && chart.activeIndex <= chart._to
            x: chart.padL
            y: chart.padT + chart._tipAnchorY
            width: chart.plotW
            height: 1
            color: Theme.textSecondary
            opacity: 0.35
        }

        // 活跃 X 序号上的圆点
        Repeater {
            model: (!chart.isCandleMode && !chart.isDailyBarMode && chart.activeIndex >= 0) ? chart.visibleSeries : []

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
                x: chart.padL + chart.xOf(chart.activeIndex) - width / 2
                y: chart.padT + chart.yOfValue(_vals[chart.activeIndex]) - height / 2
            }
        }

        // 右侧参考线标签
        Repeater {
            model: chart.refLines || []

            Text {
                required property var modelData
                visible: isFinite(Number(modelData.value))
                x: chart.padL + chart.plotW + 4
                y: chart.padT + chart.yOfValue(Number(modelData.value)) - height / 2
                width: chart.padR - 6
                text: modelData.label || chart.formatValue(Number(modelData.value))
                color: modelData.color || Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: Math.max(9, chart.fntSmall - 1)
                elide: Text.ElideRight
            }
        }

        // 右侧最新值徽章
        Repeater {
            model: chart._latestBadges

            Rectangle {
                required property var modelData
                x: chart.padL + chart.plotW + 3
                y: Math.max(chart.padT, Math.min(chart.padT + chart.mainPlotH - height, modelData.y - height / 2))
                width: Math.min(chart.padR - 5, badgeTxt.implicitWidth + 8)
                height: badgeTxt.implicitHeight + 2
                radius: 2
                color: Theme.bgSurfaceLight
                border.width: 1
                border.color: modelData.color
                visible: chart.padR >= 40

                Text {
                    id: badgeTxt
                    anchors.centerIn: parent
                    text: modelData.text
                    color: modelData.color
                    font.family: Theme.fontFamily
                    font.pixelSize: Math.max(9, chart.fntSmall - 1)
                }
            }
        }

        // Y 轴悬停值徽章
        Rectangle {
            visible: chart.activeIndex >= chart._from && chart.activeIndex <= chart._to
                     && (chart.isCandleMode || chart.isDailyBarMode || chart.visibleSeries.length > 0)
            x: 2
            width: chart.padL - 6
            height: yBadgeTxt.implicitHeight + 4
            y: Math.max(chart.padT, Math.min(chart.padT + chart.mainPlotH - height,
                                             chart.padT + chart._tipAnchorY - height / 2))
            radius: 2
            color: Theme.primary

            Text {
                id: yBadgeTxt
                anchors.centerIn: parent
                text: {
                    if (chart.isCandleMode) {
                        const cs = chart.candles || []
                        const c = (chart.activeIndex >= 0 && chart.activeIndex < cs.length) ? cs[chart.activeIndex] : null
                        return c && c.close !== undefined ? chart.formatValue(Number(c.close)) : ""
                    }
                    if (chart.isDailyBarMode) {
                        const db = chart.dailyBars || []
                        if (chart.activeIndex < 0 || chart.activeIndex >= db.length) return ""
                        const v = Number(db[chart.activeIndex] || 0)
                        return (v > 0 ? "+" : "") + v.toFixed(1) + "%"
                    }
                    const s = chart.visibleSeries[0]
                    if (!s) return ""
                    const vs = chart.valuesOf(s)
                    if (chart.activeIndex < 0 || chart.activeIndex >= vs.length) return ""
                    const v = vs[chart.activeIndex]
                    return chart.relativePct ? ((v > 0 ? "+" : "") + v.toFixed(1) + "%") : chart.formatValue(v)
                }
                color: Theme.textOnPrimary
                font.family: Theme.fontFamily
                font.pixelSize: Math.max(9, chart.fntSmall - 1)
            }
        }

        // X 轴悬停日期徽章
        Rectangle {
            visible: chart.activeIndex >= chart._from && chart.activeIndex <= chart._to
                     && chart._labelAt(chart.activeIndex) !== ""
            x: Math.max(chart.padL, Math.min(chart.padL + chart.plotW - width,
                                             chart.padL + chart.xOf(chart.activeIndex) - width / 2))
            y: chart.padT + chart.plotH + 2
            width: xBadgeTxt.implicitWidth + 8
            height: xBadgeTxt.implicitHeight + 2
            radius: 2
            color: Theme.primary

            Text {
                id: xBadgeTxt
                anchors.centerIn: parent
                text: chart._labelAt(chart.activeIndex)
                color: Theme.textOnPrimary
                font.family: Theme.fontFamily
                font.pixelSize: Math.max(9, chart.fntSmall - 1)
            }
        }

        // 悬停气泡
        Rectangle {
            id: hoverTip
            objectName: "flineHoverTip"
            visible: chart.hasData && chart.activeIndex >= chart._from
                     && chart.activeIndex <= chart._to
            width: Math.min(hoverCol.implicitWidth + 2 * Math.round(8 * Theme.fontScale), chart.width - 8)
            height: hoverCol.implicitHeight + 2 * Math.round(6 * Theme.fontScale)
            radius: Theme.radiusSmall
            color: Theme.bgSurfaceLight
            border.width: 1
            border.color: Theme.border
            x: Math.max(4, Math.min(chart.padL + chart.xOf(chart.activeIndex) + 10, chart.width - width - 4))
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

                readonly property var _activeCandle: {
                    if (!chart.isCandleMode) return null
                    const cs = chart.candles || []
                    return (chart.activeIndex >= 0 && chart.activeIndex < cs.length) ? cs[chart.activeIndex] : null
                }

                Text {
                    text: {
                        const lbl = (hoverCol._activeCandle && hoverCol._activeCandle.date)
                            ? String(hoverCol._activeCandle.date)
                            : chart._labelAt(chart.activeIndex)
                        return lbl + (chart.pinnedIndex >= 0 ? "  " + qsTr("已钉住") : "")
                    }
                    color: Theme.textBright
                    font.family: Theme.fontFamily
                    font.pixelSize: chart.fntSmall
                    font.bold: true
                }

                // K 线 OHLCV 详情
                Text {
                    visible: hoverCol._activeCandle !== null
                    text: {
                        const c = hoverCol._activeCandle
                        if (!c) return ""
                        const op = Number(c.open !== undefined ? c.open : c.close)
                        const cl = Number(c.close !== undefined ? c.close : op)
                        const hi = Number(c.high !== undefined ? c.high : Math.max(op, cl))
                        const lo = Number(c.low !== undefined ? c.low : Math.min(op, cl))
                        return qsTr("开 %1  收 %2  高 %3  低 %4")
                               .arg(chart.formatValue(op)).arg(chart.formatValue(cl))
                               .arg(chart.formatValue(hi)).arg(chart.formatValue(lo))
                    }
                    color: Theme.textPrimary
                    font.family: Theme.fontFamily
                    font.pixelSize: chart.fntSmall
                }

                Text {
                    visible: hoverCol._activeCandle !== null
                    text: {
                        const c = hoverCol._activeCandle
                        if (!c) return ""
                        const chg = c.chg_pct !== undefined && c.chg_pct !== null
                            ? Number(c.chg_pct)
                            : (Number(c.open) ? (Number(c.close) / Number(c.open) - 1) * 100 : 0)
                        const vol = Number(c.volume || 0)
                        const turn = Number(c.turnover || 0)
                        return qsTr("涨跌 %1  量 %2  额 %3")
                               .arg(chart._fmtPct(chg))
                               .arg(chart.formatValue(vol))
                               .arg(chart.formatValue(turn))
                    }
                    color: {
                        const c = hoverCol._activeCandle
                        if (!c) return Theme.textSecondary
                        const cl = Number(c.close !== undefined ? c.close : 0)
                        const op = Number(c.open !== undefined ? c.open : cl)
                        return cl >= op ? chart.upColor : chart.downColor
                    }
                    font.family: Theme.fontFamily
                    font.pixelSize: chart.fntSmall
                }

                // 日涨跌柱状图详情
                Text {
                    visible: chart.isDailyBarMode
                    text: {
                        const db = chart.dailyBars || []
                        if (chart.activeIndex < 0 || chart.activeIndex >= db.length) return ""
                        return qsTr("日涨跌  %1").arg(chart._fmtPct(Number(db[chart.activeIndex] || 0)))
                    }
                    color: {
                        const db = chart.dailyBars || []
                        if (chart.activeIndex < 0 || chart.activeIndex >= db.length) return Theme.textSecondary
                        return Number(db[chart.activeIndex] || 0) >= 0 ? chart.upColor : chart.downColor
                    }
                    font.family: Theme.fontFamily
                    font.pixelSize: chart.fntSmall
                }

                Repeater {
                    model: (hoverTip.visible && !chart.isCandleMode && !chart.isDailyBarMode) ? chart.visibleSeries : []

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
                            text: {
                                const valTxt = chart.relativePct
                                    ? ((parent._shown > 0 ? "+" : "") + parent._shown.toFixed(2) + "%")
                                    : chart.formatValue(parent._shown)
                                const rawTxt = (chart.normalize || chart.relativePct)
                                    ? ("（原值 " + chart.formatValue(parent._raw) + "）") : ""
                                return modelData.label + "  " + valTxt + rawTxt
                            }
                            color: Theme.textPrimary
                            font.family: Theme.fontFamily
                            font.pixelSize: chart.fntSmall
                        }
                    }
                }
            }
        }

        // 浮动拖拽区间统计卡 + 「问 AI 解读」按钮
        Rectangle {
            id: rangeCard
            objectName: "flineRangeCard"
            visible: chart._rangeSummary !== null
            z: 12
            width: Math.min(rangeCardCol.implicitWidth + 2 * Math.round(10 * Theme.fontScale), chart.plotW)
            height: rangeCardCol.implicitHeight + 2 * Math.round(6 * Theme.fontScale)
            radius: Theme.radiusSmall
            color: Theme.bgSurface
            border.width: 1
            border.color: Theme.primary
            x: {
                if (!chart._rangeSummary) return chart.padL + 8
                const midX = chart.padL + (chart.xOf(chart._rangeSummary.from) + chart.xOf(chart._rangeSummary.to)) / 2
                return Math.max(chart.padL + 4, Math.min(chart.padL + chart.plotW - width - 4, midX - width / 2))
            }
            y: chart.padT + 8

            Column {
                id: rangeCardCol
                anchors.centerIn: parent
                spacing: Math.round(4 * Theme.fontScale)

                Text {
                    text: chart._rangeSummary
                          ? qsTr("%1 → %2（%3天）").arg(chart._rangeSummary.fromLabel)
                                .arg(chart._rangeSummary.toLabel).arg(chart._rangeSummary.days)
                          : ""
                    color: Theme.textBright
                    font.family: Theme.fontFamily
                    font.pixelSize: chart.fntSmall
                    font.bold: true
                }

                Text {
                    text: {
                        const s = chart._rangeSummary
                        if (!s) return ""
                        let t = qsTr("涨跌 %1  · 最大回撤 %2")
                                .arg(chart._fmtPct(s.pctChg))
                                .arg(chart._fmtPct(s.maxDrawdown))
                        if (s.avgVolume >= 0)
                            t += qsTr("  · 日均量 %1").arg(chart.formatValue(s.avgVolume))
                        return t
                    }
                    color: Theme.textPrimary
                    font.family: Theme.fontFamily
                    font.pixelSize: chart.fntSmall
                }

                Row {
                    spacing: Math.round(6 * Theme.fontScale)
                    FButton {
                        objectName: "flineAskAiRangeButton"
                        compact: true
                        primary: true
                        text: qsTr("问 AI 解读")
                        onClicked: {
                            if (chart._rangeSummary)
                                chart.askAiForRange(chart._rangeSummary.from, chart._rangeSummary.to, chart._rangeSummary)
                        }
                    }
                    FButton {
                        compact: true
                        text: qsTr("清除")
                        onClicked: chart.clearSelection()
                    }
                }
            }
        }
    }

    // ── 纵轴刻度文字（在 plotBox 之外避免被裁切）───────────────
    Repeater {
        model: chart.hasData ? chart._axis.ticks : []

        Text {
            required property var modelData
            x: 0
            width: chart.padL - Theme.spacingXs
            height: Math.round(14 * Theme.fontScale)
            y: chart.padT + (1 - modelData.pos) * chart.mainPlotH - height / 2
            verticalAlignment: Text.AlignVCenter
            horizontalAlignment: Text.AlignRight
            text: modelData.label + ((chart.relativePct || (chart.isDailyBarMode && !chart.isCandleMode)) ? "" : chart.unit)
            color: Theme.textSecondary
            font.family: Theme.fontFamily
            font.pixelSize: chart.fntSmall
            elide: Text.ElideRight
        }
    }

    // ── 横轴日期标签 ──────────────────────────────────────────
    Repeater {
        model: chart._xTicks

        Text {
            required property var modelData
            required property int index
            readonly property bool _first: index === 0
            readonly property bool _last: index === (chart._xTicks.length - 1)
            x: chart.padL + chart.xOf(modelData) - (_first ? 0 : (_last ? width : width / 2))
            y: chart.padT + chart.plotH + Theme.spacingXs
            text: chart._labelAt(modelData)
            color: modelData === chart.activeIndex ? Theme.textPrimary : Theme.textSecondary
            font.bold: modelData === chart.activeIndex
            font.family: Theme.fontFamily
            font.pixelSize: chart.fntSmall
        }
    }

    // ── 基期说明 ──────────────────────────────────────────────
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

    // ── 图例 ──────────────────────────────────────────────────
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
                height: chart.legendLineH
                opacity: legendItem.off ? 0.45 : 1.0

                Rectangle {
                    anchors.verticalCenter: parent.verticalCenter
                    width: Math.round(8 * Theme.fontScale)
                    height: width
                    radius: width / 2
                    color: legendItem.modelData.color
                    border.width: legendItem.off ? 1 : 0
                    border.color: legendItem.modelData.color
                    opacity: legendItem.off ? 0 : 1
                }

                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: legendItem.modelData.label
                          + (legendItem.modelData.note ? "  " + legendItem.modelData.note : "")
                    color: legendItem.off ? Theme.textSecondary : Theme.textPrimary
                    font.family: Theme.fontFamily
                    font.pixelSize: chart.fntSmall
                    font.strikeout: legendItem.off
                }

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

                ToolTip.visible: legendHover.hovered && chart.legendClickable
                ToolTip.text: legendItem.off ? qsTr("点击显示这条线") : qsTr("点击隐藏这条线")
                ToolTip.delay: 400
            }
        }
    }
}
