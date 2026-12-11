import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../components"
import "market_pulse"

/* 大盘 Tab —— 规格见 `docs/dev/market-monitor-plan.md` §4.1。
 *
 * 页面分区（子组件位于 `pages/market_pulse/`）：
 *   页面工具栏：「7 日均线」开关 + 「刷新指数」（后台重算物化表）
 *   内容区（整页一条 Flickable）：引导/诊断 → `PulseIndexCards` → `PulseChartPanel`
 *        → 量价/广度 → `PulseMoverTables` → 数据状态行
 *   右侧抽屉：`PulseDetailDrawer`（走势图 + 挂单建议 + BOM 传导链 + 放大覆盖层）
 *   页面状态栏：本页本地数据的概况
 *
 * 业务全在 `ui_qml/bridge/market_pulse_bridge.py`，这里只画与转发。
 */
Item {
    id: page

    /* 大盘桥。常规挂页（注册表按 `bridge` 注入）与「两个 Tab 共用一个页面」的容器
     * （那时 `bridge` 被关注页占着，大盘桥按 `pulseBridge` 注入）都认。 */
    readonly property var pulse: typeof pulseBridge !== "undefined" ? pulseBridge
                               : (typeof bridge !== "undefined" ? bridge : null)

    readonly property int fntBase: Math.round(12 * Theme.fontScale)
    readonly property int fntSmall: Math.round(11 * Theme.fontScale)
    readonly property int pad: Theme.spacingSm
    readonly property int rowH: Math.max(22, Math.round(12 * Theme.fontScale) + 10)
    readonly property int drawerW: Math.round(560 * Theme.fontScale)

    // ── 图表舞台 / 钉住（页面本地状态：桥只管数据与持久化）──────
    property int pinnedIndex: -1
    property var pinnedDetail: ({})
    property var rangeDetail: ({})
    property alias itemChartExpanded: detailDrawer.itemChartExpanded

    readonly property int chartPanelHeight: {
        if (page.pulse && page.pulse.chartHeight > 0)
            return page.pulse.chartHeight
        return Math.max(Math.round(320 * Theme.fontScale), Math.round(pulseScroll.height * 0.55))
    }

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

    function chartSeries(rows) {
        const out = [];
        for (let i = 0; rows && i < rows.length; ++i) {
            const row = rows[i];
            out.push({
                "label": row.label,
                "color": page.tokenColor(row.token),
                "points": row.points,
                "note": row.note || ""
            });
        }
        return out;
    }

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

    function showRangeStats(from, to) {
        if (!page.pulse)
            return
        page.rangeDetail = page.pulse.rangeStats(from, to)
        page.pinnedIndex = -1
        page.pinnedDetail = ({})
    }

    function clearRangeStats() {
        page.rangeDetail = ({})
        chartPanel.clearSelection()
    }

    function commitChartHeight(height) {
        if (page.pulse)
            page.pulse.setChartHeight(height)
    }

    function openRowMenu(section, row, source, mouseX, mouseY) {
        const p = source.mapToItem(page, mouseX, mouseY);
        rowMenu.section = section;
        rowMenu.row = row;
        rowMenu.x = p.x;
        rowMenu.y = p.y;
        rowMenu.openSoon();
    }

    Component.onCompleted: if (page.pulse)
        page.pulse.refresh()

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
        //  内容区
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

            ColumnLayout {
                id: body
                x: page.pad
                y: page.pad
                width: pulseScroll.width - 2 * page.pad
                spacing: page.pad

                // ── 0. 首次使用引导 ────────────────────────────────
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

                // ── 0b. 市场诊断 ───────────────────────────────────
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

                // ── 1. 指数卡 ×5 ──────────────────────────────────
                PulseIndexCards {
                    Layout.fillWidth: true
                    pulse: page.pulse
                    tokenColorFn: page.tokenColor
                    pad: page.pad
                    fntBase: page.fntBase
                    fntSmall: page.fntSmall
                }

                // ── 2. 主图（五条指数折线）─────────────────────────
                PulseChartPanel {
                    id: chartPanel

                    Layout.fillWidth: true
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

                // ── 3. 量价 / 广度 ────────────────────────────────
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

                // ── 4 & 5. 篮子成员表 + 异动榜两区 ─────────────────
                PulseMoverTables {
                    Layout.fillWidth: true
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

                // ── 6. 数据状态行 ─────────────────────────────────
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

    // ── 右侧抽屉 & 走势放大视图 ─────────────────────────────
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
