import QtQuick

/* 图表舞台 —— 大盘主图与物品走势共用的「大图」容器：标题 + 内容 + 底部拖高条 + 放大/还原。

 * 为什么要单独抽：`FPanel` 只负责「标题 + 一块内容」，高度由调用方写死；而大盘主图与
 * 物品走势都要求「图要够大、用户能自己拖高度、能一键放大」。拖拽逻辑若在两张页面上各写
 * 一份，就是两份会漂移的几何与两套边界值（与 `FLineChart` 抽出来的理由相同：骨架第二次
 * 出现就该收敛）。本组件只管舞台，**不碰图表** —— 图表由调用方塞进 `contentData`。

 * 用法（**高度真源是 `stageHeight`**；`Layout.preferredHeight` 必须绑它，拖拽才逐帧跟手）：
 *
 *     FChartStage {
 *         id: stage
 *         Layout.fillWidth: true
 *         Layout.preferredHeight: stage.stageHeight
 *         // 初始值 / 放大 / 还原都**命令式**写 stageHeight；不要写 `stageHeight: 某个页面属性`
 *         // —— 拖动时组件内部会赋值 stageHeight，那条外部绑定会被打断，之后页面再改高度就不同步。
 *         Component.onCompleted: stage.stageHeight = prefs.mainChartHeight
 *         onHeightEdited: (h) => prefs.mainChartHeight = h
 *         onExpandRequested: stage.stageHeight = Math.round(viewportHeight * 0.92)
 *         onCollapseRequested: stage.stageHeight = prefs.mainChartHeight
 *
 *         FLineChart { anchors.fill: parent; series: … }
 *     }

 * ⚠️ 拖拽条必须 `preventStealing: true`：本组件会被放进整页的 `Flickable`（内容区是一条
 * 纵向滚动），不写这一句时按下后稍微一动，Flickable 就把鼠标从拖拽条手里抢走 ——
 * 表现是「拖一下变成页面在滚，高度纹丝不动」。

 * ⚠️ 内部**不用** `Layout.*`：标题行/内容/拖拽条是锚点定位的，换成 `ColumnLayout` 后
 * 内容区的 `anchors.fill` 会被布局系统静默忽略（`FPanel` 头部记过同一个坑：整块图表
 * 塌成一条 20px 的线）。

 * ⚠️ 字号/间距一律乘 `Theme.fontScale`，**不要用 `Theme.fs()`**：它是 Slot，QML 的绑定
 * 不追踪 Slot 内部读到的属性，改全局字号后不会重算（见 `theme_bridge.fontScale` 注释）。
 */
