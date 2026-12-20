import QtQuick
import QtQuick.Controls
import QtQuick.Effects
import QtQuick.Layouts
import "../components"
import "watchlist"

/* 关注 Tab（原「价格监控」页）—— 阶段 3 建的页，WP5 重构成**两栏**：
 *
 *   ┌ 顶部：搜索物品 + 区域 + 备注 + 添加关注（原样保留） ─────────────┐
 *   ├ 左（220–260px，可拖拽）：关注列表 + 排序 ─┬ 右：选中物品详情 ────┤
 *   │  阈值触发/价格变化的行底色、右键菜单照旧   │  `WatchlistDetailPane` │
 *   ├ 底部：刷新价格 / 删除选中 / 计数（原样保留）─────────────────────┤
 *
 * **业务动作一律不在这里实现**：每次交互都调 `watch.<方法>`，
 * 由 `ui_qml/bridge/watchlist_bridge.py` 转给 `services.watchlist_manager`。
 *
 * 左侧列表从 10 列 `TableView` 改成**行卡片 `ListView`**（窄栏放不下 10 列）：
 *   - 行内两段文字：物品名 / 「买 x 卖 y 涨幅」；
 *   - 行点击仍走 `FTableClickArea`（`objectName: "watchClickArea"`，命中固定在按下那一刻）；
 *   - **阈值能力没有丢**：右键菜单（设置买价/卖价阈值）与右详情面板的两个按钮都在，
 *     外加**双击行 = 设置买价阈值**（原版双击第 7 列做的事，窄列表里没有那一列了）。
 *
 * 参考：`docs/dev/market-monitor-plan.md` 4.2（关注 Tab 的目标结构）。
 */
