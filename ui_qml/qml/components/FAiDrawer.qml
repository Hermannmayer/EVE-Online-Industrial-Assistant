import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

/* AI 盘点抽屉（P1 / P1'，见 docs/dev/ai-plan.md 5.4 / 5.7、docs/dev/ui-blueprint.md 层次陷阱）。
 *
 * 仓库管理页底部那一条：**收起 40px 只留一行摘要，展开 300px 出结论与分类表**。
 * 「机库管理 / 蓝图管理」两个 Tab 共用本组件，只换内容（P1'），所以它**不认识机库、
 * 也不认识库存** —— 内容由调用方用默认属性塞进来：
 *
 *     FAiDrawer {
 *         title: "AI 盘点"
 *         summary: "总资产 128.4B · 6.2B 卖价不可信已剔除 · 可开工 17 条"
 *         expanded: bridge.drawerExpanded
 *         busy: bridge.busy
 *         onToggleRequested: bridge.toggleDrawer()
 *         onRefreshRequested: bridge.refreshAppraisal()
 *
 *         FSummaryTable { ... }        // 收进 content
 *     }
 *
 * **状态契约（与 ShellIconButton 同一条）**：本组件**不自己翻** `expanded` ——
 * 点击只发 `toggleRequested()`，由桥改属性、再回来驱动动画。否则「按钮里一个状态、
 * 桥里一个状态」，收起/展开迟早对不上。
 *
 * 配色/字号/间距一律走 `Theme.*` token（见 docs/dev/task-nav.md 的「铁律」），本文件零颜色字面量。
 */
