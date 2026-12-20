import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Effects
import "../components"

// AI 对话浮层 / 右侧停靠栏：支持增量 QAbstractListModel、多会话、实时工具进度、
// 可点击证据芯片、@实体上下文胶囊、可微调提案卡片与智能自动滚动。
Rectangle {
    id: root

    // ── 公开属性（向后兼容旧测试 + 新增能力）───────────────────
    property bool opened: false
    property bool configured: false
    property bool imageSupported: false
    property string pendingImagePath: ""
    property bool hasPendingImage: (typeof ai !== "undefined" && ai && ai.hasPendingImage !== undefined)
                                   ? ai.hasPendingImage
                                   : (pendingImagePath !== "")
    property var quickPrompts: (typeof ai !== "undefined" && ai && ai.quickPrompts !== undefined)
                               ? ai.quickPrompts
                               : []
    property var proposal: ({})
    property string proposalNote: ""
    property bool canUndoProposal: false
    property bool busy: false
    property string statusText: ""
    property string usageText: ""
    property string contextTokensText: ""
    property real contextUsageRatio: 0.0
    property bool contextCompacted: false
    property bool suggestNewSession: false
    property string contextBannerText: ""
    property var messages: []
    //: 可选 QAbstractListModel（绑定后流式刷新 O(1)，未绑定时回落 root.messages）
    property var messageModel: null
    property var contextPills: []
    property var contextPillsModel: null
    property var sessionsModel: null
    property var sessions: []
    property string activeSessionId: ""

    // ── 公开方法 ─────────────────────────────────────────────
    function appendMessage(m) {
        if (!m)
            return
        root.messages = (root.messages || []).concat([m])
    }

    function clearInput() {
        chatInput.text = ""
    }

    property bool _scrollPending: false

    function scrollToBottom() {
        if (!root.opened)
            return
        messageList.autoFollow = true
        scheduleScrollToBottom()
    }

    function scheduleScrollToBottom() {
        if (!root.opened || root._scrollPending)
            return
        root._scrollPending = true
        Qt.callLater(function() {
            root._scrollPending = false
            if (root.opened && messageList.autoFollow && messageList.count > 0)
                messageList.positionViewAtEnd()
        })
    }

    // 安全的非递归 Markdown→扁平 HTML 渲染：规避 Qt 6 TextEdit.MarkdownText
    // 在 QTextTable / 嵌套列表布局时触发 QQuickTextEdit::updateSize 无限递归卡死主线程
    function _escapeHtml(str) {
        return String(str || "")
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
    }

    function _renderInlineMarkdown(escapedLine) {
        let s = escapedLine
        s = s.replace(/`([^`]+)`/g, '<span style="font-family:monospace;background-color:#232833;"> $1 </span>')
        s = s.replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>")
        s = s.replace(/__([^_]+)__/g, "<b>$1</b>")
        s = s.replace(/(^|[^*])\*([^*\n]+)\*(?!\*)/g, "$1<i>$2</i>")
        return s
    }

    function renderSafeMarkdownHtml(raw) {
        const src = String(raw || "")
        if (!src)
            return ""
        const lines = src.replace(/\r\n/g, "\n").split("\n")
        const out = []
        let inCode = false
        for (let i = 0; i < lines.length; ++i) {
            const line = lines[i]
            if (/^\s*```/.test(line)) {
                inCode = !inCode
                continue
            }
            if (inCode) {
                out.push('<span style="font-family:monospace;color:' + Theme.textSecondary + ';">' + _escapeHtml(line) + "</span>")
                continue
            }
            const trimmed = line.trim()
            if (/^[-*_]{3,}$/.test(trimmed)) {
                out.push('<span style="color:' + Theme.border + ';">────────────────</span>')
                continue
            }
            const hMatch = line.match(/^\s*(#{1,4})\s+(.+)$/)
            if (hMatch) {
                out.push("<b>" + _renderInlineMarkdown(_escapeHtml(hMatch[2])) + "</b>")
                continue
            }
            const bMatch = line.match(/^(\s*)[-*+]\s+(.+)$/)
            if (bMatch) {
                const indent = bMatch[1].length >= 2 ? "&nbsp;&nbsp;&nbsp;&nbsp;" : ""
                out.push(indent + "• " + _renderInlineMarkdown(_escapeHtml(bMatch[2])))
                continue
            }
            // Markdown 表格按扁平行输出，坚决不生成 <table> 以避免 QTextTable 布局死循环
            out.push(_renderInlineMarkdown(_escapeHtml(line)))
        }
        return out.join("<br/>")
    }

    // ── 信号 ─────────────────────────────────────────────────
    signal sendRequested(string text)
    signal clearRequested()
    signal settingsRequested()
    signal closeRequested()
    signal proposalApplyRequested(var indices)
    signal proposalApplyWithOverridesRequested(var indices, var overrides)
    signal proposalUndoRequested()
    signal proposalDismissRequested()
    signal proposalMultibuyRequested()
    signal cancelRequested()
    signal pasteImageRequested()
    signal attachImageRequested()
    signal clearImageRequested()
    signal evidenceClicked(string toolName)
    signal removeContextPillRequested(int index)
    signal regenerateRequested()
    signal copyMessageRequested(int index)
    signal newSessionRequested()
    signal switchSessionRequested(string sessionId)
    signal deleteSessionRequested(string sessionId)
    signal compactContextRequested()
    signal dismissContextBannerRequested()
    signal exportMarkdownRequested()
    signal navigateRequested(string pageKey)

    // ── 几何 ─────────────────────────────────────────────────
    readonly property int baseWidth: 420
    readonly property int baseHeight: 520
    property bool docked: false

    implicitWidth: Math.round(root.baseWidth * Theme.fontScale)
    implicitHeight: Math.round(root.baseHeight * Theme.fontScale)
    width: root.docked && parent ? parent.width : root.implicitWidth
    height: root.docked && parent ? parent.height : root.implicitHeight
    radius: root.docked ? 0 : 12
    color: root.docked ? Theme.bgSurface : Theme.bgDark
    border.width: 1
    border.color: Theme.border

    visible: root.opened
    opacity: root.opened ? 1.0 : 0.0
    onOpenedChanged: {
        if (opened && Theme.isRhine && !Theme.reducedMotion)
            rhineScanAnim.restart()
    }

    Behavior on opacity {
        NumberAnimation {
            duration: Theme.reducedMotion ? 0 : Theme.durationFast
            easing.type: Easing.OutCubic
        }
    }

    layer.enabled: !root.docked
    layer.effect: MultiEffect {
        shadowEnabled: true
        shadowBlur: Theme.elevationBlur(4)
        shadowVerticalOffset: Theme.elevationOffset(4)
        shadowColor: Qt.rgba(0, 0, 0, Theme.elevationAlpha(4))
        autoPaddingEnabled: true
    }

    // 莱茵生命打开时的激光扫描线（仅莱茵主题，不拦截鼠标）
    Rectangle {
        id: rhineScanLine
        z: 90
        anchors.left: parent.left
        anchors.right: parent.right
        y: -height
        height: 24
        opacity: 0
        visible: Theme.isRhine && opacity > 0.01
        gradient: Gradient {
            GradientStop { position: 0.0; color: "transparent" }
            GradientStop { position: 0.78; color: Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, 0.24) }
            GradientStop { position: 1.0; color: Theme.primary }
        }

        ParallelAnimation {
            id: rhineScanAnim
            NumberAnimation {
                target: rhineScanLine
                property: "y"
                from: -rhineScanLine.height
                to: root.height
                duration: 420
                easing.type: Easing.OutCubic
            }
            SequentialAnimation {
                NumberAnimation { target: rhineScanLine; property: "opacity"; from: 0.0; to: 0.85; duration: 80 }
                NumberAnimation { target: rhineScanLine; property: "opacity"; to: 0.0; duration: 340 }
            }
        }
    }

    // ═══════════════════════════════════════════════════════════
    Keys.onEscapePressed: root.closeRequested()

    //  标题行（多会话 + 新建 + 导出 + 清空 + 设置 + 关闭）
    // ═══════════════════════════════════════════════════════════

    Rectangle {
        id: header
        objectName: "aiChatHeader"
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.topMargin: root.border.width
        height: Math.max(36, Math.round(38 * Theme.fontScale))
        color: Theme.bgSurface
        topLeftRadius: Math.max(0, root.radius - root.border.width)
        topRightRadius: Math.max(0, root.radius - root.border.width)

        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: Theme.spacingMd
            anchors.rightMargin: Theme.spacingSm
            spacing: Theme.spacingXs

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

            Rectangle {
                id: readOnlyBadge
                objectName: "aiChatReadOnlyBadge"
                visible: root.width >= Math.round(390 * Theme.fontScale)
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
                    text: qsTr("本地只读 · 写入需确认")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fs(10)
                }
            }

            Item { Layout.fillWidth: true }

            ShellIconButton {
                objectName: "aiChatNewSession"
                Layout.alignment: Qt.AlignVCenter
                visible: root.configured
                icon: "plus"
                tooltip: qsTr("新建会话")
                tint: Theme.textSecondary
                onClicked: root.newSessionRequested()
            }

            ShellIconButton {
                objectName: "aiChatExportMd"
                Layout.alignment: Qt.AlignVCenter
                visible: root.configured && messageList.count > 0
                icon: "clipboard-text"
                tooltip: qsTr("复制为 Markdown")
                tint: Theme.textSecondary
                onClicked: root.exportMarkdownRequested()
            }

            ShellIconButton {
                objectName: "aiChatClear"
                Layout.alignment: Qt.AlignVCenter
                icon: "trash"
                tooltip: qsTr("清空当前会话")
                tint: Theme.textSecondary
                onClicked: root.clearRequested()
            }

            ShellIconButton {
                objectName: "aiChatSettings"
                Layout.alignment: Qt.AlignVCenter
                icon: "gear-six"
                tooltip: qsTr("AI 设置")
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

        Rectangle {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            height: 1
            color: Theme.border
        }
    }

    // ── 多会话切换条（有 2 个及以上会话时显示）──
    Rectangle {
        id: sessionBar
        visible: root.configured && ((root.sessionsModel ? root.sessionsModel.count : (root.sessions ? root.sessions.length : 0)) > 1)
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: header.bottom
        height: visible ? Math.max(28, Math.round(30 * Theme.fontScale)) : 0
        color: Theme.bgSurface

        ListView {
            anchors.fill: parent
            anchors.leftMargin: Theme.spacingSm
            anchors.rightMargin: Theme.spacingSm
            orientation: ListView.Horizontal
            spacing: Theme.spacingXs
            clip: true
            model: root.sessionsModel || root.sessions || []

            delegate: Rectangle {
                required property var modelData
                anchors.verticalCenter: parent.verticalCenter
                height: Math.round(22 * Theme.fontScale)
                width: Math.min(148, sessionTabText.implicitWidth + 32)
                radius: Theme.radiusSmall
                color: modelData.active ? Theme.bgSurfaceLight : "transparent"
                border.width: modelData.active ? 1 : 0
                border.color: Theme.accentCyan

                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    onClicked: {
                        const sid = modelData ? String(modelData.id || "") : ""
                        if (!modelData.active && sid)
                            Qt.callLater(function() { root.switchSessionRequested(sid) })
                    }
                }

                Text {
                    id: sessionTabText
                    anchors.left: parent.left
                    anchors.right: sessionDelBtn.left
                    anchors.verticalCenter: parent.verticalCenter
                    anchors.leftMargin: 8
                    anchors.rightMargin: 2
                    text: modelData.title || qsTr("新对话")
                    color: modelData.active ? Theme.textBright : Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fs(10.5)
                    elide: Text.ElideRight
                }

                Text {
                    id: sessionDelBtn
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    anchors.rightMargin: 5
                    width: 14
                    text: "×"
                    color: delTabMouse.containsMouse ? Theme.danger : Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fs(11)
                    horizontalAlignment: Text.AlignHCenter

                    MouseArea {
                        id: delTabMouse
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            const sid = modelData ? String(modelData.id || "") : ""
                            if (sid)
                                Qt.callLater(function() { root.deleteSessionRequested(sid) })
                        }
                    }
                }
            }
        }

        Rectangle {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            height: 1
            color: Theme.border
        }
    }

    // ═══════════════════════════════════════════════════════════
    //  消息区 + 提案卡片
    // ═══════════════════════════════════════════════════════════

    ColumnLayout {
        id: body
        objectName: "aiChatBody"
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: sessionBar.visible ? sessionBar.bottom : header.bottom
        anchors.bottom: contextPillsBar.visible
                        ? contextPillsBar.top
                        : (contextBanner.visible
                           ? contextBanner.top
                           : (quickPromptsBar.visible ? quickPromptsBar.top : inputRow.top))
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
                // 面板关闭时不绑定 model，避免启动期 width=0 时孵化历史消息委托
                model: root.opened ? (root.messageModel ? root.messageModel : root.messages) : null
                boundsBehavior: Flickable.StopAtBounds

                // 智能自动滚动：用户在底部时跟随流式文本，上翻阅读历史时不抢滚动条
                property bool autoFollow: true

                ScrollBar.vertical: ScrollBar {
                    policy: ScrollBar.AsNeeded
                }

                onMovementEnded: {
                    autoFollow = atYEnd || (contentHeight <= height)
                }
                onContentYChanged: {
                    if (dragging || flicking)
                        autoFollow = atYEnd || (contentHeight <= height)
                }
                onCountChanged: {
                    if (root.opened && autoFollow)
                        root.scrollToBottom()
                }
                onContentHeightChanged: {
                    if (root.opened && autoFollow)
                        root.scheduleScrollToBottom()
                }

                delegate: Item {
                    id: messageRow

                    required property int index
                    required property var modelData

                    readonly property string msgRole: (modelData && modelData.role) ? String(modelData.role) : "user"
                    readonly property string msgText: (modelData && modelData.text) ? String(modelData.text) : ""
                    readonly property string msgMeta: (modelData && modelData.meta) ? String(modelData.meta) : ""
                    readonly property string msgReasoning: (modelData && modelData.reasoning) ? String(modelData.reasoning) : ""
                    readonly property var evidenceItems: {
                        const raw = (modelData && modelData.evidence) ? modelData.evidence : [];
                        const seen = ({});
                        const out = [];
                        for (let i = 0; i < raw.length; ++i) {
                            const key = String(raw[i] || "");
                            if (key && !seen[key]) {
                                seen[key] = true;
                                out.push(key);
                            }
                        }
                        return out;
                    }
                    readonly property var stepItems: (modelData && modelData.tool_steps) ? modelData.tool_steps : []
                    readonly property bool isUser: msgRole === "user"
                    readonly property bool isPending: !!(modelData && modelData.pending)
                    readonly property bool isFailed: !!(modelData && modelData.failed)

                    width: messageList.width
                    height: bubble.height

                    Rectangle {
                        id: bubble
                        anchors.left: parent.left
                        anchors.leftMargin: messageRow.isUser ? Math.round(40 * Theme.fontScale) : 0
                        anchors.right: parent.right
                        anchors.rightMargin: messageRow.isUser ? Math.round(10 * Theme.fontScale) : Math.round(18 * Theme.fontScale)
                        height: bubbleContent.implicitHeight + 2 * Theme.spacingSm
                        radius: Theme.radiusSmall + 2
                        color: messageRow.isUser ? Theme.bgSurfaceLight : Theme.bgSurface
                        border.width: 1
                        border.color: messageRow.isFailed ? Theme.accentRed : Theme.border

                        Rectangle {
                            id: bubbleAccent
                            visible: !messageRow.isUser
                            anchors.left: parent.left
                            anchors.top: parent.top
                            anchors.bottom: parent.bottom
                            width: 3
                            topLeftRadius: bubble.radius
                            bottomLeftRadius: bubble.radius
                            color: messageRow.isFailed
                                   ? Theme.accentRed
                                   : (messageRow.isPending ? Theme.accentYellow : Theme.accentPurple)
                        }

                        ColumnLayout {
                            id: bubbleContent
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.top: parent.top
                            anchors.leftMargin: (messageRow.isUser ? 0 : bubbleAccent.width) + Theme.spacingSm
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

                                Text {
                                    objectName: "aiChatMessageMeta" + messageRow.index
                                    Layout.fillWidth: true
                                    visible: text !== ""
                                    text: messageRow.msgMeta
                                    color: Theme.textSecondary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: Theme.fs(10.5)
                                    elide: Text.ElideRight
                                }

                                FButton {
                                    id: regenBubbleButton
                                    objectName: "aiChatRegenerate" + messageRow.index
                                    compact: true
                                    visible: !messageRow.isUser
                                             && !messageRow.isPending
                                             && !root.busy
                                             && messageRow.index === messageList.count - 1
                                    text: qsTr("重试")
                                    onClicked: root.regenerateRequested()
                                }

                                FButton {
                                    id: copyBubbleButton
                                    objectName: "aiChatCopy" + messageRow.index
                                    compact: true
                                    visible: !messageRow.isUser
                                             && !messageRow.isPending
                                             && messageRow.msgText !== ""
                                    text: copied ? qsTr("已复制") : qsTr("复制")
                                    property bool copied: false

                                    Timer {
                                        id: copyResetTimer
                                        interval: 1500
                                        onTriggered: copyBubbleButton.copied = false
                                    }

                                    onClicked: {
                                        root.copyMessageRequested(messageRow.index)
                                        if (typeof ai === "undefined" || !ai || !ai.copyMessage) {
                                            messageTextEdit.selectAll()
                                            messageTextEdit.copy()
                                            messageTextEdit.deselect()
                                        }
                                        copied = true
                                        copyResetTimer.restart()
                                    }
                                }
                            }

                            // 实时工具执行轨迹（running / ok / error）
                            Flow {
                                Layout.fillWidth: true
                                visible: messageRow.stepItems && messageRow.stepItems.length > 0
                                spacing: 4

                                Repeater {
                                    model: messageRow.stepItems || []
                                    delegate: Rectangle {
                                        required property var modelData
                                        readonly property bool clickable: modelData.status !== "running" && !!modelData.name
                                        radius: Theme.radiusSmall
                                        color: (clickable && stepMa.containsMouse) ? Theme.bgSurfaceLight : Theme.bgSurface
                                        border.width: 1
                                        border.color: modelData.status === "error"
                                                      ? Theme.accentRed
                                                      : (modelData.status === "running"
                                                         ? Theme.accentYellow
                                                         : (stepMa.containsMouse ? Theme.accentCyan : Theme.border))
                                        implicitWidth: stepLabel.implicitWidth + 12
                                        implicitHeight: stepLabel.implicitHeight + 4
                                        clip: true

                                        // 莱茵实验室采样扫描条（工具执行中循环扫掠）
                                        Rectangle {
                                            id: stepSweep
                                            visible: Theme.isRhine && modelData.status === "running"
                                            anchors.bottom: parent.bottom
                                            width: Math.max(18, parent.width * 0.45)
                                            height: 2
                                            x: -width
                                            color: Theme.primary

                                            NumberAnimation on x {
                                                running: stepSweep.visible && root.visible && !Theme.reducedMotion
                                                loops: Animation.Infinite
                                                from: -stepSweep.width
                                                to: stepSweep.parent.width
                                                duration: 900
                                                easing.type: Easing.InOutQuad
                                            }
                                        }

                                        Text {
                                            id: stepLabel
                                            anchors.centerIn: parent
                                            text: (modelData.status === "running" ? "◌ " : (modelData.status === "error" ? "✕ " : "✓ "))
                                                  + modelData.name
                                                  + (modelData.duration_ms > 0 ? (" · " + modelData.duration_ms + "ms") : "")
                                            color: (clickable && stepMa.containsMouse) ? Theme.accentCyan : Theme.textSecondary
                                            font.family: Theme.fontFamily
                                            font.pixelSize: Theme.fs(10)
                                        }

                                        MouseArea {
                                            id: stepMa
                                            anchors.fill: parent
                                            enabled: parent.clickable
                                            hoverEnabled: true
                                            cursorShape: parent.clickable ? Qt.PointingHandCursor : Qt.ArrowCursor
                                            onClicked: root.evidenceClicked(String(parent.modelData.name))
                                        }
                                    }
                                }
                            }

                            // 思考过程（默认折叠，点标题展开）
                            ColumnLayout {
                                Layout.fillWidth: true
                                visible: messageRow.msgReasoning !== ""
                                spacing: 2

                                property bool shown: false

                                Text {
                                    objectName: "aiChatReasoningToggle" + messageRow.index
                                    text: (parent.shown ? "− " : "+ ") + qsTr("思考过程（%1 字）").arg(messageRow.msgReasoning.length)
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
                                    text: messageRow.msgReasoning
                                    color: Theme.textSecondary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: Theme.fs(11)
                                    wrapMode: Text.WordWrap
                                    lineHeight: 1.35
                                }
                            }

                            // 正文（安全扁平富文本渲染 + 鼠标划选复制；规避 Qt 6 MarkdownText 递归布局死循环）
                            TextEdit {
                                id: messageTextEdit
                                objectName: "aiChatMessageText" + messageRow.index
                                Layout.fillWidth: true
                                readonly property bool useRich: !messageRow.isUser && messageRow.msgText.length > 0 && messageRow.msgText.length <= 25000
                                visible: messageRow.msgText !== "" && root.opened
                                readOnly: true
                                selectByMouse: true
                                textFormat: useRich ? TextEdit.RichText : TextEdit.PlainText
                                text: useRich ? root.renderSafeMarkdownHtml(messageRow.msgText) : messageRow.msgText
                                color: Theme.textPrimary
                                selectionColor: Theme.accentCyan
                                selectedTextColor: Theme.bgDark
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.fs(12)
                                wrapMode: TextEdit.WrapAtWordBoundaryOrAnywhere
                            }

                            // 可点击证据芯片：点击直跳对应业务页面
                            Flow {
                                objectName: "aiChatEvidence" + messageRow.index
                                Layout.fillWidth: true
                                visible: (!messageRow.stepItems || messageRow.stepItems.length === 0) && messageRow.evidenceItems && messageRow.evidenceItems.length > 0
                                spacing: Theme.spacingXs

                                Repeater {
                                    model: messageRow.evidenceItems

                                    Rectangle {
                                        required property var modelData
                                        radius: Theme.radiusSmall
                                        color: chipMa.containsMouse ? Theme.bgSurface : Theme.bgSurfaceLight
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

                                        MouseArea {
                                            id: chipMa
                                            anchors.fill: parent
                                            hoverEnabled: true
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: root.evidenceClicked(String(parent.modelData))
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }

            // 回到底部悬浮胶囊（用户上翻历史时出现）
            Rectangle {
                objectName: "aiChatScrollBottom"
                visible: root.configured && !messageList.autoFollow && messageList.contentHeight > messageList.height + 24
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                anchors.margins: Theme.spacingMd
                radius: 12
                color: Theme.bgSurfaceLight
                border.width: 1
                border.color: Theme.accentCyan
                implicitWidth: scrollBottomLbl.implicitWidth + 16
                implicitHeight: scrollBottomLbl.implicitHeight + 8

                Text {
                    id: scrollBottomLbl
                    anchors.centerIn: parent
                    text: qsTr("↓ 回到底部")
                    color: Theme.accentCyan
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fs(10.5)
                }

                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    onClicked: root.scrollToBottom()
                }
            }

            // 空态引导
            Text {
                objectName: "aiChatEmpty"
                anchors.centerIn: parent
                width: Math.max(120, parent.width - 2 * Theme.spacingLg)
                visible: root.configured && messageList.count === 0
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.WordWrap
                text: qsTr("查询库存、蓝图、排产、化矿或行情；写入操作需手动确认。\nCtrl+/ 开关 · Esc 关闭")
                color: Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fs(12)
            }

            // 未配置引导
            Column {
                id: unconfiguredPane
                objectName: "aiChatUnconfigured"
                anchors.centerIn: parent
                width: Math.min(parent.width - 2 * Theme.spacingLg,
                                Math.round(280 * Theme.fontScale))
                spacing: Theme.spacingMd
                visible: !root.configured

                Text {
                    objectName: "aiChatUnconfiguredText"
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                    text: qsTr("请先配置 API Key 或本地模型")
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

        // ── 计划 / 采购 / 关注提案卡片（支持轮次微调 + 应用 + 撤销 + 跳转）──
        Rectangle {
            id: proposalCard
            objectName: "aiProposalCard"
            visible: !!(root.proposal && root.proposal.items && root.proposal.items.length > 0)
            Layout.fillWidth: true
            Layout.margins: Theme.spacingMd
            Layout.topMargin: 0
            Layout.bottomMargin: Theme.spacingSm
            Layout.preferredHeight: visible
                                    ? Math.min(250, proposalHeader.implicitHeight + proposalList.contentHeight + proposalFooter.implicitHeight + 3 * Theme.spacingSm)
                                    : 0
            radius: Theme.radius
            color: Theme.bgSurfaceLight
            border.width: 1
            border.color: Theme.border

            property var items: root.proposal && root.proposal.items ? root.proposal.items : []
            property var checked: ({})
            property var runOverrides: ({})

            function resetChecked() {
                const next = ({});
                const list = root.proposal && root.proposal.items ? root.proposal.items : [];
                for (let i = 0; i < list.length; i++) {
                    next[i] = true;
                }
                checked = next;
                runOverrides = ({});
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
                        onClicked: root.proposalDismissRequested()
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

                        readonly property int curRuns: proposalCard.runOverrides[index] !== undefined
                                                       ? proposalCard.runOverrides[index]
                                                       : (modelData.runs || 1)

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
                            text: modelData.name + (root.proposal && root.proposal.kind === "watchlist" ? "" : ("  ×" + curRuns))
                            color: Theme.textPrimary
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.fs(11)
                            elide: Text.ElideRight
                        }
                        // build 提案支持卡片内快速微调轮次
                        FButton {
                            visible: root.proposal && root.proposal.kind === "build" && !root.proposalNote
                            compact: true
                            text: "−"
                            enabled: curRuns > 1
                            onClicked: {
                                const next = Object.assign({}, proposalCard.runOverrides);
                                next[index] = Math.max(1, curRuns - 1);
                                proposalCard.runOverrides = next;
                            }
                        }
                        FButton {
                            visible: root.proposal && root.proposal.kind === "build" && !root.proposalNote
                            compact: true
                            text: "+"
                            onClicked: {
                                const next = Object.assign({}, proposalCard.runOverrides);
                                next[index] = curRuns + 1;
                                proposalCard.runOverrides = next;
                            }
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
                        objectName: "aiProposalUndo"
                        compact: true
                        visible: root.canUndoProposal
                        text: qsTr("撤销")
                        onClicked: root.proposalUndoRequested()
                    }
                    FButton {
                        objectName: "aiProposalJump"
                        compact: true
                        visible: root.canUndoProposal
                        text: qsTr("前往查看")
                        onClicked: root.navigateRequested(root.proposal && root.proposal.kind === "watchlist" ? "watchlist" : "industry")
                    }
                    FButton {
                        objectName: "aiProposalMultibuy"
                        compact: true
                        text: qsTr("复制 Multibuy")
                        visible: !!(root.proposal && root.proposal.kind === "purchase")
                        onClicked: root.proposalMultibuyRequested()
                    }
                    FButton {
                        objectName: "aiProposalApply"
                        compact: true
                        primary: true
                        text: qsTr("应用")
                        visible: !root.proposal || root.proposal.kind !== "purchase"
                        enabled: !root.busy && !root.proposalNote
                        onClicked: {
                            const picked = [];
                            const ov = ({});
                            let hasOv = false;
                            for (const key in proposalCard.checked) {
                                if (proposalCard.checked[key]) {
                                    const idx = parseInt(key, 10);
                                    picked.push(idx);
                                    if (proposalCard.runOverrides[idx] !== undefined) {
                                        ov[String(idx)] = { "runs": proposalCard.runOverrides[idx] };
                                        hasOv = true;
                                    }
                                }
                            }
                            if (hasOv)
                                root.proposalApplyWithOverridesRequested(picked, ov);
                            else
                                root.proposalApplyRequested(picked);
                        }
                    }
                }
            }
        }
    }

    // ── @ 实体上下文胶囊栏 ──
    Flow {
        id: contextPillsBar
        objectName: "aiContextPillsBar"
        visible: root.configured && ((root.contextPillsModel ? root.contextPillsModel.count : (root.contextPills ? root.contextPills.length : 0)) > 0)
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: contextBanner.visible ? contextBanner.top : (quickPromptsBar.visible ? quickPromptsBar.top : inputRow.top)
        anchors.leftMargin: Theme.spacingMd
        anchors.rightMargin: Theme.spacingMd
        anchors.bottomMargin: visible ? Theme.spacingXs : 0
        spacing: Theme.spacingXs

        Repeater {
            model: root.contextPillsModel || root.contextPills || []

            Rectangle {
                required property var modelData
                required property int index
                radius: Theme.radiusSmall
                color: Theme.bgSurfaceLight
                border.width: 1
                border.color: Theme.accentPurple
                implicitWidth: pillLbl.implicitWidth + 16
                implicitHeight: pillLbl.implicitHeight + 4

                Text {
                    id: pillLbl
                    anchors.centerIn: parent
                    text: "@" + (modelData.label || "") + " ✕"
                    color: Theme.textPrimary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fs(10.5)
                }

                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    onClicked: {
                        var pillIdx = index;
                        Qt.callLater(function () {
                            root.removeContextPillRequested(pillIdx);
                        });
                    }
                }
            }
        }
    }

    // ═══════════════════════════════════════════════════════════
    //  场景快捷提问栏 + 输入行
    // ═══════════════════════════════════════════════════════════

    // ── 上下文过长 / 已压缩提示条（引导新开会话或一键压缩省 Token）──
    Rectangle {
        id: contextBanner
        objectName: "aiContextBanner"
        visible: root.configured && root.suggestNewSession && root.contextBannerText !== ""
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: quickPromptsBar.visible ? quickPromptsBar.top : inputRow.top
        anchors.leftMargin: Theme.spacingMd
        anchors.rightMargin: Theme.spacingMd
        anchors.bottomMargin: visible ? Theme.spacingXs : 0
        height: visible ? Math.max(30, bannerRow.implicitHeight + 10) : 0
        radius: Theme.radiusSmall
        color: Theme.bgSurfaceLight
        border.width: 1
        border.color: root.contextCompacted ? Theme.accentCyan : Theme.accentOrange

        RowLayout {
            id: bannerRow
            anchors.fill: parent
            anchors.leftMargin: Theme.spacingSm
            anchors.rightMargin: Theme.spacingXs
            spacing: Theme.spacingXs

            Text {
                Layout.fillWidth: true
                text: root.contextBannerText
                color: Theme.textPrimary
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fs(10.5)
                wrapMode: Text.WordWrap
            }

            FButton {
                objectName: "aiBannerCompactBtn"
                compact: true
                visible: !root.contextCompacted && !root.busy && messageList.count > 6
                text: qsTr("压缩")
                onClicked: root.compactContextRequested()
            }

            FButton {
                objectName: "aiBannerNewSessionBtn"
                compact: true
                primary: true
                text: qsTr("新开会话")
                onClicked: root.newSessionRequested()
            }

            Text {
                text: "✕"
                color: dismissBannerMouse.containsMouse ? Theme.textBright : Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fs(10.5)
                Layout.leftMargin: 2
                Layout.rightMargin: 2

                MouseArea {
                    id: dismissBannerMouse
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: root.dismissContextBannerRequested()
                }
            }
        }
    }

    Flow {
        id: quickPromptsBar
        objectName: "aiQuickPromptsBar"
        visible: root.configured && !root.busy && messageList.count === 0 && !!(root.quickPrompts && root.quickPrompts.length > 0)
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
        enabled: root.configured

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
            placeholderText: root.busy ? qsTr("正在查询…") : qsTr("问点什么…（Enter 发送）")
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
            onClicked: root.cancelRequested()
        }

        FButton {
            id: sendButton
            objectName: "aiChatSend"
            Layout.alignment: Qt.AlignVCenter
            compact: true
            primary: true
            visible: !root.busy
            text: qsTr("发送")
            enabled: root.configured && !root.busy && chatInput.text.trim() !== ""
            onClicked: {
                root.sendRequested(chatInput.text)
                root.clearInput()
            }
        }
    }

    // ═══════════════════════════════════════════════════════════
    //  底栏：今日用量 · 状态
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
                objectName: "aiChatStatus"
                Layout.fillWidth: true
                text: root.statusText
                color: Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fs(10.5)
                elide: Text.ElideRight
            }

            Text {
                objectName: "aiChatContextTokens"
                visible: root.contextTokensText !== ""
                text: root.contextTokensText
                color: root.contextUsageRatio >= 0.75
                       ? Theme.accentOrange
                       : (root.contextCompacted ? Theme.accentCyan : Theme.textSecondary)
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fs(10.5)
            }

            Text {
                objectName: "aiChatUsage"
                text: root.usageText
                color: Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fs(10.5)
            }
        }
    }
}
