import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../components"

/* 估价页 —— 阶段 1 试点页。

   对照原 Widgets 版，四个区块逐项对齐：
   导入栏 / 精炼栏 / 主工作区（表格）/ 底部汇总栏。
   所有颜色与尺寸取自 Theme，禁止字面量。
*/
Item {
    id: page

    // 与 Widgets 版 _COLUMNS 的宽度逐列对齐
    readonly property var defaultColumnWidths: [50, 160, 70, 110, 120, 120, 80, 120]
    property var customColumnWidths: {
        const v = Theme.uiLayoutGet("estimate_table.cols", null)
        return (v && typeof v === "object") ? Object.assign({}, v) : ({})
    }
    /* 列宽：provider / delegate / 点击区必须同口径。 */
    function colWidth(col) {
        if (customColumnWidths[col] !== undefined && Number(customColumnWidths[col]) >= 40)
            return Number(customColumnWidths[col])
        return page.defaultColumnWidths[col]
    }
    function resizeCol(col, delta) {
        const next = Math.max(40, Math.round(colWidth(col) + delta))
        const copy = Object.assign({}, customColumnWidths)
        copy[col] = next
        customColumnWidths = copy
        table.forceLayout()
    }
    function resetCols() {
        customColumnWidths = ({})
        Theme.uiLayoutSet("estimate_table.cols", ({}))
        table.forceLayout()
    }

    readonly property var columnTitles: ["图标", "名字", "数量", "单价", "卖价合计", "买价合计", "体积 m³", "精炼价值"]
    // 可排序列 → 模型字段（与 _SORT_KEYS 对齐；图标列不可排）
    readonly property var sortKeys: [null, "name", "qty", "unit_price", "sell_total", "buy_total", "volume", "refine_value"]

    property int selectedRow: -1
    property int sortColumn: -1
    property bool sortDescending: false

    Rectangle {
        anchors.fill: parent
        color: Theme.pageBg
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        /* ── 工具栏（两行三组）──
         *
         * 两行按**功能**切，不按控件多少切：
         *   行1 = 数据进出（导入 / 清空）+ 取价口径（中心 / 折扣 / 更新价格）
         *   行2 = 精炼口径（人物 / 场地）—— 只影响表格的「精炼价值」列
         *
         * 早先这里是「导入栏 + 精炼栏」，控件按历史顺序堆着：卖价/买价的选择与底部两个
         * 「…到剪贴板」按钮重复；「刷新」与底部的「更新价格」是同一个 Slot，两处各有一个；
         * 「气云解压率」是个被丢掉的值（全库没有气云压缩逻辑，压缩比固定 10:1 也是物品
         * 固有属性，不是可调参数），「残余也精炼掉」同样从来没人读。
         */
        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: Theme.spacingSm
            Layout.rightMargin: Theme.spacingSm
            Layout.topMargin: 6
            //: 组与组之间用 spacingLg；组内「标签 + 控件」用 spacingXs（见各组 RowLayout）——
            //: 全用 spacingSm 时分不出「标签↔自己的控件」与「控件↔下一组的标签」。
            spacing: Theme.spacingLg

            //: 页面主操作：放大档 + primary，与同行的「清空」形成尺寸与配色的双重主次。
            FButton {
                text: qsTr("粘贴剪贴板")
                large: true
                primary: true
                enabled: bridge && !bridge.busy
                onClicked: bridge.paste()
            }

            //: 一键清空当前估价（与「粘贴」互为反操作，放一起）。清空是幂等的，
            //: 不弹二次确认 —— 用户要的就是「一键」。
            FButton {
                objectName: "estimateClearButton"
                text: qsTr("清空")
                enabled: bridge && bridge.summary.rowCount > 0
                onClicked: {
                    bridge.clearAll()
                    page.selectedRow = -1
                }
            }

            Text {
                text: qsTr("怎么用")
                color: Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fs(12)
                HoverHandler { id: helpHover }
                ToolTip.visible: helpHover.hovered
                ToolTip.text: qsTr("从游戏内复制物品列表（Ctrl+C）\n然后点击「粘贴剪贴板」即可自动估价\n「精炼价值」列按下方人物与场地的技能/设施算")
            }

            Item { Layout.fillWidth: true }

            RowLayout {
                spacing: Theme.spacingXs
                Text {
                    text: qsTr("价格中心")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fs(12)
                }
                FComboBox {
                    id: hubCombo
                    implicitWidth: 132
                    textRole: "label"
                    valueRole: "value"
                    model: hubModel
                    onActivated: if (bridge)
                        bridge.hub = currentValue
                }
            }

            RowLayout {
                spacing: Theme.spacingXs
                Text {
                    text: qsTr("折扣")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fs(12)
                }
                FDoubleSpinBox {
                    id: discountBox
                    implicitWidth: 96
                    from: 0.01
                    to: 10.0
                    stepSize: 0.01
                    decimals: 2
                    value: bridge ? bridge.discount : 1.0
                    onValueModified: bridge.discount = value
                }
            }

            FButton {
                text: qsTr("更新价格")
                enabled: bridge && !bridge.busy && bridge.summary.rowCount > 0
                onClicked: bridge.refreshPrices()
            }
        }

        // ── 工具栏第二行：精炼口径 ──
        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: Theme.spacingSm
            Layout.rightMargin: Theme.spacingSm
            Layout.bottomMargin: 2
            //: 与行1 同一口径：组间 spacingLg，组内 spacingXs。
            spacing: Theme.spacingLg

            RowLayout {
                spacing: Theme.spacingXs
                Text {
                    text: qsTr("人物")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fs(12)
                }
                /* 真实人物（`data/char_config.json`），不再是「技能全5 / 技能全0」两档死值 ——
                 * 精炼产率吃的是人物的提炼学概论/提炼效率理论/矿石专精等级。 */
                FComboBox {
                    id: charCombo
                    implicitWidth: 140
                    model: bridge ? bridge.characters : []
                    onActivated: if (bridge)
                        bridge.character = currentText
                }
            }

            RowLayout {
                spacing: Theme.spacingXs
                Text {
                    text: qsTr("精炼场地")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fs(12)
                }
                FComboBox {
                    id: refineModeCombo
                    implicitWidth: 104
                    model: bridge ? bridge.refineModes : []
                    onActivated: if (bridge)
                        bridge.refineMode = currentText
                }
            }

            Item { Layout.fillWidth: true }
        }

        // ── 主工作区：表格 ──
        FCard {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.margins: Theme.spacingSm
            interactive: false

            ColumnLayout {
                anchors.fill: parent
                spacing: 0

                // 表头（可点击排序，与表体横向滚动同步）
                Item {
                    Layout.fillWidth: true
                    height: 30
                    clip: true

                    Row {
                        id: headerRow
                        x: -table.contentX
                        height: parent.height

                    Repeater {
                        model: page.columnTitles.length
                        delegate: Item {
                            id: estHead
                            required property int index
                            width: (page.customColumnWidths[index] !== undefined && Number(page.customColumnWidths[index]) >= 40)
                                   ? Number(page.customColumnWidths[index])
                                   : page.defaultColumnWidths[index]
                            height: headerRow.height

                            Rectangle {
                                anchors.fill: parent
                                color: headerHover.hovered && page.sortKeys[index] !== null
                                       ? Theme.bgHover : "transparent"
                            }
                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                anchors.left: parent.left
                                anchors.leftMargin: Theme.spacingSm
                                anchors.right: parent.right
                                anchors.rightMargin: Theme.spacingSm
                                elide: Text.ElideRight
                                text: page.columnTitles[index] + (page.sortColumn === index
                                      ? (page.sortDescending ? " ↓" : " ↑") : "")
                                color: page.sortColumn === index ? Theme.primary : Theme.textSecondary
                                font.family: Theme.fontFamily
                                font.pixelSize: Math.round(11 * Theme.fontScale)
                                font.weight: Font.DemiBold
                            }
                            HoverHandler { id: headerHover }
                            MouseArea {
                                anchors.fill: parent
                                anchors.rightMargin: 6
                                acceptedButtons: Qt.LeftButton
                                onClicked: {
                                    if (page.sortKeys[index] === null)
                                        return
                                    if (page.sortColumn === index)
                                        page.sortDescending = !page.sortDescending
                                    else {
                                        page.sortColumn = index
                                        page.sortDescending = false
                                    }
                                    bridge.model.sort(index, page.sortDescending
                                                      ? Qt.DescendingOrder : Qt.AscendingOrder)
                                }
                            }

                            FTableResizeHandle {
                                onResized: dx => page.resizeCol(estHead.index, dx)
                                onResizeFinished: Theme.uiLayoutSet("estimate_table.cols", page.customColumnWidths)
                                onResetRequested: page.resetCols()
                            }
                        }
                    }
                    }
                }

                Rectangle {
                    Layout.fillWidth: true
                    height: 1
                    color: Theme.border
                }

                Item {
                    Layout.fillWidth: true
                    Layout.fillHeight: true

                    TableView {
                        id: table
                        anchors.fill: parent
                        clip: true

                        model: bridge ? bridge.model : null
                        columnWidthProvider: function (column) { return page.colWidth(column) }
                        rowHeightProvider: function () { return 36 }
                        boundsBehavior: Flickable.StopAtBounds

                        ScrollBar.vertical: ScrollBar {}
                        ScrollBar.horizontal: ScrollBar { policy: ScrollBar.AsNeeded }

                    delegate: Rectangle {
                        required property int row
                        required property int column
                        required property var model

                        HoverHandler { id: estHover }
                        color: row === page.selectedRow
                               ? Theme.tableRowSelectedBg
                               : (estHover.hovered
                                  ? Theme.tableRowHoverBg
                                  : (row % 2 === 1 ? Qt.rgba(1, 1, 1, 0.02) : "transparent"))

                        Rectangle {
                            visible: Theme.isRhine && row === page.selectedRow && column === 0
                            anchors.left: parent.left
                            anchors.top: parent.top
                            anchors.bottom: parent.bottom
                            width: 3
                            color: Theme.primary
                        }

                        // 图标列
                        Image {
                            visible: column === 0
                            anchors.centerIn: parent
                            source: visible ? (model.iconUrl || "") : ""
                            sourceSize.width: 32
                            sourceSize.height: 32
                            asynchronous: true
                        }

                        Text {
                            visible: column !== 0
                            anchors.verticalCenter: parent.verticalCenter
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.leftMargin: Theme.spacingSm
                            anchors.rightMargin: Theme.spacingSm
                            text: {
                                if (column === 1) return model.name
                                if (column === 2) return model.qtyText
                                if (column === 3) return model.unitPriceText
                                if (column === 4) return model.sellTotalText
                                if (column === 5) return model.buyTotalText
                                if (column === 6) return model.volumeText
                                if (column === 7) return model.refineValueText
                                return ""
                            }
                            color: column === 4 ? Theme.accentGreen
                                 : column === 5 ? Theme.accentRed
                                 : column === 3 ? Theme.accentGreen
                                 : Theme.textPrimary
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.fs(12)
                            elide: Text.ElideRight
                            horizontalAlignment: column >= 2 ? Text.AlignRight : Text.AlignLeft

                            HoverHandler { id: estCellTextHover }
                            ToolTip.visible: estCellTextHover.hovered && truncated
                            ToolTip.text: text
                            ToolTip.delay: 450
                        }

                    }

                    // 行点击命中固定在按下那一刻（见 FTableClickArea 的说明）
                    FTableClickArea {
                        objectName: "estimateClickArea"
                        anchors.fill: parent
                        rowHeight: 36
                        columnWidth: page.colWidth

                        onRowClicked: function (row, _column) {
                            page.selectedRow = row
                        }
                        onRowRightClicked: function (row, _column, _x, _y) {
                            page.selectedRow = row
                            rowMenu.popupSoon()
                        }
                        // 数量列双击内联编辑（对齐 Widgets 版的 setData/EditRole）
                        onRowDoubleClicked: function (row, column) {
                            if (column !== 2)
                                return
                            page.selectedRow = row
                            qtyEditor.targetRow = row
                            // 初值用**原始整数**：模型给的 `qtyText` 带千分位（"1,000"），
                            // 而 IntValidator 不接受千分位、`Number("1,000")` 还是 NaN，
                            // 数量 ≥1000 时按 OK 会写不进去（既有缺陷，顺手修掉）。
                            qtyEditor.initialQty = String(bridge.rowAt(row).qty)
                            qtyEditor.open()
                        }
                    }
                }

                    Item {
                        anchors.fill: parent
                        visible: !bridge || bridge.summary.rowCount === 0

                        Text {
                            anchors.centerIn: parent
                            text: qsTr("从游戏内复制物品列表后点击「粘贴剪贴板」，或搜索添加物品")
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: Math.round(12 * Theme.fontScale)
                        }
                    }
                }
            }
        }

        // ── 底部汇总栏 ──
        FCard {
            Layout.fillWidth: true
            Layout.leftMargin: Theme.spacingSm
            Layout.rightMargin: Theme.spacingSm
            Layout.bottomMargin: Theme.spacingSm
            // 高度按右侧按钮网格算：2 行 32px + 1 个间距 + 卡片内边距，
            // 给少了会把「添加到机库」裁掉（之前写死 96 就是这样）。
            Layout.preferredHeight: 2 * 32 + Theme.spacingXs + 2 * Theme.spacingMd
            interactive: false

            RowLayout {
                anchors.fill: parent
                spacing: Theme.spacingLg

                ColumnLayout {
                    spacing: 2
                    Text {
                        text: qsTr("体积（精炼前）")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fs(11)
                    }
                    Text {
                        text: bridge ? bridge.summary.volume : "—"
                        color: Theme.textPrimary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fs(18)
                        font.weight: Font.DemiBold
                    }
                }

                Item { Layout.fillWidth: true }

                GridLayout {
                    columns: 2
                    rowSpacing: 1
                    columnSpacing: Theme.spacingMd

                    Text {
                        text: qsTr("卖价合计")
                        color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fs(11)
                    }
                    Text {
                        text: bridge ? bridge.summary.sell : "—"
                        color: Theme.accentGreen; font.family: Theme.fontFamily
                        font.pixelSize: Theme.fs(16); font.weight: Font.DemiBold
                    }
                    Text {
                        text: qsTr("买价合计")
                        color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fs(11)
                    }
                    Text {
                        text: bridge ? bridge.summary.buy : "—"
                        color: Theme.accentRed; font.family: Theme.fontFamily
                        font.pixelSize: Theme.fs(16); font.weight: Font.DemiBold
                    }
                    Text {
                        text: qsTr("买卖均价")
                        color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fs(11)
                    }
                    Text {
                        text: bridge ? bridge.summary.avg : "—"
                        color: Theme.textPrimary; font.family: Theme.fontFamily
                        font.pixelSize: Theme.fs(16); font.weight: Font.DemiBold
                    }
                }

                Item { Layout.fillWidth: true }

                GridLayout {
                    id: actionGrid

                    // 两列等宽：FButton 的 implicitWidth 是按文字量的，
                    // 各按钮文字长短不一就会宽度参差、列也對不齐（实测过）。
                    // 这里给统一单元格宽度，每个子项都按它定宽。
                    readonly property int cellWidth: 124

                    Layout.alignment: Qt.AlignVCenter
                    columns: 2
                    columnSpacing: Theme.spacingMd
                    rowSpacing: Theme.spacingXs

                    FButton {
                        text: qsTr("卖价到剪贴板")
                        Layout.preferredWidth: actionGrid.cellWidth
                        enabled: !!bridge && bridge.summary.rowCount > 0
                        onClicked: bridge.copyTotals("sell")
                    }
                    FButton {
                        text: qsTr("买价到剪贴板")
                        Layout.preferredWidth: actionGrid.cellWidth
                        enabled: !!bridge && bridge.summary.rowCount > 0
                        onClicked: bridge.copyTotals("buy")
                    }

                    RowLayout {
                        // 必须封顶：FComboBox 的 implicitWidth 是按内容（机库名）算的，
                        // 实测能到 461px，会把这一列撑爆、把右列整体推走。
                        Layout.preferredWidth: actionGrid.cellWidth
                        Layout.maximumWidth: actionGrid.cellWidth
                        Layout.alignment: Qt.AlignVCenter
                        spacing: Theme.spacingXs
                        Text {
                            text: qsTr("机库")
                            color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fs(11)
                        }
                        FComboBox {
                            id: hangarCombo
                            Layout.fillWidth: true
                            implicitWidth: 0
                            textRole: "name"
                            valueRole: "id"
                            model: hangarModel
                        }
                    }
                    FButton {
                        text: qsTr("添加到机库")
                        Layout.preferredWidth: actionGrid.cellWidth
                        enabled: !!bridge && bridge.summary.rowCount > 0
                        onClicked: bridge.addToHangar(hangarCombo.currentValue)
                    }
                }
            }
        }
    }

    ListModel { id: hangarModel }
    ListModel { id: hubModel }

    function _reloadHangars() {
        hangarModel.clear()
        if (!bridge)
            return
        const list = bridge.hangars()
        for (let i = 0; i < list.length; ++i)
            hangarModel.append(list[i])
    }

    function _reloadHubs() {
        hubModel.clear()
        if (!bridge)
            return
        const list = bridge.hubOptions()
        let index = 0
        for (let i = 0; i < list.length; ++i) {
            hubModel.append(list[i])
            if (list[i].value === bridge.hub)
                index = i
        }
        hubCombo.currentIndex = index
    }

    /* 人物下拉：真实角色名列表 + 默认选中 `char_config.json` 的 current。
     * 这里只是把初值同步到下拉，之后以控件自己的选择为准（与 hub 同理）。 */
    function _syncCharacter() {
        if (!bridge)
            return
        const list = bridge.characters
        for (let i = 0; i < list.length; ++i) {
            if (list[i] === bridge.character) {
                charCombo.currentIndex = i
                return
            }
        }
    }

    Component.onCompleted: {
        _reloadHangars()
        _reloadHubs()
        _syncCharacter()
    }

    // ── 右键菜单 ──
    // 用 FMenu 而非原生 Menu：Qt 官方 Fluent 样式的菜单表面是中性灰图集、
    // 不跟主题（实测恒为 #353535），不覆盖就会与彩色主题格格不入。
    FMenu {
        id: rowMenu
        property var rowData: bridge ? bridge.rowAt(page.selectedRow) : ({})

        FMenuItem {
            text: qsTr("复制名称")
            enabled: page.selectedRow >= 0
            onTriggered: bridge.copyText(rowMenu.rowData.name || "")
        }
        FMenuItem {
            text: qsTr("复制 Type ID")
            visible: (rowMenu.rowData.typeId || 0) > 0
            onTriggered: bridge.copyText(String(rowMenu.rowData.typeId))
        }
        MenuSeparator {}
        FMenuItem {
            text: qsTr("修改数量")
            enabled: page.selectedRow >= 0
            onTriggered: {
                qtyEditor.targetRow = page.selectedRow
                qtyEditor.initialQty = String(rowMenu.rowData.qty || 1)
                qtyEditor.open()
            }
        }
        FMenuItem {
            text: qsTr("数量翻倍")
            enabled: page.selectedRow >= 0
            onTriggered: bridge.multiplyQty(page.selectedRow, 2)
        }
        FMenuItem {
            text: qsTr("修改蓝图")
            enabled: page.selectedRow >= 0
            onTriggered: {
                const bp = bridge.blueprintOf(page.selectedRow)
                bpEditor.targetRow = page.selectedRow
                bpEditor.title = qsTr("蓝图属性 — %1").arg(bp.name)
                meBox.value = bp.me
                teBox.value = bp.te
                bpEditor.open()
            }
        }
        MenuSeparator {}
        FMenuItem {
            text: qsTr("删除条目")
            enabled: page.selectedRow >= 0
            onTriggered: {
                bridge.removeRow(page.selectedRow)
                page.selectedRow = -1
            }
        }
        FMenuItem {
            text: qsTr("清空表格")
            onTriggered: {
                bridge.clearAll()
                page.selectedRow = -1
            }
        }
    }

    // ── 数量编辑 ──
    FDialog {
        id: qtyEditor
        property int targetRow: -1
        // FDialog（Dialog）没有 text 属性，原代码的 qtyEditor.text 是无效绑定，
        // 会报 "Unable to assign [undefined] to QString"。这里用显式属性传初值。
        property string initialQty: "1"
        title: qsTr("修改数量")
        standardButtons: Dialog.Ok | Dialog.Cancel
        implicitWidth: 260

        onOpened: qtyField.text = qtyEditor.initialQty
        onAccepted: bridge.setQty(targetRow, Number(qtyField.text))

        FTextField {
            id: qtyField
            Layout.fillWidth: true
            text: qtyEditor.initialQty
            validator: IntValidator { bottom: 1; top: 999999999 }
        }
    }

    // ── 蓝图编辑 ──
    FDialog {
        id: bpEditor
        property int targetRow: -1
        standardButtons: Dialog.Ok | Dialog.Cancel
        implicitWidth: 300

        onAccepted: bridge.setBlueprint(targetRow, meBox.value, teBox.value)

        GridLayout {
            Layout.fillWidth: true
            columns: 2
            columnSpacing: Theme.spacingSm

            Text {
                text: qsTr("材料效率 (ME):")
                color: Theme.textPrimary; font.family: Theme.fontFamily; font.pixelSize: Theme.fs(12)
            }
            FSpinBox { id: meBox; from: 0; to: 10 }

            Text {
                text: qsTr("时间效率 (TE):")
                color: Theme.textPrimary; font.family: Theme.fontFamily; font.pixelSize: Theme.fs(12)
            }
            FSpinBox { id: teBox; from: 0; to: 20 }
        }
    }

    Connections {
        target: bridge
        function onStatusChanged(message) {
            if (shell)
                shell.setStatus(message)
        }
    }
}