Item {
    id: root

    //: 标题；空字符串时整个标题行高为 0（内容直接顶上）
    property string title: ""
    //: 标题右侧的补充说明（例如「基期 2026-03-04 = 100」）；空则不画
    property string note: ""
    /* 当前高度。**外部**用 `Layout.preferredHeight: stage.stageHeight` 绑定；组件自己不写
       `height` —— 写了会和布局系统抢几何（Layout 会按 preferredHeight 覆盖 item 的 height，
       组件再写回去就是两边互相打断）。拖拽与放大都只改这一个属性。 */
    property int stageHeight: 360
    property int minHeight: 240
    property int maxHeight: 100000
    //: 是否显示底部拖拽条（不允许改高度时置 false：拖拽条让位，内容一直铺到底边）
    property bool resizable: true
    //: 放大态：标题栏按钮显示「还原」，点击改发 `collapseRequested`
    property bool expanded: false

    default property alias contentData: contentHost.data

    /* 拖动结束（松手）才发一次，参数是最终高度：拖动过程中每帧发会让调用方每帧写一次
       偏好设置（磁盘抖动）。放大/还原是**请求**而非组件自己翻转的开关 —— 页面要同时改
       布局与外层状态，组件擅自改 `expanded` 会和页面各说各话。 */
    signal heightEdited(int height)
    signal expandRequested()
    signal collapseRequested()

    // ── 度量（颜色/字号只从 Theme 取）────────────────────────
    readonly property int fntBase: Math.round(12 * Theme.fontScale)
    /* 标题行高照 `FPanel`（13*fontScale+4）；标题为空时给 0 —— 不是「藏起文字但留白」，
       留白会在只有一个内容的舞台上凭空多出一条空带。 */
    readonly property int headerH: root.title !== "" ? Math.round(13 * Theme.fontScale) + 4 : 0
    /* 拖拽条 8px：更矮不好点，更高会吃掉图表高度；乘 fontScale 是因为大字号（150%）下
       8px 在高 DPI 上几乎点不中。 */
    readonly property int dragH: Math.round(8 * Theme.fontScale)
    readonly property int pad: Theme.spacingSm
    readonly property int gap: Theme.spacingXs

    implicitWidth: 320
    // 不在 Layout 里时（直接塞进普通 Item）高度也得跟着 stageHeight 走
    implicitHeight: root.stageHeight

    // ── 背景（照 FPanel：表面色 + 1px 描边 + 圆角）──────────
    Rectangle {
        id: bg
        anchors.fill: parent
        radius: Theme.radius
        color: Theme.bgSurface
        border.width: 1
        border.color: Theme.border
    }

    // ── 标题行：标题 … 补充说明，最右「放大/还原」──────────────
    Item {
        id: headerRow
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.leftMargin: root.pad
        anchors.rightMargin: root.pad
        height: root.headerH
        // 高度为 0 时子项仍会画到行外，必须整行一起隐藏（title 为空 = 这一行不成立）
        visible: root.title !== ""

        Text {
            id: titleText
            anchors.left: parent.left
            anchors.right: noteText.left
            // note 不画时不留缝，否则标题与按钮之间凭空多出一段空白
            anchors.rightMargin: noteText.visible ? root.gap : 0
            anchors.verticalCenter: parent.verticalCenter
            text: root.title
            color: Theme.textSecondary
            font.family: Theme.fontFamily
            font.pixelSize: root.fntBase
            elide: Text.ElideRight
        }

        /* note 与标题抢宽度：不设上限时一句长补充说明会把标题挤成「…」，而标题才是这一块
           的主语。上限取标题行的 45%，超出部分交给省略号。 */
        Text {
            id: noteText
            anchors.right: expandButton.left
            anchors.rightMargin: root.gap
            anchors.verticalCenter: parent.verticalCenter
            width: visible ? Math.min(implicitWidth, headerRow.width * 0.45) : 0
            visible: root.note !== ""
            text: root.note
            horizontalAlignment: Text.AlignRight
            color: Theme.textSecondary
            font.family: Theme.fontFamily
            font.pixelSize: root.fntBase
            elide: Text.ElideRight
        }

        Rectangle {
            id: expandButton
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            width: Math.ceil(expandLabel.implicitWidth) + 2 * Math.round(6 * Theme.fontScale)
            height: Math.min(headerRow.height, Math.max(16, Math.round(18 * Theme.fontScale)))
            radius: Theme.radiusSmall
            // 常驻底色块会让标题行看起来像挤了两个按钮，只在悬停时给
            color: expandArea.containsMouse ? Theme.bgHover : "transparent"

            Text {
                id: expandLabel
                anchors.centerIn: parent
                text: root.expanded ? qsTr("还原") : qsTr("放大")
                color: Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: root.fntBase
            }

            /* 用 `anchors.fill` 是安全的：这里在 Rectangle 里，**不在** Row/Flow 位置器中
               （位置器里锚点会被静默忽略，按钮会塌成 0 尺寸，只剩一块看不见的空白）。 */
            MouseArea {
                id: expandArea
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: root.expanded ? root.collapseRequested() : root.expandRequested()
            }
        }
    }

    // ── 内容区：标题行以下、拖拽条以上，锚点撑满 ──────────────
    Item {
        id: contentHost
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: headerRow.bottom
        anchors.bottom: dragBar.top
        /* 不给边距：图表自带内边距（`FLineChart` 的 padL/padT/padB），这里再加一圈等于
           把可画区域白吃掉两遍；标题行已经用 pad 内缩，视觉上仍对得齐。 */
    }

    // ── 底部拖高条 ────────────────────────────────────────
    Item {
        id: dragBar
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: root.resizable ? root.dragH : 0
        visible: root.resizable

        /* 细线只在悬停/拖动时出现：8px 高的透明条平时完全看不出存在（用户不知道能拖），
           但常驻一条线又会在上下两张图叠放时变成「多出来的分隔线」。 */
        Rectangle {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            height: 1
            color: Theme.border
            visible: dragArea.containsMouse || dragArea.pressed
        }

        MouseArea {
            id: dragArea
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.SizeVerCursor
            // 只认左键：右键/中键不该改布局高度
            acceptedButtons: Qt.LeftButton
            /* 本组件在整页 Flickable 里：没有这句，Flickable 会在第一次移动时抢走手势，
               拖拽条变成「根本拖不动」（见文件头）。 */
            preventStealing: true

            //: 按下那一刻的舞台高度，与按下点的**场景**纵坐标
            property int baseHeight: 0
            property real pressSceneY: 0

            onPressed: (mouse) => {
                dragArea.baseHeight = root.stageHeight
                /* 记**场景**坐标而不是 `mouse.y`：拖拽条锚在底边，高度一变它就跟着走，
                   于是 `mouse.y` 每帧都被自己的位移抵消掉 —— 用局部坐标按
                   `baseH + (mouse.y - pressY)` 算会出现自反馈：实测 6 步拖 +60，
                   高度只长 +30（本组件验收时与场景坐标版本逐项对比过）。
                   场景坐标不随本项移动，位移才是真位移。 */
                dragArea.pressSceneY = dragArea.mapToItem(null, mouse.x, mouse.y).y
            }
            onPositionChanged: (mouse) => {
                if (!pressed)
                    return
                const sceneY = dragArea.mapToItem(null, mouse.x, mouse.y).y
                // 夹在 [minHeight, maxHeight]：拖过头既不能把图压没，也不能把页面撑到没边
                root.stageHeight = Math.max(root.minHeight,
                                            Math.min(root.maxHeight,
                                                     dragArea.baseHeight + (sceneY - dragArea.pressSceneY)))
            }
            onReleased: root.heightEdited(root.stageHeight)
        }
    }
}