Rectangle {
    id: root

    // ── 公开属性（桥按这几项接）───────────────────────────────
    //: 标题徽章文字（如「AI 盘点」）。空串则不画徽章。
    property string title: ""
    //: 收起态那一行摘要（单行，超长省略）。
    property string summary: ""
    //: 是否展开。**由调用方持有**，本组件只读它画高度（见文件头状态契约）。
    property bool expanded: false
    //: 收起态高度（ai-plan 5.4：40px）。
    property int collapsedHeight: 40
    //: 展开态高度（ai-plan 5.4：300px，含标题行）。
    property int expandedHeight: 300
    //: 计算中：标题行底部走一条 2px 进度条，且刷新按钮暂时不可点（防重复触发）。
    property bool busy: false

    /* 内容区。默认属性直接收进 body —— 调用方写子项即可，
     * 收起时 body 高度为 0 且不可见（不是只藏起来：不可见的 Item 仍占位）。 */
    default property alias content: body.data

    //: 点「刷新」—— 由桥去重算盘点结论。
    signal refreshRequested()
    //: 点「展开 / 收起」—— 由桥翻转 `expanded`。
    signal toggleRequested()

    // ── 几何 ──────────────────────────────────────────────────
    //: 顶部强调条高度（ai-plan 5.7：2px 紫色）。
    readonly property int accentHeight: 2
    //: 标题行高度：收起态的下限减去强调条。展开后标题行**不跟着变高**，摘要一直在。
    readonly property int headerHeight: Math.max(0, root.collapsedHeight - root.accentHeight)
    //: 目标高度。写成只读属性而不是两处重复的三元式（height / implicitHeight 各一份会漂）。
    readonly property int targetHeight: root.expanded ? root.expandedHeight : root.collapsedHeight

    implicitHeight: root.targetHeight
    height: root.targetHeight
    radius: Theme.radius
    color: Theme.bgSurface
    border.width: 1
    border.color: Theme.border
    clip: true

    /* 展开/收起的高度过渡。150ms 就是 Theme.durationFast；
     * 系统开了「减弱动效」时置 0（与 FButton / FCard 同一条约定）。 */
    Behavior on height {
        NumberAnimation {
            duration: Theme.reducedMotion ? 0 : Theme.durationFast
            easing.type: Easing.OutCubic
        }
    }

    /* 顶部 2px 紫色强调条。左右上圆角跟根一致：根不 clip 圆角形状
     * （clip 只裁外接矩形），方角会盖掉根自己的圆角。*/
    Rectangle {
        id: accentBar
        objectName: "aiDrawerAccent"
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        height: root.accentHeight
        topLeftRadius: root.radius
        topRightRadius: root.radius
        color: Theme.accentPurple
    }

    // ═══════════════════════════════════════════════════════════
    //  标题行：徽章 + 摘要 + 刷新 / 展开·收起
    // ═══════════════════════════════════════════════════════════

    Item {
        id: header
        objectName: "aiDrawerHeader"
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: accentBar.bottom
        height: root.headerHeight

        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: Theme.spacingSm
            anchors.rightMargin: Theme.spacingSm
            spacing: Theme.spacingSm

            /* 标题徽章。`title` 为空时整块不画（高度一并压成 0，不留空档）。 */
            Rectangle {
                id: titleBadge
                objectName: "aiDrawerTitleBadge"
                Layout.alignment: Qt.AlignVCenter
                visible: root.title !== ""
                implicitWidth: titleText.implicitWidth + 2 * Theme.spacingSm
                implicitHeight: titleText.implicitHeight + 4
                radius: Theme.radiusSmall
                color: Theme.bgSurfaceLight
                border.width: 1
                border.color: Theme.accentPurple

                Text {
                    id: titleText
                    objectName: "aiDrawerTitle"
                    anchors.centerIn: parent
                    text: root.title
                    color: Theme.textPrimary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fs(11)
                }
            }

            /* 摘要：收起态的唯一信息，必须单行省略 —— 换行会把 40px 的条撑破。 */
            Text {
                objectName: "aiDrawerSummary"
                Layout.fillWidth: true
                Layout.alignment: Qt.AlignVCenter
                text: root.summary
                color: Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fs(12)
                elide: Text.ElideRight
                verticalAlignment: Text.AlignVCenter
            }

            FButton {
                objectName: "aiDrawerRefresh"
                Layout.alignment: Qt.AlignVCenter
                compact: true
                // 计算中把按钮文字换成状态：不然「点了没反应」只能靠进度条猜
                text: root.busy ? qsTr("计算中") : qsTr("刷新")
                enabled: !root.busy
                onClicked: root.refreshRequested()

                ToolTip.visible: hovered
                ToolTip.text: qsTr("重新计算盘点结论")
                ToolTip.delay: 500
            }

            /* 折叠/展开用 + / −：`▸ ▾ ▶` 在 theme.FONT_FAMILY 下是豆腐块
             * （见 ui-blueprint「字形可用性」），且与中文不同字号。 */
            FButton {
                objectName: "aiDrawerToggle"
                Layout.alignment: Qt.AlignVCenter
                compact: true
                text: root.expanded ? qsTr("收起 −") : qsTr("展开 +")
                onClicked: root.toggleRequested()

                ToolTip.visible: hovered
                ToolTip.text: root.expanded ? qsTr("收起盘点结论") : qsTr("展开盘点结论")
                ToolTip.delay: 500
            }
        }

        /* 计算中：标题行底部一条走动的 2px 进度条（不确定态）。
         * 不用转圈图标 —— 字形可用性一节禁了这类符号；`busy` 为假时动画一起停。 */
        Rectangle {
            id: busyBar
            objectName: "aiDrawerBusyBar"
            y: header.height - height
            width: Math.max(24, Math.round(header.width / 3))
            height: 2
            radius: height / 2
            visible: root.busy
            color: Theme.primary

            SequentialAnimation on x {
                running: root.busy && root.visible
                loops: Animation.Infinite
                NumberAnimation {
                    from: -busyBar.width
                    to: header.width
                    duration: 1200
                    easing.type: Easing.InOutQuad
                }
            }
        }
    }

    // ═══════════════════════════════════════════════════════════
    //  内容区（默认属性收这里）
    // ═══════════════════════════════════════════════════════════

    Item {
        id: body
        objectName: "aiDrawerBody"
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: header.bottom
        anchors.leftMargin: Theme.spacingSm
        anchors.rightMargin: Theme.spacingSm
        /* 收起时**高度也归零**：只写 visible: false 的话，子项仍按自己的
         * implicitHeight 撑开根矩形，40px 的收起态就变不回 40px。 */
        height: root.expanded ? Math.max(0, root.height - header.height - Theme.spacingSm) : 0
        visible: root.expanded
        clip: true
    }
}
