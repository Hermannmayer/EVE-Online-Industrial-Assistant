import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../components"

/* 可制造物品浏览器 —— 覆盖在游戏上使用的浮窗。
 *
 * 布局：工具栏（刷新计算 + **内联的评分设置**「中心 / 人物 / 设施税」+ 最右「置顶」）
 * → 筛选行（搜索 / 类别 / 库存 / 日销量 / 利润率下限 / 状态）→ 3px 进度条 →
 * 左「可制造分类树」右「表单」的可拖动分栏。
 *
 * 与其它窗口统一的四件事（用户要求「按钮逻辑统一」）：
 *   1. 功能按钮靠左、**置顶复选框贴最右**（与 `AllItemsDialog.qml` / `ProcurementWindow.qml`
 *      同款）；没有二级「设置」对话框，设置项直接铺在工具栏。
 *   2. 内联设置控件用 `onActivated / onValueModified` 主动回写，**不写属性绑定**
 *      （写成 `currentIndex: model.indexOf(...)` 会被绑定立刻冲回去，见 `FPriceSourceRow.qml`）。
 *   3. 已按需求删掉「批量对比」「导出」两个按钮。
 *   4. **末列不再吃满剩余宽度**：列宽由桥按内容实测（`QFontMetrics`），越窄越好 ——
 *      这个窗口要在游戏界面上层显示，不能遮住后面的游戏数据。
 *
 * 表格列：图标 / 中文名 / English / 买价(hub) / 卖价(hub) / 成本 / 收入 / 产能·天 /
 * 日订单量 / 日成交量 / 状态 / 利润率%（已按需求删掉「均价 / 体积 / 日利润 / 收益」）。
 * 「日订单量 / 日成交量」是近 7 日平均（`order_count` / `volume`），由主界面右上角的
 * 「更新价格」统一拉取到本地 —— 本窗口零 ESI 请求。
 *
 * 业务一律不在这里实现：每次交互都调 `mi.<方法>`，由桥转给既有 worker / service。
 */

