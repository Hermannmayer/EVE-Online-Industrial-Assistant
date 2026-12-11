import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../components"

/* 大盘 Tab —— 规格见 `docs/dev/market-monitor-plan.md` §4.1。
 *
 * 页面分区（区域名照 `docs/dev/ui-blueprint.md`）：
 *   页面工具栏：「7 日均线」开关 + 「刷新指数」（后台重算物化表）
 *   内容区（整页一条 Flickable）：指数卡 ×5 → 主图（五条基期=100 的指数折线）
 *        → 量价/广度 → 篮子成员表 → 异动榜两区（合格成分 / 全市场）→ 数据状态行
 *   右侧抽屉：点异动行弹出的 BOM 传导链（层级缩进 / 用量 / 成本占比 / 30-90-180 涨跌 /
 *        未跟涨高亮 / 口径标签）
 *   页面状态栏：本页本地数据的概况
 *
 * 业务全在 `ui_qml/bridge/market_pulse_bridge.py`，这里只画与转发 ——
 * 格式化（`—`、千分位、百分点、份额）与配色 token 都在桥里算好。
 *
 * ⚠️ 三条硬约束：
 *  1. 颜色一律 `Theme.*`（token 由桥给**名字**，这里翻成色值，见 `tokenColor`）；
 *  2. **不用 `Canvas`** —— 离屏截图路径下 Canvas 整块是空的（见 FLineChart 头部说明），
 *     折线交给共享组件 `FLineChart`（Shape 画线）；
 *  3. 表格**列宽只在函数里算一次**（`*Widths()`），表头与数据行共用同一份 ——
 *     两处各算一遍必然错位（表头对不齐数据是这页最容易出的外观缺陷）。
 */
