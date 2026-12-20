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
    readonly property bool itemChartExpanded: detailDrawerLoader.item ? detailDrawerLoader.item.itemChartExpanded : false

    property string initialView: "chains"
    property bool hideTopViewTabs: false

    readonly property string activeView: {
        if (page.hideTopViewTabs)
            return page.initialView
        if (page.pulse && page.pulse.activeView)
            return page.pulse.activeView
        return page.initialView
    }
    readonly property bool isPlexSpView: page.activeView === "plex_sp" || page.activeView === "lp_brain"

    property bool _plexVisited: false
    property bool _merVisited: false
    property bool _detailLoaded: false

    onActiveViewChanged: {
        if (page.isPlexSpView) page._plexVisited = true
        else if (page.activeView === "mer") page._merVisited = true
    }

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
        if (merViewLoader.item) merViewLoader.item.clearSelection()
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
        if (page.isPlexSpView) page._plexVisited = true
        else if (page.activeView === "mer") page._merVisited = true
        if (page.pulse && page.pulse.detailOpen) page._detailLoaded = true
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
                            text: qsTr("点击卡片切换产业链，点击列表项查看日K线；Ctrl+滚轮缩放，Shift+拖拽框选。")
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
                //  VIEW 2: PLEX·脑浆·LP (lazy-loaded PlexSpPane)
                // ═══════════════════════════════════════════════════
                Loader {
                    id: plexSpViewLoader
                    objectName: "plexSpViewLoader"
                    Layout.fillWidth: true
                    visible: page.isPlexSpView
                    active: page.isPlexSpView || page._plexVisited
                    sourceComponent: Component {
                        PlexSpPane {
                            width: body.width
                            pulse: page.pulse
                            tokenColorFn: page.tokenColor
                            pad: page.pad
                            fntBase: page.fntBase
                            fntSmall: page.fntSmall
                            rowH: page.rowH
                            viewportHeight: pulseScroll.height
                        }
                    }
                }

                // ═══════════════════════════════════════════════════
                //  VIEW 3: 宏观 MER (lazy-loaded LegacyMerPane)
                // ═══════════════════════════════════════════════════
                Loader {
                    id: merViewLoader
                    objectName: "merViewLoader"
                    Layout.fillWidth: true
                    visible: page.activeView === "mer"
                    active: page.activeView === "mer" || page._merVisited
                    sourceComponent: Component {
                        LegacyMerPane {
                            width: body.width
                            pulse: page.pulse
                            tokenColorFn: page.tokenColor
                            chartSeriesFn: page.chartSeries
                            pad: page.pad
                            fntBase: page.fntBase
                            fntSmall: page.fntSmall
                            rowH: page.rowH
                            viewportHeight: pulseScroll.height
                            chartPanelHeight: page.chartPanelHeight
                            pinnedIndex: page.pinnedIndex
                            pinnedDetail: page.pinnedDetail
                            rangeDetail: page.rangeDetail
                            onPointClicked: (index) => page.togglePin(index)
                            onRangeSelected: (from, to) => page.showRangeStats(from, to)
                            onHeightCommitted: (h) => page.commitChartHeight(h)
                            onRowMenuRequested: (section, row, source, mouseX, mouseY) => {
                                page.openRowMenu(section, row, source, mouseX, mouseY)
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

    Loader {
        id: detailDrawerLoader
        objectName: "detailDrawerLoader"
        anchors.fill: parent
        z: 4
        active: (page.pulse ? page.pulse.detailOpen : false) || page._detailLoaded
        sourceComponent: Component {
            PulseDetailDrawer {
                pulse: page.pulse
                tokenColorFn: page.tokenColor
                chartSeriesFn: page.chartSeries
                pad: page.pad
                fntBase: page.fntBase
                fntSmall: page.fntSmall
                rowH: page.rowH
                drawerW: page.drawerW
            }
        }
    }

    Connections {
        target: page.pulse
        function onDetailOpenChanged() {
            if (page.pulse && page.pulse.detailOpen)
                page._detailLoaded = true
        }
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
            if (page.itemChartExpanded && detailDrawerLoader.item) {
                detailDrawerLoader.item.itemChartExpanded = false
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