Item {
    id: page

    //: 可制造物品桥，由 `PageHost` 以 context property `bridge` 注入。
    //: 别名不与 context property 同名（同名声明会遮蔽它，恒为 null 且无报错）。
    readonly property var mi: typeof bridge !== "undefined" ? bridge : null

    readonly property int fntSmall: Math.round(11 * Theme.fontScale)
    readonly property int fntBase: Math.round(12 * Theme.fontScale)
    readonly property int rowH: Math.max(26, Math.round(13 * Theme.fontScale) + 13)
    readonly property int headerH: Math.max(26, fntSmall + 15)
    readonly property int treeRowH: Math.max(20, Math.round(13 * Theme.fontScale) + 8)
    readonly property int treeIndent: Math.round(12 * Theme.fontScale)
    //: 底部状态脚注的高（见文件末尾那个 `statusText`）
    readonly property int statusH: Math.max(18, fntSmall + 7)

    /* 列宽：`TableView` 的 provider 与点击区必须同口径。
     * **不再把剩余宽度补给末列**（那是「列固定宽 + 铺满视口」的老口径）：宽度由桥按
     * 内容实测，表格右侧留白好过把每一列都拉宽 —— 这是覆盖在游戏上的浮窗。 */
    function colWidth(col) {
        const cols = page.mi ? page.mi.columns : []
        return col < cols.length ? cols[col].width : 0
    }

    Rectangle {
        anchors.fill: parent
        color: Theme.bgDark
    }

    // ── 键盘快捷键（原 `keyPressEvent`）──
    // 当搜索框或利润率输入框拥有焦点时放行，不劫持输入框文本的复制与全选
    Shortcut {
        sequences: ["Ctrl+C"]
        enabled: !searchField.activeFocus && !marginField.activeFocus
        onActivated: if (page.mi)
            page.mi.copySelection()
    }

    Shortcut {
        sequences: ["Ctrl+A"]
        enabled: !searchField.activeFocus && !marginField.activeFocus
        onActivated: if (page.mi)
            page.mi.copyAll()
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 2
        anchors.bottomMargin: page.statusH  // 给底部的状态脚注让位
        spacing: 1

        // ═══════════════════════════════════════════════════════
        //  1. 工具栏：搜索 + 全部筛选 + 内联设置，**宽度不够就折行**；
        //     「置顶」在折行区之外，任何窗口尺寸下都露出来
        // ═══════════════════════════════════════════════════════

        RowLayout {
            objectName: "mfgToolbar"
            Layout.fillWidth: true
            spacing: Theme.spacingXs

            FButton {
                objectName: "refreshButton"
                Layout.alignment: Qt.AlignVCenter
                text: qsTr("刷新计算")
                onClicked: if (page.mi)
                    page.mi.refreshScores()
            }

            /* 折行区：`Flow` 从左到右排，放不下就换行。
             *
             * 为什么不是普通 `RowLayout`：窗口可以缩到 1000px（还能被上次保存的几何恢复），
             * 而这一排控件实测要 ~1350px —— 用 RowLayout 的话最右的「置顶」会被推出可视区
             * （用户截图实测：「打开小窗口时置顶没显示」）。所以中间这坨交给 Flow 折成两行，
             * **「置顶」留在 Flow 外面**，永远在最右。
             * `Flow` 的隐式高度由折行结果决定，外层 `ColumnLayout` 会把高度让给它。
             *
             * 每个「标签 + 控件」自己是一组 `RowLayout`：Flow 是按**直接子项**折行的，
             * 不分组的话会出现「标签在上一行末尾、控件在下一行开头」。 */
            Flow {
                objectName: "mfgToolbarFlow"
                Layout.fillWidth: true
                Layout.alignment: Qt.AlignVCenter
                spacing: Theme.spacingXs

                /* 搜索框：**做成一眼能看见的** —— 浅底 + 圆角 + 1px 边框（聚焦转主题色），
                 * 左侧挂放大镜。宽度固定：Flow 里不能用 `Layout.*`。 */
                FTextField {
                    id: searchField
                    objectName: "searchField"
                    width: 176
                    leftPadding: 26
                    placeholderText: qsTr("搜索物品名称 / ID…")
                    // 回写时加不等值判断：不加就是「设 text → textChanged → setSearchText → 属性变 → 重绑」的循环
                    text: page.mi ? page.mi.searchText : ""
                    onTextChanged: if (page.mi && text !== page.mi.searchText)
                        page.mi.setSearchText(text)

                    background: Rectangle {
                        color: Theme.bgSurfaceLight
                        radius: Theme.radiusSmall
                        border.width: 1
                        border.color: searchField.activeFocus ? Theme.primary : Theme.border
                    }

                    /* 放大镜走图标 provider（`image://phosphor/<name>`，与外壳同一套）。
                     * **不能用 `🔍` 字符**：真平台上它会渲染成一个彩色圆点（emoji 回退），
                     * 出图核对时一眼就看出来了。`c` 必须 encodeURIComponent（见 ShellIconButton）。 */
                    Image {
                        anchors.left: parent.left
                        anchors.leftMargin: 8
                        anchors.verticalCenter: parent.verticalCenter
                        width: 14
                        height: 14
                        sourceSize.width: 14
                        sourceSize.height: 14
                        fillMode: Image.PreserveAspectFit
                        source: "image://phosphor/magnifying-glass?c="
                                + encodeURIComponent(Theme.hex(Theme.textSecondary)) + "&s=14"
                    }
                }

                // ── 筛选：类别 / 库存 / 状态 / 日销量 / 利润率下限 ──
                RowLayout {
                    spacing: 4

                    Text {
                        text: qsTr("类别:")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: page.fntSmall
                    }

                    FComboBox {
                        objectName: "categoryBox"
                        implicitWidth: 106
                        model: page.mi ? page.mi.categories : []
                        currentIndex: page.mi ? page.mi.categoryIndex : 0
                        onActivated: if (page.mi)
                            page.mi.setCategoryIndex(currentIndex)
                    }
                }

                RowLayout {
                    spacing: 4

                    Text {
                        text: qsTr("库存/状态:")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: page.fntSmall
                    }

                    FComboBox {
                        objectName: "stockBox"
                        implicitWidth: 138
                        model: page.mi ? page.mi.stockFilters : []
                        currentIndex: page.mi ? page.mi.stockFilterIndex : 0
                        onActivated: if (page.mi)
                            page.mi.setStockFilterIndex(currentIndex)
                    }
                }

                RowLayout {
                    spacing: 4

                    Text {
                        text: qsTr("日销量:")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: page.fntSmall
                    }

                    FComboBox {
                        objectName: "salesBox"
                        implicitWidth: 80
                        model: page.mi ? page.mi.salesFilters : []
                        currentIndex: page.mi ? page.mi.salesFilterIndex : 0
                        onActivated: if (page.mi)
                            page.mi.setSalesFilterIndex(currentIndex)
                    }
                }

                RowLayout {
                    spacing: 4

                    Text {
                        text: qsTr("利润率 ≥")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: page.fntSmall
                    }

                    /* 阈值输入框：**空 = 不筛**（不能拿 0 当默认 —— 那会把亏损行默认滤掉）。
                     * 不限制只能输数字：非法输入桥侧一律当作「不筛」，比弹校验提示省事。 */
                    FTextField {
                        id: marginField
                        objectName: "marginField"
                        implicitWidth: 48
                        placeholderText: qsTr("不限")
                        text: page.mi ? page.mi.minMarginText : ""
                        onTextChanged: if (page.mi && text !== page.mi.minMarginText)
                            page.mi.setMinMarginText(text)
                    }

                    Text {
                        text: qsTr("%")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: page.fntSmall
                    }
                }

                // ── 内联设置：中心 / 人物 / 设施税（原「设置」二级对话框的三个字段）──
                RowLayout {
                    spacing: 4

                    Text {
                        text: qsTr("中心:")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: page.fntSmall
                    }

                    FComboBox {
                        objectName: "hubBox"
                        implicitWidth: 80
                        model: page.mi ? page.mi.hubs : []
                        currentIndex: page.mi ? page.mi.hubIndex : 0
                        onActivated: if (page.mi)
                            page.mi.setHubIndex(currentIndex)
                    }
                }

                RowLayout {
                    spacing: 4

                    Text {
                        text: qsTr("人物:")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: page.fntSmall
                    }

                    FComboBox {
                        objectName: "charBox"
                        implicitWidth: 92
                        model: page.mi ? page.mi.characters : []
                        currentIndex: page.mi ? page.mi.charIndex : 0
                        onActivated: if (page.mi)
                            page.mi.setCharIndex(currentIndex)
                    }
                }

                RowLayout {
                    spacing: 4

                    Text {
                        text: qsTr("设施税:")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: page.fntSmall
                    }

                    FDoubleSpinBox {
                        objectName: "taxBox"
                        implicitWidth: 66
                        from: 0
                        to: 100
                        decimals: 2
                        value: page.mi ? page.mi.tax : 0
                        onValueModified: if (page.mi)
                            page.mi.setTax(value)
                    }
                }
            }

            /* 「置顶」放在 Flow **外面**：折行只影响中间那坨，它永远贴在最右、任何宽度都可见
             * （用户明确要求：显示不全可以两行，但置顶一定要露出来）。 */
            FCheckBox {
                objectName: "pinBox"
                Layout.alignment: Qt.AlignVCenter
                text: qsTr("置顶")
                checked: page.mi ? page.mi.pinned : false
                onToggled: if (page.mi)
                    page.mi.setPinned(checked)
            }
        }

        // ═══════════════════════════════════════════════════════
        //  3. 进度条（原版是 3px 高的 QProgressBar）
        // ═══════════════════════════════════════════════════════

        Item {
            Layout.fillWidth: true
            Layout.preferredHeight: 3
            visible: page.mi ? page.mi.progressVisible : false

            Rectangle {
                anchors.fill: parent
                color: Theme.bgSurface
            }

            Rectangle {
                height: parent.height
                color: Theme.primary
                width: (page.mi && page.mi.progressMax > 0)
                       ? parent.width * (page.mi.progressValue / page.mi.progressMax) : 0
            }
        }

        // ═══════════════════════════════════════════════════════
        //  4. 左树 + 右表
        // ═══════════════════════════════════════════════════════

        SplitView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            orientation: Qt.Horizontal

            // 1px 分隔条
            handle: Rectangle {
                implicitWidth: 1
                implicitHeight: 1
                color: Theme.border
            }

            Rectangle {
                objectName: "treePane"
                SplitView.preferredWidth: 130
                SplitView.minimumWidth: 100
                SplitView.maximumWidth: 240
                color: Theme.bgSurface
                border.width: 1
                border.color: Theme.border

                ListView {
                    id: treeList
                    anchors.fill: parent
                    anchors.margins: 1
                    clip: true
                    model: page.mi ? page.mi.treeRows : []
                    boundsBehavior: Flickable.StopAtBounds

                    ScrollBar.vertical: ScrollBar {
                        policy: ScrollBar.AsNeeded
                    }

                    delegate: Item {
                        id: treeRow

                        required property var modelData

                        readonly property bool selected: page.mi && page.mi.selectedTreeId === treeRow.modelData.id
                        //: 当前类别下这个分类里没有可制造物品 → 置灰（仍可点，点了表格给提示）
                        readonly property bool empty: treeRow.modelData.empty === true

                        width: treeList.width
                        height: page.treeRowH

                        Rectangle {
                            anchors.fill: parent
                            color: treeRow.selected ? Theme.tableRowSelectedBg : "transparent"
                        }

                        Text {
                            id: arrow
                            anchors.left: parent.left
                            anchors.leftMargin: 2
                            anchors.verticalCenter: parent.verticalCenter
                            width: page.treeIndent
                            text: treeRow.modelData.hasChildren
                                  ? (treeRow.modelData.expanded ? "▾" : "▸") : ""
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: page.fntSmall
                            horizontalAlignment: Text.AlignHCenter
                        }

                        Text {
                            anchors.left: arrow.right
                            anchors.leftMargin: 2 + treeRow.modelData.depth * page.treeIndent
                            anchors.right: parent.right
                            anchors.rightMargin: 4
                            anchors.verticalCenter: parent.verticalCenter
                            text: treeRow.modelData.name
                            color: (treeRow.empty && !treeRow.selected) ? Theme.textSecondary : Theme.textPrimary
                            font.family: Theme.fontFamily
                            font.pixelSize: page.fntSmall
                            elide: Text.ElideRight
                        }
                    }

                    FTableClickArea {
                        objectName: "treeClickArea"
                        anchors.fill: parent
                        rowHeight: page.treeRowH
                        columnWidth: function (col) {
                            return col === 0 ? page.treeIndent + 2 : treeList.width;
                        }
                        onRowClicked: function (row, column) {
                            if (!page.mi)
                                return
                            if (column === 0)
                                page.mi.toggleTreeNode(row)
                            else
                                page.mi.selectTreeNode(row)
                        }
                    }
                }
            }

            Item {
                objectName: "tablePane"
                SplitView.fillWidth: true

                Rectangle {
                    anchors.fill: parent
                    color: Theme.bgDark
                    radius: Theme.radius
                    border.width: 1
                    border.color: Theme.border
                }

                HorizontalHeaderView {
                    id: headerView
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                    height: page.headerH
                    syncView: tableView
                    clip: true
                    textRole: "text"

                    delegate: Item {
                        id: hcell
                        required property int index
                        implicitHeight: page.headerH

                        readonly property var colMeta: (page.mi && page.mi.columns.length > hcell.index)
                                                       ? page.mi.columns[hcell.index] : null
                        readonly property bool sorted: page.mi && page.mi.sortColumn === hcell.index

                        Rectangle {
                            anchors.fill: parent
                            color: Theme.bgSurfaceLight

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
                            horizontalAlignment: Text.AlignHCenter
                            text: (hcell.colMeta ? hcell.colMeta.title : "")
                                  // 必须同时挡 `page.mi`：`hcell.sorted` 是派生属性（带缓存），
                                  // 桥变成 null 时它可能还是上一轮的 true
                                  + ((page.mi && hcell.sorted)
                                     ? (page.mi.sortAscending ? " ▲" : " ▼") : "")
                            color: Theme.textPrimary
                            font.family: Theme.fontFamily
                            font.pixelSize: page.fntSmall
                            font.bold: true
                            elide: Text.ElideRight
                        }

                        MouseArea {
                            objectName: "headerClick" + hcell.index
                            anchors.fill: parent
                            cursorShape: Qt.PointingHandCursor
                            onClicked: if (page.mi)
                                page.mi.sortByColumn(hcell.index)
                        }
                    }
                }

                TableView {
                    id: tableView
                    anchors.left: parent.left
                    anchors.top: headerView.bottom
                    anchors.bottom: parent.bottom
                    // 列宽按内容实测、末列不铺满：表格宽度自己撑，超出就横向滚动
                    width: Math.min(parent.width, contentWidth)
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    model: page.mi ? page.mi.model : null
                    selectionBehavior: TableView.SelectionDisabled
                    reuseItems: true
                    rowHeightProvider: function (row) { return page.rowH }
                    columnWidthProvider: function (col) { return page.colWidth(col) }

                    ScrollBar.vertical: ScrollBar {
                        policy: ScrollBar.AsNeeded
                    }
                    ScrollBar.horizontal: ScrollBar {
                        policy: ScrollBar.AsNeeded
                    }

                    delegate: Item {
                        id: cell

                        required property int row
                        required property int column
                        required property var model

                        readonly property bool withIcon: cell.column === 0 && cell.model.iconUrl !== ""
                        readonly property bool selected: page.mi && page.mi.selectedRow === cell.row

                        implicitWidth: page.colWidth(cell.column)
                        implicitHeight: page.rowH

                        HoverHandler { id: dlgCellHover }

                        Rectangle {
                            anchors.fill: parent
                            color: cell.selected
                                   ? Theme.tableRowSelectedBg
                                   : (dlgCellHover.hovered
                                      ? Theme.tableRowHoverBg
                                      : (cell.row % 2 === 0 ? Theme.bgDark : Theme.bgSurface))
                        }

                        Rectangle {
                            visible: Theme.isRhine && cell.selected && cell.column === 0
                            anchors.left: parent.left
                            anchors.top: parent.top
                            anchors.bottom: parent.bottom
                            width: 3
                            color: Theme.primary
                        }

                        Image {
                            visible: cell.withIcon
                            anchors.left: parent.left
                            anchors.leftMargin: 4
                            anchors.verticalCenter: parent.verticalCenter
                            width: Math.round(18 * Theme.fontScale)
                            height: width
                            source: cell.withIcon ? cell.model.iconUrl : ""
                            sourceSize.width: width
                            sourceSize.height: height
                            smooth: true
                            fillMode: Image.PreserveAspectFit
                        }

                        Text {
                            anchors.fill: parent
                            anchors.leftMargin: cell.withIcon ? Math.round(26 * Theme.fontScale) : 6
                            anchors.rightMargin: 6
                            verticalAlignment: Text.AlignVCenter
                            horizontalAlignment: cell.model.alignRight ? Text.AlignRight : Text.AlignLeft
                            text: cell.model.text
                            color: cell.model.fg !== "" ? cell.model.fg : Theme.textPrimary
                            font.family: Theme.fontFamily
                            font.pixelSize: page.fntBase
                            elide: Text.ElideRight
                        }

                        HoverHandler {
                            cursorShape: Qt.PointingHandCursor
                        }
                    }

                    FTableClickArea {
                        objectName: "tableClickArea"
                        anchors.fill: parent
                        owner: tableView
                        rowHeight: page.rowH
                        columnWidth: page.colWidth

                        onRowClicked: function (row, column) {
                            if (page.mi)
                                page.mi.clickCell(row, column)
                        }

                        onRowDoubleClicked: function (row, _column) {
                            if (page.mi)
                                page.mi.openMaterials(row)
                        }

                        onRowRightClicked: function (row, _column, x, y) {
                            if (!page.mi)
                                return
                            const info = page.mi.rowInfo(row)
                            if (!info.valid)
                                return
                            rowMenu.row = row
                            rowMenu.typeId = info.typeId
                            rowMenu.itemName = info.name
                            rowMenu.blueprintName = info.blueprintName
                            rowMenu.hasMfgDetail = info.hasMfgDetail
                            const p = mapToItem(page, x, y)
                            rowMenu.x = p.x
                            rowMenu.y = p.y
                            rowMenu.openSoon()
                        }
                    }
                }

                /* 空态：**说清原因**（「这个分类在当前类别下没有物品」与「没有数据」不是一回事），
                 * 子树的置灰标记与它是配套的两半。 */
                Text {
                    anchors.centerIn: parent
                    width: Math.max(120, parent.width - 40)
                    visible: (page.mi ? page.mi.rowCount : 0) === 0
                    text: page.mi ? page.mi.emptyText : qsTr("没有数据")
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: page.fntBase
                }
            }
        }
    }

    // 换分类 / 换数据都会换整套行：`columnWidthProvider` 是函数，属性变了要显式重排
    Connections {
        target: page.mi

        function onStateChanged() {
            tableView.forceLayout()
        }
    }

    /* 状态行：单开一条**细脚注**，不占工具栏宽度。
     *
     * 为什么挪出来：工具栏按需求并成了一行（刷新 + 搜索 + 4 个筛选 + 3 个设置 + 置顶），
     * 再塞一个 240px 的状态文本就会把「置顶」挤出可视区（出图核对时实测被裁掉）。
     * 状态文本不是筛选项，放脚注更合适。 */
    Text {
        objectName: "statusText"
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.leftMargin: Theme.spacingSm
        anchors.rightMargin: Theme.spacingSm
        height: page.statusH
        verticalAlignment: Text.AlignVCenter
        horizontalAlignment: Text.AlignRight
        text: page.mi ? page.mi.statusText : ""
        color: Theme.textSecondary
        font.family: Theme.fontFamily
        font.pixelSize: page.fntSmall
        elide: Text.ElideLeft
    }

    // ═══════════════════════════════════════════════════════════
    //  行右键菜单
    //
    //  少一项「贸易核算明细」：本窗口只建了制造缓存，没有贸易模式。
    //  复制项按需求只保留「名称 / 蓝图名称」（**没有**「复制ID」）。
    //  「挂单建议」走桥里的 `showMarketAdvice`（弹 `MarketAdviceDialog.qml`，
    //  只读本地行情，不依赖制造缓存）。
    // ═══════════════════════════════════════════════════════════

    FMenu {
        id: rowMenu
        objectName: "rowMenu"

        property int row: -1
        property int typeId: 0
        property string itemName: ""
        property string blueprintName: ""
        property bool hasMfgDetail: false

        FMenuItem {
            objectName: "copyNameItem"
            text: qsTr("复制名称: ") + rowMenu.itemName
            onTriggered: if (page.mi)
                page.mi.copyName(rowMenu.row)
        }

        FMenuItem {
            objectName: "copyBlueprintItem"
            // 没有制造蓝图的物品不显示这一项（副标题里带蓝图名，选中前就知道复制的是什么）
            visible: rowMenu.blueprintName !== ""
            text: qsTr("复制蓝图名称: ") + rowMenu.blueprintName
            onTriggered: if (page.mi)
                page.mi.copyBlueprintName(rowMenu.row)
        }

        FMenuItem {
            objectName: "copyRowItem"
            text: qsTr("复制整行")
            onTriggered: if (page.mi)
                page.mi.copyRow(rowMenu.row)
        }

        FMenuSeparator {}

        FMenuItem {
            text: qsTr("制造核算明细")
            visible: rowMenu.hasMfgDetail
            onTriggered: if (page.mi)
                page.mi.showBreakdown(rowMenu.row)
        }

        /* 「挂单建议」：同一座桥弹一个 QML 对话框（与双击行的「制造材料」同一形态）。
         * 不看 `hasMfgDetail` —— 建议只依赖本地行情，没有制造缓存的物品一样能看。 */
        FMenuItem {
            objectName: "marketAdviceItem"
            text: qsTr("挂单建议")
            onTriggered: if (page.mi)
                page.mi.showMarketAdvice(rowMenu.row)
        }

        FMenuSeparator {}

        FMenuItem {
            text: qsTr("加入制造列表")
            onTriggered: if (page.mi)
                page.mi.addToPlan(rowMenu.row)
        }

        FMenuSeparator {}

        FMenuItem {
            text: qsTr("加入拷贝规划")
            onTriggered: if (page.mi)
                page.mi.addResearch(rowMenu.row, "copying")
        }

        FMenuItem {
            text: qsTr("加入发明规划")
            onTriggered: if (page.mi)
                page.mi.addResearch(rowMenu.row, "invention")
        }

        FMenuItem {
            text: qsTr("加入效率研究规划")
            onTriggered: if (page.mi)
                page.mi.addResearch(rowMenu.row, "research")
        }
    }

    RhineFrameChrome {
        anchors.fill: parent
    }
}
