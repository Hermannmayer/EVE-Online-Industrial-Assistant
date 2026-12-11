import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../components"

/* 关注 Tab 的**右详情面板**（关注页 = 左窄列表 + 本面板，见 `WatchlistPage.qml`）。

   数据全部来自 `ui_qml/bridge/watchlist_bridge.py`（本组件只画，不取数、不写库）：

     ① 价格对比表：`watch.detail.rows`（当前 / 加入时 / 30 / 90 / 180 天前 +
        涨跌绝对值 + 涨跌%，每行带口径标签）
     ② 主物品折线：`watch.priceSeries`（成交均价）+ `watch.volumeSeries`（成交量）
     ③ 勾选「显示制造材料」→ `watch.materialRows` / `watch.materialSeries`（BOM 2 级展开，
        子项**基期=100** 归一化叠加由 `FLineChart` 的 `normalize: true` 完成）

   **时间粒度**：三张图各一排分段按钮（`RangeBar`，`watch.rangeLabels`），但它们共用桥上
   **同一份状态**（`watch.rangeIndex` / `watch.setRangeIndex`）—— 切粒度只切已装配好的点，
   不重读库。图上口径写在 `baseNote`（绝对值图）与 `materialBaseNote`（归一化图）里。

   **缺数据一律显示 `—`**（桥给的就是 `—`，本组件不做 0 兜底）。

   三条有意为之的选择，写在这里免得后人「优化」回去：

   - **成交量另开一个面板**，不叠在价格图上：`FLineChart` 只有一根 y 轴（`normalize` 又是
     全图开关），价格（个位数 ~ 上亿）与成交量（可到上千万）差 5~6 个数量级，叠在一起
     必然有一条被压成直线。
   - 内容用 `Flickable + Column`，**不用 `ScrollView`**：ScrollView 会把子项宽度与内容的
     implicitWidth 绑成环（见 `TradeCartWindow.qml` 的同款说明），整块内容会塌成隐式宽度。
   - **三张图各套一层 `FChartStage`，放大走面板内覆盖层**：用户口径「那些折线图太窄了」，
     高度写死多少都只是把问题推给下一个屏幕，所以三张图都能自己拖。放大不新开窗口 ——
     详情面板本身就是一块矩形，覆盖层 `anchors.fill` 它即可，`expandedChart` 记
     「放大的是哪张」，三张图共用一块覆盖层（各写一份就是三份会漂移的几何）。
*/