Item {
    id: page
    clip: true

    /* 监控桥，由 `PageHost` 以 context property `bridge` 注入。
     * 别名不与 context property 同名（同名声明会遮蔽它，恒为 null 且无报错）。 */
    readonly property var watch: typeof bridge !== "undefined" ? bridge : null

    readonly property int fntBase: Math.round(12 * Theme.fontScale)
    readonly property int fntSmall: Math.round(11 * Theme.fontScale)
    //: 左列表的行高（两行文字）；`FTableClickArea` 的命中口径依赖它恒定
    readonly property int listRowH: Math.max(42, Math.round(26 * Theme.fontScale))
    readonly property int pad: Theme.spacingSm

    //: 当前行（右键菜单 / 删除 / 阈值编辑都作用于它）
    property int currentRow: -1
    //: 阈值弹层的目标
    property int thresholdRow: -1
    property string thresholdKind: "buy"
    //: 顶部提示（添加失败等），短暂显示
    property string hint: ""
    //: 单品 K 线与价格参考线数据（由桥属性 selectedKline 提供）
    readonly property var selectedKline: (page.watch && page.watch.selectedKline) ? page.watch.selectedKline : ({})
    property int klineChartHeight: Math.round(260 * Theme.fontScale)
    property bool klineChartExpanded: false

    onCurrentRowChanged: {
        if (page.watch && typeof page.watch.loadItemKline === "function")
            page.watch.loadItemKline(page.currentRow)
    }

    // 整页不透明底（宿主是透明清屏的 QQuickWidget，见 IndustryPage 的同款说明）
    Rectangle {
        anchors.fill: parent
        color: Theme.pageBg
    }

    function openThreshold(row, kind) {
        const info = page.watch ? page.watch.rowInfo(row) : ({})
        if (!info.valid)
            return
        page.thresholdRow = row
        page.thresholdKind = kind
        thresholdPopup.title = (kind === "buy" ? qsTr("设置买价阈值") : qsTr("设置卖价阈值"))
        thresholdPopup.hint = (kind === "buy"
                               ? qsTr("当买价 ≤ 此值时提醒")
                               : qsTr("当卖价 ≥ 此值时提醒")) + "\n" + info.name
        thresholdInput.value = kind === "buy" ? info.buyThreshold : info.sellThreshold
        thresholdPopup.open()
    }

    /* 列表刷新（60 秒轮询 / 增删 / 排序后）行号会变，当前行以桥里的选中行为准 —— 桥按
     * `watchlist_items.id` 重新定位，这里只把结果同步到高亮用的 `currentRow`。 */
    Connections {
        target: page.watch

        function onRowsChanged() {
            if (page.watch)
                page.currentRow = page.watch.selectedRow
        }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: page.pad

        // ═══════════════════════════════════════════════════════
        //  1. 顶部：添加关注
        // ═══════════════════════════════════════════════════════

        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: 2 * page.pad
            Layout.rightMargin: 2 * page.pad
            Layout.topMargin: 2 * page.pad
            spacing: page.pad

            Text {
                text: qsTr("搜索物品:")
                color: Theme.textPrimary
                font.family: Theme.fontFamily
                font.pixelSize: page.fntBase
            }

            FSearchField {
                id: searchInput
                Layout.preferredWidth: 280
                debounceMs: 150
                placeholderText: qsTr("输入物品名称或 Type ID...")
                onDebouncedTextChanged: txt => {
                    page.hint = ""
                    if (page.watch)
                        page.watch.onSearchChanged(txt)
                }
                onSubmitted: {
                    if (page.watch && !page.watch.add())
                        page.hint = qsTr("请先搜索并选择一个物品")
                }
                onCleared: suggestPopup.close()
                onEscapePressedWhenEmpty: suggestPopup.close()
            }

            Text {
                Layout.minimumWidth: 120
                text: page.watch ? page.watch.selectedName : ""
                color: Theme.primary
                font.family: Theme.fontFamily
                font.pixelSize: page.fntBase
                font.bold: true
                elide: Text.ElideRight
            }

            Text {
                text: qsTr("区域:")
                color: Theme.textPrimary
                font.family: Theme.fontFamily
                font.pixelSize: page.fntBase
            }
            FComboBox {
                implicitWidth: 100
                model: page.watch ? page.watch.regions : []
                currentIndex: page.watch ? page.watch.regionIndex : 0
                onActivated: if (page.watch)
                    page.watch.setRegionIndex(currentIndex)
            }

            Text {
                text: qsTr("备注:")
                color: Theme.textPrimary
                font.family: Theme.fontFamily
                font.pixelSize: page.fntBase
            }
            FTextField {
                id: noteInput
                Layout.preferredWidth: 150
                placeholderText: qsTr("可选")
                onTextChanged: if (page.watch)
                    page.watch.setNote(text)
            }

            FButton {
                text: qsTr("添加关注")
                primary: true
                onClicked: {
                    if (page.watch && !page.watch.add())
                        page.hint = qsTr("请先搜索并选择一个物品")
                }
            }

            Item {
                Layout.fillWidth: true
            }
        }

        Text {
            Layout.fillWidth: true
            Layout.leftMargin: 2 * page.pad
            Layout.rightMargin: 2 * page.pad
            text: page.hint
            visible: page.hint !== ""
            color: Theme.accentOrange
            font.family: Theme.fontFamily
            font.pixelSize: page.fntSmall
        }

        // M2C：触发预警提示条（仅在 triggeredAlertCount > 0 时显示）
        Rectangle {
            objectName: "watchlistAlertBanner"
            Layout.fillWidth: true
            Layout.leftMargin: 2 * page.pad
            Layout.rightMargin: 2 * page.pad
            visible: page.watch && Number(page.watch.triggeredAlertCount || 0) > 0
            implicitHeight: Math.round(34 * Theme.fontScale)
            radius: Theme.radiusSmall
            color: Theme.bgSurfaceLight
            border.width: 1
            border.color: Theme.accentOrange

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: page.pad
                anchors.rightMargin: page.pad
                spacing: page.pad

                Text {
                    Layout.fillWidth: true
                    text: qsTr("当前触发 %1 条价格/放量预警")
                        .arg(page.watch ? Number(page.watch.triggeredAlertCount || 0) : 0)
                    color: Theme.accentOrange
                    font.family: Theme.fontFamily
                    font.pixelSize: page.fntSmall
                    font.bold: true
                    elide: Text.ElideRight
                }

                FButton {
                    objectName: "checkAlertsNowButton"
                    compact: true
                    primary: true
                    text: qsTr("立即检测预警")
                    onClicked: {
                        if (page.watch && typeof page.watch.checkAlerts === "function")
                            page.watch.checkAlerts()
                    }
                }
            }
        }

        // ═══════════════════════════════════════════════════════
        //  2. 左列表 + 右详情（窄栏可拖拽）
        // ═══════════════════════════════════════════════════════

        FSplitView {
            id: split
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.leftMargin: 2 * page.pad
            Layout.rightMargin: 2 * page.pad
            orientation: Qt.Horizontal
            persistKey: "watchlist_split"

            property real savedLeftRatio: loadRatio("left", 0.24)

            onResetRequested: {
                savedLeftRatio = 0.24
                saveRatio("left", 0.24)
                watchListPane.SplitView.preferredWidth = Math.max(220, Math.round(split.width * 0.24))
            }

            // ── 左：关注列表 ────────────────────────────────────
            Rectangle {
                id: watchListPane
                objectName: "watchListPane"
                SplitView.preferredWidth: Math.max(220, Math.round((split.width > 0 ? split.width : 1000) * split.savedLeftRatio))
                SplitView.minimumWidth: 200
                SplitView.maximumWidth: 420
                onWidthChanged: {
                    if (split.width > 300 && width >= 200)
                        split.saveRatio("left", width / split.width)
                }
                color: Theme.bgSurface
                radius: Theme.radius
                border.width: 1
                border.color: Theme.border

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 2
                    spacing: Theme.spacingXs

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Theme.spacingXs

                        Text {
                            text: qsTr("排序:")
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: page.fntSmall
                        }
                        FComboBox {
                            Layout.fillWidth: true
                            model: page.watch ? page.watch.sortOptions : []
                            currentIndex: page.watch ? page.watch.sortIndex : 0
                            onActivated: if (page.watch)
                                page.watch.setSortIndex(currentIndex)
                        }
                    }

                    ListView {
                        id: watchList
                        objectName: "watchList"
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        focus: true
                        activeFocusOnTab: true
                        Keys.onUpPressed: {
                            if (watchList.count <= 0) return
                            const next = Math.max(0, page.currentRow - 1)
                            page.currentRow = next
                            watchList.positionViewAtIndex(next, ListView.Contain)
                            if (page.watch) page.watch.selectRow(next)
                        }
                        Keys.onDownPressed: {
                            if (watchList.count <= 0) return
                            const next = Math.min(watchList.count - 1, page.currentRow + 1)
                            page.currentRow = next
                            watchList.positionViewAtIndex(next, ListView.Contain)
                            if (page.watch) page.watch.selectRow(next)
                        }
                        Keys.onDeletePressed: {
                            if (page.currentRow >= 0)
                                confirmPopup.open()
                        }

                        /* ⚠️ `model` **不能**直接写 `page.watch.listRows`。
                         *
                         * 60 秒轮询（`watchlist_bridge.CHECK_INTERVAL_MS` → `checkPriceChanges`
                         * → `refresh`）以及增删/排序都会让 `listRows` 变成**新数组**；Qt 的
                         * `QQuickItemView::setModel()` 一旦判定「换了个 model」就把视图重建到
                         * 顶部，用户滚到一半看某个物品时会被弹回开头。
                         *
                         * 换 model 前把 `contentY` 记进 `keepContentY`，`onModelChanged` 里还原
                         * （同 `LauncherWindow.qml` 的 `applyRows()`/`restoreKeepContentY()` ——
                         * 那份注释记录了实测数据：contentY 500 → 0，内容没变则不跳）。
                         * 记录必须发生在 `setModel()` 之前，所以 model 只依赖私有属性
                         * `rowsModel`，由 `applyRows()` 按代码顺序「先记位置、再换数组」。 */
                        model: watchList.rowsModel
                        onModelChanged: watchList.restoreKeepContentY()

                        //: 当前 model 用的行数组 —— **只有 `applyRows()` 写它**（不挂绑定，保证顺序）
                        property var rowsModel: []
                        //: 换 model 之前记下的滚动位置（0 = 本来就在顶部，无需还原）
                        property real keepContentY: 0

                        function applyRows() {
                            watchList.keepContentY = watchList.contentY
                            watchList.rowsModel = page.watch ? page.watch.listRows : []
                        }

                        /* delegate 重建是**异步**的：`setModel()` 返回时 `contentHeight` 可能
                         * 还没重算完，这一拍赋 `contentY` 会被夹到偏小的最大可滚位置，故补一拍。 */
                        function restoreKeepContentY() {
                            if (watchList.keepContentY <= 0)
                                return
                            watchList.contentY = watchList.keepContentY
                            Qt.callLater(function () {
                                if (watchList.keepContentY > 0)
                                    watchList.contentY = watchList.keepContentY
                            })
                        }

                        // 页面建好时先拿一次行（桥的构造期 refresh 发生在 QML 实例化之前）
                        Component.onCompleted: watchList.applyRows()

                        // 刷新/排序/增删都只发 `rowsChanged` —— 统一由它驱动「先记位置、再换数组」
                        Connections {
                            target: page.watch
                            function onRowsChanged() {
                                watchList.applyRows()
                            }
                            ignoreUnknownSignals: true
                        }

                        boundsBehavior: Flickable.StopAtBounds
                        reuseItems: true
                        spacing: 0

                        ScrollBar.vertical: ScrollBar {
                            policy: ScrollBar.AsNeeded
                        }

                        delegate: Item {
                            id: rowCard

                            required property int index
                            required property var modelData

                            readonly property bool isCurrent: page.currentRow === rowCard.index

                            width: ListView.view ? ListView.view.width : 0
                            height: page.listRowH

                            HoverHandler { id: wlHover }

                            Rectangle {
                                anchors.fill: parent
                                color: rowCard.isCurrent
                                       ? Theme.tableRowSelectedBg
                                       : (wlHover.hovered
                                          ? Theme.tableRowHoverBg
                                          : (rowCard.modelData.bg ? rowCard.modelData.bg : Theme.bgSurface))
                            }

                            Rectangle {
                                visible: Theme.isRhine && rowCard.isCurrent
                                anchors.left: parent.left
                                anchors.top: parent.top
                                anchors.bottom: parent.bottom
                                width: 3
                                color: Theme.primary
                            }

                            Rectangle {
                                anchors.left: parent.left
                                anchors.right: parent.right
                                anchors.bottom: parent.bottom
                                height: 1
                                color: Theme.border
                            }

                            Image {
                                id: rowIcon
                                anchors.left: parent.left
                                anchors.leftMargin: 4
                                anchors.verticalCenter: parent.verticalCenter
                                width: Math.round(22 * Theme.fontScale)
                                height: width
                                source: rowCard.modelData.iconUrl
                                sourceSize.width: width
                                sourceSize.height: height
                                smooth: true
                                fillMode: Image.PreserveAspectFit
                            }

                            RowLayout {
                                id: rowNameRow
                                anchors.left: rowIcon.right
                                anchors.leftMargin: 6
                                anchors.right: parent.right
                                anchors.rightMargin: 6
                                anchors.top: parent.top
                                anchors.topMargin: Math.round(3 * Theme.fontScale)
                                spacing: 4

                                Text {
                                    id: rowNameText
                                    Layout.fillWidth: true
                                    text: rowCard.modelData.name
                                    color: rowCard.isCurrent ? Theme.tableRowSelectedText : Theme.textPrimary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: page.fntBase
                                    elide: Text.ElideRight
                                }

                                Rectangle {
                                    visible: String(rowCard.modelData.distToBuyText || "") !== ""
                                    implicitWidth: buyBadgeTxt.implicitWidth + 6
                                    implicitHeight: Math.round(15 * Theme.fontScale)
                                    radius: 3
                                    color: Theme.bgSurfaceLight
                                    border.width: 1
                                    border.color: Theme.accentGreen

                                    Text {
                                        id: buyBadgeTxt
                                        anchors.centerIn: parent
                                        text: String(rowCard.modelData.distToBuyText || "")
                                        color: Theme.accentGreen
                                        font.family: Theme.fontFamily
                                        font.pixelSize: Math.max(9, page.fntSmall - 2)
                                        font.bold: true
                                    }
                                }

                                Rectangle {
                                    visible: String(rowCard.modelData.distToSellText || "") !== ""
                                    implicitWidth: sellBadgeTxt.implicitWidth + 6
                                    implicitHeight: Math.round(15 * Theme.fontScale)
                                    radius: 3
                                    color: Theme.bgSurfaceLight
                                    border.width: 1
                                    border.color: Theme.accentOrange

                                    Text {
                                        id: sellBadgeTxt
                                        anchors.centerIn: parent
                                        text: String(rowCard.modelData.distToSellText || "")
                                        color: Theme.accentOrange
                                        font.family: Theme.fontFamily
                                        font.pixelSize: Math.max(9, page.fntSmall - 2)
                                        font.bold: true
                                    }
                                }
                            }

                            Text {
                                anchors.left: rowNameRow.left
                                anchors.right: parent.right
                                anchors.rightMargin: 6
                                anchors.top: rowNameRow.bottom
                                text: qsTr("买 %1  卖 %2  %3").arg(rowCard.modelData.buyText).arg(rowCard.modelData.sellText).arg(rowCard.modelData.riseText)
                                color: rowCard.isCurrent ? Theme.tableRowSelectedText : Theme.textSecondary
                                font.family: "Consolas"
                                font.pixelSize: page.fntSmall
                                elide: Text.ElideRight
                            }
                        }

                        /* 行点击命中固定在按下那一刻（见 FTableClickArea 的说明）。
                         * `columnWidth` 不传 = 整行一格（窄列表只有一列）。 */
                        FTableClickArea {
                            objectName: "watchClickArea"
                            anchors.fill: parent
                            rowHeight: page.listRowH
                            rowSpacing: watchList.spacing

                            onRowClicked: function (row, _column) {
                                page.currentRow = row
                                watchList.forceActiveFocus()
                                if (page.watch)
                                    page.watch.selectRow(row)
                            }
                            onRowDoubleClicked: function (row, _column) {
                                // 窄列表里没有独立的买/卖阈值列，双击沿用原「第 7 列」的买价阈值；
                                // 卖价阈值走右键菜单或右侧详情面板的按钮（能力没丢）
                                page.currentRow = row
                                if (page.watch)
                                    page.watch.selectRow(row)
                                page.openThreshold(row, "buy")
                            }
                            onRowRightClicked: function (row, _column, x, y) {
                                page.currentRow = row
                                if (page.watch)
                                    page.watch.selectRow(row)
                                const p = mapToItem(page, x, y)
                                rowMenu.row = row
                                rowMenu.x = p.x
                                rowMenu.y = p.y
                                rowMenu.openSoon()
                            }
                        }
                    }
                }
            }

            // ── 右：选中物品详情 ────────────────────────────────
            Rectangle {
                id: watchDetailFrame
                objectName: "watchDetailFrame"
                SplitView.fillWidth: true
                SplitView.minimumWidth: 320
                color: Theme.bgSurface
                radius: Theme.radius
                border.width: 1
                border.color: Theme.border

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 4
                    spacing: page.pad

                    // 单品 K 线与价格参考线
                    FChartStage {
                        objectName: "watchKlineStage"
                        Layout.fillWidth: true
                        stageHeight: page.klineChartExpanded
                                     ? Math.max(Math.round(420 * Theme.fontScale), Math.round(watchDetailFrame.height * 0.85))
                                     : page.klineChartHeight
                        minHeight: Math.round(180 * Theme.fontScale)
                        maxHeight: Math.max(Math.round(520 * Theme.fontScale), Math.round(watchDetailFrame.height * 0.9))
                        resizable: true
                        expanded: page.klineChartExpanded
                        onHeightEdited: (h) => {
                            page.klineChartExpanded = false
                            page.klineChartHeight = h
                        }
                        onExpandRequested: page.klineChartExpanded = true
                        onCollapseRequested: page.klineChartExpanded = false
                        title: qsTr("单品 K 线与价格参考线")
                        note: page.selectedKline.name ? String(page.selectedKline.name) : ""

                        ColumnLayout {
                            anchors.fill: parent
                            spacing: Math.round(4 * Theme.fontScale)

                            // 头部行情条 + 快捷阈值按钮 + 问 AI
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: Math.round(8 * Theme.fontScale)

                                Text {
                                    text: page.selectedKline.name ? String(page.selectedKline.name) : qsTr("未选择物品")
                                    color: Theme.textBright
                                    font.family: Theme.fontFamily
                                    font.pixelSize: Math.round(13 * Theme.fontScale)
                                    font.bold: true
                                    elide: Text.ElideRight
                                    Layout.maximumWidth: Math.round(180 * Theme.fontScale)
                                }

                                Text {
                                    visible: !!(page.selectedKline.sellPriceText || page.selectedKline.buyPriceText)
                                    text: qsTr("卖 %1 · 买 %2")
                                          .arg(page.selectedKline.sellPriceText || "—")
                                          .arg(page.selectedKline.buyPriceText || "—")
                                    color: Theme.textPrimary
                                    font.family: "Consolas"
                                    font.pixelSize: page.fntSmall
                                }

                                Text {
                                    visible: String(page.selectedKline.chgFromAddedText || "") !== ""
                                    text: qsTr("较加入 %1").arg(String(page.selectedKline.chgFromAddedText || ""))
                                    color: String(page.selectedKline.chgFromAddedText || "").indexOf("+") === 0
                                           ? Theme.accentRed
                                           : (String(page.selectedKline.chgFromAddedText || "").indexOf("-") === 0
                                              ? Theme.accentGreen : Theme.textSecondary)
                                    font.family: "Consolas"
                                    font.pixelSize: page.fntSmall
                                    font.bold: true
                                }

                                Item { Layout.fillWidth: true }

                                Repeater {
                                    model: [
                                        { days: 30, label: "30天" },
                                        { days: 90, label: "90天" },
                                        { days: 180, label: "180天" }
                                    ]
                                    delegate: FButton {
                                        compact: true
                                        primary: (page.watch ? page.watch.klineRangeDays : 180) === modelData.days
                                        text: modelData.label
                                        onClicked: if (page.watch) page.watch.setKlineRangeDays(modelData.days)
                                    }
                                }

                                FButton {
                                    compact: true
                                    enabled: page.currentRow >= 0
                                    text: qsTr("设进料线")
                                    onClicked: page.openThreshold(page.currentRow, "buy")
                                }

                                FButton {
                                    compact: true
                                    enabled: page.currentRow >= 0
                                    text: qsTr("设出货线")
                                    onClicked: page.openThreshold(page.currentRow, "sell")
                                }

                                FButton {
                                    compact: true
                                    primary: true
                                    enabled: page.currentRow >= 0
                                    text: qsTr("带划线问 AI")
                                    onClicked: {
                                        if (page.watch && typeof page.watch.askAiItem === "function")
                                            page.watch.askAiItem(page.currentRow)
                                        else if (page.watch && typeof page.watch.askAi === "function")
                                            page.watch.askAi(page.currentRow)
                                    }
                                }
                            }

                            FLineChart {
                                id: watchKlineChart
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                candles: page.selectedKline.candles || []
                                xLabels: page.selectedKline.xLabels || []
                                refLines: page.selectedKline.refLines || []
                                zoomable: true
                                showMa5: true
                                showMa20: true
                                emptyText: qsTr("点击左侧关注物品查看 K 线与进料/出货参考线")
                            }
                        }
                    }

                    WatchlistDetailPane {
                        id: detailPane
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        watch: page.watch

                        onThresholdRequested: function (kind) {
                            page.openThreshold(page.currentRow, kind)
                        }
                    }
                }
            }
        }

        // ═══════════════════════════════════════════════════════
        //  3. 底部操作栏
        // ═══════════════════════════════════════════════════════

        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: 2 * page.pad
            Layout.rightMargin: 2 * page.pad
            Layout.bottomMargin: 2 * page.pad
            spacing: page.pad

            Text {
                text: qsTr("价格与历史由顶部「数据同步」统一更新")
                color: Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: page.fntSmall
            }

            FButton {
                text: qsTr("删除选中")
                enabled: page.currentRow >= 0
                onClicked: confirmPopup.open()
            }

            Item {
                Layout.fillWidth: true
            }

            Text {
                text: page.watch ? page.watch.countText : ""
                color: Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: page.fntBase
            }
        }
    }

    Timer {
        interval: 2500
        running: page.hint !== ""
        onTriggered: page.hint = ""
    }

    // ═══════════════════════════════════════════════════════════
    //  候选列表（贴在搜索框下方）
    // ═══════════════════════════════════════════════════════════

    Popup {
        id: suggestPopup
        objectName: "suggestPopup"
        // 以输入框为父项：位置由 Qt 在 open 时换算（不用 mapToItem，见阶段 2 的同类修复）
        parent: searchInput
        x: 0
        y: searchInput.height + 2
        width: Math.max(searchInput.width, 320)
        padding: 2
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

        Connections {
            target: page.watch
            function onSuggestionsChanged() {
                if (page.watch && page.watch.suggestions.length > 0)
                    suggestPopup.open()
                else
                    suggestPopup.close()
            }
        }

        background: Rectangle {
            color: Theme.bgElevated
            border.color: Theme.border
            border.width: 1
            radius: Theme.radius
        }

        contentItem: ListView {
            clip: true
            implicitHeight: Math.min(220, contentHeight)
            model: page.watch ? page.watch.suggestions : []
            ScrollIndicator.vertical: ScrollIndicator {}

            delegate: ItemDelegate {
                id: suggestRow
                required property int index
                required property var modelData
                width: ListView.view.width
                implicitHeight: 28

                contentItem: Text {
                    leftPadding: Theme.spacingSm
                    rightPadding: Theme.spacingSm
                    verticalAlignment: Text.AlignVCenter
                    text: String(suggestRow.modelData.text)
                    color: Theme.textPrimary
                    font.family: Theme.fontFamily
                    font.pixelSize: page.fntBase
                    elide: Text.ElideRight
                }

                background: Rectangle {
                    radius: Theme.radiusSmall
                    color: suggestRow.highlighted ? Theme.bgHover : "transparent"
                }

                onClicked: {
                    if (page.watch)
                        page.watch.pickSuggestion(suggestRow.index)
                    searchInput.forceActiveFocus()
                }
            }
        }
    }

    // ═══════════════════════════════════════════════════════════
    //  行右键菜单
    // ═══════════════════════════════════════════════════════════

    FMenu {
        id: rowMenu
        objectName: "rowMenu"
        property int row: -1

        FMenuItem {
            text: qsTr("设置买价阈值")
            onTriggered: page.openThreshold(rowMenu.row, "buy")
        }
        FMenuItem {
            text: qsTr("设置卖价阈值")
            onTriggered: page.openThreshold(rowMenu.row, "sell")
        }
        FMenuSeparator {}
        FMenuItem {
            text: qsTr("删除")
            onTriggered: {
                page.currentRow = rowMenu.row
                confirmPopup.open()
            }
        }
    }

    // ═══════════════════════════════════════════════════════════
    //  阈值设置（替代原版内联 QDialog）
    // ═══════════════════════════════════════════════════════════

    Popup {
        id: thresholdPopup
        objectName: "thresholdPopup"
        anchors.centerIn: Overlay.overlay
        width: 320
        padding: page.pad
        modal: true
        closePolicy: Popup.CloseOnEscape
        property string title: ""
        property string hint: ""

        background: Rectangle {
            color: Theme.bgElevated
            border.color: Theme.border
            border.width: 1
            radius: Theme.radius
            // 与 FCard 同款：MultiEffect 的阴影（shadowBlur 是 0..1 归一化值，不是像素）
            layer.enabled: true
            layer.effect: MultiEffect {
                shadowEnabled: true
                shadowBlur: Theme.controlBlur(2)
                shadowVerticalOffset: Theme.controlOffset(2)
                shadowColor: Qt.rgba(0, 0, 0, Theme.controlAlpha(2))
                autoPaddingEnabled: true
            }
        }

        contentItem: ColumnLayout {
            spacing: page.pad

            Text {
                Layout.fillWidth: true
                text: thresholdPopup.title
                color: Theme.textPrimary
                font.family: Theme.fontFamily
                font.pixelSize: Math.round(14 * Theme.fontScale)
                font.bold: true
            }

            Text {
                Layout.fillWidth: true
                text: thresholdPopup.hint
                color: Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: page.fntSmall
                wrapMode: Text.WordWrap
            }

            FDoubleSpinBox {
                id: thresholdInput
                Layout.fillWidth: true
                from: 0
                to: 999999999
                decimals: 2
                value: 0
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: page.pad

                Item {
                    Layout.fillWidth: true
                }
                FButton {
                    text: qsTr("取消")
                    onClicked: thresholdPopup.close()
                }
                FButton {
                    text: qsTr("确定")
                    primary: true
                    onClicked: {
                        if (page.watch)
                            page.watch.setThreshold(page.thresholdRow, page.thresholdKind, thresholdInput.value)
                        thresholdPopup.close()
                    }
                }
            }
        }
    }

    // ═══════════════════════════════════════════════════════════
    //  删除确认
    // ═══════════════════════════════════════════════════════════

    Popup {
        id: confirmPopup
        objectName: "confirmPopup"
        anchors.centerIn: Overlay.overlay
        width: 300
        padding: page.pad
        modal: true
        closePolicy: Popup.CloseOnEscape

        background: Rectangle {
            color: Theme.bgElevated
            border.color: Theme.border
            border.width: 1
            radius: Theme.radius
        }

        contentItem: ColumnLayout {
            spacing: page.pad

            Text {
                Layout.fillWidth: true
                text: qsTr("确定删除这一项关注?")
                color: Theme.textPrimary
                font.family: Theme.fontFamily
                font.pixelSize: Math.round(14 * Theme.fontScale)
                wrapMode: Text.WordWrap
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: page.pad

                Item {
                    Layout.fillWidth: true
                }
                FButton {
                    text: qsTr("取消")
                    onClicked: confirmPopup.close()
                }
                FButton {
                    text: qsTr("删除")
                    /* **不**用 `primary`：`primary` 在本项目里是「推荐执行的动作」，
                       破坏性动作标成主色会误导。全仓唯一的成体系危险确认
                       （`HangarSettingsDialog` 的删除确认条）就是普通按钮 + 橙色警示。 */
                    onClicked: {
                        if (page.watch && page.currentRow >= 0)
                            page.watch.removeRow(page.currentRow)
                        page.currentRow = -1
                        confirmPopup.close()
                    }
                }
            }
        }
    }
}