Item {
    id: page

    /* 大盘桥。常规挂页（注册表按 `bridge` 注入）与「两个 Tab 共用一个页面」的容器
     * （那时 `bridge` 被关注页占着，大盘桥按 `pulseBridge` 注入）都认。
     * 别名**不与 context property 同名** —— 同名声明会遮蔽它，恒为 null 且不报错
     * （见 TradePage 顶部的同款说明）。 */
    readonly property var pulse: typeof pulseBridge !== "undefined" ? pulseBridge
                               : (typeof bridge !== "undefined" ? bridge : null)

    readonly property int fntBase: Math.round(12 * Theme.fontScale)
    readonly property int fntSmall: Math.round(11 * Theme.fontScale)
    readonly property int pad: Theme.spacingSm
    readonly property int rowH: Math.max(22, Math.round(12 * Theme.fontScale) + 10)
    readonly property int cardW: Math.round(226 * Theme.fontScale)
    readonly property int cardH: Math.round(130 * Theme.fontScale)  // 含副标题（构成/口径）一行
    readonly property int chgColW: Math.round(38 * Theme.fontScale)
    readonly property int drawerW: Math.round(560 * Theme.fontScale)
    readonly property int indentW: Math.round(12 * Theme.fontScale)

    // ── 图表舞台 / 钉住（页面本地状态：桥只管数据与持久化）──────
    //: 钉住的 x 序号（-1 = 未钉住）；再点同一天取消
    property int pinnedIndex: -1
    //: 钉住那天的明细（桥 `pointDetail()` 的结果；空 dict = 没有可显示的）
    property var pinnedDetail: ({})
    //: 拖选区间的统计结果（桥 `rangeStats()` 的结果；ok=false 表示没选/没数据）
    property var rangeDetail: ({})
    //: 物品走势放大态（覆盖整页的查看视图，Esc 退出）
    property bool itemChartExpanded: false

    //: 主图高度：拖过就用桥里存的，没拖过按视口 55%（用户口径：「太窄了，就一长条」）
    readonly property int chartPanelHeight: {
        if (page.pulse && page.pulse.chartHeight > 0)
            return page.pulse.chartHeight
        return Math.max(Math.round(320 * Theme.fontScale), Math.round(pulseScroll.height * 0.55))
    }

    /* 桥给的 token 名 → 主题色：颜色只在这里取，切主题自动跟着变
     * （同 `dialogs/ImportReviewDialog.qml` 的 `tokenColor`）。 */
    function tokenColor(token) {
        switch (token) {
        case "PRIMARY":
            return Theme.primary;
        case "ACCENT_GREEN":
            return Theme.accentGreen;
        case "ACCENT_RED":
            return Theme.accentRed;
        case "ACCENT_YELLOW":
            return Theme.accentYellow;
        case "ACCENT_ORANGE":
            return Theme.accentOrange;
        case "ACCENT_PURPLE":
            return Theme.accentPurple;
        case "ACCENT_CYAN":
            return Theme.accentCyan;
        case "TEXT_BRIGHT":
            return Theme.textBright;
        default:
            return Theme.textSecondary;
        }
    }

    /* FLineChart 要的是 `{label,color,points}`；桥给的是 token 名，这里翻成色值。
     * `series` 不是 `model`，每次求值新建数组不会碰到「新数组喂 syncView 会崩」那个坑
     * （见 TradePage 表头那段）。 */
    function chartSeries(rows) {
        const out = [];
        for (let i = 0; rows && i < rows.length; ++i) {
            const row = rows[i];
            out.push({
                "label": row.label,
                "color": page.tokenColor(row.token),
                "points": row.points,
                // 图例带上「现值 · 30 日涨跌」（FLineChart 的 note）——漏了这个字段，
                // 五条线在图上就只剩名字，看不出各自什么水平
                "note": row.note || ""
            });
        }
        return out;
    }

    /* 点图上的某一天：第一次 = 钉住并拉明细，再点同一天 = 取消。
     * 明细由桥算（格式化/口径都在桥里），页面只决定「钉住哪一天」——
     * 两处各算一遍涨跌，迟早会与图上的数值对不上。 */
    function togglePin(index) {
        if (index < 0)
            return
        if (index === page.pinnedIndex) {
            page.pinnedIndex = -1
            page.pinnedDetail = ({})
            return
        }
        page.pinnedIndex = index
        page.pinnedDetail = page.pulse ? page.pulse.pointDetail(index) : ({})
    }

    /* Shift+拖选一段 → 区间统计。桥算数据、页面只画；两种底部条（钉住 / 区间）
     * 只留一个 —— 同时显示会把「这一天」和「这一段」混成一条，读起来更容易错。 */
    function showRangeStats(from, to) {
        if (!page.pulse)
            return
        page.rangeDetail = page.pulse.rangeStats(from, to)
        page.pinnedIndex = -1
        page.pinnedDetail = ({})
    }

    function clearRangeStats() {
        page.rangeDetail = ({})
        if (pulseChart)
            pulseChart.clearSelection()
    }

    //: 拖动松手才落盘（拖动过程每像素写一次设置文件没有意义）
    function commitChartHeight(height) {
        if (page.pulse)
            page.pulse.setChartHeight(height)
    }

    // ── 三张表的列宽（单位 px，已按全局字号缩放）────────────────
    //: 第 0 列（名称）吃剩余宽度，所以数组第 0 项是占位 0。
    //: 「贡献」= 权重 × 30 日涨跌（百分点）——指数跌 8% 时一眼看出是谁在拖；
    //: 只按权重排序看不出这件事（最大成分未必是最大拖累）。
    function memberWidths() {
        return [0, Math.round(84 * Theme.fontScale), Math.round(104 * Theme.fontScale),
                Math.round(78 * Theme.fontScale), Math.round(74 * Theme.fontScale),
                Math.round(52 * Theme.fontScale)];
    }

    function moverWidths() {
        return [0, Math.round(104 * Theme.fontScale), Math.round(72 * Theme.fontScale),
                Math.round(96 * Theme.fontScale), Math.round(64 * Theme.fontScale),
                Math.round(46 * Theme.fontScale), Math.round(110 * Theme.fontScale)];
    }

    function chainWidths() {
        return [0, Math.round(64 * Theme.fontScale), Math.round(64 * Theme.fontScale),
                Math.round(58 * Theme.fontScale), Math.round(58 * Theme.fontScale),
                Math.round(58 * Theme.fontScale), Math.round(62 * Theme.fontScale)];
    }

    //: 名称列 = 总宽 − 其余固定列（下限 90，窄窗口下宁可截断也不要负宽度）
    function nameWidth(widths, total) {
        let fixed = 0;
        for (let i = 1; i < widths.length; ++i)
            fixed += widths[i];
        return Math.max(90, total - fixed);
    }

    //: 表头单元：与数据行同一个形状（列宽来自同一个 `widths`，不会错位）
    function headCells(labels, widths, total) {
        const out = [];
        const nameW = page.nameWidth(widths, total);
        for (let i = 0; i < labels.length; ++i) {
            out.push({
                "text": labels[i],
                "w": i === 0 ? nameW : widths[i],
                "indent": 0,
                "color": Theme.textSecondary,
                "right": i > 0,
                "bold": false,
                "size": page.fntSmall
            });
        }
        return out;
    }

    function memberHead(total) {
        return page.headCells([qsTr("成分"), qsTr("权重"), qsTr("现价"), qsTr("30 日涨跌"),
                               qsTr("贡献"), qsTr("触顶")],
                              page.memberWidths(), total);
    }

    function memberRow(row, total) {
        const widths = page.memberWidths();
        return [
            { "text": row.name, "w": page.nameWidth(widths, total), "indent": 0,
              "color": Theme.textPrimary, "right": false, "bold": false, "size": page.fntBase },
            { "text": row.weightText, "w": widths[1], "indent": 0,
              "color": Theme.textPrimary, "right": true, "bold": false, "size": page.fntBase },
            { "text": row.priceText, "w": widths[2], "indent": 0,
              "color": Theme.textPrimary, "right": true, "bold": false, "size": page.fntBase },
            { "text": row.chg30Text, "w": widths[3], "indent": 0,
              "color": page.tokenColor(row.chg30Token), "right": true, "bold": false, "size": page.fntBase },
            { "text": row.contribText, "w": widths[4], "indent": 0,
              "color": page.tokenColor(row.contribToken), "right": true, "bold": false, "size": page.fntBase },
            { "text": row.capped ? qsTr("已触顶") : "", "w": widths[5], "indent": 0,
              "color": Theme.accentYellow, "right": false, "bold": false, "size": page.fntSmall }
        ];
    }

    function moverHead(total) {
        return page.headCells([qsTr("物品"), qsTr("现价"), qsTr("涨跌"), qsTr("日成交量"),
                               qsTr("量比"), qsTr("流动性"), qsTr("命中指数")],
                              page.moverWidths(), total);
    }

    function moverRow(row, total) {
        const widths = page.moverWidths();
        return [
            { "text": row.name, "w": page.nameWidth(widths, total), "indent": 0,
              "color": Theme.textPrimary, "right": false, "bold": false, "size": page.fntBase },
            { "text": row.priceText, "w": widths[1], "indent": 0,
              "color": Theme.textPrimary, "right": true, "bold": false, "size": page.fntBase },
            { "text": row.chgText, "w": widths[2], "indent": 0,
              "color": page.tokenColor(row.chgToken), "right": true, "bold": true, "size": page.fntBase },
            { "text": row.volumeText, "w": widths[3], "indent": 0,
              "color": Theme.textSecondary, "right": true, "bold": false, "size": page.fntSmall },
            { "text": row.ratioText, "w": widths[4], "indent": 0,
              "color": Theme.textSecondary, "right": true, "bold": false, "size": page.fntSmall },
            // 「薄」= 近 N 日日均成交量太低（百分比很可能只是一笔成交推出来的）；
            // 「极端」= |涨幅| ≥ 200%，可能是真行情也可能是数据问题 —— 标出来让人自己判断
            { "text": row.thin ? qsTr("薄") : (row.extreme ? qsTr("极端") : ""), "w": widths[5], "indent": 0,
              "color": row.thin ? Theme.accentYellow : Theme.accentOrange, "right": false, "bold": false,
              "size": page.fntSmall },
            { "text": row.indexText, "w": widths[6], "indent": 0,
              "color": Theme.textSecondary, "right": true, "bold": false, "size": page.fntSmall }
        ];
    }

    function chainHead(total) {
        return page.headCells([qsTr("传导层级（点物品行 → 它的上游材料）"), qsTr("用量"), qsTr("成本占比"),
                               qsTr("30日"), qsTr("90日"), qsTr("180日"), qsTr("口径")],
                              page.chainWidths(), total);
    }

    function chainRow(row, total) {
        const widths = page.chainWidths();
        const level = Math.max(0, row.level - 1);
        return [
            // 层级用左内边距缩进（不是改 x：Row 会覆盖子项 x，改 x 会触发绑定冲突）
            { "text": (row.notCaughtUp ? "⚠ " : "") + (row.level > 1 ? "└ " : "") + row.name,
              "w": page.nameWidth(widths, total), "indent": level * page.indentW,
              "color": row.notCaughtUp ? Theme.accentYellow : Theme.textPrimary,
              "right": false, "bold": row.notCaughtUp, "size": page.fntBase },
            { "text": row.qtyText, "w": widths[1], "indent": 0,
              "color": Theme.textPrimary, "right": true, "bold": false, "size": page.fntBase },
            { "text": row.costShareText, "w": widths[2], "indent": 0,
              "color": Theme.textPrimary, "right": true, "bold": false, "size": page.fntBase },
            { "text": row.chg30Text, "w": widths[3], "indent": 0,
              "color": page.tokenColor(row.chg30Token), "right": true, "bold": false, "size": page.fntSmall },
            { "text": row.chg90Text, "w": widths[4], "indent": 0,
              "color": page.tokenColor(row.chg90Token), "right": true, "bold": false, "size": page.fntSmall },
            { "text": row.chg180Text, "w": widths[5], "indent": 0,
              "color": page.tokenColor(row.chg180Token), "right": true, "bold": false, "size": page.fntSmall },
            { "text": row.sourceText, "w": widths[6], "indent": 0,
              "color": Theme.textSecondary, "right": true, "bold": false, "size": page.fntSmall }
        ];
    }

    //: 挂载即拉一次本地数据（全是本地库的读，不碰网络；失败的那块由桥退化成空）
    Component.onCompleted: if (page.pulse)
        page.pulse.refresh()

    /* 行右键：把菜单弹在鼠标处。
     * `source` 是发出事件的 MouseArea —— 坐标必须先 `mapToItem` 到 page：`FMenu` 是声明在
     * page 下的 Popup，x/y 用的是**本页坐标系**，直接给 mouse.x/y 会错位（表格还在
     * Flickable 里，滚动之后差得更多）。同 `WatchlistPage` 的 `onRowRightClicked`。 */
    function openRowMenu(section, row, source, mouseX, mouseY) {
        const p = source.mapToItem(page, mouseX, mouseY);
        rowMenu.section = section;
        rowMenu.row = row;
        rowMenu.x = p.x;
        rowMenu.y = p.y;
        rowMenu.openSoon();
    }

    // 整页不透明底（宿主是透明清屏的 QQuickWidget，见 TradePage 的同款说明）
    Rectangle {
        anchors.fill: parent
        color: Theme.bgDark
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        // ═══════════════════════════════════════════════════
        //  页面工具栏
        // ═══════════════════════════════════════════════════
        RowLayout {
            objectName: "pulseToolbar"
            Layout.fillWidth: true
            Layout.margins: page.pad
            spacing: page.pad

            Text {
                text: qsTr("市场大盘")
                color: Theme.textBright
                font.family: Theme.fontFamily
                font.pixelSize: Math.round(15 * Theme.fontScale)
                font.bold: true
                verticalAlignment: Text.AlignVCenter
            }

            Text {
                text: qsTr("（基期=100 · 只用 Jita 成交均价）")
                color: Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: page.fntSmall
                verticalAlignment: Text.AlignVCenter
            }

            Item {
                Layout.fillWidth: true
            }

            FCheckBox {
                objectName: "ma7Box"
                text: qsTr("7 日均线")
                checked: page.pulse ? page.pulse.showMa7 : false
                onToggled: if (page.pulse)
                    page.pulse.setShowMa7(checked)
            }

            FButton {
                objectName: "refreshIndexButton"
                primary: true
                text: (page.pulse && page.pulse.busy) ? qsTr("重算中…") : qsTr("刷新指数")
                enabled: page.pulse ? !page.pulse.busy : false
                onClicked: if (page.pulse)
                    page.pulse.refreshIndex()
            }
        }

        // ═══════════════════════════════════════════════════
        //  内容区（整页一条 Flickable：内部各表不再各自滚动，
        //  否则窄窗口里会变成「滚动条套滚动条」）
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

            ScrollBar.vertical: ScrollBar {
                policy: ScrollBar.AsNeeded
            }

            /* 内容是一整条 ColumnLayout（不是 Column）：分区容器 `FSection` / `FPanel`
             * 的 `implicitHeight` 要靠布局系统抬成实际高度 —— 放在朴素 `Column` 里
             * 位置器**不会**改子项高度，它们会塌成 0 高（整块看不见，且不报错）。
             * 同 `components/FMarketTab.qml` 的 Flickable + ColumnLayout 写法。 */
            ColumnLayout {
                id: body
                x: page.pad
                y: page.pad
                width: pulseScroll.width - 2 * page.pad
                spacing: page.pad

                // ── 0. 首次使用引导（可关，关掉只影响本次会话）────────
                FPanel {
                    objectName: "guidePanel"
                    Layout.fillWidth: true
                    visible: page.pulse ? page.pulse.guideVisible : false
                    implicitHeight: guideCol.implicitHeight + 2 * page.pad

                    ColumnLayout {
                        id: guideCol
                        anchors.fill: parent
                        anchors.margins: page.pad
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
                                text: qsTr("知道了")
                                onClicked: if (page.pulse)
                                    page.pulse.dismissGuide()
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

                // ── 0b. 市场诊断：把指数/广度翻译成「那我该干什么」──
                FPanel {
                    objectName: "diagnosisPanel"
                    Layout.fillWidth: true
                    implicitHeight: diagCol.implicitHeight + 2 * page.pad

                    ColumnLayout {
                        id: diagCol
                        anchors.fill: parent
                        anchors.margins: page.pad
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
                                /* 明说这是规则推导：不写这句，用户会当成预测/投资建议 */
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

                // ── 1. 指数卡 ×5 ────────────────────────────────
                Flow {
                    objectName: "indexCards"
                    Layout.fillWidth: true
                    spacing: page.pad

                    Repeater {
                        model: page.pulse ? page.pulse.cards : []

                        Rectangle {
                            id: indexCard

                            required property var modelData

                            readonly property bool picked: modelData.selected === true

                            width: page.cardW
                            height: page.cardH
                            radius: Theme.radius
                            color: indexCard.picked ? Theme.bgSurfaceLight : Theme.bgSurface
                            border.width: indexCard.picked ? 2 : 1
                            border.color: indexCard.picked ? Theme.primary : Theme.border

                            Column {
                                anchors.fill: parent
                                anchors.margins: page.pad
                                spacing: 2

                                Text {
                                    width: parent.width
                                    text: indexCard.modelData.label
                                    color: Theme.textPrimary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: page.fntBase
                                    font.bold: true
                                    elide: Text.ElideRight
                                }

                                /* 「这个指数由什么构成、怎么加权」——用户不知道 MPI/PPPI 是什么，
                                 * 没有这一行就得靠记忆。文案在桥里（`_CARD_META`）。 */
                                Text {
                                    objectName: "indexCardSubtitle"
                                    width: parent.width
                                    text: indexCard.modelData.subtitle || ""
                                    color: Theme.textSecondary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: page.fntSmall
                                    elide: Text.ElideRight
                                }

                                Text {
                                    text: indexCard.modelData.valueText
                                    color: Theme.textBright
                                    font.family: Theme.fontFamily
                                    font.pixelSize: Math.round(19 * Theme.fontScale)
                                    font.bold: true
                                }

                                Text {
                                    width: parent.width
                                    text: indexCard.modelData.baseDate + " · " + indexCard.modelData.days + qsTr(" 天")
                                    color: Theme.textSecondary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: page.fntSmall
                                    elide: Text.ElideRight
                                }

                                Row {
                                    spacing: 2

                                    Repeater {
                                        model: indexCard.modelData.chgs

                                        Column {
                                            id: chgCol

                                            required property var modelData

                                            width: page.chgColW

                                            Text {
                                                width: parent.width
                                                text: chgCol.modelData.label
                                                color: Theme.textSecondary
                                                font.family: Theme.fontFamily
                                                font.pixelSize: page.fntSmall
                                                horizontalAlignment: Text.AlignRight
                                            }

                                            Text {
                                                width: parent.width
                                                text: chgCol.modelData.text
                                                color: page.tokenColor(chgCol.modelData.token)
                                                font.family: Theme.fontFamily
                                                font.pixelSize: page.fntSmall
                                                font.bold: true
                                                horizontalAlignment: Text.AlignRight
                                            }
                                        }
                                    }
                                }

                                Text {
                                    objectName: "indexCardHint"
                                    width: parent.width
                                    visible: indexCard.modelData.hint !== ""
                                    /* 文案由桥给（口径/基期提示），因为这三种情况要说的话不一样：
                                     * 「基期短，长窗口不全」是数据不足；PLEX 是**全服统一价**、
                                     * 口径与另外四条不同 —— 写死在这里必然有一边是误导。 */
                                    text: indexCard.modelData.hint
                                    color: Theme.accentYellow
                                    font.family: Theme.fontFamily
                                    font.pixelSize: page.fntSmall
                                    elide: Text.ElideRight
                                }
                            }

                            // 点卡切换选中：再点一次取消（成员表跟着切）；悬停看「怎么看」
                            MouseArea {
                                objectName: "indexCardHover"
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: if (page.pulse)
                                    page.pulse.selectIndex(indexCard.modelData.key)

                                ToolTip.visible: containsMouse && !!indexCard.modelData.toolTipText
                                ToolTip.text: indexCard.modelData.toolTipText || ""
                                ToolTip.delay: 400
                            }
                        }
                    }
                }

                Text {
                    objectName: "cardsEmpty"
                    Layout.fillWidth: true
                    visible: page.pulse ? page.pulse.cards.length === 0 : true
                    text: qsTr("还没有指数数据 —— 先在顶栏点「更新价格」补成交均价历史，再点右上「刷新指数」")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: page.fntBase
                    wrapMode: Text.WordWrap
                }

                // ── 2. 主图（五条指数折线）───────────────────────
                /* 主图舞台：标题 + 时间粒度 + 折线 + 底部拖拽调高。
                 * 高度来自 `chartPanelHeight`（拖过就沿用，否则视口 55%）——
                 * 原来是固定 268px、宽度撑满，宽高比约 11:1，用户报「太窄了，就一长条」。
                 * ⚠️ `FChartStage` 的子项塞在普通 `Item` 里，`Layout.*` 会被静默忽略 ——
                 * 必须用 anchors 自己定位（与原 `FPanel` 的坑一致）。 */
                FChartStage {
                    id: chartStage

                    objectName: "chartPanel"
                    Layout.fillWidth: true
                    // 高度以组件自己的 `stageHeight` 为准：拖动是逐帧改它，
                    // 若这里绑页面的值，拖动过程高度不会跟手（松手才跳，stage-dev 实测过）。
                    Layout.preferredHeight: chartStage.stageHeight
                    minHeight: Math.round(240 * Theme.fontScale)
                    maxHeight: Math.max(page.chartPanelHeight, Math.round(pulseScroll.height * 0.92))
                    title: page.pulse && page.pulse.showMa7
                           ? qsTr("五大指数 · 7 日均线（基期=100）")
                           : qsTr("五大指数（基期=100）")
                    note: page.pulse ? page.pulse.baseNote : ""
                    onHeightEdited: (height) => page.commitChartHeight(height)
                    // 「放大」= 拉到视口 92%（不切页面态），再点「还原」回默认高度；
                    // 两者都只是改高度，用户仍能看到上下文的其它区块。
                    expanded: chartStage.stageHeight >= Math.round(pulseScroll.height * 0.85)
                    onExpandRequested: page.commitChartHeight(Math.round(pulseScroll.height * 0.92))
                    onCollapseRequested: page.commitChartHeight(Math.max(Math.round(320 * Theme.fontScale),
                                                                         Math.round(pulseScroll.height * 0.55)))

                    /* 时间粒度：用户口径「我想看近 7 日或者近 30 天的，这个时间粒度没有筛选」。
                     * 切粒度只切已加载的点（`setRangeIndex`），不重读库 → 瞬时。 */
                    RowLayout {
                        id: rangeBar

                        objectName: "rangeBar"
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.top: parent.top
                        height: Math.round(24 * Theme.fontScale)
                        spacing: 2

                        Repeater {
                            model: page.pulse ? page.pulse.rangeLabels : []

                            Rectangle {
                                required property var modelData
                                required property int index

                                readonly property bool active: page.pulse && page.pulse.rangeIndex === index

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
                                    font.pixelSize: page.fntSmall
                                }

                                MouseArea {
                                    id: rangeMouse
                                    anchors.fill: parent
                                    hoverEnabled: true
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: if (page.pulse)
                                        page.pulse.setRangeIndex(index)
                                }
                            }
                        }

                        Item {
                            Layout.fillWidth: true
                        }

                        // 滚轮很容易缩放过头：给一个明确的「复位缩放」出口
                        FButton {
                            objectName: "chartResetViewButton"
                            compact: true
                            visible: pulseChart.zoomed
                            text: qsTr("复位缩放")
                            onClicked: pulseChart.resetView()
                        }

                        // 钉住的提示与取消：钉住之后必须能一眼看出「怎么退出去」
                        Text {
                            objectName: "pinHintText"
                            visible: page.pinnedIndex >= 0
                            text: page.pinnedDetail.date
                                  ? qsTr("已钉住 %1 · Esc 取消").arg(page.pinnedDetail.date)
                                  : qsTr("已钉住 · Esc 取消")
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: page.fntSmall
                        }
                    }

                    FLineChart {
                        id: pulseChart

                        objectName: "pulseChart"
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.top: rangeBar.bottom
                        anchors.topMargin: 4
                        // 明细条占住底部时图跟着让位（覆盖在数据上就是另一个「看不见值」的坑）
                        anchors.bottom: pinStrip.visible ? pinStrip.top : parent.bottom
                        series: page.chartSeries(page.pulse ? page.pulse.displaySeries : [])
                        xLabels: page.pulse ? page.pulse.xLabels : []
                        normalize: true
                        // 图上写明基期是哪天（用户问过「100 是从什么日期开始的」）
                        baseNote: page.pulse ? page.pulse.baseNote : ""
                        emptyText: qsTr("暂无指数序列 —— 先在顶栏「更新价格」补历史，再点「刷新指数」")
                        interactive: true
                        pinnedIndex: page.pinnedIndex
                        onPointClicked: (index) => page.togglePin(index)
                        // 滚轮缩放 / 左键拖拽平移 / Shift+左键拖选（出手成区间统计）
                        zoomable: true
                        onRangeSelected: (from, to) => page.showRangeStats(from, to)
                    }

                    /* 钉住那天的明细：日期 + 各指数的点位与 1/7/30 日涨跌。
                     * 用户口径：「点击可以查看详细的数据」。放图下而不是气泡里 ——
                     * 五个指数并排才看得清，也不会盖住曲线。明细的计算全在桥里
                     * （`pointDetail`），页面只画。 */
                    Rectangle {
                        id: pinStrip

                        objectName: "pinDetailStrip"
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.bottom: parent.bottom
                        height: visible ? pinContent.implicitHeight + 2 * page.pad : 0
                        // 两种底部条共用这一块：钉住某天（明细）或拖选一段（区间统计）
                        visible: page.pinnedIndex >= 0 || page.rangeDetail.ok === true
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
                            anchors.margins: page.pad
                            spacing: 2

                            RowLayout {
                                width: pinContent.width

                                Text {
                                    objectName: "pinDetailDate"
                                    // 区间模式优先：拖选后用户要看的是「这一段」，不是被清掉的那一天
                                    text: page.rangeDetail.ok === true
                                          ? qsTr("区间 %1 ~ %2（%3 个交易日）")
                                                .arg(page.rangeDetail.fromDate)
                                                .arg(page.rangeDetail.toDate)
                                                .arg(page.rangeDetail.days)
                                          : (page.pinnedDetail.date ? page.pinnedDetail.date : "")
                                    color: Theme.textBright
                                    font.family: Theme.fontFamily
                                    font.pixelSize: page.fntSmall
                                    font.bold: true
                                }

                                Text {
                                    text: page.rangeDetail.ok === true
                                          ? qsTr("（区间涨跌 · 最高 / 最低 / 波动幅度 · Esc 关闭）")
                                          : qsTr("（当天各指数点位 · 再点同一天或按 Esc 取消）")
                                    color: Theme.textSecondary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: page.fntSmall
                                }

                                Item {
                                    Layout.fillWidth: true
                                }
                            }

                            Row {
                                visible: page.pinnedIndex >= 0
                                width: pinContent.width
                                spacing: page.pad

                                Repeater {
                                    model: (page.pinnedDetail && page.pinnedDetail.rows) ? page.pinnedDetail.rows : []

                                    Column {
                                        required property var modelData

                                        width: Math.max(80, (pinContent.width - 4 * page.pad) / 5)
                                        spacing: 1

                                        // 点这一列 = 选中该指数（成员表跟着切）；用 TapHandler 而不是
                                        // MouseArea：位置器（Row）里的 anchors 会被静默忽略。
                                        TapHandler {
                                            objectName: "pinDetailPick"
                                            enabled: page.pulse !== null && modelData.key !== undefined
                                            cursorShape: Qt.PointingHandCursor
                                            onTapped: if (page.pulse)
                                                page.pulse.selectIndex(modelData.key)
                                        }

                                        Text {
                                            width: parent.width
                                            text: modelData.label
                                            color: Theme.textSecondary
                                            font.family: Theme.fontFamily
                                            font.pixelSize: page.fntSmall
                                            elide: Text.ElideRight
                                        }

                                        Text {
                                            width: parent.width
                                            text: modelData.valueText
                                            color: page.tokenColor(modelData.token)
                                            font.family: Theme.fontFamily
                                            font.pixelSize: page.fntBase
                                            font.bold: true
                                        }

                                        Row {
                                            spacing: 3

                                            Text {
                                                text: qsTr("日")
                                                color: Theme.textSecondary
                                                font.family: Theme.fontFamily
                                                font.pixelSize: page.fntSmall
                                            }
                                            Text {
                                                text: modelData.chg1Text
                                                color: page.tokenColor(modelData.chg1Token)
                                                font.family: Theme.fontFamily
                                                font.pixelSize: page.fntSmall
                                            }
                                            Text {
                                                text: qsTr("7日")
                                                color: Theme.textSecondary
                                                font.family: Theme.fontFamily
                                                font.pixelSize: page.fntSmall
                                            }
                                            Text {
                                                text: modelData.chg7Text
                                                color: page.tokenColor(modelData.chg7Token)
                                                font.family: Theme.fontFamily
                                                font.pixelSize: page.fntSmall
                                            }
                                            Text {
                                                text: qsTr("30日")
                                                color: Theme.textSecondary
                                                font.family: Theme.fontFamily
                                                font.pixelSize: page.fntSmall
                                            }
                                            Text {
                                                text: modelData.chg30Text
                                                color: page.tokenColor(modelData.chg30Token)
                                                font.family: Theme.fontFamily
                                                font.pixelSize: page.fntSmall
                                            }
                                        }
                                    }
                                }

                                Row {
                                    visible: page.rangeDetail.ok === true
                                    width: pinContent.width
                                    spacing: page.pad

                                    Repeater {
                                        model: (page.rangeDetail && page.rangeDetail.rows) ? page.rangeDetail.rows : []

                                        Column {
                                            required property var modelData

                                            width: Math.max(80, (pinContent.width - 4 * page.pad) / 5)
                                            spacing: 1

                                            TapHandler {
                                                objectName: "rangeDetailPick"
                                                enabled: page.pulse !== null && modelData.key !== undefined
                                                cursorShape: Qt.PointingHandCursor
                                                onTapped: if (page.pulse)
                                                    page.pulse.selectIndex(modelData.key)
                                            }

                                            Text {
                                                width: parent.width
                                                text: modelData.label
                                                color: Theme.textSecondary
                                                font.family: Theme.fontFamily
                                                font.pixelSize: page.fntSmall
                                                elide: Text.ElideRight
                                            }

                                            Text {
                                                width: parent.width
                                                text: modelData.chgText
                                                color: page.tokenColor(modelData.chgToken)
                                                font.family: Theme.fontFamily
                                                font.pixelSize: page.fntBase
                                                font.bold: true
                                            }

                                            Text {
                                                width: parent.width
                                                text: qsTr("高 %1 · 低 %2 · 波 %3")
                                                      .arg(modelData.highText).arg(modelData.lowText).arg(modelData.rangeText)
                                                color: Theme.textSecondary
                                                font.family: Theme.fontFamily
                                                font.pixelSize: page.fntSmall
                                                elide: Text.ElideRight
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }

                // ── 3. 量价 / 广度 ──────────────────────────────
                FSection {
                    objectName: "breadthSection"
                    title: qsTr("量价 / 广度")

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

                        Item {
                            Layout.fillWidth: true
                        }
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

                // ── 4. 篮子成员表 ───────────────────────────────
                FSection {
                    objectName: "memberSection"
                    title: qsTr("篮子成员 · ") + (page.pulse ? page.pulse.membersNote : "")

                    Column {
                        id: memberTable

                        Layout.fillWidth: true
                        spacing: 0

                        Row {
                            width: memberTable.width
                            height: page.rowH

                            Repeater {
                                model: page.memberHead(memberTable.width)

                                Text {
                                    required property var modelData

                                    width: modelData.w
                                    height: parent.height
                                    leftPadding: modelData.indent
                                    text: modelData.text
                                    color: modelData.color
                                    font.family: Theme.fontFamily
                                    font.pixelSize: modelData.size
                                    font.bold: modelData.bold
                                    horizontalAlignment: modelData.right ? Text.AlignRight : Text.AlignLeft
                                    verticalAlignment: Text.AlignVCenter
                                    elide: Text.ElideRight
                                }
                            }
                        }

                        Repeater {
                            model: page.pulse ? page.pulse.members : []

                            Rectangle {
                                id: memberRow

                                required property var modelData
                                required property int index

                                width: memberTable.width
                                height: page.rowH
                                color: index % 2 === 1 ? Theme.bgDark : Theme.bgSurface

                                Row {
                                    anchors.fill: parent

                                    Repeater {
                                        model: page.memberRow(memberRow.modelData, memberTable.width)

                                        Text {
                                            required property var modelData

                                            width: modelData.w
                                            height: parent.height
                                            leftPadding: modelData.indent
                                            text: modelData.text
                                            color: modelData.color
                                            font.family: Theme.fontFamily
                                            font.pixelSize: modelData.size
                                            font.bold: modelData.bold
                                            horizontalAlignment: modelData.right ? Text.AlignRight : Text.AlignLeft
                                            verticalAlignment: Text.AlignVCenter
                                            elide: Text.ElideRight
                                        }
                                    }
                                }

                                /* 成员行也能点开右侧抽屉（挂单建议 + BOM 传导链）——
                                 * 用户口径：「大盘页每行物品都能点出挂单建议」，
                                 * 原先只有异动榜两行能点。右键与异动行同一份菜单。 */
                                MouseArea {
                                    id: memberClickArea

                                    objectName: "memberRowClick"

                                    anchors.fill: parent
                                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: function (mouse) {
                                        if (mouse.button === Qt.RightButton)
                                            page.openRowMenu("member", memberRow.index, memberClickArea,
                                                             mouse.x, mouse.y);
                                        else if (page.pulse)
                                            page.pulse.openMember(memberRow.index);
                                    }
                                }
                            }
                        }

                        Text {
                            objectName: "membersEmpty"
                            width: memberTable.width
                            height: page.rowH
                            visible: page.pulse ? page.pulse.members.length === 0 : true
                            text: qsTr("（没有成分行）")
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: page.fntSmall
                            verticalAlignment: Text.AlignVCenter
                        }
                    }
                }

                // ── 5. 异动榜：①合格成分（可信）②全市场（含噪音）──
                FSection {
                    objectName: "qualifiedSection"
                    title: qsTr("异动榜 ① 合格成分（过准入 + 流动性门槛，可信） · ")
                           + (page.pulse ? page.pulse.moversNote : "")

                    Column {
                        id: qualifiedTable

                        Layout.fillWidth: true
                        spacing: 0

                        Row {
                            width: qualifiedTable.width
                            height: page.rowH

                            Repeater {
                                model: page.moverHead(qualifiedTable.width)

                                Text {
                                    required property var modelData

                                    width: modelData.w
                                    height: parent.height
                                    leftPadding: modelData.indent
                                    text: modelData.text
                                    color: modelData.color
                                    font.family: Theme.fontFamily
                                    font.pixelSize: modelData.size
                                    font.bold: modelData.bold
                                    horizontalAlignment: modelData.right ? Text.AlignRight : Text.AlignLeft
                                    verticalAlignment: Text.AlignVCenter
                                    elide: Text.ElideRight
                                }
                            }
                        }

                        Repeater {
                            model: page.pulse ? page.pulse.qualifiedMovers : []

                            Rectangle {
                                id: qualifiedRow

                                required property var modelData
                                required property int index

                                width: qualifiedTable.width
                                height: page.rowH
                                color: index % 2 === 1 ? Theme.bgDark : Theme.bgSurface

                                Row {
                                    anchors.fill: parent

                                    Repeater {
                                        model: page.moverRow(qualifiedRow.modelData, qualifiedTable.width)

                                        Text {
                                            required property var modelData

                                            width: modelData.w
                                            height: parent.height
                                            leftPadding: modelData.indent
                                            text: modelData.text
                                            color: modelData.color
                                            font.family: Theme.fontFamily
                                            font.pixelSize: modelData.size
                                            font.bold: modelData.bold
                                            horizontalAlignment: modelData.right ? Text.AlignRight : Text.AlignLeft
                                            verticalAlignment: Text.AlignVCenter
                                            elide: Text.ElideRight
                                        }
                                    }
                                }

                                MouseArea {
                                    id: qualifiedClickArea

                                    objectName: "qualifiedRowClick"

                                    anchors.fill: parent
                                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: function (mouse) {
                                        if (mouse.button === Qt.RightButton)
                                            page.openRowMenu("qualified", qualifiedRow.index, qualifiedClickArea,
                                                             mouse.x, mouse.y);
                                        else if (page.pulse)
                                            page.pulse.openMover("qualified", qualifiedRow.index);
                                    }
                                }
                            }
                        }

                        Text {
                            objectName: "qualifiedEmpty"
                            width: qualifiedTable.width
                            height: page.rowH
                            visible: page.pulse ? page.pulse.qualifiedMovers.length === 0 : true
                            text: qsTr("（没有合格成分异动 —— 样本不足或都在阈值内）")
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: page.fntSmall
                            verticalAlignment: Text.AlignVCenter
                        }
                    }
                }

                FSection {
                    objectName: "marketSection"
                    title: qsTr("异动榜 ② 全市场（未过指数准入的也列出来，只作线索；标「极端」的是 ≥200% 的大幅波动）")

                    Column {
                        id: marketTable

                        Layout.fillWidth: true
                        spacing: 0

                        Row {
                            width: marketTable.width
                            height: page.rowH

                            Repeater {
                                model: page.moverHead(marketTable.width)

                                Text {
                                    required property var modelData

                                    width: modelData.w
                                    height: parent.height
                                    leftPadding: modelData.indent
                                    text: modelData.text
                                    color: modelData.color
                                    font.family: Theme.fontFamily
                                    font.pixelSize: modelData.size
                                    font.bold: modelData.bold
                                    horizontalAlignment: modelData.right ? Text.AlignRight : Text.AlignLeft
                                    verticalAlignment: Text.AlignVCenter
                                    elide: Text.ElideRight
                                }
                            }
                        }

                        Repeater {
                            model: page.pulse ? page.pulse.marketMovers : []

                            Rectangle {
                                id: marketRow

                                required property var modelData
                                required property int index

                                width: marketTable.width
                                height: page.rowH
                                color: index % 2 === 1 ? Theme.bgDark : Theme.bgSurface

                                Row {
                                    anchors.fill: parent

                                    Repeater {
                                        model: page.moverRow(marketRow.modelData, marketTable.width)

                                        Text {
                                            required property var modelData

                                            width: modelData.w
                                            height: parent.height
                                            leftPadding: modelData.indent
                                            text: modelData.text
                                            color: modelData.color
                                            font.family: Theme.fontFamily
                                            font.pixelSize: modelData.size
                                            font.bold: modelData.bold
                                            horizontalAlignment: modelData.right ? Text.AlignRight : Text.AlignLeft
                                            verticalAlignment: Text.AlignVCenter
                                            elide: Text.ElideRight
                                        }
                                    }
                                }

                                MouseArea {
                                    id: marketClickArea

                                    objectName: "marketRowClick"

                                    anchors.fill: parent
                                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                                    cursorShape: Qt.PointingHandCursor
                                    onClicked: function (mouse) {
                                        if (mouse.button === Qt.RightButton)
                                            page.openRowMenu("market", marketRow.index, marketClickArea,
                                                             mouse.x, mouse.y);
                                        else if (page.pulse)
                                            page.pulse.openMover("market", marketRow.index);
                                    }
                                }
                            }
                        }

                        Text {
                            objectName: "marketEmpty"
                            width: marketTable.width
                            height: page.rowH
                            visible: page.pulse ? page.pulse.marketMovers.length === 0 : true
                            text: qsTr("（全市场区没有异动数据）")
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: page.fntSmall
                            verticalAlignment: Text.AlignVCenter
                        }
                    }
                }

                // ── 6. 数据状态行（各中心快照天数与最后日期）──────
                FSection {
                    objectName: "dataStatusSection"
                    title: qsTr("数据状态（各中心快照天数与最后日期）")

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

    /* ── 右侧抽屉：BOM 传导链 ────────────────────────────────
     * 宽度 0↔drawerW 做展开动画；内容用固定宽度并右对齐，动画期间文字不会回流。 */
    Rectangle {
        id: scrim

        anchors.fill: parent
        z: 4
        visible: page.pulse ? page.pulse.detailOpen : false
        color: Theme.bgDark
        opacity: 0.45

        MouseArea {
            anchors.fill: parent
            onClicked: if (page.pulse)
                page.pulse.closeDetail()
        }
    }

    Rectangle {
        id: drawer

        objectName: "detailDrawer"

        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.right: parent.right
        z: 5
        width: (page.pulse && page.pulse.detailOpen) ? page.drawerW : 0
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
            width: page.drawerW
            spacing: 0

            // 抽屉标题栏
            RowLayout {
                Layout.fillWidth: true
                Layout.margins: page.pad
                spacing: page.pad

                Text {
                    objectName: "detailTitle"
                    Layout.fillWidth: true
                    text: page.pulse ? page.pulse.detailTitle : ""
                    color: Theme.textBright
                    font.family: Theme.fontFamily
                    font.pixelSize: Math.round(14 * Theme.fontScale)
                    font.bold: true
                    elide: Text.ElideRight
                    verticalAlignment: Text.AlignVCenter
                }

                FButton {
                    objectName: "detailCloseButton"
                    compact: true
                    text: qsTr("关闭")
                    onClicked: if (page.pulse)
                        page.pulse.closeDetail()
                }
            }

            // 抽屉内容**可滚动**：建议文案与传导链（实测最多 23 行）加起来常常超过抽屉高度，
            // 用户报「这个字超出了框」。抽屉自己有 `clip`，但被裁掉的链子看不到 ——
            // 所以这里给内容一层 Flickable（内容宽度锁在抽屉宽度上，避免横向溢出）。
            Flickable {
                id: detailScroll

                objectName: "detailScroll"
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                contentWidth: width
                contentHeight: detailBody.implicitHeight
                boundsBehavior: Flickable.StopAtBounds

                ScrollBar.vertical: ScrollBar {
                    policy: ScrollBar.AsNeeded
                }

                ColumnLayout {
                    id: detailBody
                    width: detailScroll.width
                    spacing: page.pad

                    Text {
                        objectName: "detailStatus"
                        Layout.fillWidth: true
                        Layout.leftMargin: page.pad
                        Layout.rightMargin: page.pad
                        text: page.pulse ? page.pulse.detailStatus : ""
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: page.fntSmall
                        wrapMode: Text.WordWrap
                    }

                    /* ── 价格走势（点成员/异动行都能看「它自己」的曲线）──────
                     * 数据在读传导链那一次顺便读（桥的 `_load_item_history`），不额外发请求；
                     * 抽屉只有 560 宽，先给一张 150px 高的图，「放大」再进整页查看视图。 */
                    FPanel {
                        objectName: "itemChartPanel"
                        Layout.fillWidth: true
                        Layout.leftMargin: page.pad
                        Layout.rightMargin: page.pad
                        Layout.topMargin: page.pad
                        implicitHeight: itemChartCol.implicitHeight + 2 * page.pad
                        title: qsTr("价格走势")

                        ColumnLayout {
                            id: itemChartCol
                            anchors.fill: parent
                            anchors.margins: page.pad
                            spacing: 4

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 2

                                Repeater {
                                    model: page.pulse ? page.pulse.itemHistoryRangeLabels : []

                                    Rectangle {
                                        required property var modelData
                                        required property int index

                                        readonly property bool active: page.pulse
                                                                     && page.pulse.itemHistoryRangeIndex === index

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
                                            font.pixelSize: page.fntSmall
                                        }

                                        MouseArea {
                                            id: itemRangeMouse
                                            anchors.fill: parent
                                            hoverEnabled: true
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: if (page.pulse)
                                                page.pulse.setItemHistoryRange(index)
                                        }
                                    }
                                }

                                Item {
                                    Layout.fillWidth: true
                                }

                                FButton {
                                    objectName: "itemChartExpandButton"
                                    compact: true
                                    text: qsTr("放大")
                                    onClicked: page.itemChartExpanded = true
                                }
                            }

                            FLineChart {
                                objectName: "itemPriceChart"
                                Layout.fillWidth: true
                                Layout.preferredHeight: Math.round(150 * Theme.fontScale)
                                series: page.chartSeries(page.pulse ? page.pulse.itemHistory : [])
                                xLabels: page.pulse ? page.pulse.itemHistoryLabels : []
                                baseNote: page.pulse ? page.pulse.itemHistoryNote : ""
                                emptyText: qsTr("本地没有成交历史（先在顶栏「更新价格」）")
                            }
                        }
                    }

            /* ── 交易建议（挂单/卖单该怎么做）───────────────────────
             * 用户口径：「真给我来点挂单、卖单之类的建议」。这里给的是**规则推导**：
             * verdict + 两条具体建议价 + 关键数字（价差/来回费用/日均成交/队列天数）+ 依据，
             * 并明确写「不构成投资建议」——数字口径都在 `market_advice_service` 里。 */
            FPanel {
                objectName: "advicePanel"
                Layout.fillWidth: true
                Layout.leftMargin: page.pad
                Layout.rightMargin: page.pad
                Layout.topMargin: page.pad
                visible: page.pulse ? page.pulse.advice.verdict !== undefined
                                      && page.pulse.advice.verdict !== "" : false
                implicitHeight: adviceCol.implicitHeight + 2 * page.pad

                ColumnLayout {
                    id: adviceCol
                    anchors.fill: parent
                    anchors.margins: page.pad
                    spacing: 3

                    RowLayout {
                        Layout.fillWidth: true

                        Text {
                            objectName: "adviceTitle"
                            text: page.pulse ? page.pulse.advice.title : ""
                            color: page.pulse ? page.tokenColor(page.pulse.advice.token) : Theme.textPrimary
                            font.family: Theme.fontFamily
                            font.pixelSize: page.fntBase
                            font.bold: true
                            elide: Text.ElideRight
                        }

                        Item {
                            Layout.fillWidth: true
                        }

                        Text {
                            text: qsTr("挂单建议")
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: page.fntSmall
                        }
                    }

                    // 关键数字：为什么这么建议，摊开给用户看
                    Repeater {
                        model: page.pulse ? page.pulse.advice.metrics : []

                        RowLayout {
                            required property var modelData

                            Layout.fillWidth: true
                            spacing: page.pad

                            Text {
                                Layout.preferredWidth: Math.round(150 * Theme.fontScale)
                                text: modelData.label
                                color: Theme.textSecondary
                                font.family: Theme.fontFamily
                                font.pixelSize: page.fntSmall
                                elide: Text.ElideRight
                            }

                            Text {
                                Layout.fillWidth: true
                                text: modelData.value
                                color: Theme.textPrimary
                                font.family: Theme.fontFamily
                                font.pixelSize: page.fntSmall
                                elide: Text.ElideRight
                            }
                        }
                    }

                    Text {
                        objectName: "adviceBuy"
                        Layout.fillWidth: true
                        text: page.pulse ? page.pulse.advice.buyAdvice : ""
                        color: Theme.textPrimary
                        font.family: Theme.fontFamily
                        font.pixelSize: page.fntSmall
                        wrapMode: Text.WordWrap
                        lineHeight: 1.2
                    }

                    Text {
                        objectName: "adviceSell"
                        Layout.fillWidth: true
                        text: page.pulse ? page.pulse.advice.sellAdvice : ""
                        color: Theme.textPrimary
                        font.family: Theme.fontFamily
                        font.pixelSize: page.fntSmall
                        wrapMode: Text.WordWrap
                        lineHeight: 1.2
                    }

                    Repeater {
                        model: page.pulse ? page.pulse.advice.reasons : []

                        Text {
                            required property var modelData

                            Layout.fillWidth: true
                            text: "· " + modelData
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: page.fntSmall
                            wrapMode: Text.WordWrap
                            lineHeight: 1.2
                        }
                    }

                    Text {
                        Layout.fillWidth: true
                        text: (page.pulse ? page.pulse.advice.caliber : "") + qsTr("　· 规则推导，不构成投资建议")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: page.fntSmall
                        wrapMode: Text.WordWrap
                    }
                }
            }

            // 传导链表
            Column {
                id: chainTable

                objectName: "chainTable"
                Layout.fillWidth: true
                Layout.topMargin: page.pad
                Layout.leftMargin: page.pad
                Layout.rightMargin: page.pad
                spacing: 0

                Row {
                    width: chainTable.width
                    height: page.rowH

                    Repeater {
                        model: page.chainHead(chainTable.width)

                        Text {
                            required property var modelData

                            width: modelData.w
                            height: parent.height
                            leftPadding: modelData.indent
                            text: modelData.text
                            color: modelData.color
                            font.family: Theme.fontFamily
                            font.pixelSize: modelData.size
                            font.bold: modelData.bold
                            horizontalAlignment: modelData.right ? Text.AlignRight : Text.AlignLeft
                            verticalAlignment: Text.AlignVCenter
                            elide: Text.ElideRight
                        }
                    }
                }

                Repeater {
                    model: page.pulse ? page.pulse.detailRows : []

                    Rectangle {
                        id: chainRow

                        required property var modelData
                        required property int index

                        width: chainTable.width
                        height: page.rowH
                        color: index % 2 === 1 ? Theme.bgDark : Theme.bgSurface

                        // 「未跟涨」高亮：上游涨了、这一环没跟上 —— 计划 §4.1 的重点信号
                        Rectangle {
                            anchors.fill: parent
                            visible: chainRow.modelData.notCaughtUp
                            color: Theme.accentYellow
                            opacity: 0.18
                        }

                        Row {
                            anchors.fill: parent

                            Repeater {
                                model: page.chainRow(chainRow.modelData, chainTable.width)

                                Text {
                                    required property var modelData

                                    width: modelData.w
                                    height: parent.height
                                    leftPadding: modelData.indent
                                    text: modelData.text
                                    color: modelData.color
                                    font.family: Theme.fontFamily
                                    font.pixelSize: modelData.size
                                    font.bold: modelData.bold
                                    horizontalAlignment: modelData.right ? Text.AlignRight : Text.AlignLeft
                                    verticalAlignment: Text.AlignVCenter
                                    elide: Text.ElideRight
                                }
                            }
                        }
                    }
                }
            }

                    Text {
                        objectName: "chainEmpty"
                        Layout.fillWidth: true
                        Layout.margins: page.pad
                        visible: page.pulse ? page.pulse.detailRows.length === 0 : true
                        text: qsTr("（没有可展开的制造链）")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: page.fntSmall
                        wrapMode: Text.WordWrap
                    }

                    Item {
                        Layout.fillHeight: true
                    }
                }
            }
        }
    }

    /* 钉住的位置会随数据变短：180 天时钉在第 120 天，切到「近 7 天」后那个序号根本不存在，
     * 竖线会画到图外、明细条还停在旧日期。数据一变就按新长度校正（越界就取消钉住）。 */
    Connections {
        target: page.pulse

        function onDataChanged() {
            if (page.pinnedIndex < 0 || !page.pulse)
                return
            const count = page.pulse.xLabels.length
            if (page.pinnedIndex >= count) {
                page.pinnedIndex = -1
                page.pinnedDetail = ({})
            } else {
                page.pinnedDetail = page.pulse.pointDetail(page.pinnedIndex)
            }
        }
    }

    /* 舞台高度由页面统一管：拖动时组件自己写 `stageHeight`、放大/还原时页面写。
     * 用 `Binding` 元素而不是普通属性绑定 —— 组件在第一次拖动时会给 `stageHeight`
     * 赋值，普通绑定当场被 QML 断开，之后「放大/还原」改的高度就传不回去了
     * （表现：按钮点了没反应，或下一次拖动从旧高度跳变）。 */
    Binding {
        target: chartStage
        property: "stageHeight"
        value: page.chartPanelHeight
        restoreMode: Binding.RestoreBindingOrValue
    }

    /* ── 物品走势的「放大」查看视图 ─────────────────────────────
     * 覆盖整个页面（含抽屉），Esc / 「返回大盘」退出。用户口径：
     * 「抽屉里嵌走势图 + 放大按钮进整页」—— 不新开窗口，也不引入第二套窗口生命周期。 */
    Rectangle {
        id: itemChartOverlay

        objectName: "itemChartOverlay"
        anchors.fill: parent
        visible: page.itemChartExpanded
        z: 210
        color: Theme.bgDark

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: page.pad
            spacing: page.pad

            RowLayout {
                Layout.fillWidth: true
                spacing: page.pad

                Text {
                    Layout.fillWidth: true
                    text: page.pulse ? page.pulse.detailTitle : ""
                    color: Theme.textBright
                    font.family: Theme.fontFamily
                    font.pixelSize: Math.round(15 * Theme.fontScale)
                    font.bold: true
                    elide: Text.ElideRight
                }

                Text {
                    text: page.pulse ? page.pulse.itemHistoryNote : ""
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: page.fntSmall
                }

                FButton {
                    objectName: "itemChartBackButton"
                    compact: true
                    text: qsTr("返回大盘")
                    onClicked: page.itemChartExpanded = false
                }
            }

            FLineChart {
                objectName: "itemPriceChartLarge"
                Layout.fillWidth: true
                Layout.fillHeight: true
                series: page.chartSeries(page.pulse ? page.pulse.itemHistory : [])
                xLabels: page.pulse ? page.pulse.itemHistoryLabels : []
                baseNote: page.pulse ? page.pulse.itemHistoryNote : ""
                emptyText: qsTr("本地没有成交历史（先在顶栏「更新价格」）")
            }

            Text {
                text: qsTr("成交量")
                color: Theme.textPrimary
                font.family: Theme.fontFamily
                font.pixelSize: page.fntBase
                font.bold: true
            }

            FLineChart {
                objectName: "itemVolumeChartLarge"
                Layout.fillWidth: true
                Layout.preferredHeight: Math.round(160 * Theme.fontScale)
                series: page.chartSeries(page.pulse ? page.pulse.itemVolume : [])
                xLabels: page.pulse ? page.pulse.itemHistoryLabels : []
                emptyText: qsTr("本地没有成交量历史（先在顶栏「更新价格」）")
            }
        }
    }

    /* Esc 退出：放大视图优先于取消钉住（按键时用户看到的是放大视图）。 */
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
    /* ── 行右键菜单 ──────────────────────────────────────────
     * 成员表与异动榜两区**共用一份**：`section` + `row` 记下这一行的位置，
     * 三个动作都由桥按 (区, 行) 去取行数据（`_row_of`）—— 页面不自己缓存行内容，
     * 桥重新装配数据后菜单也不会指向旧行。 */
    FMenu {
        id: rowMenu

        objectName: "rowMenu"

        property string section: "member"
        property int row: -1

        FMenuItem {
            objectName: "rowMenuCopyName"
            text: qsTr("复制名称")
            onTriggered: if (page.pulse)
                page.pulse.copyName(rowMenu.section, rowMenu.row)
        }

        FMenuItem {
            objectName: "rowMenuWatchlist"
            text: qsTr("加入关注列表")
            onTriggered: if (page.pulse)
                page.pulse.addToWatchlist(rowMenu.section, rowMenu.row)
        }

        FMenuItem {
            objectName: "rowMenuPlan"
            text: qsTr("加入制造列表")
            onTriggered: if (page.pulse)
                page.pulse.addToPlan(rowMenu.section, rowMenu.row)
        }
    }
}
