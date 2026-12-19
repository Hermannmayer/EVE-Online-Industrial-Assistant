import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../components"

/* 仓库管理页 —— 阶段 3（最后一个页面）。
 *
 * 对照原 Widgets 版：
 *   顶部共享机库选择器 + 两个 Tab
 *     · 机库管理：5 个操作按钮 + 10 列物品表（含统计；末列「估值可信」标出卖单价不可信的行）
 *     · 蓝图管理：粘贴导入 / 刷新计算 + 三个过滤器 + 搜索 + 13 列蓝图表
 *
 * **业务动作一律不在这里实现**：每次交互都调 `inv.<方法>`，
 * 由 `ui_qml/bridge/inventory_bridge.py` 转给既有 service / worker。
 *
 * **多选由桥实现**（这是唯一真正需要多选的页面）：桥把选中集灌进**模型的
 * `selected` 角色**，delegate 直接读 `model.selected` —— 走 `dataChanged` 是
 * TableView 的原生刷新机制。修饰键在 Python 侧读（QML 拿不到）。
 *
 * 别改用「QML 派生的选中集合 + 逐格 indexOf」：那条路不只是慢（一次选中变化
 * 200 次跨 QML/Python 调用），实测那个派生绑定**根本不随选中变化重算**，
 * 表现为点了行、高亮不动（看着像选中了别的行）。
 *
 * **点击命中也由 `FTableClickArea` 统一负责**，不在 delegate 里挂 TapHandler：
 * 后者在内容甩动/沉降时会整次丢掉点击（详见该组件的说明）。
 *
 * 各类对话框（库存修正审阅、材料覆盖、蓝图导入审查、科研计划…）都已是 QML
 * （`ui_qml/qml/dialogs/`）；本页只负责把参数凑齐后交给桥。
 */
