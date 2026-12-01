import QtQuick
import QtQuick.Controls
import "../components"
import "../dialogs"

/* 整页外壳（阶段 5 批次 6.1）—— 原 Widgets 主窗口的外框在迁移到 QML 外壳时删除。

   由 `ui_qml/shell_window.ShellWindow`（`QQuickView` 子类）加载；根元素是 `Item`
   不是 `Window`，因为窗口本身要在 Python 里继承（`nativeEvent` 要处理
   `WM_NCCALCSIZE` 等无边框窗口消息）。

   页面由 Python 挂进 `contentArea`（`registry` 造的是 QML Item，不再是 QQuickWidget
   —— QQuickWidget 是 QWidget，装不进 QQuickWindow）。尺寸同步在 Python 侧连信号做，
   这里不写回调。
*/
Item {
    id: root

    // 页面容器：Python 通过 `rootObject().property("contentArea")` 取到它
    property Item contentArea: contentArea

    /* 外壳各行的底色。**照搬原 QSS 的取值**（`ui_qml/theme/registry.py`）：
       标题行与导航是 `BG_SURFACE` 约 90% 不透明（留住一点 DWM 毛玻璃），
       状态栏不透明；**只有内容区透明**——页面自己铺底，Mica 从页面边缘透出来。
       不这么做的话顶栏会直接透到桌面，看起来像没画完。 */
    readonly property color chromeColor: Qt.rgba(
        Theme.bgSurface.r, Theme.bgSurface.g, Theme.bgSurface.b, 0.9)

    /* 标题行 / 工具行 / 状态栏的高度，以及各行的左内边距。
       以前这三行的高度是散在布局里和 body 的算式里各写一遍的字面量，
       改一处忘一处就会让内容区少算一截。 */
    readonly property int titleRowH: 32
    readonly property int toolRowH: 36
    readonly property int statusRowH: 24
    /* 标题文字、工具行左侧控件组、导航行图标列共用这一条竖线 ——
       批注「此处没有上下对齐（和旁边的字）」要的就是它。
       （侧栏 logo 不在这条线上：它按用户要求水平居中。） */
    readonly property int chromeInset: Theme.spacingMd

    Column {
        anchors.fill: parent
        spacing: 0

        Rectangle {
            width: parent.width
            height: root.titleRowH
            color: root.chromeColor
            ShellTitleBar {
                anchors.fill: parent
                leftInset: root.chromeInset
            }
        }

        /* ── 工具行 ──
           左侧一律是「状态与上下文」（区域 / 价格年龄 / 自动更新），连成一组；
           右侧只留一个动作（更新价格）。改版前自动更新被甩在最右边，
           和它讲的是同一件事的价格年龄隔了半个屏幕。 */
        Rectangle {
            width: parent.width
            height: root.toolRowH
            color: root.chromeColor

            Item {
                id: toolbar
                anchors.fill: parent

                Row {
                    anchors.left: parent.left
                    anchors.leftMargin: root.chromeInset
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: Theme.spacingSm

                    // 区域勾选下拉
                    ShellIconButton {
                        icon: shell.iconFile("caret-down")
                        label: shell.regionText
                        tooltip: "选择价格更新区域"
                        tint: Theme.textSecondary
                        onClicked: regionMenu.popupSoon()
                    }

                    // 分隔：区域是「查询范围」，后面三项是「价格是否新鲜」
                    Rectangle {
                        anchors.verticalCenter: parent.verticalCenter
                        width: 1
                        height: 16
                        color: Theme.border
                    }

                    // 价格年龄（小圆点 + 文案）
                    Item {
                        id: priceAge
                        anchors.verticalCenter: parent.verticalCenter
                        width: ageDot.width + 4 + ageText.width
                        height: ageText.height

                        Rectangle {
                            id: ageDot
                            width: 12
                            height: 12
                            radius: 6
                            color: shell.priceAgeColor
                            anchors.verticalCenter: parent.verticalCenter
                        }
                        Text {
                            id: ageText
                            anchors.left: ageDot.right
                            anchors.leftMargin: 4
                            anchors.verticalCenter: parent.verticalCenter
                            text: shell.priceAgeText
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.fs(11)
                            color: Theme.textSecondary
                        }
                    }

                    // 自动更新（紧跟价格年龄 —— 两者说的是同一件事）
                    ShellIconButton {
                        icon: shell.iconFile("clock")
                        label: shell.autoUpdateText
                        tooltip: "自动更新价格（点击切换开/关）"
                        checkable: true
                        checked: shell.autoUpdate
                        tint: shell.autoUpdate ? Theme.accentGreen : Theme.textSecondary
                        onClicked: shell.setAutoUpdate(!shell.autoUpdate)
                    }
                }

                ShellIconButton {
                    anchors.right: parent.right
                    anchors.rightMargin: root.chromeInset
                    anchors.verticalCenter: parent.verticalCenter
                    icon: shell.iconFile("refresh")
                    label: "更新价格"
                    tooltip: "立即从 ESI 拉取价格"
                    tint: Theme.textPrimary
                    onClicked: shell.refreshPrice()
                }

                /* 用 `FMenu` 而不是裸 `Menu`：Qt 官方 Fluent 样式把菜单表面画成中性灰图集
                   （实测恒为 `#353535`，不跟 `QPalette`），全仓其余 12 处菜单都走 `FMenu`。
                   本处曾是唯一例外，于是「选择价格更新区域」是灰底、别处是彩色底。 */
                FMenu {
                    id: regionMenu
                    Repeater {
                        model: shell.regions
                        FMenuItem {
                            required property var modelData
                            text: modelData.name
                            checkable: true
                            checked: modelData.checked
                            onTriggered: shell.setRegion(modelData.name, !modelData.checked)
                        }
                    }
                }
            }
        }

        // ── 主体：导航 + 页面 ──
        Item {
            id: body
            width: parent.width
            height: parent.height - root.titleRowH - root.toolRowH - root.statusRowH

            Rectangle {
                id: navBackground
                anchors.left: parent.left
                anchors.top: parent.top
                anchors.bottom: parent.bottom
                width: 160
                color: root.chromeColor
            }

            ShellNavPanel {
                anchors.left: parent.left
                anchors.top: parent.top
                anchors.bottom: parent.bottom
                width: 160
            }

            // 内容区**不铺底**：页面自己画背景，Mica 从页面边缘透出来。
            // AI 边栏展开时内容区让出宽度（**停靠而非遮挡** —— 页面表格很宽，
            // 盖上去等于把数据藏起来）。
            Item {
                id: contentArea
                objectName: "contentArea"
                anchors.left: navBackground.right
                anchors.right: aiDock.visible ? aiDock.left : parent.right
                anchors.top: parent.top
                anchors.bottom: parent.bottom
            }

            /* ── AI 对话边栏（右侧停靠）──
               宽度固定，展开时压在 body 的右侧、把内容区挤窄；收起时整块不可见。
               它**不是 overlay**，也不改 z：与页面同层，靠布局让位。 */
            Rectangle {
                id: aiDock
                objectName: "aiDock"
                anchors.right: parent.right
                anchors.top: parent.top
                anchors.bottom: parent.bottom
                width: Math.round(380 * Theme.fontScale)
                visible: ai.chatOpened
                color: Theme.bgSurface
                border.width: 1
                border.color: Theme.border

                AiChatOverlay {
                    id: chatOverlay
                    objectName: "aiChatOverlay"
                    /* 传 opened 而不是 visible：组件内部按 opened 绑 visible 与 opacity，
                       只传 visible 会得到「visible=true 但 opacity=0」（透明浮层）。 */
                    opened: ai.chatOpened
                    docked: true
                    anchors.fill: parent
                    configured: ai.configured
                    busy: ai.busy
                    statusText: ai.statusText
                    usageText: ai.usageText
                    messages: ai.messages
                    imageSupported: ai.imageSupported
                    pendingImagePath: ai.pendingImagePath
                    proposal: ai.lastProposal
                    proposalNote: ai.proposalNote
                    onProposalApplyRequested: indices => ai.applyProposal(indices)
                    onAttachImageRequested: ai.pickImage("")
                    onClearImageRequested: ai.clearImage()
                    onSendRequested: text => ai.send(text)
                    onClearRequested: ai.clearHistory()
                    onSettingsRequested: shell.openAiSettings()
                    onCloseRequested: ai.closeChat()
                }
            }

            /* ── AI 悬浮钮（C1）+ 对话浮层（C2）──
               挂在 body 里、锚到**内容区**右下角：跟随内容区而不是整个窗口，
               标题栏/导航栏/状态栏都不会被压住。

               浮层是一层 overlay（z 最高），**不是新窗口** —— 没有任务栏图标、
               不会进 Alt+Tab、不会跑到别的窗口上面（第 5.3 节）。 */
            Item {
                id: aiLayer
                anchors.fill: contentArea
                z: 100

                /* 对话本体已移到右侧停靠边栏（`aiDock`）；这里只剩悬浮钮与角标。 */
                Rectangle {
                    id: fab
                    objectName: "aiFab"
                    readonly property int fabSize: Math.round(52 * Theme.fontScale)
                    /* 边栏展开时隐藏：它自带关闭按钮，两个关闭入口并排会打架。 */
                    visible: !ai.chatOpened
                    width: fabSize
                    height: fabSize
                    radius: fabSize / 2
                    color: ai.chatOpened ? Theme.bgSurfaceLight : Theme.primary
                    border.width: ai.chatOpened ? 1 : 0
                    border.color: Theme.border

                    /* 可拖动：默认落在内容区右下角，按住可移到任意位置（避开遮挡）。
                       位置夹在内容区内，窗口缩小或缩放变化时自动收回可视范围。
                       点击与拖动的区分交给 MouseArea 的拖动阈值 —— 拖动后不再触发 clicked。 */
                    property bool placed: false

                    function clampPosition() {
                        const maxX = Math.max(0, aiLayer.width - width);
                        const maxY = Math.max(0, aiLayer.height - height);
                        x = Math.max(0, Math.min(x, maxX));
                        y = Math.max(0, Math.min(y, maxY));
                    }

                    /* 首次拿到有效尺寸才摆位：Component.onCompleted 时内容区往往还是 0×0，
                       当场算会落成 (0,0)（左上角）。 */
                    function placeDefaultIfNeeded() {
                        if (placed || aiLayer.width <= width || aiLayer.height <= height)
                            return;
                        x = aiLayer.width - width - Theme.spacingLg;
                        y = aiLayer.height - height - Theme.spacingLg;
                        placed = true;
                        clampPosition();
                    }

                    Component.onCompleted: placeDefaultIfNeeded()

                    Connections {
                        target: aiLayer
                        function onWidthChanged() {
                            fab.placeDefaultIfNeeded();
                            fab.clampPosition();
                        }
                        function onHeightChanged() {
                            fab.placeDefaultIfNeeded();
                            fab.clampPosition();
                        }
                    }

                    Text {
                        anchors.centerIn: parent
                        text: ai.chatOpened ? "\u2715" : "AI"
                        color: ai.chatOpened ? Theme.textPrimary : Theme.textOnPrimary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fs(ai.chatOpened ? 15 : 13)
                        font.weight: Font.DemiBold
                    }

                    MouseArea {
                        anchors.fill: parent
                        cursorShape: drag.active ? Qt.ClosedHandCursor : Qt.PointingHandCursor
                        drag.target: fab
                        drag.minimumX: 0
                        drag.minimumY: 0
                        drag.maximumX: Math.max(0, aiLayer.width - fab.width)
                        drag.maximumY: Math.max(0, aiLayer.height - fab.height)
                        onClicked: ai.chatOpened ? ai.closeChat() : ai.openChat()
                    }
                }

                /* 未读角标：有历史消息且浮层收着时提示 */
                Rectangle {
                    objectName: "aiFabBadge"
                    visible: !ai.chatOpened && ai.messages.length > 0
                    width: Math.round(14 * Theme.fontScale)
                    height: width
                    radius: width / 2
                    color: Theme.accentRed
                    anchors.right: fab.right
                    anchors.top: fab.top
                    anchors.rightMargin: -2
                    anchors.topMargin: -2
                }

                /* AI 的配置**不在外壳里**：对话浮层右上角的齿轮直接跳到
                   系统设置 → AI 页（`shell.openAiSettings()`），配置项只此一处。 */
            }
        }

        Rectangle {
            width: parent.width
            height: root.statusRowH
            color: Theme.bgSurface
            ShellStatusBar {
                anchors.fill: parent
            }
        }
    }
}
