import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../components"
import "market_pulse"

/* 大盘 Tab（Batch 2 升级）：
 *   顶部切换条：「产业链大盘」/「LP 与脑浆」/「宏观 MER」 + 时间窗口 + 刷新按钮
 *   chains 视图：3 动态产业链卡 + PLEX/脑浆卡 → FChartStage 剪刀差主图 + Top 5 → 高流动性异动 + 受影响物料预警
 *   lp_brain 视图：PLEX & 脑浆净收益曲线 + LP ISK/LP 排行榜（带「同步公开 LP 表」）
 *   mer 视图：保留原 CCP MER 5 指数卡片、折线图、广度、三表与数据状态
 * ⚠️ 禁用 FSection、Theme.fs()、Canvas。
 */
Item {
    id: page
    clip: true

    readonly property var pulse: typeof pulseBridge !== "undefined" ? pulseBridge
                               : (typeof bridge !== "undefined" ? bridge : null)

    readonly property int fntBase: Math.round(12 * Theme.fontScale)
    readonly property int fntSmall: Math.round(11 * Theme.fontScale)
    readonly property int pad: Theme.spacingSm
    readonly property int rowH: Math.max(24, Math.round(12 * Theme.fontScale) + 12)
    readonly property int drawerW: Math.round(560 * Theme.fontScale)

    property int pinnedIndex: -1
    property var pinnedDetail: ({})
    property var rangeDetail: ({})
    property alias itemChartExpanded: detailDrawer.itemChartExpanded

    property string initialView: "chains"
    property bool hideTopViewTabs: false
    property string spSortKey: "iskPer10kSp"
    property bool spSortDesc: false

    function toggleSpSort(key) {
        if (page.spSortKey === key) page.spSortDesc = !page.spSortDesc
        else { page.spSortKey = key; page.spSortDesc = (key === "spGain") }
    }
    function spSortArrow(key) { return page.spSortKey === key ? (page.spSortDesc ? " ▼" : " ▲") : "" }

    readonly property var sortedSpCostTable: {
        const raw = (page.pulse && page.pulse.barometer && page.pulse.barometer.spCostTable)
                    ? page.pulse.barometer.spCostTable : []
        const out = []
        for (let i = 0; i < raw.length; ++i) out.push(raw[i])
        const sk = page.spSortKey
        const desc = page.spSortDesc
        out.sort(function(a, b) {
            if (sk === "method") {
                const sa = String(a.method || "")
                const sb = String(b.method || "")
                return desc ? sb.localeCompare(sa) : sa.localeCompare(sb)
            }
            const parseNum = function(row, k) {
                const rawVal = row ? row[k] : undefined
                if (rawVal === undefined || rawVal === null || rawVal === "" || rawVal === "—")
                    return NaN
                const n = Number(rawVal)
                return isNaN(n) ? NaN : n
            }
            const va = parseNum(a, sk)
            const vb = parseNum(b, sk)
            const aBad = isNaN(va)
            const bBad = isNaN(vb)
            if (aBad && bBad) return 0
            if (aBad) return 1
            if (bBad) return -1
            return desc ? (vb - va) : (va - vb)
        })
        return out
    }

    readonly property string activeView: {
        if (page.hideTopViewTabs)
            return page.initialView
        if (page.pulse && page.pulse.activeView)
            return page.pulse.activeView
        return page.initialView
    }
    readonly property bool isPlexSpView: page.activeView === "plex_sp" || page.activeView === "lp_brain"

    readonly property int chartPanelHeight: {
        if (page.pulse && page.pulse.chartHeight > 0)
            return page.pulse.chartHeight
        return Math.max(Math.round(340 * Theme.fontScale), Math.round(pulseScroll.height * 0.55))
    }

    function tokenColor(token) {
        switch (token) {
        case "PRIMARY": return Theme.primary
        case "ACCENT_GREEN": return Theme.accentGreen
        case "ACCENT_RED": return Theme.accentRed
        case "ACCENT_YELLOW": return Theme.accentYellow
        case "ACCENT_ORANGE": return Theme.accentOrange
        case "ACCENT_PURPLE": return Theme.accentPurple
        case "ACCENT_CYAN": return Theme.accentCyan
        case "TEXT_BRIGHT": return Theme.textBright
        default: return Theme.textSecondary
        }
    }

    function chartSeries(rows) {
        const out = []
        for (let i = 0; rows && i < rows.length; ++i) {
            const row = rows[i]
            out.push({
                "label": row.label,
                "color": row.color ? row.color : page.tokenColor(row.token),
                "points": row.points,
                "note": row.note || ""
            })
        }
        return out
    }

    function togglePin(index) {
        if (index < 0) return
        if (index === page.pinnedIndex) {
            page.pinnedIndex = -1
            page.pinnedDetail = ({})
            return
        }
        page.pinnedIndex = index
        page.pinnedDetail = page.pulse ? page.pulse.pointDetail(index) : ({})
    }

    function showRangeStats(from, to) {
        if (!page.pulse) return
        page.rangeDetail = page.pulse.rangeStats(from, to)
        page.pinnedIndex = -1
        page.pinnedDetail = ({})
    }

    function clearRangeStats() {
        page.rangeDetail = ({})
        if (chainsChartPanel) chainsChartPanel.clearSelection()
        if (merChartPanel) merChartPanel.clearSelection()
    }

    function commitChartHeight(height) {
        if (page.pulse) page.pulse.setChartHeight(height)
    }

    function openRowMenu(section, row, source, mouseX, mouseY) {
        const p = source.mapToItem(page, mouseX, mouseY)
        rowMenu.section = section
        rowMenu.row = row
        rowMenu.x = p.x
        rowMenu.y = p.y
        rowMenu.openSoon()
    }

    Component.onCompleted: {
        if (page.pulse && (!page.hideTopViewTabs || page.initialView === "chains"))
            page.pulse.refresh()
    }

    Rectangle {
        anchors.fill: parent
        color: Theme.bgDark
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        // ═══════════════════════════════════════════════════
        //  顶部工具栏：分段视图切换 + 窗口切换 + 刷新按钮
        // ═══════════════════════════════════════════════════
        RowLayout {
            objectName: "pulseToolbar"
            Layout.fillWidth: true
            Layout.margins: page.pad
            spacing: page.pad

            Text {
                text: page.hideTopViewTabs
                      ? (page.isPlexSpView ? qsTr("PLEX 与技能点（SP）") : (page.activeView === "mer" ? qsTr("宏观指数") : qsTr("产业链大盘")))
                      : qsTr("市场大盘")
                color: Theme.textBright
                font.family: Theme.fontFamily
                font.pixelSize: Math.round(15 * Theme.fontScale)
                font.bold: true
                verticalAlignment: Text.AlignVCenter
            }

            // 分段视图按钮（被外层 6 页签托管时隐藏，避免重复页签）
            Row {
                visible: !page.hideTopViewTabs
                spacing: Math.round(4 * Theme.fontScale)

                Repeater {
                    model: [
                        { key: "chains", label: qsTr("产业链大盘") },
                        { key: "lp_brain", label: qsTr("PLEX 与 SP") },
                        { key: "mer", label: qsTr("宏观指数") }
                    ]

                    FButton {
                        required property var modelData
                        objectName: "viewTab_" + modelData.key
                        compact: true
                        primary: page.activeView === modelData.key || (modelData.key === "lp_brain" && page.isPlexSpView)
                        text: modelData.label
                        onClicked: if (page.pulse) page.pulse.setActiveView(modelData.key)
                    }
                }
            }

            Item { Layout.fillWidth: true }

            // 宏观 MER 专用的 7日均线开关
            FCheckBox {
                objectName: "ma7Box"
                visible: page.activeView === "mer"
                text: qsTr("7 日均线")
                checked: page.pulse ? page.pulse.showMa7 : false
                onToggled: if (page.pulse) page.pulse.setShowMa7(checked)
            }

            Text {
                text: qsTr("行情与历史由顶部「数据同步」统一更新")
                color: Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: page.fntSmall
            }
        }

        // ═══════════════════════════════════════════════════
        //  主内容滚动区
        // ═══════════════════════════════════════════════════
        Flickable {
            id: pulseScroll
            objectName: "pulseScroll"
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            contentWidth: width
            contentHeight: body.y + body.implicitHeight + page.pad

            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

            ColumnLayout {
                id: body
                x: page.pad
                y: page.pad
                width: pulseScroll.width - 2 * page.pad
                spacing: page.pad

                // ── 首次使用引导 ──────────────────────────────────
                FPanel {
                    objectName: "guidePanel"
                    Layout.fillWidth: true
                    visible: page.pulse ? page.pulse.guideVisible : false
                    implicitHeight: guideCol.implicitHeight + 2 * page.pad

                    ColumnLayout {
                        id: guideCol
                        anchors.fill: parent
                        spacing: 4

                        RowLayout {
                            Layout.fillWidth: true
                            Text {
                                Layout.fillWidth: true
                                text: qsTr("这一页怎么用")
                                color: Theme.textPrimary
                                font.family: Theme.fontFamily
                                font.pixelSize: page.fntBase
                                font.bold: true
                            }
                            FButton {
                                objectName: "dismissGuideButton"
                                compact: true
                                text: qsTr("知道了")
                                onClicked: if (page.pulse) page.pulse.dismissGuide()
                            }
                        }

                        Text {
                            Layout.fillWidth: true
                            text: page.pulse ? page.pulse.guideText : ""
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: page.fntSmall
                            wrapMode: Text.WordWrap
                            lineHeight: 1.25
                        }
                    }
                }

                // ═══════════════════════════════════════════════════
                //  VIEW 1: 产业链大盘 (chains)
                // ═══════════════════════════════════════════════════
                ColumnLayout {
                    visible: page.activeView === "chains"
                    Layout.fillWidth: true
                    spacing: page.pad

                    Rectangle {
                        objectName: "chainsGuidanceBanner"
                        Layout.fillWidth: true
                        implicitHeight: chainsGuideText.implicitHeight + Math.round(10 * Theme.fontScale)
                        radius: Theme.radiusSmall
                        color: Theme.bgSurfaceLight
                        border.width: 1
                        border.color: Theme.border

                        Text {
                            id: chainsGuideText
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.verticalCenter: parent.verticalCenter
                            anchors.leftMargin: page.pad
                            anchors.rightMargin: page.pad
                            text: qsTr("使用说明：点顶部卡片切换 T1/T2/势力产业链 → 点右侧成分股直接在主图看真实日K线 → 按住 Ctrl+滚轮 缩放，Shift+拖拽 可框选区间问 AI")
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: page.fntSmall
                            wrapMode: Text.WordWrap
                        }
                    }

                    PulseIndexCards {
                        Layout.fillWidth: true
                        mode: "chains"
                        pulse: page.pulse
                        tokenColorFn: page.tokenColor
                        pad: page.pad
                        fntBase: page.fntBase
                        fntSmall: page.fntSmall
                    }

                    PulseChartPanel {
                        id: chainsChartPanel
                        Layout.fillWidth: true
                        mode: "chains"
                        pulse: page.pulse
                        tokenColorFn: page.tokenColor
                        chartSeriesFn: page.chartSeries
                        pad: page.pad
                        fntBase: page.fntBase
                        fntSmall: page.fntSmall
                        viewportHeight: pulseScroll.height
                        chartPanelHeight: page.chartPanelHeight
                        onHeightCommitted: (h) => page.commitChartHeight(h)
                    }

                    PulseMoverTables {
                        Layout.fillWidth: true
                        mode: "chains"
                        pulse: page.pulse
                        tokenColorFn: page.tokenColor
                        pad: page.pad
                        fntBase: page.fntBase
                        fntSmall: page.fntSmall
                        rowH: page.rowH
                    }
                }

                // ═══════════════════════════════════════════════════
                //  VIEW 2: PLEX·脑浆·LP (lp_brain)
                // ═══════════════════════════════════════════════════
                ColumnLayout {
                    id: lpBrainView
                    property string lpChartMode: "plex"   // "plex" | "brain"
                    property int lpChartHeight: Math.round(360 * Theme.fontScale)
                    property bool lpChartExpanded: false
                    property string spRemapMode: "mapped"     // "mapped" | "balanced"
                    property int spImplantBonus: 4            // 0 | 3 | 4 | 5
                    property int spBiologyLevel: 5            // 0..5
                    property string spTier: "5to50m"          // "lt5m" | "5to50m" | "50to80m" | "gt80m"
                    property int spMonthlyPlex: (page.pulse && page.pulse.spMonthlyPlex !== undefined)
                                                ? Number(page.pulse.spMonthlyPlex) : 500
                    readonly property var _trainingProfile: (page.pulse && page.pulse.barometer && page.pulse.barometer.trainingProfile)
                                                            ? page.pulse.barometer.trainingProfile : null
                    function _commitSpProfile() {
                        if (page.pulse && typeof page.pulse.setSpProfile === "function")
                            page.pulse.setSpProfile(lpBrainView.spRemapMode, lpBrainView.spImplantBonus, lpBrainView.spBiologyLevel, lpBrainView.spTier)
                    }
                    visible: page.isPlexSpView
                    Layout.fillWidth: true
                    spacing: page.pad

                    Rectangle {
                        objectName: "lpBrainGuidanceBanner"
                        Layout.fillWidth: true
                        implicitHeight: lpGuideText.implicitHeight + Math.round(10 * Theme.fontScale)
                        radius: Theme.radiusSmall
                        color: Theme.bgSurfaceLight
                        border.width: 1
                        border.color: Theme.border

                        Text {
                            id: lpGuideText
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.verticalCenter: parent.verticalCenter
                            anchors.leftMargin: page.pad
                            anchors.rightMargin: page.pad
                            text: qsTr("使用说明：监控 PLEX 月卡、脑抽/脑浆养殖盈亏、SP 获取成本对比（月卡 vs 注入器 vs 加速器）及主流军团 LP 变现汇率")
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: page.fntSmall
                            wrapMode: Text.WordWrap
                        }
                    }

                    // 顶部 4 张晴雨表卡片：PLEX & 月卡 / 技能提取器 / 大型技能注入器 / 技能农场月净盈亏
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: page.pad

                        Rectangle {
                            Layout.fillWidth: true
                            Layout.preferredHeight: Math.round(106 * Theme.fontScale)
                            radius: Theme.radius
                            color: Theme.bgSurface
                            border.width: 1
                            border.color: Theme.border
                            clip: true

                            ColumnLayout {
                                anchors.left: parent.left
                                anchors.right: parent.right
                                anchors.top: parent.top
                                anchors.margins: page.pad
                                spacing: 3

                                Text {
                                    Layout.fillWidth: true
                                    text: qsTr("PLEX 全服现价 & 500 PLEX 月卡成本")
                                    color: Theme.textSecondary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: page.fntSmall
                                    elide: Text.ElideRight
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: page.pulse && page.pulse.barometer ? (page.pulse.barometer.plexPriceText || "—") : "—"
                                    color: Theme.textBright
                                    font.family: Theme.fontFamily
                                    font.pixelSize: Math.round(18 * Theme.fontScale)
                                    font.bold: true
                                    elide: Text.ElideRight
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: qsTr("月卡 500 PLEX：%1").arg(page.pulse && page.pulse.barometer ? (page.pulse.barometer.omegaMonthlyText || "—") : "—")
                                    color: Theme.textPrimary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: page.fntSmall
                                    elide: Text.ElideRight
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: {
                                        const b = page.pulse ? page.pulse.barometer : null
                                        const c7 = b ? (b.plexChg7Text || "—") : "—"
                                        const p90 = b ? (b.plexPct90dText || "—") : "—"
                                        const p365 = b ? (b.plexPct365dText || "—") : "—"
                                        return qsTr("7日: %1 · 90日分位 %2 · 年分位 %3").arg(c7).arg(p90).arg(p365)
                                    }
                                    color: page.tokenColor(page.pulse && page.pulse.barometer ? page.pulse.barometer.plexChg7Token : "")
                                    font.family: Theme.fontFamily
                                    font.pixelSize: Math.max(9, page.fntSmall - 1)
                                    elide: Text.ElideRight
                                }
                            }
                        }

                        Rectangle {
                            Layout.fillWidth: true
                            Layout.preferredHeight: Math.round(106 * Theme.fontScale)
                            radius: Theme.radius
                            color: Theme.bgSurface
                            border.width: 1
                            border.color: Theme.border
                            clip: true

                            ColumnLayout {
                                anchors.left: parent.left
                                anchors.right: parent.right
                                anchors.top: parent.top
                                anchors.margins: page.pad
                                spacing: 3

                                Text {
                                    Layout.fillWidth: true
                                    text: qsTr("技能提取器（脑抽）")
                                    color: Theme.textSecondary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: page.fntSmall
                                    elide: Text.ElideRight
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: page.pulse && page.pulse.barometer ? (page.pulse.barometer.extractorPriceText || "—") : "—"
                                    color: Theme.textPrimary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: Math.round(18 * Theme.fontScale)
                                    font.bold: true
                                    elide: Text.ElideRight
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: qsTr("7日: %1").arg(page.pulse && page.pulse.barometer ? (page.pulse.barometer.extractorChg7Text || "—") : "—")
                                    color: page.tokenColor(page.pulse && page.pulse.barometer ? page.pulse.barometer.extractorChg7Token : "")
                                    font.family: Theme.fontFamily
                                    font.pixelSize: page.fntSmall
                                    elide: Text.ElideRight
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: qsTr("Jita 成交均价")
                                    color: Theme.textSecondary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: page.fntSmall
                                }
                            }
                        }

                        Rectangle {
                            Layout.fillWidth: true
                            Layout.preferredHeight: Math.round(106 * Theme.fontScale)
                            radius: Theme.radius
                            color: Theme.bgSurface
                            border.width: 1
                            border.color: Theme.border
                            clip: true

                            ColumnLayout {
                                anchors.left: parent.left
                                anchors.right: parent.right
                                anchors.top: parent.top
                                anchors.margins: page.pad
                                spacing: 3

                                Text {
                                    Layout.fillWidth: true
                                    text: qsTr("大型技能注入器（脑浆）")
                                    color: Theme.textSecondary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: page.fntSmall
                                    elide: Text.ElideRight
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: page.pulse && page.pulse.barometer ? (page.pulse.barometer.injectorPriceText || "—") : "—"
                                    color: Theme.textPrimary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: Math.round(18 * Theme.fontScale)
                                    font.bold: true
                                    elide: Text.ElideRight
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: qsTr("7日: %1").arg(page.pulse && page.pulse.barometer ? (page.pulse.barometer.injectorChg7Text || "—") : "—")
                                    color: page.tokenColor(page.pulse && page.pulse.barometer ? page.pulse.barometer.injectorChg7Token : "")
                                    font.family: Theme.fontFamily
                                    font.pixelSize: page.fntSmall
                                    elide: Text.ElideRight
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: qsTr("Jita 成交均价")
                                    color: Theme.textSecondary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: page.fntSmall
                                }
                            }
                        }

                        Rectangle {
                            Layout.fillWidth: true
                            Layout.preferredHeight: Math.round(112 * Theme.fontScale)
                            radius: Theme.radius
                            color: Theme.bgSurface
                            border.width: 1
                            border.color: Theme.border
                            clip: true

                            ColumnLayout {
                                anchors.left: parent.left
                                anchors.right: parent.right
                                anchors.top: parent.top
                                anchors.margins: page.pad
                                spacing: 3

                                Text {
                                    Layout.fillWidth: true
                                    text: qsTr("单号单月拔脑毛利 & 盈亏平衡 PLEX")
                                    color: Theme.textSecondary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: page.fntSmall
                                    elide: Text.ElideRight
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: {
                                        const b = page.pulse ? page.pulse.barometer : null
                                        if (!b) return "—"
                                        return b.singleSlotMonthlyGrossText || b.netYieldText || "—"
                                    }
                                    color: {
                                        const b = page.pulse ? page.pulse.barometer : null
                                        if (!b) return Theme.textSecondary
                                        return page.tokenColor(b.singleSlotMonthlyGrossToken || b.netYieldToken || "")
                                    }
                                    font.family: Theme.fontFamily
                                    font.pixelSize: Math.round(18 * Theme.fontScale)
                                    font.bold: true
                                    elide: Text.ElideRight
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: qsTr("单管扣税净利：%1").arg(page.pulse && page.pulse.barometer ? (page.pulse.barometer.netYieldText || "—") : "—")
                                    color: page.tokenColor(page.pulse && page.pulse.barometer ? page.pulse.barometer.netYieldToken : "")
                                    font.family: Theme.fontFamily
                                    font.pixelSize: page.fntSmall
                                    elide: Text.ElideRight
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: qsTr("单月盈亏平衡 PLEX：%1（高于此价可对照年卡/MCT折扣）")
                                          .arg(page.pulse && page.pulse.barometer ? (page.pulse.barometer.breakevenPlexText || "—") : "—")
                                    color: Theme.textSecondary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: Math.max(9, page.fntSmall - 1)
                                    elide: Text.ElideRight
                                }
                            }
                        }
                    }

                    // 计价口径说明 + 会计学税率快捷条
                    Rectangle {
                        objectName: "spPriceBasisTaxBar"
                        Layout.fillWidth: true
                        implicitHeight: Math.round(32 * Theme.fontScale)
                        radius: Theme.radiusSmall
                        color: Theme.bgSurfaceLight
                        border.width: 1
                        border.color: Theme.border

                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: page.pad
                            anchors.rightMargin: page.pad
                            spacing: Math.round(8 * Theme.fontScale)

                            Text {
                                Layout.fillWidth: true
                                text: (page.pulse && page.pulse.barometer && page.pulse.barometer.priceBasisText)
                                      ? page.pulse.barometer.priceBasisText
                                      : qsTr("脑抽/脑浆按吉他均价 · 可调会计学等级")
                                color: Theme.textSecondary
                                font.family: Theme.fontFamily
                                font.pixelSize: page.fntSmall
                                elide: Text.ElideRight
                            }

                            Text {
                                text: qsTr("会计学税率：")
                                color: Theme.textSecondary
                                font.family: Theme.fontFamily
                                font.pixelSize: page.fntSmall
                            }

                            Repeater {
                                model: [0, 4, 5]

                                FButton {
                                    required property int modelData
                                    objectName: "taxAccountingBtn_Lv" + modelData
                                    compact: true
                                    primary: (page.pulse && page.pulse.taxAccountingLevel !== undefined
                                              ? Number(page.pulse.taxAccountingLevel) : 5) === modelData
                                    text: qsTr("会计学 Lv%1").arg(modelData)
                                    onClicked: {
                                        if (page.pulse && typeof page.pulse.setTaxSkills === "function") {
                                            const brokerLv = (page.pulse.taxBrokerLevel !== undefined) ? Number(page.pulse.taxBrokerLevel) : 5
                                            page.pulse.setTaxSkills(modelData, brokerLv)
                                        }
                                    }
                                }
                            }
                        }
                    }

                    // 我的 PLEX / 脑抽 / 脑浆 持仓成本与市价浮盈对比
                    FPanel {
                        id: spHoldingsPanel
                        objectName: "spHoldingsPanel"
                        Layout.fillWidth: true
                        implicitHeight: spHoldingsCol.implicitHeight + Math.round(38 * Theme.fontScale)
                        title: qsTr("我的持仓成本 vs 市场现价")
                        readonly property var hData: (page.pulse && page.pulse.spHoldings) ? page.pulse.spHoldings : ({})

                        function _commitHoldings() {
                            if (!page.pulse || typeof page.pulse.setSpHoldings !== "function")
                                return
                            page.pulse.setSpHoldings(
                                parseInt(plexQtyIn.text) || 0,
                                parseFloat(plexCostIn.text) || 0,
                                parseInt(extQtyIn.text) || 0,
                                parseFloat(extCostIn.text) || 0,
                                parseInt(injQtyIn.text) || 0,
                                parseFloat(injCostIn.text) || 0
                            )
                        }

                        function _syncHoldingsFields() {
                            const h = spHoldingsPanel.hData || ({})
                            if (!plexQtyIn.activeFocus) plexQtyIn.text = String(h.plexQty || 0)
                            if (!plexCostIn.activeFocus) plexCostIn.text = (h.plexCost > 0) ? String(Math.round(h.plexCost)) : ""
                            if (!extQtyIn.activeFocus) extQtyIn.text = String(h.extQty || 0)
                            if (!extCostIn.activeFocus) extCostIn.text = (h.extCost > 0) ? String(Math.round(h.extCost)) : ""
                            if (!injQtyIn.activeFocus) injQtyIn.text = String(h.injQty || 0)
                            if (!injCostIn.activeFocus) injCostIn.text = (h.injCost > 0) ? String(Math.round(h.injCost)) : ""
                        }

                        Component.onCompleted: spHoldingsPanel._syncHoldingsFields()

                        Connections {
                            target: page.pulse
                            ignoreUnknownSignals: true
                            function onBarometerChanged() {
                                spHoldingsPanel._syncHoldingsFields()
                            }
                        }

                        ColumnLayout {
                            id: spHoldingsCol
                            anchors.fill: parent
                            spacing: Math.round(6 * Theme.fontScale)

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: Math.round(8 * Theme.fontScale)

                                Text {
                                    text: qsTr("合计扣税浮盈/亏：")
                                    color: Theme.textSecondary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: page.fntSmall
                                }
                                Text {
                                    text: spHoldingsPanel.hData.totalPnlText || "—"
                                    color: page.tokenColor(spHoldingsPanel.hData.totalPnlToken || "")
                                    font.family: Theme.fontFamily
                                    font.pixelSize: page.fntBase
                                    font.bold: true
                                }
                                Text {
                                    visible: !!(page.pulse && page.pulse.barometer && page.pulse.barometer.plexRange365dText && page.pulse.barometer.plexRange365dText !== "—")
                                    text: qsTr("· PLEX 年内区间：%1").arg(page.pulse && page.pulse.barometer ? (page.pulse.barometer.plexRange365dText || "—") : "—")
                                    color: Theme.textSecondary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: page.fntSmall
                                }
                                Item { Layout.fillWidth: true }
                                FButton {
                                    objectName: "loadSpHoldingsBtn"
                                    compact: true
                                    text: qsTr("从机库读取持仓")
                                    onClicked: if (page.pulse && typeof page.pulse.loadSpHoldingsFromAssets === "function")
                                        page.pulse.loadSpHoldingsFromAssets()
                                }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: Math.round(8 * Theme.fontScale)

                                // PLEX
                                Rectangle {
                                    id: plexCard
                                    Layout.fillWidth: true
                                    implicitHeight: Math.round(54 * Theme.fontScale)
                                    radius: Theme.radiusSmall
                                    color: Theme.bgDark
                                    border.width: 1
                                    border.color: Theme.border
                                    readonly property var r0: (spHoldingsPanel.hData.rows && spHoldingsPanel.hData.rows.length > 0) ? spHoldingsPanel.hData.rows[0] : ({})

                                    ColumnLayout {
                                        anchors.fill: parent
                                        anchors.margins: Math.round(5 * Theme.fontScale)
                                        spacing: 2
                                        RowLayout {
                                            Layout.fillWidth: true
                                            Text { text: qsTr("PLEX"); color: Theme.textBright; font.family: Theme.fontFamily; font.pixelSize: page.fntSmall; font.bold: true }
                                            Item { Layout.fillWidth: true }
                                            Text { text: (plexCard.r0.pnlTotalText || "—") + " (" + (plexCard.r0.pnlPctText || "—") + ")"; color: page.tokenColor(plexCard.r0.pnlToken || ""); font.family: Theme.fontFamily; font.pixelSize: page.fntSmall; font.bold: true }
                                        }
                                        RowLayout {
                                            Layout.fillWidth: true
                                            spacing: 4
                                            Text { text: qsTr("量"); color: Theme.textSecondary; font.pixelSize: page.fntSmall }
                                            TextField {
                                                id: plexQtyIn
                                                Layout.preferredWidth: Math.round(62 * Theme.fontScale)
                                                implicitHeight: Math.round(22 * Theme.fontScale)
                                                font.pixelSize: page.fntSmall
                                                color: Theme.textPrimary
                                                background: Rectangle { color: Theme.bgSurface; border.color: Theme.border; radius: 3 }
                                                onEditingFinished: spHoldingsPanel._commitHoldings()
                                            }
                                            Text { text: qsTr("均价"); color: Theme.textSecondary; font.pixelSize: page.fntSmall }
                                            TextField {
                                                id: plexCostIn
                                                Layout.fillWidth: true
                                                implicitHeight: Math.round(22 * Theme.fontScale)
                                                font.pixelSize: page.fntSmall
                                                color: Theme.textPrimary
                                                placeholderText: qsTr("ISK")
                                                background: Rectangle { color: Theme.bgSurface; border.color: Theme.border; radius: 3 }
                                                onEditingFinished: spHoldingsPanel._commitHoldings()
                                            }
                                        }
                                    }
                                }

                                // 技能提取器
                                Rectangle {
                                    id: extCard
                                    Layout.fillWidth: true
                                    implicitHeight: Math.round(54 * Theme.fontScale)
                                    radius: Theme.radiusSmall
                                    color: Theme.bgDark
                                    border.width: 1
                                    border.color: Theme.border
                                    readonly property var r1: (spHoldingsPanel.hData.rows && spHoldingsPanel.hData.rows.length > 1) ? spHoldingsPanel.hData.rows[1] : ({})

                                    ColumnLayout {
                                        anchors.fill: parent
                                        anchors.margins: Math.round(5 * Theme.fontScale)
                                        spacing: 2
                                        RowLayout {
                                            Layout.fillWidth: true
                                            Text { text: qsTr("技能提取器"); color: Theme.textBright; font.family: Theme.fontFamily; font.pixelSize: page.fntSmall; font.bold: true }
                                            Item { Layout.fillWidth: true }
                                            Text { text: (extCard.r1.pnlTotalText || "—") + " (" + (extCard.r1.pnlPctText || "—") + ")"; color: page.tokenColor(extCard.r1.pnlToken || ""); font.family: Theme.fontFamily; font.pixelSize: page.fntSmall; font.bold: true }
                                        }
                                        RowLayout {
                                            Layout.fillWidth: true
                                            spacing: 4
                                            Text { text: qsTr("量"); color: Theme.textSecondary; font.pixelSize: page.fntSmall }
                                            TextField {
                                                id: extQtyIn
                                                Layout.preferredWidth: Math.round(54 * Theme.fontScale)
                                                implicitHeight: Math.round(22 * Theme.fontScale)
                                                font.pixelSize: page.fntSmall
                                                color: Theme.textPrimary
                                                background: Rectangle { color: Theme.bgSurface; border.color: Theme.border; radius: 3 }
                                                onEditingFinished: spHoldingsPanel._commitHoldings()
                                            }
                                            Text { text: qsTr("均价"); color: Theme.textSecondary; font.pixelSize: page.fntSmall }
                                            TextField {
                                                id: extCostIn
                                                Layout.fillWidth: true
                                                implicitHeight: Math.round(22 * Theme.fontScale)
                                                font.pixelSize: page.fntSmall
                                                color: Theme.textPrimary
                                                placeholderText: qsTr("ISK")
                                                background: Rectangle { color: Theme.bgSurface; border.color: Theme.border; radius: 3 }
                                                onEditingFinished: spHoldingsPanel._commitHoldings()
                                            }
                                        }
                                    }
                                }

                                // 大型技能注入器
                                Rectangle {
                                    id: injCard
                                    Layout.fillWidth: true
                                    implicitHeight: Math.round(54 * Theme.fontScale)
                                    radius: Theme.radiusSmall
                                    color: Theme.bgDark
                                    border.width: 1
                                    border.color: Theme.border
                                    readonly property var r2: (spHoldingsPanel.hData.rows && spHoldingsPanel.hData.rows.length > 2) ? spHoldingsPanel.hData.rows[2] : ({})

                                    ColumnLayout {
                                        anchors.fill: parent
                                        anchors.margins: Math.round(5 * Theme.fontScale)
                                        spacing: 2
                                        RowLayout {
                                            Layout.fillWidth: true
                                            Text { text: qsTr("大型技能注入器"); color: Theme.textBright; font.family: Theme.fontFamily; font.pixelSize: page.fntSmall; font.bold: true }
                                            Item { Layout.fillWidth: true }
                                            Text { text: (injCard.r2.pnlTotalText || "—") + " (" + (injCard.r2.pnlPctText || "—") + ")"; color: page.tokenColor(injCard.r2.pnlToken || ""); font.family: Theme.fontFamily; font.pixelSize: page.fntSmall; font.bold: true }
                                        }
                                        RowLayout {
                                            Layout.fillWidth: true
                                            spacing: 4
                                            Text { text: qsTr("量"); color: Theme.textSecondary; font.pixelSize: page.fntSmall }
                                            TextField {
                                                id: injQtyIn
                                                Layout.preferredWidth: Math.round(54 * Theme.fontScale)
                                                implicitHeight: Math.round(22 * Theme.fontScale)
                                                font.pixelSize: page.fntSmall
                                                color: Theme.textPrimary
                                                background: Rectangle { color: Theme.bgSurface; border.color: Theme.border; radius: 3 }
                                                onEditingFinished: spHoldingsPanel._commitHoldings()
                                            }
                                            Text { text: qsTr("均价"); color: Theme.textSecondary; font.pixelSize: page.fntSmall }
                                            TextField {
                                                id: injCostIn
                                                Layout.fillWidth: true
                                                implicitHeight: Math.round(22 * Theme.fontScale)
                                                font.pixelSize: page.fntSmall
                                                color: Theme.textPrimary
                                                placeholderText: qsTr("ISK")
                                                background: Rectangle { color: Theme.bgSurface; border.color: Theme.border; radius: 3 }
                                                onEditingFinished: spHoldingsPanel._commitHoldings()
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }

                    FChartStage {
                        Layout.fillWidth: true
                        stageHeight: lpBrainView.lpChartExpanded
                                     ? Math.max(Math.round(520 * Theme.fontScale), Math.round(pulseScroll.height * 0.85))
                                     : lpBrainView.lpChartHeight
                        minHeight: Math.round(280 * Theme.fontScale)
                        maxHeight: Math.max(Math.round(640 * Theme.fontScale), Math.round(pulseScroll.height * 0.92))
                        resizable: true
                        expanded: lpBrainView.lpChartExpanded
                        onHeightEdited: (h) => {
                            lpBrainView.lpChartExpanded = false
                            lpBrainView.lpChartHeight = h
                        }
                        onExpandRequested: lpBrainView.lpChartExpanded = true
                        onCollapseRequested: lpBrainView.lpChartExpanded = false
                        title: lpBrainView.lpChartMode === "brain"
                               ? qsTr("脑浆提取扣税净利走势")
                               : qsTr("PLEX 日K线走势")
                        note: page.pulse && page.pulse.barometer ? (page.pulse.barometer.note || "") : ""

                        ColumnLayout {
                            anchors.fill: parent
                            spacing: Math.round(4 * Theme.fontScale)

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: Math.round(4 * Theme.fontScale)

                                FButton {
                                    compact: true
                                    primary: lpBrainView.lpChartMode === "plex"
                                    text: qsTr("PLEX 日K线")
                                    onClicked: lpBrainView.lpChartMode = "plex"
                                }
                                FButton {
                                    compact: true
                                    primary: lpBrainView.lpChartMode === "brain"
                                    text: qsTr("脑浆利润走势")
                                    onClicked: lpBrainView.lpChartMode = "brain"
                                }

                                Row {
                                    visible: lpBrainView.lpChartMode === "brain"
                                    spacing: Math.round(3 * Theme.fontScale)
                                    Repeater {
                                        model: [
                                            { key: "tube", label: qsTr("单管净利") },
                                            { key: "monthly_gross", label: qsTr("月毛利") },
                                            { key: "monthly_net", label: qsTr("月净利(含月卡)") }
                                        ]
                                        FButton {
                                            required property var modelData
                                            compact: true
                                            primary: (page.pulse ? page.pulse.brainChartMode : "tube") === modelData.key
                                            text: modelData.label
                                            onClicked: if (page.pulse && typeof page.pulse.setBrainChartMode === "function")
                                                page.pulse.setBrainChartMode(modelData.key)
                                        }
                                    }
                                    Repeater {
                                        model: [1, 3, 5, 10]
                                        FButton {
                                            required property int modelData
                                            visible: (page.pulse ? page.pulse.brainChartMode : "tube") !== "tube"
                                            compact: true
                                            primary: (page.pulse ? page.pulse.spCharCount : 1) === modelData
                                            text: qsTr("%1号").arg(modelData)
                                            onClicked: if (page.pulse && typeof page.pulse.setSpCharCount === "function")
                                                page.pulse.setSpCharCount(modelData)
                                        }
                                    }
                                }

                                Item { width: Math.round(6 * Theme.fontScale) }

                                Repeater {
                                    model: [
                                        { days: 90, label: qsTr("近 90 天") },
                                        { days: 180, label: qsTr("近 180 天") },
                                        { days: 365, label: qsTr("近 1 年 (365天)") }
                                    ]

                                    FButton {
                                        required property var modelData
                                        objectName: "barometerRange_" + modelData.days
                                        compact: true
                                        primary: (page.pulse ? page.pulse.barometerDays : 365) === modelData.days
                                        text: modelData.label
                                        onClicked: if (page.pulse) page.pulse.setBarometerDays(modelData.days)
                                    }
                                }

                                Item { Layout.fillWidth: true }
                            }

                            FLineChart {
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                series: {
                                    const b = page.pulse ? page.pulse.barometer : null
                                    if (!b) return []
                                    if (lpBrainView.lpChartMode === "brain") {
                                        if (b.brainProfitSeries && b.brainProfitSeries.length > 0)
                                            return b.brainProfitSeries
                                        if (b.brainProfitBars && b.brainProfitBars.length > 0) {
                                            const pts = []
                                            for (let i = 0; i < b.brainProfitBars.length; ++i)
                                                pts.push({ x: i, y: Number(b.brainProfitBars[i] || 0) })
                                            return [{ label: qsTr("脑浆净利（ISK）"), color: Theme.accentGreen, points: pts }]
                                        }
                                        return []
                                    }
                                    return b.spreadSeries || []
                                }
                                xLabels: page.pulse && page.pulse.barometer ? (page.pulse.barometer.xLabels || []) : []
                                candles: (lpBrainView.lpChartMode === "plex" && page.pulse && page.pulse.barometer)
                                         ? (page.pulse.barometer.plexCandles || []) : []
                                dailyBars: []
                                relativePct: false
                                rebaseToViewport: false
                                zoomable: true
                                emptyText: qsTr("暂无 PLEX / 脑浆走势数据 —— 请先在顶部「数据同步 ▾」拉取历史")
                            }
                        }
                    }

                    // 角色训练配置条（属性分配 / 脑插 / 生物学 / 角色 SP）
                    Rectangle {
                        objectName: "spProfileConfigBar"
                        Layout.fillWidth: true
                        implicitHeight: spProfileCol.implicitHeight + 2 * page.pad
                        radius: Theme.radiusSmall
                        color: Theme.bgSurface
                        border.width: 1
                        border.color: Theme.border

                        ColumnLayout {
                            id: spProfileCol
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.top: parent.top
                            anchors.margins: page.pad
                            spacing: Math.round(6 * Theme.fontScale)

                            Flow {
                                Layout.fillWidth: true
                                spacing: Math.round(8 * Theme.fontScale)

                                // 属性分配
                                Row {
                                    spacing: Math.round(3 * Theme.fontScale)
                                    Text {
                                        height: Math.round(24 * Theme.fontScale)
                                        verticalAlignment: Text.AlignVCenter
                                        text: qsTr("属性分配：")
                                        color: Theme.textSecondary
                                        font.family: Theme.fontFamily
                                        font.pixelSize: page.fntSmall
                                    }
                                    Repeater {
                                        model: [
                                            { key: "mapped", label: qsTr("专精 27/21") },
                                            { key: "balanced", label: qsTr("均衡 20/20") }
                                        ]
                                        FButton {
                                            required property var modelData
                                            compact: true
                                            primary: lpBrainView.spRemapMode === modelData.key
                                            text: modelData.label
                                            onClicked: {
                                                lpBrainView.spRemapMode = modelData.key
                                                lpBrainView._commitSpProfile()
                                            }
                                        }
                                    }
                                }

                                // 脑插
                                Row {
                                    spacing: Math.round(3 * Theme.fontScale)
                                    Text {
                                        height: Math.round(24 * Theme.fontScale)
                                        verticalAlignment: Text.AlignVCenter
                                        text: qsTr("脑插：")
                                        color: Theme.textSecondary
                                        font.family: Theme.fontFamily
                                        font.pixelSize: page.fntSmall
                                    }
                                    Repeater {
                                        model: [
                                            { val: 0, label: qsTr("无") },
                                            { val: 3, label: "+3" },
                                            { val: 4, label: "+4" },
                                            { val: 5, label: "+5" }
                                        ]
                                        FButton {
                                            required property var modelData
                                            compact: true
                                            primary: lpBrainView.spImplantBonus === modelData.val
                                            text: modelData.label
                                            onClicked: {
                                                lpBrainView.spImplantBonus = modelData.val
                                                lpBrainView._commitSpProfile()
                                            }
                                        }
                                    }
                                }

                                // 生物学
                                Row {
                                    spacing: Math.round(3 * Theme.fontScale)
                                    Text {
                                        height: Math.round(24 * Theme.fontScale)
                                        verticalAlignment: Text.AlignVCenter
                                        text: qsTr("生物学：")
                                        color: Theme.textSecondary
                                        font.family: Theme.fontFamily
                                        font.pixelSize: page.fntSmall
                                    }
                                    Repeater {
                                        model: [0, 1, 2, 3, 4, 5]
                                        FButton {
                                            required property int modelData
                                            compact: true
                                            primary: lpBrainView.spBiologyLevel === modelData
                                            text: "Lv" + modelData
                                            onClicked: {
                                                lpBrainView.spBiologyLevel = modelData
                                                lpBrainView._commitSpProfile()
                                            }
                                        }
                                    }
                                }

                                // 角色 SP 档位
                                Row {
                                    spacing: Math.round(3 * Theme.fontScale)
                                    Text {
                                        height: Math.round(24 * Theme.fontScale)
                                        verticalAlignment: Text.AlignVCenter
                                        text: qsTr("角色 SP：")
                                        color: Theme.textSecondary
                                        font.family: Theme.fontFamily
                                        font.pixelSize: page.fntSmall
                                    }
                                    Repeater {
                                        model: [
                                            { key: "lt5m", label: "<5M" },
                                            { key: "5to50m", label: "5–50M" },
                                            { key: "50to80m", label: "50–80M" },
                                            { key: "gt80m", label: ">80M" }
                                        ]
                                        FButton {
                                            required property var modelData
                                            compact: true
                                            primary: lpBrainView.spTier === modelData.key
                                            text: modelData.label
                                            onClicked: {
                                                lpBrainView.spTier = modelData.key
                                                lpBrainView._commitSpProfile()
                                            }
                                        }
                                    }
                                }
                            }

                            // 单月订阅成本预设
                            RowLayout {
                                objectName: "spMonthlyPlexRow"
                                Layout.fillWidth: true
                                spacing: Math.round(6 * Theme.fontScale)

                                Text {
                                    height: Math.round(24 * Theme.fontScale)
                                    verticalAlignment: Text.AlignVCenter
                                    text: qsTr("单月订阅成本：")
                                    color: Theme.textSecondary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: page.fntSmall
                                }

                                Repeater {
                                    model: [
                                        { val: 500, label: qsTr("500 PLEX (原价)") },
                                        { val: 325, label: qsTr("325 PLEX (年卡折合)") },
                                        { val: 200, label: qsTr("200 PLEX (MCT折合)") }
                                    ]
                                    FButton {
                                        required property var modelData
                                        objectName: "spMonthlyPlexBtn_" + modelData.val
                                        compact: true
                                        primary: lpBrainView.spMonthlyPlex === modelData.val
                                        text: modelData.label
                                        onClicked: {
                                            lpBrainView.spMonthlyPlex = modelData.val
                                            if (page.pulse && typeof page.pulse.setSpMonthlyPlex === "function")
                                                page.pulse.setSpMonthlyPlex(modelData.val)
                                        }
                                    }
                                }

                                Item { Layout.fillWidth: true }
                            }

                            // 动态计算结果摘要
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: Math.round(16 * Theme.fontScale)

                                Text {
                                    text: qsTr("训练速度：%1").arg(lpBrainView._trainingProfile && lpBrainView._trainingProfile.spPerHourText ? lpBrainView._trainingProfile.spPerHourText : "—")
                                    color: Theme.textPrimary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: page.fntSmall
                                    font.bold: true
                                }
                                Text {
                                    text: qsTr("月产 SP：%1").arg(lpBrainView._trainingProfile && lpBrainView._trainingProfile.monthlySpText ? lpBrainView._trainingProfile.monthlySpText : "—")
                                    color: Theme.textPrimary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: page.fntSmall
                                    font.bold: true
                                }
                                Text {
                                    text: qsTr("月可提取：%1").arg(lpBrainView._trainingProfile && lpBrainView._trainingProfile.monthlyExtractionsText ? lpBrainView._trainingProfile.monthlyExtractionsText : "—")
                                    color: Theme.accentGreen
                                    font.family: Theme.fontFamily
                                    font.pixelSize: page.fntSmall
                                    font.bold: true
                                }
                                Item { Layout.fillWidth: true }
                            }
                        }
                    }

                    // SP 获取成本与加速器对照表（精简 5 列：获取方式 / 获得 SP / 当前市价 / 折合 ISK/万SP / 相比月卡溢价）
                    FPanel {
                        objectName: "spCostTablePanel"
                        Layout.fillWidth: true
                        implicitHeight: Math.max(Math.round(140 * Theme.fontScale), spTableCol.implicitHeight + Math.round(38 * Theme.fontScale))
                        title: qsTr("SP 获取成本与加速器对照表")

                        ColumnLayout {
                            id: spTableCol
                            anchors.fill: parent
                            spacing: 0

                            RowLayout {
                                Layout.fillWidth: true
                                height: page.rowH
                                spacing: Math.round(6 * Theme.fontScale)
                                clip: true

                                Item {
                                    Layout.fillWidth: true
                                    Layout.minimumWidth: Math.round(180 * Theme.fontScale)
                                    Layout.fillHeight: true
                                    Text { anchors.fill: parent; text: qsTr("获取方式") + page.spSortArrow("method"); color: page.spSortKey === "method" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: page.fntSmall; font.bold: page.spSortKey === "method"; verticalAlignment: Text.AlignVCenter }
                                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: page.toggleSpSort("method") }
                                }
                                Item {
                                    Layout.preferredWidth: Math.round(92 * Theme.fontScale)
                                    Layout.fillHeight: true
                                    Text { anchors.fill: parent; text: qsTr("获得 SP") + page.spSortArrow("spGain"); color: page.spSortKey === "spGain" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: page.fntSmall; font.bold: page.spSortKey === "spGain"; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: page.toggleSpSort("spGain") }
                                }
                                Item {
                                    Layout.preferredWidth: Math.round(108 * Theme.fontScale)
                                    Layout.fillHeight: true
                                    Text { anchors.fill: parent; text: qsTr("当前市价") + page.spSortArrow("unitPrice"); color: page.spSortKey === "unitPrice" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: page.fntSmall; font.bold: page.spSortKey === "unitPrice"; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: page.toggleSpSort("unitPrice") }
                                }
                                Item {
                                    Layout.preferredWidth: Math.round(122 * Theme.fontScale)
                                    Layout.fillHeight: true
                                    Text { anchors.fill: parent; text: qsTr("折合 ISK/万SP") + page.spSortArrow("iskPer10kSp"); color: page.spSortKey === "iskPer10kSp" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: page.fntSmall; font.bold: page.spSortKey === "iskPer10kSp"; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: page.toggleSpSort("iskPer10kSp") }
                                }
                                Item {
                                    Layout.preferredWidth: Math.round(108 * Theme.fontScale)
                                    Layout.fillHeight: true
                                    Text { anchors.fill: parent; text: qsTr("相比月卡溢价") + page.spSortArrow("premiumVsOmegaPct"); color: page.spSortKey === "premiumVsOmegaPct" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: page.fntSmall; font.bold: page.spSortKey === "premiumVsOmegaPct"; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: page.toggleSpSort("premiumVsOmegaPct") }
                                }
                            }

                            Repeater {
                                model: page.sortedSpCostTable

                                Rectangle {
                                    required property var modelData
                                    required property int index
                                    readonly property bool isRec: modelData.recommended === true
                                    Layout.fillWidth: true
                                    height: page.rowH
                                    color: isRec ? Theme.bgSurfaceLight : (index % 2 === 1 ? Theme.bgDark : Theme.bgSurface)
                                    border.width: isRec ? 1 : 0
                                    border.color: Theme.accentGreen

                                    RowLayout {
                                        anchors.fill: parent
                                        spacing: Math.round(6 * Theme.fontScale)

                                        Item {
                                            Layout.fillWidth: true
                                            Layout.minimumWidth: Math.round(180 * Theme.fontScale)
                                            Layout.fillHeight: true

                                            HoverHandler { id: methodHover }
                                            ToolTip.visible: methodHover.hovered && (modelData.method || "") !== ""
                                            ToolTip.text: (modelData.method || "") + ((modelData.note || "") ? ("\n" + modelData.note) : "")

                                            RowLayout {
                                                anchors.fill: parent
                                                spacing: Math.round(6 * Theme.fontScale)

                                                Text {
                                                    Layout.fillWidth: true
                                                    Layout.fillHeight: true
                                                    text: modelData.method || "—"
                                                    color: isRec ? Theme.textBright : Theme.textPrimary
                                                    font.family: Theme.fontFamily
                                                    font.pixelSize: page.fntBase
                                                    font.bold: isRec
                                                    verticalAlignment: Text.AlignVCenter
                                                    elide: Text.ElideRight
                                                }

                                                Rectangle {
                                                    visible: isRec
                                                    Layout.alignment: Qt.AlignVCenter
                                                    implicitWidth: recBadgeTxt.implicitWidth + Math.round(8 * Theme.fontScale)
                                                    implicitHeight: Math.round(18 * Theme.fontScale)
                                                    radius: 3
                                                    color: Theme.bgDark
                                                    border.width: 1
                                                    border.color: Theme.accentGreen

                                                    Text {
                                                        id: recBadgeTxt
                                                        anchors.centerIn: parent
                                                        text: qsTr("最划算")
                                                        color: Theme.accentGreen
                                                        font.family: Theme.fontFamily
                                                        font.pixelSize: Math.max(9, page.fntSmall - 1)
                                                        font.bold: true
                                                    }
                                                }
                                            }
                                        }

                                        Text { Layout.preferredWidth: Math.round(92 * Theme.fontScale); Layout.fillHeight: true; text: modelData.spGainText || "—"; color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: page.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                                        Text { Layout.preferredWidth: Math.round(108 * Theme.fontScale); Layout.fillHeight: true; text: modelData.unitPriceText || modelData.priceText || "—"; color: Theme.textPrimary; font.family: Theme.fontFamily; font.pixelSize: page.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                                        Text { Layout.preferredWidth: Math.round(122 * Theme.fontScale); Layout.fillHeight: true; text: modelData.iskPer10kText || modelData.costPer100kText || "—"; color: Theme.accentGreen; font.family: Theme.fontFamily; font.pixelSize: page.fntBase; font.bold: true; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                                        Text { Layout.preferredWidth: Math.round(108 * Theme.fontScale); Layout.fillHeight: true; text: modelData.premiumVsOmegaText || "—"; color: page.tokenColor(modelData.premiumToken || ""); font.family: Theme.fontFamily; font.pixelSize: page.fntSmall; font.bold: isRec; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                                    }
                                }
                            }

                            Text {
                                Layout.fillWidth: true
                                Layout.topMargin: Math.round(6 * Theme.fontScale)
                                visible: !(page.pulse && page.pulse.barometer && page.pulse.barometer.spCostTable && page.pulse.barometer.spCostTable.length > 0)
                                text: qsTr("暂无 SP 成本对照数据 —— 请通过顶部「数据同步」拉取行情与历史")
                                color: Theme.textSecondary
                                font.family: Theme.fontFamily
                                font.pixelSize: page.fntSmall
                            }
                        }
                    }
                }

                // ═══════════════════════════════════════════════════
                //  VIEW 3: 宏观 MER (mer) — 完整保留原有 5 指数视图
                // ═══════════════════════════════════════════════════
                ColumnLayout {
                    visible: page.activeView === "mer"
                    Layout.fillWidth: true
                    spacing: page.pad

                    Rectangle {
                        objectName: "merGuidanceBanner"
                        Layout.fillWidth: true
                        implicitHeight: merGuideText.implicitHeight + Math.round(10 * Theme.fontScale)
                        radius: Theme.radiusSmall
                        color: Theme.bgSurfaceLight
                        border.width: 1
                        border.color: Theme.border

                        Text {
                            id: merGuideText
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.verticalCenter: parent.verticalCenter
                            anchors.leftMargin: page.pad
                            anchors.rightMargin: page.pad
                            text: qsTr("使用说明：CCP 官方月报口径 5 大宏观指数（看全服通胀与矿价大周期）；日常造船选品与 K 线请切回「产业链大盘」")
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: page.fntSmall
                            wrapMode: Text.WordWrap
                        }
                    }

                    FPanel {
                        objectName: "diagnosisPanel"
                        Layout.fillWidth: true
                        implicitHeight: diagCol.implicitHeight + 2 * page.pad

                        ColumnLayout {
                            id: diagCol
                            anchors.fill: parent
                            spacing: 4

                            RowLayout {
                                Layout.fillWidth: true
                                Text {
                                    text: qsTr("市场诊断")
                                    color: Theme.textPrimary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: page.fntBase
                                    font.bold: true
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: qsTr("（按指数与广度规则推导，不是预测、也不是投资建议）")
                                    color: Theme.textSecondary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: page.fntSmall
                                    elide: Text.ElideRight
                                }
                            }

                            Repeater {
                                model: page.pulse ? page.pulse.diagnosis : []

                                Text {
                                    required property var modelData
                                    Layout.fillWidth: true
                                    text: "· " + modelData.text
                                    color: page.tokenColor(modelData.token)
                                    font.family: Theme.fontFamily
                                    font.pixelSize: page.fntSmall
                                    wrapMode: Text.WordWrap
                                    lineHeight: 1.25
                                }
                            }
                        }
                    }

                    PulseIndexCards {
                        Layout.fillWidth: true
                        mode: "mer"
                        pulse: page.pulse
                        tokenColorFn: page.tokenColor
                        pad: page.pad
                        fntBase: page.fntBase
                        fntSmall: page.fntSmall
                    }

                    PulseChartPanel {
                        id: merChartPanel
                        Layout.fillWidth: true
                        mode: "mer"
                        pulse: page.pulse
                        tokenColorFn: page.tokenColor
                        chartSeriesFn: page.chartSeries
                        pad: page.pad
                        fntBase: page.fntBase
                        fntSmall: page.fntSmall
                        viewportHeight: pulseScroll.height
                        chartPanelHeight: page.chartPanelHeight
                        pinnedIndex: page.pinnedIndex
                        pinnedDetail: page.pinnedDetail
                        rangeDetail: page.rangeDetail
                        onPointClicked: (index) => page.togglePin(index)
                        onRangeSelected: (from, to) => page.showRangeStats(from, to)
                        onHeightCommitted: (h) => page.commitChartHeight(h)
                    }

                    FPanel {
                        objectName: "breadthSection"
                        Layout.fillWidth: true
                        implicitHeight: breadthCol.implicitHeight + Math.round(38 * Theme.fontScale)
                        title: qsTr("量价 / 广度")

                        ColumnLayout {
                            id: breadthCol
                            anchors.fill: parent
                            spacing: 4

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 2 * page.pad

                                Text {
                                    objectName: "turnoverText"
                                    text: page.pulse ? page.pulse.turnoverText : ""
                                    color: Theme.textPrimary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: page.fntBase
                                }
                                Text {
                                    objectName: "advDeclText"
                                    text: page.pulse ? page.pulse.advDeclText : ""
                                    color: Theme.textPrimary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: page.fntBase
                                }
                                Item { Layout.fillWidth: true }
                            }

                            Text {
                                objectName: "divergenceText"
                                Layout.fillWidth: true
                                visible: text !== ""
                                text: page.pulse ? page.pulse.divergenceText : ""
                                color: page.tokenColor(page.pulse ? page.pulse.divergenceToken : "")
                                font.family: Theme.fontFamily
                                font.pixelSize: page.fntBase
                                wrapMode: Text.WordWrap
                            }
                        }
                    }

                    PulseMoverTables {
                        Layout.fillWidth: true
                        mode: "mer"
                        pulse: page.pulse
                        tokenColorFn: page.tokenColor
                        pad: page.pad
                        fntBase: page.fntBase
                        fntSmall: page.fntSmall
                        rowH: page.rowH
                        onRowMenuRequested: (section, row, source, mouseX, mouseY) => {
                            page.openRowMenu(section, row, source, mouseX, mouseY)
                        }
                    }

                    FPanel {
                        objectName: "dataStatusSection"
                        Layout.fillWidth: true
                        implicitHeight: statusCol.implicitHeight + Math.round(38 * Theme.fontScale)
                        title: qsTr("数据状态（各中心快照天数与最后日期）")

                        ColumnLayout {
                            id: statusCol
                            anchors.fill: parent
                            spacing: 4

                            Flow {
                                Layout.fillWidth: true
                                spacing: page.pad

                                Repeater {
                                    model: page.pulse ? page.pulse.statusRows : []
                                    Text {
                                        required property var modelData
                                        text: modelData.text
                                        color: page.tokenColor(modelData.token)
                                        font.family: Theme.fontFamily
                                        font.pixelSize: page.fntSmall
                                    }
                                }
                            }

                            Text {
                                objectName: "statusHint"
                                Layout.fillWidth: true
                                visible: text !== ""
                                text: page.pulse ? page.pulse.statusHint : ""
                                color: Theme.accentYellow
                                font.family: Theme.fontFamily
                                font.pixelSize: page.fntSmall
                                wrapMode: Text.WordWrap
                            }
                        }
                    }
                }
            }
        }

        // ═══════════════════════════════════════════════════
        //  页面状态栏
        // ═══════════════════════════════════════════════════
        Rectangle {
            objectName: "pulseStatusBar"
            Layout.fillWidth: true
            implicitHeight: Math.max(28, page.fntSmall + 14)
            color: Theme.bgSurface

            Text {
                objectName: "statusText"
                anchors.fill: parent
                anchors.leftMargin: 2 * page.pad
                anchors.rightMargin: 2 * page.pad
                text: page.pulse ? page.pulse.statusText : ""
                color: Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: page.fntSmall
                verticalAlignment: Text.AlignVCenter
                elide: Text.ElideRight
            }
        }
    }

    PulseDetailDrawer {
        id: detailDrawer
        anchors.fill: parent
        z: 4
        pulse: page.pulse
        tokenColorFn: page.tokenColor
        chartSeriesFn: page.chartSeries
        pad: page.pad
        fntBase: page.fntBase
        fntSmall: page.fntSmall
        rowH: page.rowH
        drawerW: page.drawerW
    }

    Connections {
        target: page.pulse
        function onDataChanged() {
            if (page.pinnedIndex < 0 || !page.pulse) return
            const count = page.pulse.xLabels.length
            if (page.pinnedIndex >= count) {
                page.pinnedIndex = -1
                page.pinnedDetail = ({})
            } else {
                page.pinnedDetail = page.pulse.pointDetail(page.pinnedIndex)
            }
        }
    }

    Shortcut {
        sequence: "Esc"
        enabled: page.visible && (page.itemChartExpanded || page.pinnedIndex >= 0 || page.rangeDetail.ok === true)
        onActivated: {
            if (page.itemChartExpanded) {
                page.itemChartExpanded = false
            } else if (page.rangeDetail.ok === true) {
                page.clearRangeStats()
            } else if (page.pinnedIndex >= 0) {
                page.togglePin(page.pinnedIndex)
            }
        }
    }

    FMenu {
        id: rowMenu
        objectName: "rowMenu"
        property string section: "member"
        property int row: -1

        FMenuItem {
            objectName: "rowMenuCopyName"
            text: qsTr("复制名称")
            onTriggered: if (page.pulse) page.pulse.copyName(rowMenu.section, rowMenu.row)
        }
        FMenuItem {
            objectName: "rowMenuWatchlist"
            text: qsTr("加入关注列表")
            onTriggered: if (page.pulse) page.pulse.addToWatchlist(rowMenu.section, rowMenu.row)
        }
        FMenuItem {
            objectName: "rowMenuPlan"
            text: qsTr("加入制造列表")
            onTriggered: if (page.pulse) page.pulse.addToPlan(rowMenu.section, rowMenu.row)
        }
    }
}