Item {
    id: page

    readonly property var inv: typeof bridge !== "undefined" ? bridge : null

    readonly property int fntBase: Math.round(12 * Theme.fontScale)
    readonly property int fntSmall: Math.round(11 * Theme.fontScale)
    readonly property int rowH: Math.max(28, Math.round(13 * Theme.fontScale) + 15)
    readonly property int headerH: Math.max(26, fntSmall + 15)
    readonly property int gap: Theme.spacingSm


    // 整页不透明底（宿主是透明清屏的 QQuickWidget，见 IndustryPage 的同款说明）
    Rectangle {
        anchors.fill: parent
        color: Theme.pageBg
    }

    /* 表格 delegate：文本 + 选中/当前高亮 + 图标 + 斑马纹。
     * `selectedRow` 由使用处给（两张表各自的选中判定）。 */
    component Cell: Item {
        id: tcell
        required property int row
        required property int column
        required property var model
        property bool selectedRow: false
        property int iconColumn: 0
        property bool wideIcon: false

        implicitHeight: page.rowH

        HoverHandler { id: rowCellHover }

        Rectangle {
            anchors.fill: parent
            color: tcell.selectedRow
                   ? Theme.tableRowSelectedBg
                   : (rowCellHover.hovered
                      ? Theme.tableRowHoverBg
                      : (tcell.model.bg ? tcell.model.bg : Theme.bgSurface))
        }
        Rectangle {
            visible: Theme.isRhine && tcell.selectedRow && tcell.column === 0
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
            visible: tcell.column === tcell.iconColumn
            anchors.centerIn: parent
            width: tcell.wideIcon ? Math.round(28 * Theme.fontScale) : Math.round(20 * Theme.fontScale)
            height: width
            source: tcell.model.iconUrl
            sourceSize.width: width
            sourceSize.height: height
            smooth: true
            fillMode: Image.PreserveAspectFit
        }

        Text {
            id: cellText
            visible: tcell.column !== tcell.iconColumn
            anchors.fill: parent
            anchors.leftMargin: Math.round(6 * Theme.fontScale)
            anchors.rightMargin: Math.round(6 * Theme.fontScale)
            verticalAlignment: Text.AlignVCenter
            horizontalAlignment: tcell.model.alignRight ? Text.AlignRight : Text.AlignLeft
            text: tcell.model.text !== undefined ? tcell.model.text : ""
            color: tcell.selectedRow ? Theme.tableRowSelectedText : (tcell.model.fg ? tcell.model.fg : Theme.textPrimary)
            font.family: Theme.fontFamily
            font.pixelSize: page.fntBase
            elide: Text.ElideRight

            /* 逐格 tooltip：优先显示模型的 `tooltip` 角色，未提供且文本被截断时自动显示完整文本。 */
            HoverHandler {
                id: cellHover
            }
            readonly property string _tip: tcell.model.tooltip ? String(tcell.model.tooltip) : (cellText.truncated ? cellText.text : "")
            ToolTip.visible: cellHover.hovered && _tip.length > 0
            ToolTip.text: _tip
            ToolTip.delay: 450
        }
    }

    property var itemCustomWidths: {
        const v = Theme.uiLayoutGet("storage_items.cols", null)
        return (v && typeof v === "object") ? Object.assign({}, v) : ({})
    }
    property var bpCustomWidths: {
        const v = Theme.uiLayoutGet("storage_blueprints.cols", null)
        return (v && typeof v === "object") ? Object.assign({}, v) : ({})
    }

    /* 列宽：provider 与 delegate 必须同口径 —— 两处各算一次会错位。
     * 用户拖拽覆盖优先；默认状态下名称列吃满剩余空间。 */
    function itemColWidth(col) {
        const cols = inv ? inv.itemColumns : []
        if (col >= cols.length)
            return 0
        if (itemCustomWidths[col] !== undefined && Number(itemCustomWidths[col]) >= 40)
            return Number(itemCustomWidths[col])
        if (col === 1) {
            let used = 0
            for (let i = 0; i < cols.length; ++i) {
                if (i !== 1)
                    used += (itemCustomWidths[i] !== undefined && Number(itemCustomWidths[i]) >= 40)
                            ? Number(itemCustomWidths[i]) : cols[i].width
            }
            return Math.max(140, itemTable.width - used)
        }
        return cols[col].width
    }

    function resizeItemCol(col, delta) {
        const cur = itemColWidth(col)
        const next = Math.max(44, Math.round(cur + delta))
        const copy = Object.assign({}, itemCustomWidths)
        copy[col] = next
        itemCustomWidths = copy
        itemTable.forceLayout()
    }

    function resetItemCols() {
        itemCustomWidths = ({})
        Theme.uiLayoutSet("storage_items.cols", ({}))
        itemTable.forceLayout()
    }

    function bpColWidth(col) {
        if (bpCustomWidths[col] !== undefined && Number(bpCustomWidths[col]) >= 40)
            return Number(bpCustomWidths[col])
        const cols = inv ? inv.blueprintColumns : []
        return col < cols.length ? cols[col].width : 80
    }

    function resizeBpCol(col, delta) {
        const cur = bpColWidth(col)
        const next = Math.max(44, Math.round(cur + delta))
        const copy = Object.assign({}, bpCustomWidths)
        copy[col] = next
        bpCustomWidths = copy
        bpTable.forceLayout()
    }

    function resetBpCols() {
        bpCustomWidths = ({})
        Theme.uiLayoutSet("storage_blueprints.cols", ({}))
        bpTable.forceLayout()
    }

    /* 把桥里的价格来源设置灌进两个 FPriceSourceRow。
     *
     * 为什么必须主动同步：`FPriceSourceRow` 刻意不写属性绑定（见其头部注释，写成绑定
     * 用户就切不动下拉框）。所以要「初始一次 + 每次设置变化再来一次」。 */
    function syncPriceSettings() {
        if (!inv)
            return
        const s = inv.priceSettings
        bpMatPriceRow.applySettings(s.mat_hub || "", s.mat_price_type || "sell", s.mat_mult || 1.0)
        bpProdPriceRow.applySettings(s.prod_hub || "", s.prod_price_type || "sell", s.prod_mult || 1.0)
    }

    /* AI 桥是**全局** context property（shell_window 注入）。页面单独加载时
       （测试 / 快照工具）它不存在 —— 用 `typeof` 兜一层，与 `MarketMonitorPage` 同款。
       不做这一层的话，绑定会静默失败，界面只是「那一块空着」，不报错。 */
    readonly property var aiBridge: (typeof ai !== "undefined") ? ai : null
    readonly property var aiSummary: aiBridge ? aiBridge.appraisalSummary : []
    readonly property var aiBlueprint: aiBridge ? aiBridge.blueprintSummary : ({})

    ColumnLayout {
        anchors.fill: parent
        spacing: page.gap

        // ═══════════════════════════════════════════════════════
        //  共享机库选择器
        // ═══════════════════════════════════════════════════════

        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: page.gap
            Layout.rightMargin: page.gap
            Layout.topMargin: page.gap
            spacing: page.gap

            Text {
                text: qsTr("机库:")
                color: Theme.textPrimary
                font.family: Theme.fontFamily
                font.pixelSize: page.fntBase
            }
            FComboBox {
                implicitWidth: 220
                model: page.inv ? page.inv.hangarNames : []
                currentIndex: page.inv ? page.inv.hangarIndex : 0
                onActivated: if (page.inv)
                    page.inv.setHangarIndex(currentIndex)
            }
            Item {
                Layout.fillWidth: true
            }
        }

        /* 标签栏靠左收窄，别铺满整行：`Layout.fillWidth: true` 会让两个 TabButton
         * 各撑到窗口一半宽，上半区看着一大片空荡（用户反馈「上面空的、不紧凑」）。*/
        RowLayout {
            Layout.fillWidth: true
            spacing: page.gap

            // 收窄的标签栏用 `FTabBar`（普通 `TabBar` 会等分宽度、截掉最长的标签）
            FTabBar {
                id: tabBar
                objectName: "storageTabBar"

                TabButton {
                    text: qsTr("机库管理")
                }
                TabButton {
                    text: qsTr("蓝图管理")
                }
            }
            Item {
                Layout.fillWidth: true
            }
        }

        StackLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            currentIndex: tabBar.currentIndex

            // ═══════════════════════════════════════════════════
            //  Tab 1：机库管理
            // ═══════════════════════════════════════════════════

            ColumnLayout {
                spacing: page.gap

                RowLayout {
                    Layout.fillWidth: true
                    Layout.leftMargin: page.gap
                    Layout.rightMargin: page.gap
                    spacing: page.gap

                    FButton {
                        text: qsTr("库存修正")
                        onClicked: if (page.inv)
                            page.inv.runClipboardImport("full")
                    }
                    FButton {
                        text: qsTr("增量粘贴")
                        onClicked: if (page.inv)
                            page.inv.runClipboardImport("incremental")

                        HoverHandler {
                            id: incHover
                        }
                        ToolTip.visible: incHover.hovered
                        ToolTip.text: qsTr("读取剪贴板（游戏内复制物品 Ctrl+C），按增量累加的方式加入当前机库（只增不减）")
                    }
                    FButton {
                        text: qsTr("从钱包交易记录粘贴")
                        onClicked: if (page.inv)
                            page.inv.importPurchasesFromClipboard()

                        HoverHandler {
                            id: buyImportHover
                        }
                        ToolTip.visible: buyImportHover.hovered
                        ToolTip.text: qsTr("在游戏「钱包 → 交易记录」里 Ctrl+A/C 复制后点这里：把负 ISK 的买入行按单价（成本）入到指定机库")
                    }
                    FButton {
                        text: qsTr("查看规划缺失材料")
                        onClicked: if (page.inv)
                            page.inv.openMaterialCoverage()
                    }

                    Item {
                        Layout.fillWidth: true
                    }

                    Text {
                        text: page.inv ? page.inv.itemCountText : ""
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: page.fntBase
                    }
                }

                Text {
                    Layout.fillWidth: true
                    Layout.leftMargin: 2 * page.gap
                    text: page.inv ? page.inv.itemTotalText : ""
                    color: Theme.primary
                    font.family: Theme.fontFamily
                    font.pixelSize: Math.round(13 * Theme.fontScale)
                    font.bold: true
                }

                Item {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.leftMargin: page.gap
                    Layout.rightMargin: page.gap
                    Layout.bottomMargin: page.gap

                    Rectangle {
                        anchors.fill: parent
                        color: Theme.bgSurface
                        radius: Theme.radius
                        border.width: 1
                        border.color: Theme.border
                    }

                    HorizontalHeaderView {
                        id: itemHeader
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.top: parent.top
                        height: page.headerH
                        syncView: itemTable
                        clip: true
                        textRole: "text"

                        delegate: Item {
                            id: ih
                            required property int index
                            implicitHeight: page.headerH

                            readonly property var meta: (page.inv && page.inv.itemColumns.length > ih.index)
                                                        ? page.inv.itemColumns[ih.index] : null

                            Rectangle {
                                anchors.fill: parent
                                color: Theme.bgSurface

                                Rectangle {
                                    anchors.left: parent.left
                                    anchors.right: parent.right
                                    anchors.bottom: parent.bottom
                                    height: 1
                                    color: Theme.border
                                }
                                Rectangle {
                                    anchors.right: parent.right
                                    anchors.top: parent.top
                                    anchors.bottom: parent.bottom
                                    width: 1
                                    color: Theme.border
                                }
                            }

                            Text {
                                anchors.fill: parent
                                anchors.leftMargin: 6
                                anchors.rightMargin: 6
                                verticalAlignment: Text.AlignVCenter
                                horizontalAlignment: (ih.meta && ih.meta.alignRight) ? Text.AlignRight : Text.AlignLeft
                                text: (ih.meta ? ih.meta.title : "")
                                      + (page.inv && page.inv.itemSortColumn === ih.index
                                         ? (page.inv.itemSortAscending ? " ▲" : " ▼") : "")
                                color: Theme.textPrimary
                                font.family: Theme.fontFamily
                                font.pixelSize: page.fntSmall
                                elide: Text.ElideRight
                            }

                            MouseArea {
                                anchors.fill: parent
                                anchors.rightMargin: 6
                                acceptedButtons: Qt.LeftButton
                                // 只让可排序的列表头可点（可排序列由模型给出，只有一份判据）
                                enabled: page.inv ? page.inv.itemSortableColumns.indexOf(ih.index) >= 0 : false
                                onClicked: if (page.inv)
                                    page.inv.sortItems(ih.index)
                            }

                            FTableResizeHandle {
                                onResized: dx => page.resizeItemCol(ih.index, dx)
                                onResizeFinished: Theme.uiLayoutSet("storage_items.cols", page.itemCustomWidths)
                                onResetRequested: page.resetItemCols()
                            }
                        }
                    }

                    TableView {
                        id: itemTable
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.top: itemHeader.bottom
                        anchors.bottom: parent.bottom

                        property real _savedContentY: 0

                        clip: true
                        boundsBehavior: Flickable.StopAtBounds
                        model: page.inv ? page.inv.itemModel : null
                        selectionBehavior: TableView.SelectionDisabled
                        reuseItems: true
                        rowHeightProvider: function (row) { return page.rowH }
                        columnWidthProvider: function (col) { return page.itemColWidth(col) }

                        Connections {
                            target: itemTable.model
                            function onModelAboutToBeReset() {
                                itemTable._savedContentY = itemTable.contentY
                            }
                            function onModelReset() {
                                const saved = itemTable._savedContentY
                                if (saved <= itemTable.originY)
                                    return
                                Qt.callLater(function () {
                                    const minY = itemTable.originY
                                    const maxY = Math.max(minY, itemTable.originY + itemTable.contentHeight - itemTable.height)
                                    itemTable.contentY = Math.max(minY, Math.min(saved, maxY))
                                })
                            }
                        }

                        ScrollBar.vertical: ScrollBar {
                            policy: ScrollBar.AsNeeded
                        }
                        ScrollBar.horizontal: ScrollBar {
                            policy: ScrollBar.AsNeeded
                        }
                        delegate: Cell {
                            wideIcon: true
                            selectedRow: model.selected === true
                            implicitWidth: page.itemColWidth(column)
                        }

                        /* 点击命中固定在按下那一刻（见 FTableClickArea 的说明）：
                         * delegate 内的 TapHandler 会在内容甩动/沉降时整次丢失点击。 */
                        FTableClickArea {
                            objectName: "itemClickArea"
                            anchors.fill: parent
                            rowHeight: page.rowH
                            columnWidth: page.itemColWidth

                            onRowClicked: function (row, _column) {
                                if (page.inv)
                                    page.inv.selectItemRow(row)
                            }
                            onRowRightClicked: function (row, _column, x, y) {
                                if (!page.inv)
                                    return
                                const p = mapToItem(page, x, y)
                                itemMenu.state = page.inv.itemMenuState(row)
                                itemMenu.targetRows = page.inv.itemsForMenu(row)
                                itemMenu.row = row
                                itemMenu.x = p.x
                                itemMenu.y = p.y
                                itemMenu.openSoon()
                            }
                        }
                    }
                }
            }

            // ═══════════════════════════════════════════════════
            //  Tab 2：蓝图管理
            // ═══════════════════════════════════════════════════

            ColumnLayout {
                spacing: page.gap

                RowLayout {
                    Layout.fillWidth: true
                    Layout.leftMargin: page.gap
                    Layout.rightMargin: page.gap
                    spacing: page.gap

                    FButton {
                        text: qsTr("粘贴导入蓝图")
                        onClicked: if (page.inv)
                            page.inv.pasteBlueprints()
                    }
                    FButton {
                        text: qsTr("刷新计算")
                        onClicked: if (page.inv)
                            page.inv.refreshEconomics()
                    }
                    Item {
                        Layout.fillWidth: true
                    }
                }

                /* ── 价格来源：材料成本 / 销售收入各一行 ──
                 *
                 * **与工业页工具栏的「双行价格设置」共用同一份 `settings.json.price_settings`**
                 * （`mat_hub` / `mat_price_type` / `mat_mult` / `prod_hub` / `prod_price_type` /
                 * `prod_mult`）—— 一处改，另一处跟着变；「材料倍率」早先就已经是这么共用的。
                 * 本页的「材料成本」「销售收入」「利润率」三列直接按它算。
                 *
                 * `FPriceSourceRow` **不做属性绑定同步**（见该组件头部：写成绑定会让用户的选择
                 * 被立刻冲回去），所以初始值与外部变更都靠主动 `applySettings()`。 */
                RowLayout {
                    Layout.fillWidth: true
                    Layout.leftMargin: page.gap
                    Layout.rightMargin: page.gap
                    spacing: page.gap

                    FPriceSourceRow {
                        id: bpMatPriceRow
                        objectName: "bpMatPriceRow"
                        label: qsTr("材料")
                        hubs: page.inv ? page.inv.hubs : []
                        priceTypes: page.inv ? page.inv.priceTypes : []
                        onHubEdited: value => {
                            if (page.inv)
                                page.inv.setPriceSetting("mat_hub", value);
                        }
                        onPriceTypeEdited: value => {
                            if (page.inv)
                                page.inv.setPriceSetting("mat_price_type", value);
                        }
                        onMultEdited: value => {
                            if (page.inv)
                                page.inv.setPriceSetting("mat_mult", value);
                        }
                    }

                    // 组间分隔竖线。两个坑都在这一小块里，别再踩：
                    // ① **不用 `Divider`** —— 那是 `IndustryPage.qml` 的**内联组件**
                    //    （`component Divider: Rectangle`），作用域只在本文件，引用它会
                    //    当场 ReferenceError、整页加载失败。
                    // ② **不给它 `Layout.fillHeight: true`**（实测 2026-10-01）：在
                    //    `RowLayout` 的直接子项上挂 fillHeight 会让**整个 RowLayout**
                    //    吃掉本列的全部剩余高度 —— 分隔线被拉成 585px 高，价格行跟着
                    //    拉满，表格被挤成 60px（用户报「蓝图管理界面崩掉」）。
                    //    照 `IndustryPage` 的分隔线写法：只给显式 width/height。
                    Rectangle {
                        width: 1
                        height: Math.round(28 * Theme.fontScale)
                        color: Theme.border
                    }

                    FPriceSourceRow {
                        id: bpProdPriceRow
                        objectName: "bpProdPriceRow"
                        label: qsTr("成品")
                        hubs: page.inv ? page.inv.hubs : []
                        priceTypes: page.inv ? page.inv.priceTypes : []
                        onHubEdited: value => {
                            if (page.inv)
                                page.inv.setPriceSetting("prod_hub", value);
                        }
                        onPriceTypeEdited: value => {
                            if (page.inv)
                                page.inv.setPriceSetting("prod_price_type", value);
                        }
                        onMultEdited: value => {
                            if (page.inv)
                                page.inv.setPriceSetting("prod_mult", value);
                        }
                    }

                    Item {
                        Layout.fillWidth: true
                    }
                }

                RowLayout {
                    Layout.fillWidth: true
                    Layout.leftMargin: page.gap
                    Layout.rightMargin: page.gap
                    spacing: page.gap

                    Text {
                        text: qsTr("类型:")
                        color: Theme.textPrimary
                        font.family: Theme.fontFamily
                        font.pixelSize: page.fntBase
                    }
                    FComboBox {
                        implicitWidth: 110
                        model: page.inv ? page.inv.typeFilters : []
                        currentIndex: page.inv ? page.inv.typeFilterIndex : 0
                        onActivated: if (page.inv)
                            page.inv.setTypeFilterIndex(currentIndex)
                    }

                    Text {
                        text: qsTr("科技等级:")
                        color: Theme.textPrimary
                        font.family: Theme.fontFamily
                        font.pixelSize: page.fntBase
                    }
                    FComboBox {
                        implicitWidth: 90
                        model: page.inv ? page.inv.techFilters : []
                        currentIndex: page.inv ? page.inv.techFilterIndex : 0
                        onActivated: if (page.inv)
                            page.inv.setTechFilterIndex(currentIndex)
                    }

                    Text {
                        text: qsTr("市场分类:")
                        color: Theme.textPrimary
                        font.family: Theme.fontFamily
                        font.pixelSize: page.fntBase
                    }
                    FComboBox {
                        Layout.fillWidth: true
                        model: page.inv ? page.inv.marketCategories.map(c => c.name) : []
                        currentIndex: page.inv ? page.inv.marketFilterIndex : 0
                        onActivated: if (page.inv)
                            page.inv.setMarketFilterIndex(currentIndex)
                    }

                    Text {
                        text: qsTr("搜索:")
                        color: Theme.textPrimary
                        font.family: Theme.fontFamily
                        font.pixelSize: page.fntBase
                    }
                    FSearchField {
                        Layout.preferredWidth: 220
                        debounceMs: 200
                        placeholderText: qsTr("输入蓝图/产物名称...")
                        onDebouncedTextChanged: txt => {
                            if (page.inv)
                                page.inv.setBlueprintSearch(txt)
                        }
                    }

                    FButton {
                        text: qsTr("批量填充 T2/T3 蓝图成本")
                        onClicked: if (page.inv)
                            page.inv.autoFillSelectedBlueprints()

                        HoverHandler {
                            id: bpFillCostHover
                        }
                        ToolTip.visible: bpFillCostHover.hovered
                        ToolTip.text: qsTr("对蓝图表中选中的 T2/T3 蓝图拷贝（发明产物），按发明期望成本批量填写「蓝图成本」列（右键菜单里也有单张入口）")
                    }
                }

                Item {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.leftMargin: page.gap
                    Layout.rightMargin: page.gap

                    Rectangle {
                        anchors.fill: parent
                        color: Theme.bgSurface
                        radius: Theme.radius
                        border.width: 1
                        border.color: Theme.border
                    }

                    HorizontalHeaderView {
                        id: bpHeader
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.top: parent.top
                        height: page.headerH
                        syncView: bpTable
                        clip: true
                        textRole: "text"

                        delegate: Item {
                            id: bh
                            required property int index
                            implicitHeight: page.headerH

                            readonly property var meta: (page.inv && page.inv.blueprintColumns.length > bh.index)
                                                        ? page.inv.blueprintColumns[bh.index] : null

                            Rectangle {
                                anchors.fill: parent
                                color: Theme.bgSurface

                                Rectangle {
                                    anchors.left: parent.left
                                    anchors.right: parent.right
                                    anchors.bottom: parent.bottom
                                    height: 1
                                    color: Theme.border
                                }
                                Rectangle {
                                    anchors.right: parent.right
                                    anchors.top: parent.top
                                    anchors.bottom: parent.bottom
                                    width: 1
                                    color: Theme.border
                                }
                            }

                            Text {
                                anchors.fill: parent
                                anchors.leftMargin: 6
                                anchors.rightMargin: 6
                                verticalAlignment: Text.AlignVCenter
                                horizontalAlignment: (bh.meta && bh.meta.alignRight) ? Text.AlignRight : Text.AlignLeft
                                text: (bh.meta ? bh.meta.title : "")
                                      + (page.inv && page.inv.blueprintSortColumn === bh.index
                                         ? (page.inv.blueprintSortAscending ? " ▲" : " ▼") : "")
                                color: Theme.textPrimary
                                font.family: Theme.fontFamily
                                font.pixelSize: page.fntSmall
                                elide: Text.ElideRight
                            }

                            MouseArea {
                                anchors.fill: parent
                                anchors.rightMargin: 6
                                acceptedButtons: Qt.LeftButton
                                // 只让可排序的列表头可点（可排序列由模型给出，只有一份判据）
                                enabled: page.inv ? page.inv.blueprintSortableColumns.indexOf(bh.index) >= 0 : false
                                onClicked: if (page.inv)
                                    page.inv.sortBlueprints(bh.index)
                            }

                            FTableResizeHandle {
                                onResized: dx => page.resizeBpCol(bh.index, dx)
                                onResizeFinished: Theme.uiLayoutSet("storage_blueprints.cols", page.bpCustomWidths)
                                onResetRequested: page.resetBpCols()
                            }
                        }
                    }

                    TableView {
                        id: bpTable
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.top: bpHeader.bottom
                        anchors.bottom: parent.bottom

                        property real _savedContentY: 0

                        clip: true
                        boundsBehavior: Flickable.StopAtBounds
                        model: page.inv ? page.inv.blueprintModel : null
                        selectionBehavior: TableView.SelectionDisabled
                        reuseItems: true
                        rowHeightProvider: function (row) { return page.rowH }
                        columnWidthProvider: function (col) { return page.bpColWidth(col) }

                        Connections {
                            target: bpTable.model
                            function onModelAboutToBeReset() {
                                bpTable._savedContentY = bpTable.contentY
                            }
                            function onModelReset() {
                                const saved = bpTable._savedContentY
                                if (saved <= bpTable.originY)
                                    return
                                Qt.callLater(function () {
                                    const minY = bpTable.originY
                                    const maxY = Math.max(minY, bpTable.originY + bpTable.contentHeight - bpTable.height)
                                    bpTable.contentY = Math.max(minY, Math.min(saved, maxY))
                                })
                            }
                        }

                        ScrollBar.vertical: ScrollBar {
                            policy: ScrollBar.AsNeeded
                        }
                        ScrollBar.horizontal: ScrollBar {
                            policy: ScrollBar.AsNeeded
                        }

                        delegate: Cell {
                            iconColumn: 0
                            selectedRow: model.selected === true
                            implicitWidth: page.bpColWidth(column)
                        }

                        // 同上：命中固定在按下那一刻
                        FTableClickArea {
                            objectName: "bpClickArea"
                            anchors.fill: parent
                            rowHeight: page.rowH
                            columnWidth: page.bpColWidth

                            onRowClicked: function (row, _column) {
                                if (!page.inv)
                                    return
                                page.inv.selectBlueprintRow(row)
                            }
                            onRowRightClicked: function (row, _column, x, y) {
                                if (!page.inv)
                                    return
                                const p = mapToItem(page, x, y)
                                bpMenu.state = page.inv.blueprintMenuState(row)
                                bpMenu.targetRows = page.inv.blueprintsForMenu(row)
                                bpMenu.row = row
                                bpMenu.x = p.x
                                bpMenu.y = p.y
                                bpMenu.openSoon()
                            }
                        }
                    }
                }

                RowLayout {
                    Layout.fillWidth: true
                    Layout.leftMargin: 2 * page.gap
                    Layout.rightMargin: 2 * page.gap
                    Layout.bottomMargin: page.gap

                    Text {
                        text: page.inv ? page.inv.blueprintCountText : ""
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: page.fntBase
                    }
                    Item {
                        Layout.fillWidth: true
                    }
                }
            }
        }

        /* ── AI 盘点抽屉（P1 / P1'）──
           两个 Tab 共用：收起时是一行摘要（40px），展开是 300px 的可拖面板。
           **放底部**而不是右侧竖栏：仓库表已经 10 列，右侧再挂面板会把表压到横向滚动
           （第 5.4 节已定口径）。 */
        FAiDrawer {
            objectName: "aiDrawer"
            Layout.fillWidth: true
            Layout.leftMargin: page.gap
            Layout.rightMargin: page.gap
            Layout.bottomMargin: page.gap
            title: tabBar.currentIndex === 0 ? qsTr("AI 盘点") : qsTr("蓝图组合")
            expanded: page.aiBridge ? page.aiBridge.drawerExpanded : false
            busy: page.aiBridge ? page.aiBridge.refreshing : false
            summary: {
                if (tabBar.currentIndex !== 0) {
                    const bp = page.aiBlueprint || ({});
                    return qsTr("蓝图 %1 张 · 原图 %2 · 拷贝 %3 · 从未使用 %4")
                        .arg(bp.total || 0).arg(bp.bpo || 0).arg(bp.bpc || 0).arg(bp.unused || 0);
                }
                const items = page.aiSummary;
                if (!items || items.length === 0)
                    return qsTr("还没有盘点结果 · 点刷新");
                return items.map(function (item) {
                    return item.label + " " + item.value;
                }).join("  ·  ");
            }
            onToggleRequested: if (page.aiBridge) page.aiBridge.toggleDrawer()
            onRefreshRequested: if (page.aiBridge) page.aiBridge.refresh()

            RowLayout {
                Layout.fillWidth: true
                spacing: page.gap

                Repeater {
                    model: {
                        if (tabBar.currentIndex !== 0) {
                            const bp = page.aiBlueprint || ({});
                            return [
                                { label: qsTr("蓝图总数"), value: String(bp.total || 0), tone: "" },
                                { label: qsTr("原图 (BPO)"), value: String(bp.bpo || 0), tone: "" },
                                { label: qsTr("拷贝 (BPC)"), value: String(bp.bpc || 0), tone: "" },
                                { label: qsTr("从未使用"), value: String(bp.unused || 0), tone: (bp.unused || 0) > 0 ? "warn" : "" }
                            ];
                        }
                        return page.aiSummary;
                    }
                    delegate: ColumnLayout {
                        required property var modelData
                        Layout.fillWidth: true
                        spacing: 2

                        Text {
                            text: modelData.label
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.fs(10)
                        }
                        Text {
                            text: modelData.value
                            color: modelData.tone === "warn" ? Theme.accentYellow : Theme.textPrimary
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.fs(13)
                            font.weight: Font.DemiBold
                        }
                    }
                }
                Item {
                    Layout.fillWidth: true
                }
            }
        }
    }

    // 价格来源：初始灌一次，之后靠桥的信号同步（见 syncPriceSettings 的说明）
    Component.onCompleted: page.syncPriceSettings()

    Connections {
        target: page.inv
        function onPriceSettingsChanged() {
            page.syncPriceSettings();
        }
    }

    // ═══════════════════════════════════════════════════════════
    //  机库行右键菜单
    // ═══════════════════════════════════════════════════════════

    FMenu {
        id: itemMenu
        objectName: "itemMenu"
        property int row: -1
        property var state: ({})
        property var targetRows: []

        FMenuItem {
            text: qsTr("编辑数量")
            visible: itemMenu.state.single === true
            onTriggered: page.inv.editItemQuantity(itemMenu.row)
        }
        FMenuItem {
            text: qsTr("编辑成本价")
            onTriggered: page.inv.editItemsCost(itemMenu.targetRows)
        }
        FMenuItem {
            text: itemMenu.state.count > 1 ? qsTr("删除 (%1)").arg(itemMenu.state.count) : qsTr("删除")
            onTriggered: page.inv.deleteItems(itemMenu.targetRows)
        }

        FMenu {
            title: itemMenu.state.count > 1
                   ? qsTr("移动到 (%1)").arg(itemMenu.state.count) : qsTr("移动到")
            Repeater {
                model: itemMenu.state.moveTargets || []
                FMenuItem {
                    required property var modelData
                    text: modelData.name
                    onTriggered: page.inv.moveItems(itemMenu.targetRows, modelData.id)
                }
            }
        }

        FMenuSeparator {}
        FMenuItem {
            text: qsTr("复制名称")
            onTriggered: page.inv.copyItemNames(itemMenu.targetRows)
        }
        FMenuItem {
            // 名词用中文全称，与估价页的「复制 Type ID」同一写法（此前是 `复制 type_id`）
            text: qsTr("复制 Type ID")
            onTriggered: page.inv.copyItemTypeIds(itemMenu.targetRows)
        }
        FMenuSeparator {}
        FMenuItem {
            text: qsTr("问 AI 分析此物品")
            visible: itemMenu.state.single === true && !!page.aiBridge
            onTriggered: {
                const name = (itemMenu.state && itemMenu.state.name) ? String(itemMenu.state.name) : ("行 #" + itemMenu.row);
                page.aiBridge.askAboutEntity(
                    "item",
                    name,
                    { "row": itemMenu.row, "type_id": itemMenu.state.type_id || 0 },
                    qsTr("请帮我分析 %1 的当前库存成本、近期市场行情与处理建议（留用、制造还是出售）").arg(name)
                );
            }
        }
    }

    // ═══════════════════════════════════════════════════════════
    //  蓝图行右键菜单
    // ═══════════════════════════════════════════════════════════

    FMenu {
        id: bpMenu
        objectName: "bpMenu"
        property int row: -1
        property var state: ({})
        property var targetRows: []

        FMenuItem {
            text: qsTr("研究分析")
            onTriggered: page.inv.showResearchAnalysis(bpMenu.targetRows)
        }
        FMenuItem {
            text: qsTr("复制蓝图名称")
            onTriggered: page.inv.copyBlueprintCell(bpMenu.row)
        }
        FMenuSeparator {}
        FMenuItem {
            text: bpMenu.state.count > 1 ? qsTr("删除行 (%1)").arg(bpMenu.state.count) : qsTr("删除行")
            onTriggered: page.inv.deleteBlueprints(bpMenu.targetRows)
        }
        FMenuSeparator {}
        FMenuItem {
            text: qsTr("修改蓝图所在机库")
            onTriggered: page.inv.moveBlueprints(bpMenu.targetRows)
        }
        FMenuItem {
            text: qsTr("修改蓝图每流程成本")
            onTriggered: page.inv.setBlueprintCostPerRun(bpMenu.targetRows)
        }
        FMenuItem {
            text: qsTr("自动填写每流程成本(T2/T3发明)")
            onTriggered: page.inv.autoFillCostPerRun(bpMenu.targetRows)
        }
        FMenuSeparator {}
        FMenuItem {
            text: qsTr("加入制造业规划")
            onTriggered: page.inv.addToManufacturingPlan(bpMenu.targetRows)
        }
        FMenuItem {
            text: qsTr("加入拷贝规划")
            onTriggered: page.inv.addCopyPlan(bpMenu.targetRows)
        }
        FMenuItem {
            text: qsTr("加入发明规划")
            onTriggered: page.inv.addInventionPlan(bpMenu.targetRows)
        }
        FMenuItem {
            text: qsTr("加入效率研究规划")
            onTriggered: page.inv.addResearchPlan(bpMenu.targetRows)
        }
        FMenuSeparator {}
        FMenuItem {
            text: qsTr("修改蓝图等级")
            onTriggered: page.inv.editBlueprintLevels(bpMenu.targetRows)
        }
        FMenuItem {
            text: qsTr("修改流程数")
            onTriggered: page.inv.editBlueprintRuns(bpMenu.targetRows)
        }
    }
}
