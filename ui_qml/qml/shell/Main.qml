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
                    anchors.right: aiToolbarButton.left
                    anchors.rightMargin: Theme.spacingSm
                    anchors.verticalCenter: parent.verticalCenter
                    clip: true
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
                            font.pixelSize: Math.round(11 * Theme.fontScale)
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

                /* AI 助手入口：原来那个右下角悬浮钮已去掉（会挡住内容区）。
                   放在「更新价格」左边，跟工具栏其余动作同一套样式。 */
                ShellIconButton {
                    id: aiToolbarButton
                    objectName: "aiToolbarButton"
                    anchors.right: priceButton.left
                    anchors.rightMargin: Theme.spacingSm
                    anchors.verticalCenter: parent.verticalCenter
                    icon: shell.iconFile("star")
                    label: ai.chatOpened ? "隐藏 AI" : "AI 助手"
                    tooltip: ai.configured ? "AI 助手" : "尚未配置 AI，点击前往设置"
                    tint: ai.chatOpened ? Theme.primary : Theme.textPrimary
                    onClicked: ai.chatOpened ? ai.closeChat() : ai.openChat()
                }

                ShellIconButton {
                    id: priceButton
                    anchors.right: parent.right
                    anchors.rightMargin: root.chromeInset
                    anchors.verticalCenter: parent.verticalCenter
                    icon: shell.iconFile("refresh")
                    label: shell.syncBusy ? "同步中…" : "数据同步 ▾"
                    tooltip: "数据同步（行情 / 历史 / 工业指数 / LP）"
                    tint: shell.syncBusy ? Theme.accentCyan : Theme.textPrimary
                    onClicked: {
                        shell.refreshSyncStatus()
                        syncCenterMenu.popup(priceButton, 0, priceButton.height + 4)
                    }
                }

                FMenu {
                    id: syncCenterMenu
                    FMenuItem {
                        text: "⚡ 智能增量同步"
                        enabled: !shell.syncBusy
                        onTriggered: shell.runDataSync("", false)
                    }
                    FMenuItem {
                        text: "🔄 拉取实时行情与 PLEX"
                        enabled: !shell.syncBusy
                        onTriggered: shell.refreshPrice()
                    }
                    MenuSeparator {}
                    Repeater {
                        model: shell.syncDomains
                        FMenuItem {
                            required property var modelData
                            text: (modelData.isFresh ? "✓ " : "• ") + modelData.label + "（" + modelData.ageText + "）"
                            enabled: !shell.syncBusy
                            onTriggered: shell.runDataSync(modelData.key, true)
                        }
                    }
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

            property bool navCollapsed: Boolean(Theme.uiLayoutGet("shell.nav_collapsed", false))
            readonly property int navWidth: navCollapsed ? 56 : 160

            Rectangle {
                id: navBackground
                anchors.left: parent.left
                anchors.top: parent.top
                anchors.bottom: parent.bottom
                width: body.navWidth
                color: root.chromeColor

                Behavior on width {
                    NumberAnimation { duration: Theme.reducedMotion ? 0 : Theme.durationFast; easing.type: Easing.OutCubic }
                }
            }

            ShellNavPanel {
                anchors.left: parent.left
                anchors.top: parent.top
                anchors.bottom: parent.bottom
                width: navBackground.width
                collapsed: body.navCollapsed
                onToggleCollapsed: {
                    body.navCollapsed = !body.navCollapsed
                    Theme.uiLayoutSet("shell.nav_collapsed", body.navCollapsed)
                }
            }

            // 内容区兜底底色（莱茵模式下供半透明页面透出 RhineBackground，不露黑洞）
            Rectangle {
                visible: Theme.isRhine
                anchors.left: navBackground.right
                anchors.right: aiDock.visible ? aiDock.left : parent.right
                anchors.top: parent.top
                anchors.bottom: parent.bottom
                color: Theme.bgDark
                z: -1
            }

            // 莱茵生命背景视觉层（位于内容区之后，纯矢量零 Canvas，不拦截鼠标）
            RhineBackground {
                id: rhineBg
                anchors.left: navBackground.right
                anchors.right: aiDock.visible ? aiDock.left : parent.right
                anchors.top: parent.top
                anchors.bottom: parent.bottom
                z: 0
            }

            // 内容区**不铺底**：页面自己画背景，Mica / 莱茵背景从页面边缘透出来。
            // AI 边栏展开时内容区让出宽度（**停靠而非遮挡** —— 页面表格很宽，
            // 盖上去等于把数据藏起来）。
            Item {
                id: contentArea
                objectName: "contentArea"
                z: 1
                clip: true
                anchors.left: navBackground.right
                anchors.right: aiDock.visible ? aiDock.left : parent.right
                anchors.top: parent.top
                anchors.bottom: parent.bottom
            }

            // 莱茵生命页面切换转场遮罩（Iris 双线六边形光圈 / Glitch 信号故障）
            RhineTransitionOverlay {
                id: rhineTransition
                anchors.fill: contentArea
                z: 50
            }

            // 莱茵生命右上角毛玻璃浮窗通知
            RhineToastOverlay {
                id: rhineToast
                anchors.top: contentArea.top
                anchors.topMargin: Theme.spacingMd
                anchors.right: contentArea.right
                anchors.rightMargin: Theme.spacingMd
                z: 60
            }

            /* ── AI 对话边栏（右侧停靠）──
               宽度固定，展开时压在 body 的右侧、把内容区挤窄；收起时整块不可见。
               它**不是 overlay**，也不改 z：与页面同层，靠布局让位。 */
            Shortcut {
                sequence: "Ctrl+/"
                onActivated: ai.chatOpened ? ai.closeChat() : ai.openChat()
            }
            Rectangle {
                id: aiDock
                objectName: "aiDock"
                z: 10
                clip: true
                anchors.right: parent.right
                anchors.top: parent.top
                anchors.bottom: parent.bottom
                property int customWidth: Math.round(380 * Theme.fontScale)
                width: Math.round(
                    Math.min(
                        Math.max(300, customWidth),
                        Math.max(300, Math.min(body.width * 0.48, body.width - navBackground.width - 480))
                    )
                )
                visible: ai.chatOpened
                color: Theme.bgSurface
                border.width: 1
                border.color: Theme.border

                // 左侧拖拽调宽手柄
                MouseArea {
                    id: aiDockResizer
                    anchors.left: parent.left
                    anchors.top: parent.top
                    anchors.bottom: parent.bottom
                    width: 5
                    z: 20
                    cursorShape: Qt.SizeHorCursor
                    property real pressX: 0
                    property int startW: 380
                    onPressed: mouse => {
                        pressX = mapToItem(body, mouse.x, 0).x
                        startW = aiDock.width
                    }
                    onPositionChanged: mouse => {
                        if (pressed) {
                            const curX = mapToItem(body, mouse.x, 0).x
                            const delta = pressX - curX
                            aiDock.customWidth = Math.max(300, Math.min(640, Math.round(startW + delta)))
                        }
                    }
                }

                AiChatOverlay {
                    id: chatOverlay
                    objectName: "aiChatOverlay"
                    opened: ai.chatOpened
                    docked: true
                    anchors.fill: parent
                    configured: ai.configured
                    busy: ai.busy
                    statusText: ai.statusText
                    usageText: ai.usageText
                    contextTokensText: ai.contextTokensText
                    contextUsageRatio: ai.contextUsageRatio
                    contextCompacted: ai.contextCompacted
                    suggestNewSession: ai.suggestNewSession
                    contextBannerText: ai.contextBannerText
                    messages: ai.messages
                    messageModel: ai.messageModel
                    imageSupported: ai.imageSupported
                    pendingImagePath: ai.pendingImagePath
                    proposal: ai.lastProposal
                    proposalNote: ai.proposalNote
                    canUndoProposal: ai.canUndoProposal
                    contextPills: ai.contextPills
                    contextPillsModel: ai.contextPillsModel
                    sessions: ai.sessions
                    sessionsModel: ai.sessionsModel
                    activeSessionId: ai.activeSessionId
                    onProposalApplyRequested: indices => ai.applyProposal(indices)
                    onProposalApplyWithOverridesRequested: (indices, overrides) => ai.applyProposalWithOverrides(indices, overrides)
                    onProposalUndoRequested: ai.undoLastProposal()
                    onProposalDismissRequested: ai.dismissProposal()
                    onProposalMultibuyRequested: ai.copyProposalMultibuy()
                    onCancelRequested: ai.cancel()
                    onAttachImageRequested: ai.pickImage("")
                    onClearImageRequested: ai.clearImage()
                    onPasteImageRequested: ai.pasteImage()
                    onSendRequested: text => ai.send(text)
                    onClearRequested: ai.clearHistory()
                    onSettingsRequested: shell.openAiSettings()
                    onCloseRequested: ai.closeChat()
                    onEvidenceClicked: toolName => ai.openEvidence(toolName)
                    onRemoveContextPillRequested: idx => ai.removeContextPill(idx)
                    onRegenerateRequested: ai.regenerateLast()
                    onCopyMessageRequested: idx => ai.copyMessage(idx)
                    onNewSessionRequested: ai.newSession()
                    onSwitchSessionRequested: sid => ai.switchSession(sid)
                    onDeleteSessionRequested: sid => ai.deleteSession(sid)
                    onCompactContextRequested: ai.compactContext()
                    onDismissContextBannerRequested: ai.dismissContextBanner()
                    onExportMarkdownRequested: ai.exportMarkdown()
                    onNavigateRequested: pageKey => ai.navigateTo(pageKey)
                }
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

    // 莱茵切页转场与状态浮窗桥接（跳过启动首帧的空状态，避免刚开窗就弹通知）
    property string _lastNavKey: ""
    property string _lastStatusToast: ""

    Connections {
        target: shell
        function onNavChanged() {
            const key = String(shell.currentKey || "")
            if (root._lastNavKey !== "" && key !== "" && key !== root._lastNavKey)
                rhineTransition.trigger(key)
            root._lastNavKey = key
        }
        function onStatusChanged() {
            const msg = String(shell.statusText || "").trim()
            if (msg === "" || msg === "就绪" || msg === root._lastStatusToast)
                return
            // 过滤中间进度提示，避免启动/同步期间堆叠大量浮窗遮挡按钮
            const noisyTerms = ["初始化数据库", "获取基准价格", "正在更新", "拉取"]
            const isProgress = noisyTerms.some(term => msg.indexOf(term) !== -1)
                || msg.endsWith("...") || msg.endsWith("…")
            if (isProgress)
                return
            root._lastStatusToast = msg
            rhineToast.showToast("系统状态", msg)
        }
    }

    Connections {
        target: Theme
        function onPreviewTransitionRequested() {
            rhineTransition.trigger(shell.currentKey || "PREVIEW")
        }
        function onPreviewToastRequested(title, message) {
            rhineToast.showToast(title, message)
        }
    }
}
