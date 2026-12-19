import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../components"

/* 空闲态仪表盘 · 挂单列表（买单 / 卖单各一张表）。
 *
 * 重构要点：
 * - 顶部操作按钮改为自适应 Flow + compact FButton，窄栏下自然折行，绝不横向溢出
 * - 位次列改为紧凑参考宽（完整最优价与行情时间由 PanelTable 截断悬浮 Tooltip 展示），
 *   配合 PanelTable 最小列宽保底 + 横向滚动 + 拖拽列宽，避免挤压金额/数量/位置/角色列
 */
Item {
    id: root

    //: `bridge.dashboard`
    property var dashboard: null

    readonly property int fntSmall: Math.round(11 * Theme.fontScale)
    readonly property int rowH: Math.max(22, fntSmall + 10)
    readonly property int headRowH: Math.max(18, fntSmall + 6)

    readonly property var heads: dashboard ? dashboard.openOrderHeads : []
    //: 物品 / 位次 / 价格 / 剩余·总量 / 位置 / 角色
    readonly property var ratios: [2.0, 1.3, 1.5, 1.3, 1.6, 1.6]
    readonly property var fitTexts: ["", "不在首位", "", "", "", ""]

    ColumnLayout {
        anchors.fill: parent
        spacing: Theme.spacingXs

        // ── 操作按钮区（Flow 自适应折行，窄栏不溢出）──────────
        Flow {
            Layout.fillWidth: true
            spacing: Theme.spacingXs

            FButton {
                objectName: "syncFromEsiButton"
                compact: true
                primary: true
                text: qsTr("从 ESI 同步")
                enabled: root.dashboard !== null && !root.dashboard.busy
                onClicked: if (root.dashboard)
                    root.dashboard.syncOrdersFromEsi()

                HoverHandler { id: esiSyncHover }
                ToolTip.visible: esiSyncHover.hovered
                ToolTip.text: qsTr("从 ESI 拉取所有已绑定角色的钱包余额与未结挂单。余额是绝对值、挂单是完整集，会直接覆盖本地。")
            }

            FButton {
                objectName: "refreshMarketQuotesButton"
                compact: true
                text: qsTr("刷新行情")
                enabled: root.dashboard !== null && !root.dashboard.busy && !root.dashboard.marketQuoteBusy
                onClicked: if (root.dashboard)
                    root.dashboard.refreshMarketQuotes()

                HoverHandler { id: marketQuoteHover }
                ToolTip.visible: marketQuoteHover.hovered
                ToolTip.text: root.dashboard ? root.dashboard.marketQuoteStatus : ""
            }

            FButton {
                objectName: "readOrdersButton"
                compact: true
                text: qsTr("读取订单")
                enabled: root.dashboard !== null && !root.dashboard.busy
                onClicked: if (root.dashboard)
                    root.dashboard.readOrders()
            }

            FButton {
                objectName: "importWalletButton"
                compact: true
                text: qsTr("剪贴板余额")
                enabled: root.dashboard !== null && !root.dashboard.busy
                onClicked: if (root.dashboard)
                    root.dashboard.importWalletFromClipboard()

                HoverHandler { id: walletImportHover }
                ToolTip.visible: walletImportHover.hovered
                ToolTip.text: qsTr("在游戏「钱包 → 交易记录」里 Ctrl+A/C 复制后点这里：读取最新一笔的余额并记录，免手打")
            }
        }

        // 状态提示（仅非空时占位）
        Text {
            Layout.fillWidth: true
            visible: text !== ""
            text: root.dashboard ? root.dashboard.statusText : ""
            color: Theme.textSecondary
            font.family: Theme.fontFamily
            font.pixelSize: root.fntSmall
            elide: Text.ElideRight

            HoverHandler { id: statusHover }
            ToolTip.visible: statusHover.hovered && truncated
            ToolTip.text: text
        }

        // ── 钱包余额 ──────────────────────────────────────────
        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.spacingXs

            Text {
                text: qsTr("钱包")
                color: Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: root.fntSmall
            }

            FTextField {
                id: walletField
                objectName: "walletField"
                Layout.fillWidth: true
                Layout.minimumWidth: 80
                Layout.preferredHeight: Math.max(24, root.fntSmall + 13)
                placeholderText: qsTr("当前钱包 ISK")
                text: root.dashboard ? root.dashboard.walletText : ""
                onAccepted: if (root.dashboard)
                    root.dashboard.setWalletText(text)
            }

            FButton {
                compact: true
                text: qsTr("记录")
                onClicked: if (root.dashboard)
                    root.dashboard.setWalletText(walletField.text)
            }
        }

        // ── 军团钱包开关 ──────────────────────────────────────
        FCheckBox {
            objectName: "includeCorpWalletBox"
            Layout.fillWidth: true
            text: qsTr("钱包余额含军团钱包")
            checked: root.dashboard ? root.dashboard.includeCorpWallet : false
            onToggled: if (root.dashboard)
                root.dashboard.setIncludeCorpWallet(checked)

            HoverHandler { id: corpWalletHover }
            ToolTip.visible: corpWalletHover.hovered
            ToolTip.text: qsTr("把军团钱包各分部余额也算进总资产 —— 需要角色有军团会计权限。")
        }

        // ── 卖单（上）────────────────────────────────────────
        Text {
            Layout.fillWidth: true
            Layout.preferredHeight: root.headRowH
            verticalAlignment: Text.AlignVCenter
            text: qsTr("卖单 · %1 笔").arg(root.dashboard ? root.dashboard.sellOrderCount : 0)
            color: Theme.accentRed
            font.family: Theme.fontFamily
            font.pixelSize: root.fntSmall
        }

        PanelTable {
            objectName: "sellOrdersTable"
            persistKey: "open_orders_sell"
            Layout.fillWidth: true
            Layout.fillHeight: true
            minColW: Math.round(64 * Theme.fontScale)
            headers: root.heads
            ratios: root.ratios
            fitTexts: root.fitTexts
            rows: root.dashboard ? root.dashboard.sellOrderRows : []
            emptyText: root.dashboard ? root.dashboard.sellEmptyText : ""
        }

        // ── 买单（下）────────────────────────────────────────
        Text {
            Layout.fillWidth: true
            Layout.preferredHeight: root.headRowH
            verticalAlignment: Text.AlignVCenter
            text: qsTr("买单 · %1 笔").arg(root.dashboard ? root.dashboard.buyOrderCount : 0)
            color: Theme.accentGreen
            font.family: Theme.fontFamily
            font.pixelSize: root.fntSmall
        }

        PanelTable {
            objectName: "buyOrdersTable"
            persistKey: "open_orders_buy"
            Layout.fillWidth: true
            Layout.fillHeight: true
            minColW: Math.round(64 * Theme.fontScale)
            headers: root.heads
            ratios: root.ratios
            fitTexts: root.fitTexts
            rows: root.dashboard ? root.dashboard.buyOrderRows : []
            emptyText: root.dashboard ? root.dashboard.buyEmptyText : ""
        }

        // ── 汇总 ──────────────────────────────────────────────
        Text {
            Layout.fillWidth: true
            Layout.preferredHeight: root.headRowH
            verticalAlignment: Text.AlignVCenter
            horizontalAlignment: Text.AlignRight
            text: root.dashboard ? root.dashboard.openOrderSummary : ""
            color: Theme.textSecondary
            font.family: Theme.fontFamily
            font.pixelSize: root.fntSmall
            elide: Text.ElideRight

            HoverHandler { id: sumHover }
            ToolTip.visible: sumHover.hovered && truncated
            ToolTip.text: text
        }
    }
}
