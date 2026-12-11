import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Effects
import "../components"

// AI 对话浮层（C2）：Main.qml 里的一层 overlay，不是独立窗口。
// 不含业务：所有动作只发信号，由 ui_qml/bridge/ai_bridge.py 转发。
Rectangle {
    id: root

    // ── 公开属性（桥按这几项接）───────────────────────────────
    //: 浮层是否可见。**由调用方持有**（FAB / Esc / 点浮层外都改它）。
    property bool opened: false
    //: 是否已配置 API Key。false = 消息区给引导、输入行禁用。
    property bool configured: false
    //: 当前模型能否吃图片（设置里的「支持图片」）；false 时附图按钮禁用并给引导
    property bool imageSupported: false
    //: 待发送图片的本地路径（空串 = 没附图）
    property string pendingImagePath: ""
    //: 是否有待发送图片（含剪贴板贴图，无本地路径时也为 true）
    property bool hasPendingImage: (typeof ai !== "undefined" && ai && ai.hasPendingImage !== undefined)
                                   ? ai.hasPendingImage
                                   : (pendingImagePath !== "")
    //: 场景一键提问列表
    property var quickPrompts: (typeof ai !== "undefined" && ai && ai.quickPrompts !== undefined)
                               ? ai.quickPrompts
                               : []
    //: 最近一次计划提案（桥的 lastProposal）+ 应用结果回显
    property var proposal: ({})
    property string proposalNote: ""
    signal proposalApplyRequested(var indices)
    signal proposalDismissRequested()
    signal proposalMultibuyRequested()
    signal cancelRequested()
    signal pasteImageRequested()
    signal attachImageRequested()
    signal clearImageRequested()

    //: 对话中（正在查工具）。禁用发送并改占位文案；消息级「计算中」看 `messages[i].pending`。
    property bool busy: false
    //: 状态行（如「正在查 inventory.stock（3/6 轮）」/「调用失败：401」）。空串则不占位。
    property string statusText: ""
    //: 今日用量（如「今日 37 次 · 62k tokens · ¥0.42」）。
    property string usageText: ""
    /* 消息数组，每项 `{role, text, meta, evidence, pending}`：
     *   role     "user" | "ai"
     *   text     正文（多行自动换行）
     *   meta     工具痕迹（「调了 3 个工具 · 1.8k tokens · ¥0.01」），空串不画
     *   evidence 证据 chip 文字数组（工具名），空数组不画
     *   pending  计算中（左侧强调条转黄）
     * 桥可以整体赋值（载入历史），也可以逐条 `appendMessage()`（流式）。 */
    property var messages: []

    // ── 公开方法 ─────────────────────────────────────────────
    /* 追加一条消息并滚到底。**不原地 push** —— JS 数组改元素不通知视图，
     * ListView 会停在上一条的位置（本仓 planList 踩过同一个坑）。 */
    function appendMessage(m) {
        if (!m)
            return
        root.messages = (root.messages || []).concat([m])
    }

    //: 发送后清空输入框（焦点留在框里，方便接着问）。
    function clearInput() {
        chatInput.text = ""
    }

    /* 滚到底。补一拍 `Qt.callLater`：`appendMessage` 返回时新 delegate 还没建好，
     * 这一拍量到的 contentHeight 是旧的，直接滚会差一行。 */
    function scrollToBottom() {
        messageList.positionViewAtEnd()
        Qt.callLater(messageList.positionViewAtEnd)
    }

    // ── 信号 ─────────────────────────────────────────────────
    //: 点「发送」/ 输入框回车。`text` 已 trim 判空（空串不会发出来）。
    signal sendRequested(string text)
    //: 清空对话历史（标题行垃圾桶）。
    signal clearRequested()
    //: 去配置（未配置引导按钮 / 标题行齿轮）。
    signal settingsRequested()
    //: 关闭浮层（标题行 ✕）。
    signal closeRequested()

    // ── 几何 ─────────────────────────────────────────────────
    //: ai-plan 5.3：420 × 520，随全局字号缩放（写死的话放大字号后文字会被裁）。
    readonly property int baseWidth: 420
    readonly property int baseHeight: 520

    /* 首选尺寸给全（implicitWidth / implicitHeight）：浮层常被锚在悬浮钮上方，
     * 但布局/窗口按 implicit 尺寸摆放时也要量得到 —— 只绑 width/height 的话
     * 在外面看 implicit 是 0×0（QQuickView 的 SizeViewToRootObject 会缩成 0）。*/
    /* 停靠形态（右侧边栏）：铺满宿主、无圆角无阴影无边框 —— 它是版面的一部分，
       不是浮在页面上的卡片。悬浮形态保留原来的卡片外观。 */
    property bool docked: false

    implicitWidth: Math.round(root.baseWidth * Theme.fontScale)
    implicitHeight: Math.round(root.baseHeight * Theme.fontScale)
    width: root.docked && parent ? parent.width : root.implicitWidth
    height: root.docked && parent ? parent.height : root.implicitHeight
    radius: root.docked ? 0 : 12
    color: root.docked ? Theme.bgSurface : Theme.bgDark
    border.width: root.docked ? 1 : 1
    border.color: Theme.border

    //: 打开才占位置。opacity 只负责淡入（收起是瞬间的，不留半透明残影）。
    visible: root.opened
    opacity: root.opened ? 1.0 : 0.0

    Behavior on opacity {
        NumberAnimation {
            duration: Theme.reducedMotion ? 0 : Theme.durationFast
            easing.type: Easing.OutCubic
        }
    }

    /* 浮层阴影。与 FCard 同一套 MultiEffect 取值（卡片级 elevation 4 = 悬停档），
     * 这里直接取最高档：它是**浮在页面之上**的一层，不浮起来就看不出层次。
     * `autoPaddingEnabled` 必须开：不开的话阴影会被裁在 420×520 之内。 */
    layer.enabled: !root.docked
    layer.effect: MultiEffect {
        shadowEnabled: true
        shadowBlur: Theme.elevationBlur(4)
        shadowVerticalOffset: Theme.elevationOffset(4)
        shadowColor: Qt.rgba(0, 0, 0, Theme.elevationAlpha(4))
        autoPaddingEnabled: true
    }

    // ═══════════════════════════════════════════════════════════
    //  标题行
    // ═══════════════════════════════════════════════════════════

    Rectangle {
        id: header
        objectName: "aiChatHeader"
        anchors.left: parent.left
        anchors.right: parent.right
        // 让出根矩形那 1px 描边，否则标题行的浅底会把上边框盖掉
        anchors.top: parent.top
        anchors.topMargin: root.border.width
        height: Math.max(34, Math.round(36 * Theme.fontScale))
        color: Theme.bgSurface
        // 根不裁圆角形状，标题行得自己跟着圆（否则方角盖掉根的圆角）
        topLeftRadius: root.radius - root.border.width
        topRightRadius: root.radius - root.border.width

        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: Theme.spacingMd
            anchors.rightMargin: Theme.spacingSm
            spacing: Theme.spacingSm

            // 图标（Phosphor 走供应器染色：QML 的 Image 拿原始 SVG 是不染色的）
            Rectangle {
                id: headerIcon
                objectName: "aiChatIcon"
                Layout.alignment: Qt.AlignVCenter
                implicitWidth: Math.round(22 * Theme.fontScale)
                implicitHeight: implicitWidth
                radius: Theme.radiusSmall
                color: Theme.bgSurfaceLight

                Image {
                    anchors.centerIn: parent
                    width: Math.round(14 * Theme.fontScale)
                    height: width
                    sourceSize.width: width
                    sourceSize.height: height
                    fillMode: Image.PreserveAspectFit
                    /* `c` 必须 encodeURIComponent（`#` 会被当成 URL 片段分隔符，
                     * 颜色静默退回默认值 —— 见 ShellIconButton 头部说明）。 */
                    source: "image://phosphor/spiral?c="
                            + encodeURIComponent(Theme.hex(Theme.accentCyan))
                            + "&s=" + Math.round(14 * Theme.fontScale)
                }
            }

            Text {
                objectName: "aiChatTitle"
                Layout.alignment: Qt.AlignVCenter
                text: qsTr("AI 助手")
                color: Theme.textBright
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fs(12)
                font.weight: Font.DemiBold
            }

            /* 「只读」徽章：这是本浮层最重要的一条边界，写在标题行上。
             * 不给它配色强调（accent 不作文字色，见 ui-blueprint 配色不变量），
             * 靠底色块与正文区分。 */
            Rectangle {
                id: readOnlyBadge
                objectName: "aiChatReadOnlyBadge"
                Layout.alignment: Qt.AlignVCenter
                implicitWidth: readOnlyText.implicitWidth + 2 * Theme.spacingSm
                implicitHeight: readOnlyText.implicitHeight + 4
                radius: Theme.radiusSmall
                color: Theme.bgSurfaceLight
                border.width: 1
                border.color: Theme.border

                Text {
                    id: readOnlyText
                    anchors.centerIn: parent
                    text: qsTr("不直连 ESI · 写入需确认")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fs(10.5)
                }
            }

            Item {
                Layout.fillWidth: true
            }

            ShellIconButton {
                objectName: "aiChatClear"
                Layout.alignment: Qt.AlignVCenter
                icon: "trash"
                tooltip: qsTr("清空对话历史")
                tint: Theme.textSecondary
                onClicked: root.clearRequested()
            }

            ShellIconButton {
                objectName: "aiChatSettings"
                Layout.alignment: Qt.AlignVCenter
                icon: "gear-six"
                tooltip: qsTr("AI 设置（模型 / 密钥 / 用量）")
                tint: Theme.textSecondary
                onClicked: root.settingsRequested()
            }

            ShellIconButton {
                objectName: "aiChatClose"
                Layout.alignment: Qt.AlignVCenter
                icon: "x"
                tooltip: qsTr("关闭（Esc）")
                tint: Theme.textSecondary
                dangerHover: true
                onClicked: root.closeRequested()
            }
        }

        // 标题行底部分隔线
        Rectangle {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            height: 1
            color: Theme.border
        }
    }

    // ═══════════════════════════════════════════════════════════
    //  消息区 + 流式提案卡片（ColumnLayout 防止提案遮挡最新消息）
    // ═══════════════════════════════════════════════════════════

    ColumnLayout {
        id: body
        objectName: "aiChatBody"
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: header.bottom
        anchors.bottom: quickPromptsBar.visible ? quickPromptsBar.top : inputRow.top
        spacing: 0

        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true

            ListView {
                id: messageList
                objectName: "aiChatMessages"
                anchors.fill: parent
                anchors.margins: Theme.spacingMd
                visible: root.configured
                clip: true
                spacing: Theme.spacingSm
                model: root.messages
                boundsBehavior: Flickable.StopAtBounds

                ScrollBar.vertical: ScrollBar {
                    policy: ScrollBar.AsNeeded
                }

                /* 换数组（载入历史 / 追加一条）后滚到底：对话窗的默认位置就是最新一条。 */
                onCountChanged: root.scrollToBottom()

                delegate: Item {
                    id: messageRow

                    required property int index
                    required property var modelData

                    readonly property bool isUser: messageRow.modelData.role === "user"
                    readonly property bool isPending: messageRow.modelData.pending === true
                    readonly property string metaText: messageRow.modelData.meta
                                                       ? messageRow.modelData.meta : ""
                    readonly property var evidenceItems: messageRow.modelData.evidence
                                                         ? messageRow.modelData.evidence : []

                    width: messageList.width
                    height: bubble.height

                    /* 气泡。用户右对齐靠**左边留白**（40px）而不是收缩到内容宽：
                     * 收缩宽要自己量换行后的文字宽，窄窗口下会算出负宽度。 */
                    Rectangle {
                        id: bubble
                        anchors.left: parent.left
                        anchors.leftMargin: messageRow.isUser ? Math.round(40 * Theme.fontScale) : 0
                        anchors.right: parent.right
                        anchors.rightMargin: messageRow.isUser ? 0 : Math.round(14 * Theme.fontScale)
                        height: bubbleContent.implicitHeight + 2 * Theme.spacingSm
                        radius: Theme.radiusSmall + 2
                        color: messageRow.isUser ? Theme.bgSurfaceLight : Theme.bgSurface
                        border.width: 1
                        border.color: Theme.border

                        /* AI 气泡左侧 3px 强调条（用户气泡没有）。计算中转黄 ——
                         * 与 ai-plan 5.6「对话中」一态对应。 */
                        Rectangle {
                            id: bubbleAccent
                            visible: !messageRow.isUser
                            anchors.left: parent.left
                            anchors.top: parent.top
                            anchors.bottom: parent.bottom
                            width: 3
                            topLeftRadius: bubble.radius
                            bottomLeftRadius: bubble.radius
                            color: messageRow.isPending ? Theme.accentYellow : Theme.accentPurple
                        }

                        /* 用 ColumnLayout 而不是 Column：谁/工具痕迹那一行与正文都要
                         * 「跟着气泡宽」，Column 不给孩子分配宽度（会溢出到气泡外）。 */
                        ColumnLayout {
                            id: bubbleContent
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.top: parent.top
                            anchors.leftMargin: (messageRow.isUser ? 0 : bubbleAccent.width)
                                              + Theme.spacingSm
                            anchors.rightMargin: Theme.spacingSm
                            anchors.topMargin: Theme.spacingSm
                            spacing: Theme.spacingXs

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: Theme.spacingSm

                                Text {
                                    objectName: "aiChatMessageWho" + messageRow.index
                                    text: messageRow.isUser ? qsTr("你") : qsTr("AI")
                                    color: Theme.textSecondary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: Theme.fs(10.5)
                                }

                                // 工具痕迹（调了哪些、多少 token、多少钱）
                                Text {
                                    objectName: "aiChatMessageMeta" + messageRow.index
                                    Layout.fillWidth: true
                                    visible: text !== ""
                                    text: messageRow.metaText
                                    color: Theme.textPrimary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: Theme.fs(10.5)
                                    elide: Text.ElideRight
                                }

                                FButton {
                                    id: copyBubbleButton
                                    objectName: "aiChatCopy" + messageRow.index
                                    compact: true
                                    visible: !messageRow.isUser
                                             && !messageRow.isPending
                                             && (messageRow.modelData.text || "") !== ""
                                    text: copied ? qsTr("已复制") : qsTr("复制")
                                    property bool copied: false

                                    Timer {
                                        id: copyResetTimer
                                        interval: 1500
                                        onTriggered: copyBubbleButton.copied = false
                                    }

                                    onClicked: {
                                        messageTextEdit.selectAll()
                                        messageTextEdit.copy()
                                        messageTextEdit.deselect()
                                        copied = true
                                        copyResetTimer.restart()
                                    }
                                }
                            }

                            // 正文（Markdown 渲染 + 鼠标划选复制）
                            TextEdit {
                                id: messageTextEdit
                                objectName: "aiChatMessageText" + messageRow.index
                                Layout.fillWidth: true
                                visible: text !== ""
                                readOnly: true
                                selectByMouse: true
                                textFormat: TextEdit.MarkdownText
                                text: messageRow.modelData.text ? messageRow.modelData.text : ""
                                color: Theme.textPrimary
                                selectionColor: Theme.accentCyan
                                selectedTextColor: Theme.bgDark
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.fs(12)
                                wrapMode: TextEdit.Wrap
                            }

                            /* 思考过程：**默认折叠**，点标题展开。模型不回 reasoning 就整块不出现。
                               不折叠的话一屏全是推理，正文反而看不见。 */
                            ColumnLayout {
                                Layout.fillWidth: true
                                visible: (messageRow.modelData.reasoning || "") !== ""
                                spacing: 2

                                property bool shown: false

                                Text {
                                    objectName: "aiChatReasoningToggle" + messageRow.index
                                    text: (parent.shown ? "− " : "+ ") + qsTr("思考过程")
                                    color: Theme.textSecondary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: Theme.fs(11)
                                    MouseArea {
                                        anchors.fill: parent
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: parent.parent.shown = !parent.parent.shown
                                    }
                                }

                                Text {
                                    Layout.fillWidth: true
                                    visible: parent.shown
                                    text: messageRow.modelData.reasoning || ""
                                    color: Theme.textSecondary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: Theme.fs(11)
                                    wrapMode: Text.WordWrap
                                    lineHeight: 1.35
                                }
                            }

                            /* 证据 chip：Flow + Repeater（一行放不下自动折行）。
                             * 点一下跳到对应页面那一行 —— 动作由桥接（本组件只画）。 */
                            Flow {
                                objectName: "aiChatEvidence" + messageRow.index
                                Layout.fillWidth: true
                                visible: messageRow.evidenceItems.length > 0
                                spacing: Theme.spacingXs

                                Repeater {
                                    model: messageRow.evidenceItems

                                    Rectangle {
                                        required property var modelData

                                        radius: Theme.radiusSmall
                                        color: Theme.bgSurfaceLight
                                        border.width: 1
                                        border.color: Theme.accentCyan
                                        implicitWidth: chipText.implicitWidth + 2 * Theme.spacingSm
                                        implicitHeight: chipText.implicitHeight + 2

                                        Text {
                                            id: chipText
                                            anchors.centerIn: parent
                                            text: parent.modelData
                                            color: Theme.accentCyan
                                            font.family: Theme.fontFamily
                                            font.pixelSize: Theme.fs(10.5)
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }

            /* 空态：已配置但还没有对话 —— 给一句「能问什么」，不是一片空白。 */
            Text {
                objectName: "aiChatEmpty"
                anchors.centerIn: parent
                width: Math.max(120, parent.width - 2 * Theme.spacingLg)
                visible: root.configured && messageList.count === 0
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.WordWrap
                text: qsTr("问我库存、蓝图或行情——我只读本机 4 个数据库。")
                color: Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fs(12)
            }

            /* 未配置：**明确引导，不给假结论**（ai-plan 5.5「出厂 = 未配置」）。 */
            Column {
                id: unconfiguredPane
                objectName: "aiChatUnconfigured"
                anchors.centerIn: parent
                width: Math.min(parent.width - 2 * Theme.spacingLg,
                                Math.round(260 * Theme.fontScale))
                spacing: Theme.spacingMd
                visible: !root.configured

                Text {
                    objectName: "aiChatUnconfiguredText"
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                    text: qsTr("先配置 API Key")
                    color: Theme.textPrimary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fs(13)
                }

                Item {
                    width: parent.width
                    height: configureButton.height

                    FButton {
                        id: configureButton
                        objectName: "aiChatConfigure"
                        anchors.horizontalCenter: parent.horizontalCenter
                        primary: true
                        text: qsTr("去配置")
                        onClicked: root.settingsRequested()
                    }
                }
            }
        }

        /* ── 计划/采购提案卡片（流式置于消息区下方，不遮挡最新消息）── */
        Rectangle {
            id: proposalCard
            objectName: "aiProposalCard"
            // !! 不能省：proposal 是空对象时整个表达式会得到 undefined，赋给 bool 会刷告警
            visible: !!(root.proposal && root.proposal.items && root.proposal.items.length > 0)
            Layout.fillWidth: true
            Layout.margins: Theme.spacingMd
            Layout.topMargin: 0
            Layout.bottomMargin: Theme.spacingSm
            Layout.preferredHeight: visible
                                    ? Math.min(240, proposalHeader.implicitHeight + proposalList.contentHeight + proposalFooter.implicitHeight + 3 * Theme.spacingSm)
                                    : 0
            radius: Theme.radius
            color: Theme.bgSurfaceLight
            border.width: 1
            border.color: Theme.border

            property var items: root.proposal && root.proposal.items ? root.proposal.items : []
            property var checked: ({})

            function resetChecked() {
                const next = ({});
                const list = root.proposal && root.proposal.items ? root.proposal.items : [];
                for (let i = 0; i < list.length; i++) {
                    next[i] = true;
                }
                checked = next;
            }

            Connections {
                target: root
                function onProposalChanged() {
                    proposalCard.resetChecked()
                }
            }

            Component.onCompleted: resetChecked()

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: Theme.spacingSm
                spacing: Theme.spacingXs

                RowLayout {
                    id: proposalHeader
                    Layout.fillWidth: true
                    spacing: Theme.spacingXs

                    Text {
                        Layout.fillWidth: true
                        text: root.proposal ? (root.proposal.title || "") : ""
                        color: Theme.textPrimary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fs(12)
                        font.weight: Font.DemiBold
                        elide: Text.ElideRight
                    }
                    Text {
                        text: root.proposal ? (root.proposal.summary || "") : ""
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fs(10)
                    }
                    FButton {
                        objectName: "aiProposalDismiss"
                        compact: true
                        text: qsTr("关闭")
                        onClicked: {
                            root.proposalDismissRequested()
                            if (typeof ai !== "undefined" && ai && ai.dismissProposal)
                                ai.dismissProposal()
                        }
                    }
                }

                ListView {
                    id: proposalList
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    model: proposalCard.items
                    spacing: 2

                    delegate: RowLayout {
                        width: proposalList.width
                        spacing: Theme.spacingXs
                        required property var modelData
                        required property int index

                        FCheckBox {
                            checked: !!proposalCard.checked[index]
                            onToggled: {
                                const next = Object.assign({}, proposalCard.checked);
                                next[index] = checked;
                                proposalCard.checked = next;
                            }
                        }
                        Text {
                            Layout.fillWidth: true
                            text: modelData.name + "  ×" + modelData.runs
                            color: Theme.textPrimary
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.fs(11)
                            elide: Text.ElideRight
                        }
                        Text {
                            text: modelData.note
                                  ? modelData.note
                                  : (modelData.missing_count > 0 ? qsTr("缺 %1").arg(modelData.missing_count) : qsTr("齐"))
                            color: modelData.missing_count > 0 ? Theme.textSecondary : Theme.accentGreen
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.fs(10)
                        }
                    }
                }

                RowLayout {
                    id: proposalFooter
                    Layout.fillWidth: true
                    spacing: Theme.spacingXs

                    Text {
                        Layout.fillWidth: true
                        text: root.proposalNote
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fs(10)
                        elide: Text.ElideRight
                    }
                    FButton {
                        objectName: "aiProposalMultibuy"
                        compact: true
                        text: qsTr("复制 Multibuy")
                        visible: !!(root.proposal && root.proposal.kind === "purchase")
                        onClicked: {
                            root.proposalMultibuyRequested()
                            if (typeof ai !== "undefined" && ai && ai.copyProposalMultibuy)
                                ai.copyProposalMultibuy()
                        }
                    }
                    FButton {
                        objectName: "aiProposalApply"
                        compact: true
                        primary: true
                        text: qsTr("应用")
                        /* 采购提案不可应用：采购清单由计划派生，硬加会造出一份没有计划支撑的待采购 */
                        visible: !root.proposal || root.proposal.kind !== "purchase"
                        enabled: !root.busy && !root.proposalNote
                        onClicked: {
                            const picked = [];
                            for (const key in proposalCard.checked) {
                                if (proposalCard.checked[key])
                                    picked.push(parseInt(key));
                            }
                            root.proposalApplyRequested(picked);
                        }
                    }
                }
            }
        }
    }

    // ═══════════════════════════════════════════════════════════
    //  场景快捷提问栏 + 输入行
    // ═══════════════════════════════════════════════════════════

    Flow {
        id: quickPromptsBar
        objectName: "aiQuickPromptsBar"
        visible: root.configured && !root.busy && !!(root.quickPrompts && root.quickPrompts.length > 0)
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: inputRow.top
        anchors.leftMargin: Theme.spacingMd
        anchors.rightMargin: Theme.spacingMd
        anchors.bottomMargin: visible ? Theme.spacingXs : 0
        spacing: Theme.spacingXs

        Repeater {
            model: root.quickPrompts || []

            Rectangle {
                required property var modelData

                radius: Theme.radiusSmall
                color: Theme.bgSurfaceLight
                border.width: 1
                border.color: Theme.border
                implicitWidth: promptLabel.implicitWidth + 2 * Theme.spacingSm
                implicitHeight: promptLabel.implicitHeight + Theme.spacingXs

                Text {
                    id: promptLabel
                    anchors.centerIn: parent
                    text: parent.modelData
                    color: Theme.textPrimary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fs(10.5)
                }

                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    onClicked: root.sendRequested(parent.modelData)
                }
            }
        }
    }

    RowLayout {
        id: inputRow
        objectName: "aiChatInputRow"
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: statusBar.top
        anchors.leftMargin: Theme.spacingMd
        anchors.rightMargin: Theme.spacingMd
        height: Math.max(32, chatInput.implicitHeight) + 2 * Theme.spacingSm
        spacing: Theme.spacingSm
        // 未配置时整行禁用（含发送）；发送另有一条「空串不发」的判据
        enabled: root.configured

        /* 附图：只在模型勾了「支持图片」时可用。缩略图用本地路径预览，
           真正发出去的是压缩后的 data URL（桥里备好）。 */
        FButton {
            id: attachButton
            objectName: "aiChatAttach"
            Layout.alignment: Qt.AlignVCenter
            compact: true
            text: root.hasPendingImage ? qsTr("换图") : qsTr("附图")
            enabled: root.configured && root.imageSupported && !root.busy
            onClicked: root.attachImageRequested()
        }

        Image {
            id: attachPreview
            objectName: "aiChatAttachPreview"
            Layout.alignment: Qt.AlignVCenter
            visible: root.pendingImagePath !== ""
            source: root.pendingImagePath !== "" ? "file:///" + root.pendingImagePath : ""
            sourceSize.width: 28
            sourceSize.height: 28
            fillMode: Image.PreserveAspectCrop
            width: 28
            height: 28
            MouseArea {
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: root.clearImageRequested()
            }
        }

        Rectangle {
            id: pastedBadge
            objectName: "aiChatPastedBadge"
            Layout.alignment: Qt.AlignVCenter
            visible: root.hasPendingImage && root.pendingImagePath === ""
            radius: Theme.radiusSmall
            color: Theme.bgSurfaceLight
            border.width: 1
            border.color: Theme.accentCyan
            implicitWidth: pastedLabel.implicitWidth + 2 * Theme.spacingSm
            implicitHeight: pastedLabel.implicitHeight + 4

            Text {
                id: pastedLabel
                anchors.centerIn: parent
                text: qsTr("已贴图 ✕")
                color: Theme.accentCyan
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fs(10.5)
            }

            MouseArea {
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: root.clearImageRequested()
            }
        }

        FTextField {
            id: chatInput
            objectName: "aiChatInput"
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignVCenter
            placeholderText: root.busy ? qsTr("正在查询…") : qsTr("再问点什么…")
            Keys.onPressed: event => {
                if ((event.modifiers & Qt.ControlModifier) && event.key === Qt.Key_V
                        && chatInput.activeFocus && root.configured && root.imageSupported) {
                    if (typeof ai !== "undefined" && ai && ai.hasClipboardImage && ai.hasClipboardImage()) {
                        root.pasteImageRequested()
                        event.accepted = true
                    }
                }
            }
            onAccepted: {
                if (!root.busy && chatInput.text.trim() !== "") {
                    root.sendRequested(chatInput.text)
                    root.clearInput()
                }
            }
        }

        FButton {
            id: stopButton
            objectName: "aiChatStop"
            Layout.alignment: Qt.AlignVCenter
            compact: true
            visible: root.busy
            text: qsTr("停止")
            onClicked: {
                root.cancelRequested()
                if (typeof ai !== "undefined" && ai && ai.cancel)
                    ai.cancel()
            }
        }

        FButton {
            id: sendButton
            objectName: "aiChatSend"
            Layout.alignment: Qt.AlignVCenter
            compact: true
            primary: true
            visible: !root.busy
            text: qsTr("发送")
            // 空串不发、计算中不发（重复点只会多烧一次 token）
            enabled: root.configured && !root.busy && chatInput.text.trim() !== ""
            onClicked: {
                root.sendRequested(chatInput.text)
                root.clearInput()
            }
        }
    }

    // ═══════════════════════════════════════════════════════════
    //  底栏：今日用量 · 状态 · 「只读 · 不联网」
    // ═══════════════════════════════════════════════════════════

    Item {
        id: statusBar
        objectName: "aiChatStatusBar"
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.bottomMargin: root.border.width
        height: Math.max(22, Theme.fs(11) + 10)

        Rectangle {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            height: 1
            color: Theme.border
        }

        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: Theme.spacingMd
            anchors.rightMargin: Theme.spacingMd
            spacing: Theme.spacingSm

            Text {
                objectName: "aiChatUsage"
                Layout.alignment: Qt.AlignVCenter
                visible: text !== ""
                text: root.usageText
                color: Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fs(11)
                elide: Text.ElideRight
            }

            /* 状态行：正在查什么工具 / 第几轮 / 失败原因。空串时不占位。 */
            Text {
                objectName: "aiChatStatus"
                Layout.fillWidth: true
                Layout.alignment: Qt.AlignVCenter
                visible: text !== ""
                text: root.statusText
                // 不用 accent 作文字色（ui-blueprint 配色不变量）：忙碌时提亮到正文色
                color: root.busy ? Theme.textPrimary : Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fs(11)
                elide: Text.ElideRight
            }

            //: 这一条是产品承诺，不是我随口加的：AI 层不直连 ESI（ai-plan 7.5）
            Text {
                objectName: "aiChatReadOnly"
                Layout.alignment: Qt.AlignVCenter
                text: qsTr("不直连 ESI · 写入需确认")
                color: Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fs(11)
            }
        }
    }

    /* 打开时把焦点交给输入框（已配置的话）—— 不用点两下才能打字。 */
    onOpenedChanged: {
        if (root.opened && root.configured)
            chatInput.forceActiveFocus()
    }
}
