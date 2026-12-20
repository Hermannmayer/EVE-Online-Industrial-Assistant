import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../components"

/* AI 投资建议页（Phase 2 #14）。
 * 默认不自动消耗 token：仅当用户点击「生成 AI 市场研判」或快捷追问按钮时调用 AI 桥。
 * 永远带免责声明。禁用 Canvas、Theme.fs()、FSection、delegate 内 TapHandler。
 */
Item {
    id: root

    property var pulse: typeof pulseBridge !== "undefined" ? pulseBridge : null
    readonly property var aiObj: typeof ai !== "undefined" ? ai : null

    property int pad: Theme.spacingSm
    property int fntBase: Math.round(12 * Theme.fontScale)
    property int fntSmall: Math.round(11 * Theme.fontScale)
    clip: true
    property string scope: "market"   // "market" | "watchlist" | "inventory"

    readonly property var _inTabQaItems: (root.aiObj && root.aiObj.inTabQaItems) ? root.aiObj.inTabQaItems : []
    readonly property bool _inTabQaBusy: (root.aiObj && root.aiObj.inTabQaBusy) ? true : false
    readonly property string _inTabQaQuestion: (root.aiObj && root.aiObj.inTabQaQuestion) ? String(root.aiObj.inTabQaQuestion) : ""

    // 页内 Q&A 实时耗时秒表
    property int _qaElapsedSec: 0
    on_InTabQaBusyChanged: {
        if (root._inTabQaBusy)
            root._qaElapsedSec = 0
    }
    Timer {
        id: inTabQaTimer
        interval: 1000
        repeat: true
        running: root._inTabQaBusy
        onTriggered: root._qaElapsedSec += 1
    }

    readonly property int _aiAlertCount: (root.pulse && root.pulse.aiAlertCount > 0) ? Number(root.pulse.aiAlertCount) : 0
    readonly property string _aiAlertSummary: (root.pulse && root.pulse.aiAlertSummary) ? String(root.pulse.aiAlertSummary) : ""
    readonly property var _aiAlertTriggers: (root.pulse && root.pulse.aiAlertTriggers) ? root.pulse.aiAlertTriggers : []

    readonly property string _scopeLabel: {
        if (root.scope === "watchlist") return qsTr("我的关注")
        if (root.scope === "inventory") return qsTr("我的机库与产线")
        return qsTr("综合大盘")
    }

    readonly property string _scopePreviewText: {
        if (root.scope === "watchlist") {
            const cnt = (root.pulse && root.pulse.watchedIds) ? root.pulse.watchedIds.length : 0
            return qsTr("当前研判范围：我的关注（已关注 %1 项物品）—— 点击「生成 AI 市场研判」将聚焦你的关注标的给进出货时机。").arg(cnt)
        }
        if (root.scope === "inventory") {
            const alerts = (root.pulse && root.pulse.affectedAlerts) ? root.pulse.affectedAlerts.length : 0
            const plans = (root.pulse && root.pulse.planCostImpacts) ? root.pulse.planCostImpacts.length : 0
            return qsTr("当前研判范围：我的机库与产线（受影响物料预警 %1 条 · 制造计划成本追踪 %2 条）—— 将针对你的库存与产线生成清仓/补料建议。").arg(alerts).arg(plans)
        }
        const sectors = (root.pulse && root.pulse.macroSectors) ? root.pulse.macroSectors.length : 0
        const chains = (root.pulse && root.pulse.dynamicChains) ? root.pulse.dynamicChains.length : 0
        return qsTr("当前研判范围：综合大盘（%1 大宏观板块 · %2 条核心产业链 · PLEX/脑浆 · LP 商店）—— 全面扫描全市场机会与风险。").arg(sectors).arg(chains)
    }
    property string profileCapital: "10-50b"      // "lt10b" | "10-50b" | "50-200b" | "gt200b"
    property string profileFocus: "manufacturing" // "manufacturing" | "faction_lp" | "materials" | "hauling"
    property string profileRisk: "balanced"       // "conservative" | "balanced" | "aggressive"
    property bool historyExpanded: false

    signal openItemKline(int typeId, string itemName)

    readonly property var _summaryLines: {
        if (root.aiObj && root.aiObj.aiBriefSummary)
            return root.aiObj.aiBriefSummary
        return []
    }

    readonly property var _briefCards: {
        if (root.aiObj && root.aiObj.aiBriefCards)
            return root.aiObj.aiBriefCards
        return []
    }

    readonly property var _briefHistory: {
        if (root.aiObj && root.aiObj.aiBriefHistory)
            return root.aiObj.aiBriefHistory
        return []
    }

    readonly property bool _briefBusy: (root.aiObj && root.aiObj.aiBriefBusy) ? true : false
    readonly property string _briefError: (root.aiObj && root.aiObj.aiBriefError) ? String(root.aiObj.aiBriefError) : ""
    readonly property string _modeLabel: (root.aiObj && root.aiObj.aiBriefModeLabel) ? String(root.aiObj.aiBriefModeLabel) : qsTr("待生成")
    readonly property string _updatedAt: (root.aiObj && root.aiObj.aiBriefUpdatedAt) ? String(root.aiObj.aiBriefUpdatedAt) : ""

    readonly property var _quickPrompts: {
        if (root.scope === "watchlist") {
            return [
                qsTr("我关注的物品哪些接近买点？"),
                qsTr("关注清单里哪些风险偏高需警惕？"),
                qsTr("对比我关注标的的近期流动性与价差"),
                qsTr("帮我规划关注物品的分批建仓/止盈")
            ]
        }
        if (root.scope === "inventory") {
            return [
                qsTr("诊断我机库哪些货该优先清仓"),
                qsTr("我的活跃制造计划原料成本有何变动？"),
                qsTr("当前库存有哪些物料急需低位补料？"),
                qsTr("机库现有材料最适合转产什么成品？")
            ]
        }
        return [
            qsTr("本周适合囤什么原料？"),
            qsTr("当前大盘哪个产业链毛利扩张最明显？"),
            qsTr("当前拔脑农场盈亏分析"),
            qsTr("帮我挑高流动性 LP 变现品")
        ]
    }

    function _syncTradingProfile() {
        if (!root.aiObj) return
        if (root.aiObj.aiProfileCapital) root.profileCapital = String(root.aiObj.aiProfileCapital)
        if (root.aiObj.aiProfileFocus) root.profileFocus = String(root.aiObj.aiProfileFocus)
        if (root.aiObj.aiProfileRisk) root.profileRisk = String(root.aiObj.aiProfileRisk)
    }

    Component.onCompleted: root._syncTradingProfile()

    Connections {
        target: root.aiObj
        ignoreUnknownSignals: true
        function onAiProfileChanged() { root._syncTradingProfile() }
    }

    function _commitTradingProfile() {
        if (root.aiObj && typeof root.aiObj.saveAiTradingProfile === "function")
            root.aiObj.saveAiTradingProfile(root.profileCapital, root.profileFocus, root.profileRisk)
    }

    function _categoryColor(cat) {
        const s = String(cat || "")
        if (s.indexOf("产线") >= 0 || s.indexOf("制造") >= 0) return Theme.accentCyan
        if (s.indexOf("止盈") >= 0 || s.indexOf("清仓") >= 0 || s.indexOf("库存") >= 0) return Theme.accentOrange
        if (s.indexOf("建仓") >= 0 || s.indexOf("囤货") >= 0 || s.indexOf("进料") >= 0) return Theme.accentGreen
        if (s.indexOf("套利") >= 0 || s.indexOf("周期") >= 0 || s.indexOf("LP") >= 0) return Theme.accentPurple
        if (s.indexOf("风险") >= 0) return Theme.accentRed
        return Theme.primary
    }

    function _isWatched(tid) {
        if (!root.pulse || !root.pulse.watchedIds || tid <= 0)
            return false
        return root.pulse.watchedIds.indexOf(tid) >= 0
    }

    Rectangle {
        anchors.fill: parent
        color: Theme.bgDark
    }

    Flickable {
        id: aiScroll
        anchors.fill: parent
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        contentWidth: width
        contentHeight: aiBody.y + aiBody.implicitHeight + root.pad

        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

        ColumnLayout {
            id: aiBody
            x: root.pad
            y: root.pad
            width: aiScroll.width - 2 * root.pad
            spacing: root.pad

            // 0-Token 事件驱动告警横幅
            Rectangle {
                objectName: "aiAlertBanner"
                visible: root._aiAlertCount > 0
                Layout.fillWidth: true
                implicitHeight: alertBannerCol.implicitHeight + 2 * root.pad
                radius: Theme.radiusSmall
                color: Theme.bgSurfaceLight
                border.width: 1
                border.color: Theme.accentRed

                ColumnLayout {
                    id: alertBannerCol
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                    anchors.margins: root.pad
                    spacing: Math.round(4 * Theme.fontScale)

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Math.round(6 * Theme.fontScale)

                        Rectangle {
                            width: Math.round(8 * Theme.fontScale)
                            height: width
                            radius: width / 2
                            color: Theme.accentRed
                        }

                        Text {
                            Layout.fillWidth: true
                            text: qsTr("检测到 %1 条 0-Token 触发信号：%2")
                                  .arg(root._aiAlertCount)
                                  .arg(root._aiAlertSummary !== "" ? root._aiAlertSummary : qsTr("可立即生成研判分析"))
                            color: Theme.textBright
                            font.family: Theme.fontFamily
                            font.pixelSize: root.fntSmall
                            font.bold: true
                            wrapMode: Text.WordWrap
                        }

                        FButton {
                            objectName: "aiAlertGenerateButton"
                            compact: true
                            primary: true
                            enabled: !root._briefBusy
                            text: qsTr("立即生成研判")
                            onClicked: {
                                if (root.aiObj && typeof root.aiObj.generateAiMarketBrief === "function")
                                    root.aiObj.generateAiMarketBrief(root.scope)
                            }
                        }
                    }

                    Flow {
                        visible: root._aiAlertTriggers.length > 0
                        Layout.fillWidth: true
                        spacing: Math.round(6 * Theme.fontScale)

                        Repeater {
                            model: root._aiAlertTriggers

                            Rectangle {
                                required property var modelData
                                implicitWidth: trigTxt.implicitWidth + Math.round(12 * Theme.fontScale)
                                implicitHeight: Math.round(20 * Theme.fontScale)
                                radius: 3
                                color: Theme.bgDark
                                border.width: 1
                                border.color: String(modelData.severity || "") === "high" ? Theme.accentRed : Theme.accentOrange

                                Text {
                                    id: trigTxt
                                    anchors.centerIn: parent
                                    text: String(modelData.title || modelData.detail || modelData.kind || "")
                                    color: Theme.textPrimary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: Math.max(9, root.fntSmall - 1)
                                }
                            }
                        }
                    }
                }
            }

            // 顶部控制栏：范围选择 + 生成按钮 + 状态徽标
            RowLayout {
                Layout.fillWidth: true
                spacing: Math.round(6 * Theme.fontScale)

                Repeater {
                    model: [
                        { key: "market", label: qsTr("综合大盘") },
                        { key: "watchlist", label: qsTr("我的关注") },
                        { key: "inventory", label: qsTr("我的机库与产线") }
                    ]

                    FButton {
                        required property var modelData
                        compact: true
                        primary: root.scope === modelData.key
                        text: modelData.label
                        onClicked: {
                            root.scope = modelData.key
                            if (root.aiObj && typeof root.aiObj.selectAiBriefScope === "function")
                                root.aiObj.selectAiBriefScope(modelData.key)
                        }
                    }
                }

                Item { width: Math.round(8 * Theme.fontScale) }

                FButton {
                    objectName: "generateAiBriefButton"
                    primary: true
                    enabled: !root._briefBusy
                    text: root._briefBusy ? qsTr("研判生成中…") : qsTr("生成 AI 市场研判")
                    onClicked: {
                        if (root.aiObj && typeof root.aiObj.generateAiMarketBrief === "function")
                            root.aiObj.generateAiMarketBrief(root.scope)
                    }
                }

                Rectangle {
                    implicitWidth: badgeText.implicitWidth + Math.round(14 * Theme.fontScale)
                    implicitHeight: Math.round(24 * Theme.fontScale)
                    radius: Theme.radiusSmall
                    color: Theme.bgSurfaceLight
                    border.width: 1
                    border.color: Theme.border

                    Text {
                        id: badgeText
                        anchors.centerIn: parent
                        text: root._updatedAt !== ""
                              ? (root._modeLabel + " · " + root._updatedAt)
                              : root._modeLabel
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: root.fntSmall
                    }
                }

                Item { Layout.fillWidth: true }
            }

            // 后台生成进度条（生成期间保留下方上次研判结果，绝不空白）
            Rectangle {
                objectName: "aiBriefProgressBanner"
                visible: root._briefBusy
                Layout.fillWidth: true
                implicitHeight: Math.round(30 * Theme.fontScale)
                radius: Theme.radiusSmall
                color: Theme.bgSurfaceLight
                border.width: 1
                border.color: Theme.accentCyan

                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.leftMargin: root.pad
                    anchors.rightMargin: root.pad
                    text: qsTr("正在后台调用 AI 分析本地市场与机库快照，请稍候（下方保留上次研判记录供参考）…")
                    color: Theme.accentCyan
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                    font.bold: true
                    elide: Text.ElideRight
                }
            }

            // 错误提示条（生成失败时显式告知原因，保留上次研判记录）
            Rectangle {
                objectName: "aiBriefErrorBanner"
                visible: root._briefError !== ""
                Layout.fillWidth: true
                implicitHeight: briefErrTxt.implicitHeight + Math.round(12 * Theme.fontScale)
                radius: Theme.radiusSmall
                color: Theme.bgSurfaceLight
                border.width: 1
                border.color: Theme.accentRed

                Text {
                    id: briefErrTxt
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    anchors.leftMargin: root.pad
                    anchors.rightMargin: root.pad
                    text: qsTr("研判生成提示：%1").arg(root._briefError)
                    color: Theme.accentRed
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                    wrapMode: Text.WordWrap
                }
            }

            // 当前范围实时联动预览条（切换「综合大盘 / 我的关注 / 我的机库与产线」即时反馈）
            Rectangle {
                objectName: "aiScopePreviewBar"
                Layout.fillWidth: true
                implicitHeight: scopePreviewTxt.implicitHeight + Math.round(12 * Theme.fontScale)
                radius: Theme.radiusSmall
                color: Theme.bgSurfaceLight
                border.width: 1
                border.color: Theme.primary

                Text {
                    id: scopePreviewTxt
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    anchors.leftMargin: root.pad
                    anchors.rightMargin: root.pad
                    text: root._scopePreviewText
                    color: Theme.textPrimary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                    wrapMode: Text.WordWrap
                }
            }

            // 常驻免责声明
            Text {
                Layout.fillWidth: true
                text: qsTr("提示：以下研判基于本地行情与机库快照推导，仅供工业决策参考，不构成任何投资建议。")
                color: Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: root.fntSmall
                wrapMode: Text.WordWrap
            }

            // 个人资金与玩法画像条（M3A）
            Rectangle {
                objectName: "aiTradingProfileBar"
                Layout.fillWidth: true
                implicitHeight: profileFlow.implicitHeight + 2 * root.pad
                radius: Theme.radiusSmall
                color: Theme.bgSurface
                border.width: 1
                border.color: Theme.border

                Flow {
                    id: profileFlow
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                    anchors.margins: root.pad
                    spacing: Math.round(10 * Theme.fontScale)

                    Row {
                        spacing: Math.round(3 * Theme.fontScale)
                        Text {
                            height: Math.round(24 * Theme.fontScale)
                            verticalAlignment: Text.AlignVCenter
                            text: qsTr("流动资金：")
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: root.fntSmall
                        }
                        Repeater {
                            model: [
                                { key: "lt10b", label: qsTr("<10亿") },
                                { key: "10-50b", label: qsTr("10–50亿") },
                                { key: "50-200b", label: qsTr("50–200亿") },
                                { key: "gt200b", label: qsTr(">200亿") }
                            ]
                            FButton {
                                required property var modelData
                                compact: true
                                primary: root.profileCapital === modelData.key
                                text: modelData.label
                                onClicked: {
                                    root.profileCapital = modelData.key
                                    root._commitTradingProfile()
                                }
                            }
                        }
                    }

                    Row {
                        spacing: Math.round(3 * Theme.fontScale)
                        Text {
                            height: Math.round(24 * Theme.fontScale)
                            verticalAlignment: Text.AlignVCenter
                            text: qsTr("主攻方向：")
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: root.fntSmall
                        }
                        Repeater {
                            model: [
                                { key: "manufacturing", label: qsTr("T1/T2 制造") },
                                { key: "faction_lp", label: qsTr("势力与LP") },
                                { key: "materials", label: qsTr("原料囤货") },
                                { key: "hauling", label: qsTr("跨区搬砖") }
                            ]
                            FButton {
                                required property var modelData
                                compact: true
                                primary: root.profileFocus === modelData.key
                                text: modelData.label
                                onClicked: {
                                    root.profileFocus = modelData.key
                                    root._commitTradingProfile()
                                }
                            }
                        }
                    }

                    Row {
                        spacing: Math.round(3 * Theme.fontScale)
                        Text {
                            height: Math.round(24 * Theme.fontScale)
                            verticalAlignment: Text.AlignVCenter
                            text: qsTr("风险偏好：")
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: root.fntSmall
                        }
                        Repeater {
                            model: [
                                { key: "conservative", label: qsTr("稳健") },
                                { key: "balanced", label: qsTr("均衡") },
                                { key: "aggressive", label: qsTr("激进") }
                            ]
                            FButton {
                                required property var modelData
                                compact: true
                                primary: root.profileRisk === modelData.key
                                text: modelData.label
                                onClicked: {
                                    root.profileRisk = modelData.key
                                    root._commitTradingProfile()
                                }
                            }
                        }
                    }
                }
            }

            // 上部 FPanel：今日 AI 市场简报
            FPanel {
                objectName: "aiBriefSummaryPanel"
                Layout.fillWidth: true
                implicitHeight: Math.max(Math.round(120 * Theme.fontScale), summaryCol.implicitHeight + Math.round(42 * Theme.fontScale))
                title: qsTr("今日 AI 市场简报")

                ColumnLayout {
                    id: summaryCol
                    anchors.fill: parent
                    spacing: Math.round(6 * Theme.fontScale)

                    Repeater {
                        model: root._summaryLines

                        Text {
                            required property var modelData
                            Layout.fillWidth: true
                            text: "• " + String(modelData)
                            color: Theme.textPrimary
                            font.family: Theme.fontFamily
                            font.pixelSize: root.fntBase
                            wrapMode: Text.WordWrap
                            lineHeight: 1.3
                        }
                    }

                    Text {
                        Layout.fillWidth: true
                        visible: root._summaryLines.length === 0
                        text: qsTr("尚未生成本次研判。点击上方「生成 AI 市场研判」，系统将按你选定的范围打包本地市场与机库快照进行分析（切换页签不会自动消耗额度）。")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: root.fntSmall
                        wrapMode: Text.WordWrap
                        lineHeight: 1.35
                    }
                }
            }

            // 中部 FPanel：机会与风险清单
            FPanel {
                objectName: "aiBriefCardsPanel"
                Layout.fillWidth: true
                implicitHeight: Math.max(Math.round(180 * Theme.fontScale), cardsCol.implicitHeight + Math.round(42 * Theme.fontScale))
                title: qsTr("机会与风险清单")

                ColumnLayout {
                    id: cardsCol
                    anchors.fill: parent
                    spacing: root.pad

                    Repeater {
                        model: root._briefCards

                        Rectangle {
                            id: aiCardDelegate
                            required property var modelData
                            readonly property int itemTid: Number((modelData.typeId !== undefined && modelData.typeId !== null) ? modelData.typeId : (modelData.type_id || 0)) || 0
                            readonly property string itemName: String(modelData.itemName || modelData.title || itemTid)
                            readonly property double _rawBuyLine: Number((modelData.buyLine !== undefined && modelData.buyLine !== null) ? modelData.buyLine : (modelData.buy_line || 0))
                            readonly property double _rawSellLine: Number((modelData.sellLine !== undefined && modelData.sellLine !== null) ? modelData.sellLine : (modelData.sell_line || 0))
                            readonly property double buyLineVal: isFinite(_rawBuyLine) ? _rawBuyLine : 0
                            readonly property double sellLineVal: isFinite(_rawSellLine) ? _rawSellLine : 0
                            readonly property bool isWatched: root._isWatched(itemTid)
                            readonly property color catColor: root._categoryColor(modelData.category)
                            Layout.fillWidth: true
                            implicitHeight: cardInnerCol.implicitHeight + 2 * root.pad
                            radius: Theme.radiusSmall
                            color: Theme.bgDark
                            border.width: 1
                            border.color: Theme.border

                            MouseArea {
                                anchors.fill: parent
                                acceptedButtons: Qt.RightButton
                                onClicked: (mouse) => {
                                    if (mouse.button === Qt.RightButton) {
                                        aiCardMenu.targetTid = aiCardDelegate.itemTid
                                        aiCardMenu.targetName = aiCardDelegate.itemName
                                        aiCardMenu.targetBuyLine = aiCardDelegate.buyLineVal
                                        aiCardMenu.targetSellLine = aiCardDelegate.sellLineVal
                                        const pt = aiCardDelegate.mapToItem(root, mouse.x, mouse.y)
                                        aiCardMenu.popup(pt.x, pt.y)
                                    }
                                }
                            }

                            ColumnLayout {
                                id: cardInnerCol
                                anchors.left: parent.left
                                anchors.right: parent.right
                                anchors.top: parent.top
                                anchors.margins: root.pad
                                spacing: Math.round(4 * Theme.fontScale)

                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: Math.round(6 * Theme.fontScale)

                                    Rectangle {
                                        implicitWidth: catTxt.implicitWidth + Math.round(12 * Theme.fontScale)
                                        implicitHeight: Math.round(20 * Theme.fontScale)
                                        radius: 3
                                        color: Theme.bgSurface
                                        border.width: 1
                                        border.color: catColor

                                        Text {
                                            id: catTxt
                                            anchors.centerIn: parent
                                            text: String(modelData.category || qsTr("线索"))
                                            color: catColor
                                            font.family: Theme.fontFamily
                                            font.pixelSize: Math.max(9, root.fntSmall - 1)
                                            font.bold: true
                                        }
                                    }

                                    Text {
                                        Layout.fillWidth: true
                                        text: String(modelData.title || itemName)
                                        color: Theme.textBright
                                        font.family: Theme.fontFamily
                                        font.pixelSize: root.fntBase
                                        font.bold: true
                                        elide: Text.ElideRight
                                    }

                                    FButton {
                                        visible: itemTid > 0
                                        compact: true
                                        text: qsTr("K线")
                                        onClicked: {
                                            if (root.pulse && itemTid > 0) {
                                                if (typeof root.pulse.selectKlineItem === "function")
                                                    root.pulse.selectKlineItem(itemTid)
                                                root.openItemKline(itemTid, itemName)
                                            }
                                        }
                                    }

                                    FButton {
                                        visible: itemTid > 0
                                        compact: true
                                        text: isWatched ? qsTr("✓") : qsTr("+关注")
                                        contentItem: Text {
                                            text: isWatched ? qsTr("✓") : qsTr("+关注")
                                            color: isWatched ? Theme.accentGreen : Theme.textPrimary
                                            font.family: Theme.fontFamily
                                            font.pixelSize: root.fntSmall
                                            font.bold: isWatched
                                            horizontalAlignment: Text.AlignHCenter
                                            verticalAlignment: Text.AlignVCenter
                                        }
                                        onClicked: {
                                            if (root.pulse && itemTid > 0) {
                                                if (typeof root.pulse.addToWatchlistById === "function")
                                                    root.pulse.addToWatchlistById(itemTid, itemName)
                                                else if (typeof root.pulse.addToWatchlist === "function")
                                                    root.pulse.addToWatchlist(itemTid)
                                            }
                                        }
                                    }

                                    FButton {
                                        compact: true
                                        text: qsTr("追问AI")
                                        onClicked: {
                                            if (root.aiObj && typeof root.aiObj.askStrategyPrompt === "function")
                                                root.aiObj.askStrategyPrompt(qsTr("请深入分析「%1」的当前机会与风险：%2").arg(itemName).arg(String(modelData.reason || "")))
                                        }
                                    }
                                }

                                Text {
                                    Layout.fillWidth: true
                                    visible: String(modelData.reason || "") !== ""
                                    text: String(modelData.reason || "")
                                    color: Theme.textPrimary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: root.fntSmall
                                    wrapMode: Text.WordWrap
                                }

                                Text {
                                    Layout.fillWidth: true
                                    visible: String(modelData.evidence || "") !== ""
                                    text: qsTr("依据：%1").arg(String(modelData.evidence || ""))
                                    color: Theme.textSecondary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: root.fntSmall
                                    wrapMode: Text.WordWrap
                                }

                                Text {
                                    Layout.fillWidth: true
                                    visible: String(modelData.actionHint || "") !== ""
                                    text: qsTr("建议动作：%1").arg(String(modelData.actionHint || ""))
                                    color: Theme.accentCyan
                                    font.family: Theme.fontFamily
                                    font.pixelSize: root.fntSmall
                                    font.bold: true
                                    wrapMode: Text.WordWrap
                                }

                                // 一键执行草案按钮条
                                Flow {
                                    visible: itemTid > 0
                                    Layout.fillWidth: true
                                    Layout.topMargin: Math.round(2 * Theme.fontScale)
                                    spacing: Math.round(6 * Theme.fontScale)

                                    FButton {
                                        compact: true
                                        text: qsTr("写入预警线")
                                        onClicked: {
                                            if (root.aiObj && typeof root.aiObj.proposeWatchlistFromCard === "function")
                                                root.aiObj.proposeWatchlistFromCard(aiCardDelegate.itemTid, aiCardDelegate.itemName, aiCardDelegate.buyLineVal, aiCardDelegate.sellLineVal)
                                        }
                                    }

                                    FButton {
                                        compact: true
                                        text: qsTr("生成制造草案")
                                        onClicked: {
                                            if (root.aiObj && typeof root.aiObj.proposeBuildFromCard === "function")
                                                root.aiObj.proposeBuildFromCard(aiCardDelegate.itemTid, aiCardDelegate.itemName, 1)
                                        }
                                    }

                                    FButton {
                                        compact: true
                                        text: qsTr("复制 Multibuy")
                                        onClicked: {
                                            if (root.pulse && typeof root.pulse.copyMultibuyById === "function")
                                                root.pulse.copyMultibuyById(aiCardDelegate.itemTid, 1)
                                        }
                                    }
                                }
                            }
                        }
                    }

                    Text {
                        Layout.fillWidth: true
                        visible: root._briefCards.length === 0
                        text: qsTr("暂无机会与风险卡片 —— 生成研判后将按「进料时机 / 出货时机 / 套利线索 / 风险预警」分类展示。")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: root.fntSmall
                        wrapMode: Text.WordWrap
                    }
                }
            }

            // 页内策略追问与即时分析区（直接在当前标签页内生成展示，不再强跳右侧 AI 助手抽屉）
            FPanel {
                objectName: "aiQuickPromptsPanel"
                Layout.fillWidth: true
                implicitHeight: inTabQaCol.implicitHeight + Math.round(42 * Theme.fontScale)
                title: qsTr("页内策略追问与深度分析 · 当前范围：%1").arg(root._scopeLabel)

                ColumnLayout {
                    id: inTabQaCol
                    anchors.fill: parent
                    spacing: root.pad

                    Flow {
                        id: promptsFlow
                        Layout.fillWidth: true
                        spacing: root.pad

                        Repeater {
                            model: root._quickPrompts

                            FButton {
                                required property string modelData
                                enabled: !root._inTabQaBusy
                                text: modelData
                                onClicked: {
                                    if (root.aiObj && typeof root.aiObj.askStrategyInTab === "function")
                                        root.aiObj.askStrategyInTab(modelData, root.scope)
                                    else if (root.aiObj && typeof root.aiObj.askStrategyPrompt === "function")
                                        root.aiObj.askStrategyPrompt(modelData)
                                }
                            }
                        }
                    }

                    // 页内自定义追问输入框
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Math.round(6 * Theme.fontScale)

                        Rectangle {
                            Layout.fillWidth: true
                            implicitHeight: Math.round(30 * Theme.fontScale)
                            radius: Theme.radiusSmall
                            color: Theme.bgDark
                            border.width: 1
                            border.color: inTabInput.activeFocus ? Theme.primary : Theme.border

                            TextInput {
                                id: inTabInput
                                anchors.fill: parent
                                anchors.leftMargin: root.pad
                                anchors.rightMargin: root.pad
                                verticalAlignment: TextInput.AlignVCenter
                                color: Theme.textPrimary
                                font.family: Theme.fontFamily
                                font.pixelSize: root.fntSmall
                                clip: true
                                enabled: !root._inTabQaBusy
                                Keys.onReturnPressed: {
                                    const q = text.trim()
                                    if (q && root.aiObj && typeof root.aiObj.askStrategyInTab === "function") {
                                        root.aiObj.askStrategyInTab(q, root.scope)
                                        text = ""
                                    }
                                }

                                Text {
                                    anchors.fill: parent
                                    verticalAlignment: Text.AlignVCenter
                                    visible: !inTabInput.text
                                    text: qsTr("在此直接输入策略追问（按回车在当前页生成分析，不弹出右侧栏）…")
                                    color: Theme.textSecondary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: root.fntSmall
                                }
                            }
                        }

                        FButton {
                            primary: true
                            compact: true
                            enabled: !root._inTabQaBusy && inTabInput.text.trim().length > 0
                            text: root._inTabQaBusy ? qsTr("分析中…") : qsTr("页内生成")
                            onClicked: {
                                const q = inTabInput.text.trim()
                                if (q && root.aiObj && typeof root.aiObj.askStrategyInTab === "function") {
                                    root.aiObj.askStrategyInTab(q, root.scope)
                                    inTabInput.text = ""
                                }
                            }
                        }

                        FButton {
                            compact: true
                            visible: root._inTabQaItems.length > 0
                            text: qsTr("清空")
                            onClicked: if (root.aiObj && typeof root.aiObj.clearInTabQa === "function") root.aiObj.clearInTabQa()
                        }
                    }

                    // 正在生成提示（含实时计时器 + 取消按钮）
                    Rectangle {
                        objectName: "inTabQaBusyBanner"
                        visible: root._inTabQaBusy
                        Layout.fillWidth: true
                        implicitHeight: busyQaRow.implicitHeight + Math.round(14 * Theme.fontScale)
                        radius: Theme.radiusSmall
                        color: Theme.bgSurfaceLight
                        border.width: 1
                        border.color: Theme.accentCyan

                        RowLayout {
                            id: busyQaRow
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.verticalCenter: parent.verticalCenter
                            anchors.leftMargin: root.pad
                            anchors.rightMargin: root.pad
                            spacing: Math.round(8 * Theme.fontScale)

                            Text {
                                id: busyQaTxt
                                Layout.fillWidth: true
                                text: qsTr("正在基于本地快照生成页内分析：「%1」…（已用时 %2 秒）")
                                      .arg(root._inTabQaQuestion)
                                      .arg(root._qaElapsedSec)
                                color: Theme.accentCyan
                                font.family: Theme.fontFamily
                                font.pixelSize: root.fntSmall
                                wrapMode: Text.WordWrap
                            }

                            FButton {
                                objectName: "cancelInTabQaButton"
                                compact: true
                                text: qsTr("取消")
                                onClicked: {
                                    if (root.aiObj && typeof root.aiObj.cancelInTabQa === "function")
                                        root.aiObj.cancelInTabQa()
                                }
                            }
                        }
                    }

                    // 页内生成的策略分析结果卡片列表
                    Repeater {
                        model: root._inTabQaItems

                        Rectangle {
                            required property var modelData
                            Layout.fillWidth: true
                            implicitHeight: qaCardCol.implicitHeight + 2 * root.pad
                            radius: Theme.radiusSmall
                            color: Theme.bgDark
                            border.width: 1
                            border.color: Theme.border

                            ColumnLayout {
                                id: qaCardCol
                                anchors.left: parent.left
                                anchors.right: parent.right
                                anchors.top: parent.top
                                anchors.margins: root.pad
                                spacing: Math.round(4 * Theme.fontScale)

                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: Math.round(6 * Theme.fontScale)

                                    Text {
                                        Layout.fillWidth: true
                                        text: "Q: " + (modelData.question || "")
                                        color: Theme.textBright
                                        font.family: Theme.fontFamily
                                        font.pixelSize: root.fntBase
                                        font.bold: true
                                        wrapMode: Text.WordWrap
                                    }

                                    Text {
                                        text: (modelData.mode || "") + (modelData.time ? (" · " + modelData.time) : "")
                                        color: Theme.textSecondary
                                        font.family: Theme.fontFamily
                                        font.pixelSize: root.fntSmall
                                    }

                                    FButton {
                                        compact: true
                                        text: qsTr("转右侧 AI 助手")
                                        onClicked: {
                                            if (root.aiObj && typeof root.aiObj.continueInDrawer === "function")
                                                root.aiObj.continueInDrawer(modelData.question || "", modelData.answer || "")
                                            else if (root.aiObj && typeof root.aiObj.askStrategyPrompt === "function")
                                                root.aiObj.askStrategyPrompt(modelData.question || "")
                                        }
                                    }
                                }

                                TextEdit {
                                    Layout.fillWidth: true
                                    readOnly: true
                                    selectByMouse: true
                                    wrapMode: TextEdit.Wrap
                                    text: modelData.answer || ""
                                    color: Theme.textPrimary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: root.fntSmall
                                }
                            }
                        }
                    }
                }
            }

            // 折叠式 FPanel：历史研判 7 日复盘（M3A）
            FPanel {
                objectName: "aiBriefHistoryPanel"
                Layout.fillWidth: true
                implicitHeight: historyCol.implicitHeight + Math.round(28 * Theme.fontScale)

                ColumnLayout {
                    id: historyCol
                    anchors.fill: parent
                    spacing: Math.round(6 * Theme.fontScale)

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Math.round(6 * Theme.fontScale)

                        Text {
                            text: qsTr("历史研判 7 日复盘")
                            color: Theme.textBright
                            font.family: Theme.fontFamily
                            font.pixelSize: root.fntBase
                            font.bold: true
                        }

                        Text {
                            text: qsTr("（%1 条）").arg(root._briefHistory.length)
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: root.fntSmall
                        }

                        Item { Layout.fillWidth: true }

                        FButton {
                            objectName: "refreshAiHistoryButton"
                            compact: true
                            text: qsTr("刷新复盘")
                            onClicked: {
                                if (root.aiObj && typeof root.aiObj.refreshAiBriefHistory === "function")
                                    root.aiObj.refreshAiBriefHistory()
                            }
                        }

                        FButton {
                            objectName: "toggleAiHistoryButton"
                            compact: true
                            text: root.historyExpanded ? qsTr("收起") : qsTr("展开")
                            onClicked: root.historyExpanded = !root.historyExpanded
                        }
                    }

                    ColumnLayout {
                        visible: root.historyExpanded
                        Layout.fillWidth: true
                        spacing: 0

                        RowLayout {
                            Layout.fillWidth: true
                            height: Math.round(26 * Theme.fontScale)
                            spacing: Math.round(6 * Theme.fontScale)

                            Text { Layout.preferredWidth: Math.round(105 * Theme.fontScale); text: qsTr("时间"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall }
                            Text { Layout.preferredWidth: Math.round(72 * Theme.fontScale); text: qsTr("方向"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall }
                            Text { Layout.fillWidth: true; Layout.minimumWidth: Math.round(120 * Theme.fontScale); text: qsTr("物品"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall }
                            Text { Layout.preferredWidth: Math.round(165 * Theme.fontScale); text: qsTr("推荐价 → 现价"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight }
                            Text { Layout.preferredWidth: Math.round(80 * Theme.fontScale); text: qsTr("实际涨跌"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight }
                            Text { Layout.preferredWidth: Math.round(90 * Theme.fontScale); text: qsTr("复盘结果"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight }
                        }

                        Repeater {
                            model: root._briefHistory

                            Rectangle {
                                required property var modelData
                                required property int index
                                Layout.fillWidth: true
                                height: Math.round(28 * Theme.fontScale)
                                color: index % 2 === 1 ? Theme.bgDark : Theme.bgSurface

                                RowLayout {
                                    anchors.fill: parent
                                    spacing: Math.round(6 * Theme.fontScale)

                                    Text {
                                        Layout.preferredWidth: Math.round(105 * Theme.fontScale)
                                        text: String(modelData.createdAtText || modelData.date || "—")
                                        color: Theme.textSecondary
                                        font.family: Theme.fontFamily
                                        font.pixelSize: root.fntSmall
                                        elide: Text.ElideRight
                                    }
                                    Text {
                                        Layout.preferredWidth: Math.round(72 * Theme.fontScale)
                                        text: String(modelData.directionText || modelData.category || "—")
                                        color: root._categoryColor(modelData.directionText || modelData.category || "")
                                        font.family: Theme.fontFamily
                                        font.pixelSize: root.fntSmall
                                        font.bold: true
                                        elide: Text.ElideRight
                                    }
                                    Text {
                                        Layout.fillWidth: true
                                        Layout.minimumWidth: Math.round(120 * Theme.fontScale)
                                        text: String(modelData.itemName || modelData.name || "—")
                                        color: Theme.textPrimary
                                        font.family: Theme.fontFamily
                                        font.pixelSize: root.fntSmall
                                        elide: Text.ElideRight
                                    }
                                    Text {
                                        Layout.preferredWidth: Math.round(165 * Theme.fontScale)
                                        text: qsTr("%1 → %2")
                                              .arg(modelData.recPriceText || "—")
                                              .arg(modelData.curPriceText || "—")
                                        color: Theme.textPrimary
                                        font.family: Theme.fontFamily
                                        font.pixelSize: root.fntSmall
                                        horizontalAlignment: Text.AlignRight
                                        elide: Text.ElideRight
                                    }
                                    Text {
                                        Layout.preferredWidth: Math.round(80 * Theme.fontScale)
                                        readonly property string chgStr: String(modelData.actualChangeText || "—")
                                        readonly property string chgTok: String(modelData.chgToken || "")
                                        text: chgStr
                                        color: chgTok === "ACCENT_GREEN" ? Theme.accentGreen
                                               : (chgTok === "ACCENT_RED" ? Theme.accentRed
                                                  : (chgTok === "TEXT_SECONDARY" ? Theme.textSecondary
                                                     : (chgStr.indexOf("+") === 0 ? Theme.accentGreen
                                                        : (chgStr.indexOf("-") === 0 ? Theme.accentRed : Theme.textSecondary))))
                                        font.family: Theme.fontFamily
                                        font.pixelSize: root.fntSmall
                                        font.bold: true
                                        horizontalAlignment: Text.AlignRight
                                    }
                                    Text {
                                        Layout.preferredWidth: Math.round(90 * Theme.fontScale)
                                        readonly property string outTok: String(modelData.outcomeToken || "")
                                        text: String(modelData.outcomeText || modelData.result || "—")
                                        color: outTok === "ACCENT_GREEN" ? Theme.accentGreen
                                               : (outTok === "ACCENT_RED" ? Theme.accentRed : Theme.textSecondary)
                                        font.family: Theme.fontFamily
                                        font.pixelSize: root.fntSmall
                                        font.bold: outTok === "ACCENT_GREEN" || outTok === "ACCENT_RED"
                                        horizontalAlignment: Text.AlignRight
                                        elide: Text.ElideRight
                                    }
                                }
                            }
                        }

                        Text {
                            Layout.fillWidth: true
                            Layout.topMargin: Math.round(4 * Theme.fontScale)
                            visible: root._briefHistory.length === 0
                            text: qsTr("暂无历史研判复盘记录 —— 点击「刷新复盘」或先生成一次市场研判。")
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: root.fntSmall
                        }
                    }
                }
            }
        }
    }

    // 推荐卡片右键菜单（禁止 delegate 内 TapHandler）
    Menu {
        id: aiCardMenu
        property int targetTid: 0
        property string targetName: ""
        property double targetBuyLine: 0
        property double targetSellLine: 0
        readonly property bool targetWatched: root._isWatched(aiCardMenu.targetTid)

        MenuItem {
            text: qsTr("写入预警线")
            onTriggered: {
                if (root.aiObj && aiCardMenu.targetTid > 0 && typeof root.aiObj.proposeWatchlistFromCard === "function")
                    root.aiObj.proposeWatchlistFromCard(aiCardMenu.targetTid, aiCardMenu.targetName, aiCardMenu.targetBuyLine, aiCardMenu.targetSellLine)
            }
        }
        MenuItem {
            text: qsTr("生成制造草案")
            onTriggered: {
                if (root.aiObj && aiCardMenu.targetTid > 0 && typeof root.aiObj.proposeBuildFromCard === "function")
                    root.aiObj.proposeBuildFromCard(aiCardMenu.targetTid, aiCardMenu.targetName, 1)
            }
        }
        MenuItem {
            text: qsTr("复制 Multibuy")
            onTriggered: {
                if (root.pulse && aiCardMenu.targetTid > 0 && typeof root.pulse.copyMultibuyById === "function")
                    root.pulse.copyMultibuyById(aiCardMenu.targetTid, 1)
            }
        }
        MenuItem {
            text: qsTr("看 K 线")
            onTriggered: {
                if (root.pulse && aiCardMenu.targetTid > 0) {
                    if (typeof root.pulse.selectKlineItem === "function")
                        root.pulse.selectKlineItem(aiCardMenu.targetTid)
                    root.openItemKline(aiCardMenu.targetTid, aiCardMenu.targetName)
                }
            }
        }
        MenuItem {
            text: aiCardMenu.targetWatched ? qsTr("取消关注") : qsTr("加入关注")
            onTriggered: {
                if (root.pulse && aiCardMenu.targetTid > 0) {
                    if (typeof root.pulse.toggleWatchlistById === "function")
                        root.pulse.toggleWatchlistById(aiCardMenu.targetTid, aiCardMenu.targetName)
                    else if (typeof root.pulse.addToWatchlistById === "function")
                        root.pulse.addToWatchlistById(aiCardMenu.targetTid, aiCardMenu.targetName)
                }
            }
        }
    }
}
