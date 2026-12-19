import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../components"
import "../dialogs"

/* 工业制造页 —— 阶段 2b：整页骨架（5 区）。
 *
 * 对照原 Widgets 版的分区：
 *   1 页面标题栏   2 顶部工具栏   3 主工作区（表格 / 甘特图）   4 状态栏   5 功能按钮
 *
 * **业务动作一律不在这里实现**：每次交互都调 `industry.<方法>`，
 * 由 `ui_qml/bridge/industry_bridge.py` 转给 `IndustryPage`，
 * 保证迁移期只有一份业务实现。
 *
 * 计划表本体是 `PlanTablePane`，它的桥 `planTableBridge` 由同一层宿主注入，
 * 全树同名（见该文件头部的命名说明）。
 */
Item {
    id: page

    /* 工业页桥。别名不与 context property 同名 —— 同名声明会**遮蔽** context
     * property，恒为 null 且无任何报错（QML 查找顺序是「自身属性 → context」）。 */
    readonly property var industry: typeof bridge !== "undefined" ? bridge : null

    readonly property int fntBase: Math.round(12 * Theme.fontScale)
    readonly property int fntTitle: Math.round(16 * Theme.fontScale)

    /* 工具栏所有控件的统一高度（可追踪写法，随全局字号缩放）。
     *
     * 之前是 FButton 32 / FComboBox 26 / FDoubleSpinBox 32 三种高度混排，
     * 一行里高矮不齐。**不要写成 `Theme.fs(26)`** —— 那是 Slot 调用，
     * QML 不追踪其内部属性读取，改全局字号后不会重算（见 `Theme.fontScale` 注释）。 */
    readonly property int ctrlH: Math.max(24, Math.round(28 * Theme.fontScale))
    //: 组内分隔竖线的高度
    readonly property int dividerH: Math.round(16 * Theme.fontScale)

    /* 整页不透明底 —— 与 `EstimatePage` 同款，**必须有**。
     *
     * 宿主 `PageHost` 是 `QQuickWidget`，且为了让窗口级 Mica 透出来而设了
     * `setClearColor(transparent)`。于是**本页没画到的每一处都会透出窗口背后的东西**
     * （Widgets 窗口的 palette 底色，暗色下近似纯黑）。表格本体由 `PlanTablePane`
     * 自己铺了 surface 底色，但标题栏/工具栏/状态栏之间的空隙、行区以外的留白
     * 全在页面这一层 —— 少这一块，整页就是一块块黑洞（用户反馈「黑色背景」）。
     * 页级底色到手后，任何一区漏画都不会再漏到窗口外面去。 */
    Rectangle {
        anchors.fill: parent
        color: Theme.bgDark
    }

    // ═══════════════════════════════════════════════════════════
    //  1. 页面标题栏
    // ═══════════════════════════════════════════════════════════

    Item {
        id: titleBar
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        height: Math.max(30, page.fntTitle + 14)

        Text {
            anchors.left: parent.left
            anchors.leftMargin: 12
            anchors.verticalCenter: parent.verticalCenter
            text: page.industry ? page.industry.titleText : ""
            color: Theme.textPrimary
            font.family: Theme.fontFamily
            font.pixelSize: page.fntTitle
            font.bold: true
        }

        Text {
            anchors.left: parent.left
            anchors.leftMargin: 12 + 96
            anchors.verticalCenter: parent.verticalCenter
            text: page.industry ? page.industry.planCountText : ""
            color: Theme.textSecondary
            font.family: Theme.fontFamily
            font.pixelSize: Math.round(13 * Theme.fontScale)
        }
    }

    // ═══════════════════════════════════════════════════════════
    //  2. 顶部工具栏（可换行）
    // ═══════════════════════════════════════════════════════════

    Flow {
        id: toolbar
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: titleBar.bottom
        /* 左 12 与页面标题栏的文字左内边距对齐成一条竖线（见 docs/dev/ui-blueprint.md
         * 的「左对齐竖线」）。
         *
         * **这里没有 `bottomMargin`**：Flow 的高度是内容撑出来的，而它只锚了
         * top/left/right —— 对顶端锚定的 Flow 设 `bottomMargin` 完全不起作用
         * （实测：设成 12 后主工作区顶边仍紧贴工具栏下缘，间距 0px）。
         * 工具栏与主工作区之间的空隙改由 `workspace` 的 `topMargin` 给，见下。 */
        anchors.leftMargin: 12
        anchors.rightMargin: 12
        anchors.topMargin: 8
        // 组内不换行、只在组边界换行，与旧 FlowLayout 的分组策略一致；
        // 组间距（12）比组内间距（8）大，组边界一眼可辨
        spacing: Theme.spacingMd

        /* 组间分隔竖线。**不用 `Text { text: "│" }`**：那是字符，宽度占一整个字符格
         * （约 12px 的空隙），颜色也不跟主题走（两侧主题下都偏暗或偏亮），
         * 看起来像随手敲进去的笔画而不是分隔。 */
        component Divider: Rectangle {
            width: 1
            height: page.dividerH
            color: Theme.border
        }

        RowLayout {
            spacing: Theme.spacingSm

            FButton {
                text: qsTr("从全物品添加")
                compact: true
                onClicked: page.industry.openManufacturableBrowser()
            }

            Divider {}

            Text {
                text: qsTr("蓝图")
                color: Theme.textPrimary
                font.family: Theme.fontFamily
                font.pixelSize: page.fntBase
            }

            // 蓝图输入 + 搜索候选
            FSearchField {
                id: blueprintInput
                Layout.preferredWidth: 240
                Layout.preferredHeight: page.ctrlH
                compact: true
                debounceMs: 120
                placeholderText: qsTr("粘贴蓝图名或剪贴板内容")
                onDebouncedTextChanged: txt => {
                    if (page.industry)
                        page.industry.requestSuggestions(txt)
                }
                onSubmitted: page.submitBlueprint()
                onCleared: if (page.industry)
                    page.industry.requestSuggestions("")
            }

            FButton {
                text: qsTr("添加")
                compact: true
                // 本区唯一的主操作：蓝图导入的落点。实心主色与右侧「刷新」等次要动作分开，
                // 一眼能看出点哪个是「确定要做这件事」
                primary: true
                onClicked: page.submitBlueprint()
            }
        }

        RowLayout {
            spacing: Theme.spacingSm

            Divider {}

            FPriceSourceRow {
                id: matRow
                label: qsTr("材料")
                controlHeight: page.ctrlH
                hubs: page.industry ? page.industry.hubs : []
                priceTypes: page.industry ? page.industry.priceTypes : []
                onHubEdited: value => page.industry.setPriceSetting("mat_hub", value)
                onPriceTypeEdited: value => page.industry.setPriceSetting("mat_price_type", value)
                onMultEdited: value => page.industry.setPriceSetting("mat_mult", value)
            }

            Divider {}

            FPriceSourceRow {
                id: prodRow
                label: qsTr("成品")
                controlHeight: page.ctrlH
                hubs: page.industry ? page.industry.hubs : []
                priceTypes: page.industry ? page.industry.priceTypes : []
                onHubEdited: value => page.industry.setPriceSetting("prod_hub", value)
                onPriceTypeEdited: value => page.industry.setPriceSetting("prod_price_type", value)
                onMultEdited: value => page.industry.setPriceSetting("prod_mult", value)
            }
        }

        RowLayout {
            spacing: Theme.spacingSm

            Divider {}

            Text {
                text: qsTr("视图:")
                color: Theme.textPrimary
                font.family: Theme.fontFamily
                font.pixelSize: page.fntBase
            }

            // 分段切换：当前视图用主色实心，另一个描边
            FButton {
                text: qsTr("数据视图")
                compact: true
                primary: page.industry ? page.industry.viewMode === "data" : true
                onClicked: page.industry.setViewMode("data")
            }
            FButton {
                text: qsTr("甘特图")
                compact: true
                primary: page.industry ? page.industry.viewMode === "gantt" : false
                onClicked: page.industry.setViewMode("gantt")
            }
            /* 「可开工」是**第三个视图**而不是弹窗/侧栏：本页已有 5 区 + 20 列大表，
               再挂常驻面板必挤；做成视图零冲突，切回来表格状态不变（第 5.8 节方向 A）。 */
            FButton {
                text: qsTr("可开工")
                compact: true
                primary: page.industry ? page.industry.viewMode === "startable" : false
                onClicked: page.industry.setViewMode("startable")
            }

            FComboBox {
                id: filterCombo
                model: page.industry ? page.industry.filterOptions : []
                implicitWidth: 96
                implicitHeight: page.ctrlH
                onActivated: page.industry.setFilterIndex(currentIndex)
            }

            /* 类别筛选：与状态筛选**正交**（两者一起决定显示哪些行，见
             * `industry_view._visible_rows`），几何与 `filterCombo` 完全同款 ——
             * 并列两个下拉，不引入第三种控件样式（用户反馈：类别不该是 chips）。 */
            FComboBox {
                id: categoryCombo
                model: page.industry ? page.industry.categoryOptions : []
                implicitWidth: 96
                implicitHeight: page.ctrlH
                onActivated: page.industry.setCategoryIndex(currentIndex)
            }

            /* 「从库存填充」（E）：一键把能开工的候选落成计划行。
               与「可开工」视图（A）共用同一个 reverse_lookup，不另起一套口径。 */
            FButton {
                objectName: "startableFillButton"
                text: qsTr("从库存填充")
                compact: true
                onClicked: page.industry.openStartableFill()
            }

            FButton {
                text: qsTr("刷新")
                compact: true
                onClicked: page.industry.refreshPrices()
            }
        }
    }

    /* 挑选框（E）：整窗遮罩 + 勾选列表。挂在页面根上、z 最高。 */
    StartableFillDialog {
        objectName: "startableFill"
        anchors.fill: parent
        hostBridge: page.industry
        onCloseRequested: page.industry.closeStartableFill()
    }

    // ═══════════════════════════════════════════════════════════
    //  3. 主工作区（数据视图 / 甘特图）
    // ═══════════════════════════════════════════════════════════

    Item {
        id: workspace
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: toolbar.bottom
        anchors.bottom: statusBar.top
        /* 与「价格监控」页同款：主工作区被外框裹住，从页边内缩一档 */
        anchors.leftMargin: Theme.spacingSm
        anchors.rightMargin: Theme.spacingSm
        /* 上边距 12（不是 8）：工具栏最后一行按钮与表格外框之间要留得出空隙 ——
         * Flow 只锚 top，它的 `bottomMargin` 不起作用（见工具栏处的说明），
         * 这段间距只能由本区的 `topMargin` 给。 */
        anchors.topMargin: 12
        anchors.bottomMargin: Theme.spacingSm

        /* 外框。单独一层、`z` 高于两个视图 —— 它们的底色是 `anchors.fill: parent`
         * 且声明在后，把边框加在底色矩形上会被整个盖掉（见 `QueryPage` 同款说明）。
         * 纯 `Rectangle` 不含 MouseArea，不吞鼠标事件，压在上层不影响点表。 */
        Rectangle {
            anchors.fill: parent
            z: 1
            color: "transparent"
            radius: Theme.radius
            border.width: 1
            border.color: Theme.border
        }

        PlanTablePane {
            id: dataView
            anchors.fill: parent
            visible: page.industry ? page.industry.viewMode === "data" : true
        }

        /* ── 「可开工」视图（P2）：库存 → 蓝图反查 ──
           「可跑」= min(库存 ÷ 单次用量)，已按蓝图 ME 折算；数据来自全局 AI 桥。 */
        Item {
            anchors.fill: parent
            visible: page.industry ? page.industry.viewMode === "startable" : false

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 8
                spacing: 6

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8
                    Text {
                        text: qsTr("产品"); Layout.fillWidth: true
                        color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fs(11)
                    }
                    Text {
                        text: qsTr("可跑"); Layout.preferredWidth: 60; horizontalAlignment: Text.AlignRight
                        color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fs(11)
                    }
                    Text {
                        text: qsTr("缺口"); Layout.preferredWidth: 60; horizontalAlignment: Text.AlignRight
                        color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fs(11)
                    }
                    Text {
                        text: qsTr("材料数"); Layout.preferredWidth: 70; horizontalAlignment: Text.AlignRight
                        color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fs(11)
                    }
                }

                ListView {
                    id: startableView
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    spacing: 1
                    /* `ai` 是全局 context property；页面单独加载时不存在 —— 与仓库页同款兜底 */
                    model: (typeof ai !== "undefined" && ai) ? ai.startableRows : []

                    ScrollBar.vertical: ScrollBar {}

                    delegate: Rectangle {
                        required property var modelData
                        width: ListView.view.width
                        height: 28
                        color: rowHover.containsMouse ? Theme.bgHover : "transparent"

                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: 6
                            anchors.rightMargin: 6
                            spacing: 8
                            Text {
                                text: modelData.name; Layout.fillWidth: true; elide: Text.ElideRight
                                color: Theme.textPrimary; font.family: Theme.fontFamily; font.pixelSize: Theme.fs(12)
                            }
                            Text {
                                text: modelData.runs; Layout.preferredWidth: 60; horizontalAlignment: Text.AlignRight
                                color: modelData.runs > 0 ? Theme.accentGreen : Theme.textSecondary
                                font.family: Theme.fontFamily; font.pixelSize: Theme.fs(12)
                            }
                            Text {
                                text: modelData.missing_count; Layout.preferredWidth: 60; horizontalAlignment: Text.AlignRight
                                color: modelData.missing_count > 0 ? Theme.accentYellow : Theme.accentGreen
                                font.family: Theme.fontFamily; font.pixelSize: Theme.fs(12)
                            }
                            Text {
                                text: modelData.material_count; Layout.preferredWidth: 70; horizontalAlignment: Text.AlignRight
                                color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fs(12)
                            }
                        }

                        MouseArea {
                            id: rowHover
                            anchors.fill: parent
                            hoverEnabled: true
                        }
                    }
                }

                Text {
                    Layout.fillWidth: true
                    text: qsTr("共 %1 条候选 · 共享材料按 ISK/h 贪心序")
                        .arg((typeof ai !== "undefined" && ai) ? ai.startableRows.length : 0)
                    color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fs(11)
                }
            }
        }


        /* 甘特图 + 下方的「时间粒度」缩进条。
         * 甘特图**不再** `anchors.fill` —— 底部留一行给滑块，这就是用户要的
         * 「下面有一个缩进条，用来控制时间的粒度」。 */
        Item {
            anchors.fill: parent
            visible: page.industry ? page.industry.viewMode === "gantt" : false

            FGanttChart {
                id: ganttView
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: parent.top
                anchors.bottom: ganttZoomRow.top
                rows: page.industry ? page.industry.ganttRows : []
                maxHours: page.industry ? page.industry.ganttMaxHours : 48
                axisStartMs: page.industry ? page.industry.ganttAxisStartMs : 0
                // 粒度滑块直接给「每小时多少像素」：拉大看细节（横向滚动），拉小看全局
                pxPerHourBase: ganttZoom.value
            }

            RowLayout {
                id: ganttZoomRow
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                height: Math.round(28 * Theme.fontScale)
                spacing: Theme.spacingSm

                Text {
                    text: qsTr("时间粒度")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: Math.round(11 * Theme.fontScale)
                }

                /* ⚠️ 只认 `onMoved` 语义的滑块：这里读 `value` 做单向绑定
                 * （`pxPerHourBase: ganttZoom.value`），滑块自己不回写 —— 不会形成回环。
                 * 先例与教训见 `FSkillsTab.qml:207-219`。 */
                FSlider {
                    id: ganttZoom
                    Layout.fillWidth: true
                    from: 4
                    to: 60
                    value: 12
                    stepSize: 1
                    snapMode: Slider.SnapAlways
                }

                Text {
                    text: qsTr("每小时 %1 px").arg(Math.round(ganttZoom.value))
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: Math.round(11 * Theme.fontScale)
                }
            }
        }
    }

    // ═══════════════════════════════════════════════════════════
    //  4. 状态栏（甘特图模式下隐藏，与旧行为一致）
    // ═══════════════════════════════════════════════════════════

    Item {
        id: statusBar
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: actionBar.top
        height: visible ? Math.max(32, page.fntBase + 20) : 0
        visible: page.industry ? page.industry.statusVisible : true
        clip: true

        // 左侧：统计文案 + 全部下线
        RowLayout {
            anchors.left: parent.left
            anchors.leftMargin: 10
            anchors.verticalCenter: parent.verticalCenter
            spacing: Theme.spacingMd

            Text {
                text: page.industry ? page.industry.statusText : ""
                color: Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: page.fntBase
                elide: Text.ElideRight
            }

            FButton {
                visible: page.industry ? page.industry.completeAllVisible : false
                text: page.industry ? page.industry.completeAllText : ""
                onClicked: page.industry.completeAll()
            }
        }

        // 右侧：采购汇总 + 保存价格
        RowLayout {
            anchors.right: parent.right
            anchors.rightMargin: 10
            anchors.verticalCenter: parent.verticalCenter
            spacing: Theme.spacingMd

            Text {
                text: page.industry ? page.industry.materialText : ""
                color: Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: page.fntBase
            }

            FButton {
                text: qsTr("保存价格")
                onClicked: page.industry.savePrices()
            }
        }
    }

    // ═══════════════════════════════════════════════════════════
    //  5. 底部功能按钮
    // ═══════════════════════════════════════════════════════════

    RowLayout {
        id: actionBar
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.margins: 6
        visible: page.industry ? page.industry.statusVisible : true
        height: visible ? 40 : 0
        spacing: Theme.spacingMd

        FButton {
            text: qsTr("产线启动小助手")
            onClicked: page.industry.launchWizard()
        }
        FButton {
            text: qsTr("采购小助手")
            onClicked: page.industry.openProcurement()
        }
        FButton {
            text: qsTr("所需蓝图表")
            onClicked: page.industry.openBlueprintList()
        }
        FButton {
            text: qsTr("填料总表")
            onClicked: page.industry.openMaterialsSummary()
        }
        FButton {
            text: qsTr("产出总表")
            onClicked: page.industry.openOutputSummary()
        }
        FButton {
            text: qsTr("人物占用")
            onClicked: page.industry.openCharUsage()
        }
        Item {
            Layout.fillWidth: true
        }
    }

    // ═══════════════════════════════════════════════════════════
    //  蓝图搜索候选
    // ═══════════════════════════════════════════════════════════

    Popup {
        id: suggestionPopup
        objectName: "suggestionPopup"
        /* 位置：以输入框为父项，交给 Qt 的弹出物定位（在 open 时按当时的几何换算）。
         *
         * **不要写成 `x: input.mapToItem(page, 0, 0).x`** —— `mapToItem` 是函数调用，
         * 它内部读的 x/y/width/height **不会被 QML 的绑定依赖追踪记下**，于是这条绑定
         * 只在创建时求值一次。那一刻输入框还没布局完（坐标是 0,0），此后布局再变也不会
         * 重算 —— 表现就是候选框永远贴在页面左上角（用户反馈实测踩过）。
         * 与 `Theme.fs()` 不被追踪是同一类问题。
         *
         * `parent: 输入框` 之后 x/y 是**相对输入框**的偏移，Qt 自己负责换算与跟手；
         * `blueprintInput.height` 是普通属性读取，会被正常追踪。 */
        parent: blueprintInput
        x: 0
        y: blueprintInput.height + 2
        width: Math.max(blueprintInput.width, 300)
        padding: 2
        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

        Connections {
            target: page.industry
            function onSuggestionsChanged() {
                if (page.industry && page.industry.suggestions.length > 0)
                    suggestionPopup.open()
                else
                    suggestionPopup.close()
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
            implicitHeight: Math.min(280, contentHeight)
            model: page.industry ? page.industry.suggestions : []
            ScrollIndicator.vertical: ScrollIndicator {}

            delegate: ItemDelegate {
                id: suggestionItem

                required property int index
                required property var modelData

                width: ListView.view ? ListView.view.width : 0
                implicitHeight: 30
                leftPadding: Theme.spacingSm
                rightPadding: Theme.spacingSm

                contentItem: Text {
                    text: suggestionItem.modelData
                    elide: Text.ElideRight
                    verticalAlignment: Text.AlignVCenter
                    color: Theme.textPrimary
                    font.family: Theme.fontFamily
                    font.pixelSize: page.fntBase
                }

                background: Rectangle {
                    radius: Theme.radiusSmall
                    color: suggestionItem.hovered ? Theme.bgHover : "transparent"
                }

                onClicked: page.acceptSuggestion(suggestionItem.modelData)
            }
        }
    }

    // ═══════════════════════════════════════════════════════════
    //  逻辑
    // ═══════════════════════════════════════════════════════════

    function submitBlueprint(): void {
        var text = blueprintInput.text.trim()
        if (!text || !page.industry)
            return
        blueprintInput.text = ""
        page.industry.addPlan(text)
    }

    function acceptSuggestion(text: string): void {
        // "中文名 (EnglishName)" → 取中文名；仅有英文名则直接取
        var name = text
        if (name.indexOf(" (") >= 0)
            name = name.split(" (")[0]
        else if (name.indexOf("（") >= 0)
            name = name.split("（")[0]
        name = name.trim()
        page.industry.clearSuggestions()
        if (name) {
            blueprintInput.text = ""
            page.industry.addPlan(name)
        }
    }

    function syncPriceSettings(): void {
        if (!page.industry)
            return
        var s = page.industry.priceSettings
        matRow.applySettings(s.mat_hub || "", s.mat_price_type || "sell", s.mat_mult || 1.0)
        prodRow.applySettings(s.prod_hub || "", s.prod_price_type || "sell", s.prod_mult || 1.0)
    }

    Component.onCompleted: syncPriceSettings()

    Connections {
        target: page.industry
        function onPriceSettingsChanged() {
            page.syncPriceSettings()
        }
        function onFilterChanged() {
            if (filterCombo.currentIndex !== page.industry.filterIndex)
                filterCombo.currentIndex = page.industry.filterIndex
        }
        function onCategoryChanged() {
            if (categoryCombo.currentIndex !== page.industry.categoryIndex)
                categoryCombo.currentIndex = page.industry.categoryIndex
        }
    }
}