Item {
    id: pane

    //: 关注桥（由页面以属性传入；**不要**与 context property 同名，同名会遮蔽它）
    property var watch: null

    readonly property int fntBase: Math.round(12 * Theme.fontScale)
    readonly property int fntSmall: Math.round(11 * Theme.fontScale)
    readonly property int fntTitle: Math.round(14 * Theme.fontScale)
    readonly property int rowH: Math.max(24, Math.round(12 * Theme.fontScale) + 12)
    readonly property int headerH: Math.max(24, fntSmall + 14)
    readonly property int pad: Theme.spacingSm

    /* ── 三张折线图的高度（只在页面内存里，不落设置）────────────────
       用户口径「那些折线图太窄了」：原来是写死的 170 / 130 / 200，宽度撑满详情面板后
       宽高比到了 3~4:1，就是一条横带。默认值多给一截，并且让用户自己拖 —— 屏幕尺寸与
       全局字号因人而异，替所有人挑一个「够高」的值只是把问题推给下一个人。
       ⚠️ 默认值必须**高于** `chartMinHeight`：低于下限时第一下拖动会先跳一下才跟手。 */
    property int priceChartHeight: Math.round(260 * Theme.fontScale)
    property int volumeChartHeight: Math.round(190 * Theme.fontScale)
    property int materialChartHeight: Math.round(260 * Theme.fontScale)
    //: 拖高下限：再矮时 `FLineChart` 的固定开销（轴标签 22 + 图例两行约 38）会把绘图区挤没
    readonly property int chartMinHeight: Math.round(160 * Theme.fontScale)
    //: 拖高上限：拖过一屏只是把下面的对比表推出几屏，收益递减（长图靠滚动看，不靠无限拖）
    readonly property int chartMaxHeight: Math.round(720 * Theme.fontScale)

    //: 当前放大的图（"" = 没放大）：三张图共用一块覆盖层，靠它区分放大的是哪张
    property string expandedChart: ""

    readonly property var detail: pane.watch ? pane.watch.detail : null
    readonly property bool hasDetail: !!(pane.detail && pane.detail.valid)
    readonly property var detailRows: (pane.detail && pane.detail.rows) ? pane.detail.rows : []
    readonly property var priceSeries: pane.watch ? pane.watch.priceSeries : []
    readonly property var volumeSeries: pane.watch ? pane.watch.volumeSeries : []
    readonly property var chartLabels: pane.watch ? pane.watch.chartLabels : []
    readonly property bool showMaterials: pane.watch ? pane.watch.showMaterials : false
    readonly property var materialRows: pane.watch ? pane.watch.materialRows : []
    readonly property var materialSeries: pane.watch ? pane.watch.materialSeries : []
    readonly property string materialHint: pane.watch ? pane.watch.materialHint : ""

    /* 选中物品的 type_id —— 用它判断「换物品了」再回填备注框。
       不让备注框直接绑 `detail.note`：那样每 60 秒轮询都会把正在输入的内容冲掉。 */
    readonly property int selectedTypeId: (pane.detail && pane.detail.valid) ? pane.detail.typeId : 0

    onSelectedTypeIdChanged: noteField.text = (pane.detail && pane.detail.note) ? pane.detail.note : ""

    //: 对比表 5 列的宽度权重 —— 表头与数据行共用这一份，改一处即可
    readonly property var cmpWeights: [0.24, 0.16, 0.20, 0.20, 0.20]
    //: 材料表 6 列（名称 / 层级 / 数量 / 挂单价 / 30 天前 / 涨跌%）
    readonly property var matWeights: [0.30, 0.08, 0.16, 0.16, 0.15, 0.15]

    function cmpWidth(i) {
        return Math.round(cmpTable.width * pane.cmpWeights[i])
    }

    function matWidth(i) {
        return Math.round(matTable.width * pane.matWeights[i])
    }

    /*: 涨跌染色：正 = 涨（绿）、负 = 跌（红）、算不出（null/undefined/0）= 次要色。
       注意对比表的涨跌是**相对当前**：负值意味着那一档比现在贵（当时更高）。 */
    function deltaColor(value) {
        if (value === null || value === undefined || value === 0)
            return Theme.textSecondary
        return value > 0 ? Theme.accentGreen : Theme.accentRed
    }

    /* 放大覆盖层用：`expandedChart` 决定它画哪一份 series。三条分支都收在这里，
       覆盖层里就不会出现第二套「放大的是哪张」的判断（两处判断迟早会漂成两套）。 */
    function chartLabel(key) {
        switch (key) {
        case "price":
            return qsTr("成交均价")
        case "volume":
            return qsTr("成交量")
        case "material":
            return qsTr("制造材料走势")
        }
        return ""
    }

    function expandedTitle() {
        const label = pane.chartLabel(pane.expandedChart)
        const name = (pane.detail && pane.detail.valid) ? pane.detail.name : ""
        // 覆盖层盖住了面板头（物品名）—— 标题里带上名字，否则放大后不知道在看谁
        return name ? qsTr("%1 · %2").arg(name).arg(label) : label
    }

    function expandedSeries() {
        switch (pane.expandedChart) {
        case "price":
            return pane.priceSeries
        case "volume":
            return pane.volumeSeries
        case "material":
            return pane.materialSeries
        }
        return []
    }

    function expandedNormalize() {
        return pane.expandedChart === "material"
    }

    function expandedBaseNote() {
        if (!pane.watch)
            return ""
        return pane.expandedChart === "material" ? pane.watch.materialBaseNote : pane.watch.baseNote
    }

    function expandedEmptyText() {
        return pane.expandedChart === "material"
                ? qsTr("本地没有材料挂单快照（先「更新价格」）")
                : qsTr("本地没有成交历史（先「更新价格」）")
    }

    //: 右详情里的阈值按钮 → 由页面弹弹层（弹层目标行 = 当前选中行）
    signal thresholdRequested(string kind)

    /* 折线图的**时间粒度**分段按钮（近 7/30/90/180 天）—— 主物品价格图、成交量图、材料
       叠加图各一排，但共用桥上同一份状态（`watch.rangeIndex`）：点任意一排，三张图一起切。
       样式照 `MarketPulsePane.qml` 的 `rangeBar`（选中填主色 + 文字反白，其余描边透明底）。
       ⚠️ `Layout.*` 只在这个 `RowLayout` **内部**生效；实例塞进 `FChartStage` 的普通
       `Item` 之后没有布局系统，宽度要用 anchors 给（原来是 `width: parent.width`）。 */
    component RangeBar: RowLayout {
        id: rangeBar

        height: Math.round(24 * Theme.fontScale)
        spacing: 2

        Repeater {
            model: pane.watch ? pane.watch.rangeLabels : []

            Rectangle {
                required property var modelData
                required property int index

                readonly property bool active: !!pane.watch && pane.watch.rangeIndex === index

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
                    font.pixelSize: pane.fntSmall
                }

                MouseArea {
                    id: rangeMouse
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: if (pane.watch)
                        pane.watch.setRangeIndex(index)
                }
            }
        }

        Item {
            Layout.fillWidth: true
        }
    }

    // ── 两个小单元格（表头 / 数据），只在本文件内用 ────────────────

    component HeadCell: Item {
        id: hcell
        property string text: ""
        property bool alignRight: false

        implicitHeight: pane.headerH

        Rectangle {
            anchors.fill: parent
            color: Theme.bgSurface
        }
        Rectangle {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            height: 1
            color: Theme.border
        }
        Text {
            anchors.fill: parent
            anchors.leftMargin: 6
            anchors.rightMargin: 6
            verticalAlignment: Text.AlignVCenter
            horizontalAlignment: hcell.alignRight ? Text.AlignRight : Text.AlignLeft
            text: hcell.text
            color: Theme.textSecondary
            font.family: Theme.fontFamily
            font.pixelSize: pane.fntSmall
            elide: Text.ElideRight
        }
    }

    component DataCell: Item {
        id: dcell
        property string text: ""
        property bool alignRight: false
        property color fg: Theme.textPrimary
        property color cellBg: "transparent"
        //: 层级缩进（材料表用）
        property int indent: 0

        implicitHeight: pane.rowH

        Rectangle {
            anchors.fill: parent
            color: dcell.cellBg
        }
        Text {
            anchors.fill: parent
            anchors.leftMargin: 6 + dcell.indent
            anchors.rightMargin: 6
            verticalAlignment: Text.AlignVCenter
            horizontalAlignment: dcell.alignRight ? Text.AlignRight : Text.AlignLeft
            text: dcell.text
            color: dcell.fg
            font.family: dcell.alignRight ? "Consolas" : Theme.fontFamily
            font.pixelSize: pane.fntBase
            elide: Text.ElideRight
        }
    }

    Flickable {
        id: flick
        anchors.fill: parent
        clip: true
        contentHeight: pane.hasDetail ? bodyCol.height : emptyText.height
        ScrollBar.vertical: ScrollBar {
            policy: ScrollBar.AsNeeded
        }

        // ── 空态：没选中任何关注 ────────────────────────────────
        Text {
            id: emptyText
            width: flick.width
            height: Math.round(90 * Theme.fontScale)
            visible: !pane.hasDetail
            text: qsTr("在左侧选择一项关注，这里显示它的价格对比、走势与制造材料")
            color: Theme.textSecondary
            font.family: Theme.fontFamily
            font.pixelSize: pane.fntBase
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            wrapMode: Text.WordWrap
        }

        Column {
            id: bodyCol
            width: flick.width
            visible: pane.hasDetail
            spacing: Theme.spacingMd

            // ═══════════════════════════════════════════════════
            //  0. 头部：名称 + 备注 + 阈值入口
            // ═══════════════════════════════════════════════════

            Column {
                width: parent.width
                spacing: Theme.spacingXs

                Row {
                    spacing: pane.pad

                    Text {
                        text: pane.hasDetail ? pane.detail.name : ""
                        color: Theme.textPrimary
                        font.family: Theme.fontFamily
                        font.pixelSize: pane.fntTitle
                        font.bold: true
                    }
                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        text: pane.hasDetail ? ("Type " + pane.detail.typeId) : ""
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: pane.fntSmall
                    }
                }

                Row {
                    spacing: pane.pad

                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        text: qsTr("备注")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: pane.fntSmall
                    }
                    FTextField {
                        id: noteField
                        width: 200
                        placeholderText: qsTr("可选（回车/失焦提交）")
                        Component.onCompleted: noteField.text = (pane.detail && pane.detail.note) ? pane.detail.note : ""
                        onEditingFinished: if (pane.watch)
                            pane.watch.setRowNote(noteField.text)
                    }
                    FButton {
                        text: qsTr("设置买价阈值")
                        onClicked: pane.thresholdRequested("buy")
                    }
                    FButton {
                        text: qsTr("设置卖价阈值")
                        onClicked: pane.thresholdRequested("sell")
                    }
                }
            }

            // ═══════════════════════════════════════════════════
            //  1. 价格对比表：当前 / 加入时 / 30 / 90 / 180 天前
            // ═══════════════════════════════════════════════════

            Column {
                width: parent.width
                spacing: Theme.spacingXs

                Text {
                    text: qsTr("价格对比")
                    color: Theme.textPrimary
                    font.family: Theme.fontFamily
                    font.pixelSize: pane.fntBase
                    font.bold: true
                }

                Column {
                    id: cmpTable
                    width: parent.width
                    spacing: 0

                    Row {
                        HeadCell {
                            width: pane.cmpWidth(0)
                            text: qsTr("档位")
                        }
                        HeadCell {
                            width: pane.cmpWidth(1)
                            text: qsTr("口径")
                        }
                        HeadCell {
                            width: pane.cmpWidth(2)
                            text: qsTr("价格")
                            alignRight: true
                        }
                        HeadCell {
                            width: pane.cmpWidth(3)
                            text: qsTr("涨跌")
                            alignRight: true
                        }
                        HeadCell {
                            width: pane.cmpWidth(4)
                            text: qsTr("涨跌%")
                            alignRight: true
                        }
                    }

                    Repeater {
                        model: pane.detailRows

                        delegate: Row {
                            required property var modelData
                            required property int index

                            DataCell {
                                width: pane.cmpWidth(0)
                                text: String(modelData.label)
                                cellBg: index % 2 ? Theme.bgDark : Theme.bgSurface
                            }
                            DataCell {
                                width: pane.cmpWidth(1)
                                text: String(modelData.caliber)
                                fg: Theme.textSecondary
                                cellBg: index % 2 ? Theme.bgDark : Theme.bgSurface
                            }
                            DataCell {
                                width: pane.cmpWidth(2)
                                text: String(modelData.text)
                                alignRight: true
                                cellBg: index % 2 ? Theme.bgDark : Theme.bgSurface
                            }
                            DataCell {
                                width: pane.cmpWidth(3)
                                text: String(modelData.deltaText)
                                alignRight: true
                                fg: pane.deltaColor(modelData.delta)
                                cellBg: index % 2 ? Theme.bgDark : Theme.bgSurface
                            }
                            DataCell {
                                width: pane.cmpWidth(4)
                                text: String(modelData.pctText)
                                alignRight: true
                                fg: pane.deltaColor(modelData.delta)
                                cellBg: index % 2 ? Theme.bgDark : Theme.bgSurface
                            }
                        }
                    }
                }

                Text {
                    width: parent.width
                    text: pane.hasDetail ? pane.detail.hint : ""
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: pane.fntSmall
                    wrapMode: Text.WordWrap
                }
            }

            // ═══════════════════════════════════════════════════
            //  2. 主物品折线：成交均价 + 成交量（**两个面板**，理由见文件头）
            // ═══════════════════════════════════════════════════

            /* 每张图各套一层 `FChartStage`（标题行含「放大」+ 底部 8px 拖高条）。
               高度真源是舞台自己的 `stageHeight`：拖动时组件逐帧写它，页面属性只在
               初始值（`Component.onCompleted`）与松手（`onHeightEdited`）两处进出。
               反过来把 `stageHeight` 绑到页面属性，第一次拖动就会把那条绑定打断，之后
               页面再改高度就传不进去（`FChartStage` 文件头记过这个坑）。
               ⚠️ 子项塞在舞台的普通 `Item` 里，`Layout.*` 会被静默忽略，必须用 anchors
               定位（与 `MarketPulsePane` 主图同款）。 */
            FChartStage {
                id: priceStage

                objectName: "priceChartStage"
                width: parent.width
                height: priceStage.stageHeight
                minHeight: pane.chartMinHeight
                maxHeight: pane.chartMaxHeight
                title: pane.chartLabel("price")
                Component.onCompleted: priceStage.stageHeight = pane.priceChartHeight
                onHeightEdited: (height) => pane.priceChartHeight = height
                onExpandRequested: pane.expandedChart = "price"

                /* 时间粒度照旧在图的上面：标题被舞台拿走了，这排按钮就跟着图一起进来
                   （`RowLayout` 在普通 `Item` 里不会自己铺开，宽度要锚点给）。 */
                RangeBar {
                    id: priceRange

                    objectName: "priceRangeBar"
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                }

                FLineChart {
                    objectName: "priceChart"
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: priceRange.bottom
                    anchors.topMargin: Math.round(4 * Theme.fontScale)
                    anchors.bottom: parent.bottom
                    series: pane.priceSeries
                    xLabels: pane.chartLabels
                    // 这两条线是绝对值（没开 normalize）→ 图上如实写口径 + 当前粒度
                    baseNote: pane.watch ? pane.watch.baseNote : ""
                    emptyText: qsTr("本地没有成交历史（先「更新价格」）")
                }
            }

            FChartStage {
                id: volumeStage

                objectName: "volumeChartStage"
                width: parent.width
                height: volumeStage.stageHeight
                minHeight: pane.chartMinHeight
                maxHeight: pane.chartMaxHeight
                title: pane.chartLabel("volume")
                Component.onCompleted: volumeStage.stageHeight = pane.volumeChartHeight
                onHeightEdited: (height) => pane.volumeChartHeight = height
                onExpandRequested: pane.expandedChart = "volume"

                RangeBar {
                    id: volumeRange

                    objectName: "volumeRangeBar"
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                }

                FLineChart {
                    objectName: "volumeChart"
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: volumeRange.bottom
                    anchors.topMargin: Math.round(4 * Theme.fontScale)
                    anchors.bottom: parent.bottom
                    series: pane.volumeSeries
                    xLabels: pane.chartLabels
                    baseNote: pane.watch ? pane.watch.baseNote : ""
                    emptyText: qsTr("本地没有成交历史（先「更新价格」）")
                }
            }

            // ═══════════════════════════════════════════════════
            //  3. 制造材料：BOM 逐级展开 + 基期=100 归一化叠加
            // ═══════════════════════════════════════════════════

            FCheckBox {
                id: materialBox
                text: qsTr("显示制造材料")
                checked: pane.showMaterials
                onClicked: if (pane.watch)
                    pane.watch.setShowMaterials(checked)
            }

            Text {
                width: parent.width
                visible: pane.showMaterials
                text: pane.materialHint
                color: Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: pane.fntSmall
                wrapMode: Text.WordWrap
            }

            /* 材料图同样走舞台：只有两张能放大/拖高时，第三张的行为就成了例外，
               用户点它上面那块空白会以为坏了。整块（含那排粒度按钮）由 `showMaterials` 控制。
               子项折线：`normalize: true` → 每条线按**自己的首点**归一到 100（见 FLineChart.valuesOf），
               绝对值在下面的材料表里。 */
            FChartStage {
                id: materialStage

                objectName: "materialChartStage"
                width: parent.width
                height: materialStage.stageHeight
                visible: pane.showMaterials
                minHeight: pane.chartMinHeight
                maxHeight: pane.chartMaxHeight
                title: pane.chartLabel("material")
                Component.onCompleted: materialStage.stageHeight = pane.materialChartHeight
                onHeightEdited: (height) => pane.materialChartHeight = height
                onExpandRequested: pane.expandedChart = "material"

                /* 可见性由整个舞台管（`visible: pane.showMaterials`）：同一个状态只在
                   一处判断 —— 两处各写一遍，改一处就会剩半块什么都没有的舞台。 */
                RangeBar {
                    id: materialRange

                    objectName: "materialRangeBar"
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                }

                FLineChart {
                    objectName: "materialChart"
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: materialRange.bottom
                    anchors.topMargin: Math.round(4 * Theme.fontScale)
                    anchors.bottom: parent.bottom
                    normalize: true
                    series: pane.materialSeries
                    // 归一化的基期是「每条线自己的首个显示点」，不是「加入时」价 —— 别写错
                    baseNote: pane.watch ? pane.watch.materialBaseNote : ""
                    emptyText: qsTr("本地没有材料挂单快照（先「更新价格」）")
                }
            }

            Column {
                id: matTable
                width: parent.width
                visible: pane.showMaterials && pane.materialRows.length > 0
                spacing: 0

                Row {
                    HeadCell {
                        width: pane.matWidth(0)
                        text: qsTr("材料")
                    }
                    HeadCell {
                        width: pane.matWidth(1)
                        text: qsTr("层级")
                        alignRight: true
                    }
                    HeadCell {
                        width: pane.matWidth(2)
                        text: qsTr("数量")
                        alignRight: true
                    }
                    HeadCell {
                        width: pane.matWidth(3)
                        text: qsTr("挂单价")
                        alignRight: true
                    }
                    HeadCell {
                        width: pane.matWidth(4)
                        text: qsTr("30 天前")
                        alignRight: true
                    }
                    HeadCell {
                        width: pane.matWidth(5)
                        text: qsTr("涨跌%")
                        alignRight: true
                    }
                }

                Repeater {
                    model: pane.materialRows

                    delegate: Row {
                        required property var modelData
                        required property int index

                        DataCell {
                            width: pane.matWidth(0)
                            text: String(modelData.name)
                            indent: Number(modelData.indent) || 0
                            cellBg: index % 2 ? Theme.bgDark : Theme.bgSurface
                        }
                        DataCell {
                            width: pane.matWidth(1)
                            text: String(modelData.level)
                            alignRight: true
                            fg: Theme.textSecondary
                            cellBg: index % 2 ? Theme.bgDark : Theme.bgSurface
                        }
                        DataCell {
                            width: pane.matWidth(2)
                            text: String(modelData.qtyText)
                            alignRight: true
                            cellBg: index % 2 ? Theme.bgDark : Theme.bgSurface
                        }
                        DataCell {
                            width: pane.matWidth(3)
                            text: String(modelData.priceText)
                            alignRight: true
                            cellBg: index % 2 ? Theme.bgDark : Theme.bgSurface
                        }
                        DataCell {
                            width: pane.matWidth(4)
                            text: String(modelData.agoText)
                            alignRight: true
                            cellBg: index % 2 ? Theme.bgDark : Theme.bgSurface
                        }
                        DataCell {
                            width: pane.matWidth(5)
                            text: String(modelData.pctText)
                            alignRight: true
                            fg: pane.deltaColor(modelData.pct)
                            cellBg: index % 2 ? Theme.bgDark : Theme.bgSurface
                        }
                    }
                }
            }

            Item {
                width: parent.width
                height: pane.pad
            }
        }
    }

    /* ── 放大视图：三张图共用一块覆盖层 ──────────────────────────
       `FChartStage` 的「放大」不发独立窗口：详情面板本身就是一块矩形，覆盖层
       `anchors.fill` 它即可（`MarketPulsePane` 的物品走势放大用的是同一做法 ——
       不引入第二套窗口生命周期）。`expandedChart` 记「放大的是哪张」，所以三张图
       只多这一块覆盖层和一张 FLineChart；每张图各写一份就是三份会漂移的几何。 */
    Rectangle {
        id: chartOverlay

        objectName: "watchChartOverlay"
        anchors.fill: parent
        z: 50
        visible: pane.expandedChart !== ""
        // 与面板（bgSurface）不同的另一层色，一眼能看出「现在不是普通面板」
        color: Theme.bgDark

        /* 吞掉点击：覆盖层只是画在上面，不铺这层时它下面的 Flickable 仍会跟着滚。 */
        MouseArea {
            anchors.fill: parent
        }

        RowLayout {
            id: overlayHeader

            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.leftMargin: pane.pad
            anchors.rightMargin: pane.pad
            anchors.topMargin: pane.pad
            spacing: pane.pad

            Text {
                objectName: "watchChartOverlayTitle"
                Layout.fillWidth: true
                text: pane.expandedTitle()
                color: Theme.textBright
                font.family: Theme.fontFamily
                font.pixelSize: pane.fntTitle
                font.bold: true
                elide: Text.ElideRight
            }

            FButton {
                objectName: "watchChartOverlayBack"
                text: qsTr("返回")
                onClicked: pane.expandedChart = ""
            }
        }

        /* 大图与面板里那张**同一份 series** —— 覆盖层不另取数，桥也不用知道有放大这件事。 */
        FLineChart {
            objectName: "watchChartOverlayChart"
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: overlayHeader.bottom
            anchors.bottom: parent.bottom
            anchors.leftMargin: pane.pad
            anchors.rightMargin: pane.pad
            anchors.topMargin: pane.pad
            anchors.bottomMargin: pane.pad
            series: pane.expandedSeries()
            xLabels: pane.chartLabels
            normalize: pane.expandedNormalize()
            baseNote: pane.expandedBaseNote()
            emptyText: pane.expandedEmptyText()
        }
    }

    /* Esc 退出放大。`Keys.onEscapePressed` 要焦点才收得到（覆盖层里没有输入控件，
       拿不到焦点），所以用 `Shortcut`（WindowShortcut，不管焦点在哪）；
       `enabled` 只在放大时打开，否则会把别处的 Esc 吃掉。
       ⚠️ 用字面量 "Escape"，不用 `StandardKey.Cancel`：后者是多绑定标准键，`sequence:`
       只绑其中一条，Qt 每次加载会刷一行告警（见 `ProcurementWindow.qml` 同款说明）。 */
    Shortcut {
        sequence: "Escape"
        enabled: pane.visible && pane.expandedChart !== ""
        onActivated: pane.expandedChart = ""
    }
}
