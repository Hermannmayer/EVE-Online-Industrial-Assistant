import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../components"

/* 大盘页顶部卡片区：
 * - mode === "chains": 纯产业链中文板块卡（已移除重复的 PLEX/脑浆晴雨表卡）
 * - mode === "mer":    保留原 CCP MER 5 张大盘指数卡
 * ⚠️ 禁用 Theme.fs()、Canvas、FSection；卡片高度由隐式高度驱动并加 clip。
 */
ColumnLayout {
    id: root

    property var pulse: null
    property var tokenColorFn: null
    property string mode: "mer"
    property int pad: Theme.spacingSm
    property int fntBase: Math.round(12 * Theme.fontScale)
    property int fntSmall: Math.round(11 * Theme.fontScale)
    property int cardW: Math.round(244 * Theme.fontScale)
    property int minCardH: Math.round(132 * Theme.fontScale)

    spacing: root.pad

    function _color(token) {
        return root.tokenColorFn ? root.tokenColorFn(token) : Theme.textSecondary
    }

    function _profitSummaryText(card) {
        if (!card) return ""
        if (card.profitSummary && String(card.profitSummary).trim() !== "")
            return String(card.profitSummary)
        const s = String(card.spread7dText || "")
        if (s.indexOf("+") === 0)
            return qsTr("7日制造毛利扩张（成品强于原料）")
        if (s.indexOf("-") === 0)
            return qsTr("7日制造毛利收窄（原料强于成品）")
        return qsTr("7日成品与原料基本同步")
    }

    // ── 产业链模式：纯中文板块卡片（不含重复 PLEX/脑浆卡） ──────────
    GridLayout {
        objectName: "chainCardsRow"
        visible: root.mode === "chains"
        Layout.fillWidth: true
        columns: {
            const cnt = (root.pulse && root.pulse.dynamicChains) ? root.pulse.dynamicChains.length : 0
            if (cnt >= 5) return 3
            if (cnt === 4) return 4
            return Math.max(1, Math.min(3, cnt || 3))
        }
        columnSpacing: root.pad
        rowSpacing: root.pad

        Repeater {
            model: (root.pulse && root.pulse.dynamicChains) ? root.pulse.dynamicChains : []

            Rectangle {
                id: chainCard
                required property var modelData
                readonly property bool picked: (root.pulse && root.pulse.selectedChainKey) ? (root.pulse.selectedChainKey === modelData.key) : (modelData.selected === true)

                Layout.fillWidth: true
                Layout.preferredWidth: 1
                Layout.preferredHeight: Math.max(root.minCardH, chainCardCol.implicitHeight + 2 * root.pad)
                clip: true
                radius: Theme.radius
                color: chainCard.picked ? Theme.bgSurfaceLight : Theme.bgSurface
                border.width: chainCard.picked ? 2 : 1
                border.color: chainCard.picked ? (modelData.color || Theme.primary) : Theme.border

                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    onClicked: if (root.pulse && typeof root.pulse.selectChain === "function")
                        root.pulse.selectChain(chainCard.modelData.key)
                }

                ColumnLayout {
                    id: chainCardCol
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                    anchors.margins: root.pad
                    spacing: Math.round(4 * Theme.fontScale)

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 4

                        Rectangle {
                            width: Math.round(8 * Theme.fontScale)
                            height: width
                            radius: width / 2
                            color: chainCard.modelData.color || Theme.primary
                        }

                        Text {
                            Layout.fillWidth: true
                            text: chainCard.modelData.label || ""
                            color: Theme.textPrimary
                            font.family: Theme.fontFamily
                            font.pixelSize: root.fntBase
                            font.bold: true
                            elide: Text.ElideRight
                        }

                        FButton {
                            compact: true
                            text: qsTr("问AI")
                            onClicked: if (root.pulse && typeof root.pulse.askAiChain === "function")
                                root.pulse.askAiChain(chainCard.modelData.key)
                        }
                    }

                    Text {
                        Layout.fillWidth: true
                        visible: (chainCard.modelData.subtitle || "") !== ""
                        text: chainCard.modelData.subtitle || ""
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: root.fntSmall
                        elide: Text.ElideRight
                    }

                    Text {
                        Layout.fillWidth: true
                        text: chainCard.modelData.spread7dText || "—"
                        color: root._color(chainCard.modelData.spread7dToken)
                        font.family: Theme.fontFamily
                        font.pixelSize: Math.round(20 * Theme.fontScale)
                        font.bold: true
                        elide: Text.ElideRight
                    }

                    Text {
                        Layout.fillWidth: true
                        text: root._profitSummaryText(chainCard.modelData)
                        color: root._color(chainCard.modelData.spread7dToken)
                        font.family: Theme.fontFamily
                        font.pixelSize: root.fntSmall
                        font.bold: true
                        elide: Text.ElideRight
                    }

                    Text {
                        Layout.fillWidth: true
                        text: qsTr("成品 %1 · 上游原料 %2")
                              .arg(chainCard.modelData.outputChg7Text || "—")
                              .arg(chainCard.modelData.inputChg7Text || "—")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: root.fntSmall
                        elide: Text.ElideRight
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Math.round(6 * Theme.fontScale)
                        visible: (chainCard.modelData.todayChgText || chainCard.modelData.outputChg1Text || chainCard.modelData.turnoverText || "") !== ""

                        Text {
                            visible: (chainCard.modelData.todayChgText || chainCard.modelData.outputChg1Text || "") !== ""
                            text: qsTr("今日 %1").arg(chainCard.modelData.todayChgText || chainCard.modelData.outputChg1Text || "—")
                            color: root._color(chainCard.modelData.todayChgToken || chainCard.modelData.outputChg1Token || "")
                            font.family: Theme.fontFamily
                            font.pixelSize: root.fntSmall
                        }

                        Item { Layout.fillWidth: true }

                        Text {
                            visible: (chainCard.modelData.turnoverText || "") !== ""
                            text: qsTr("日均 %1").arg(chainCard.modelData.turnoverText || "—")
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: root.fntSmall
                            elide: Text.ElideRight
                        }
                    }

                    Text {
                        Layout.fillWidth: true
                        visible: chainCard.modelData.memberCount !== undefined && Number(chainCard.modelData.memberCount) === 0
                        text: qsTr("暂无历史数据，请先点顶部「数据同步 ▾」")
                        color: Theme.accentYellow
                        font.family: Theme.fontFamily
                        font.pixelSize: root.fntSmall
                        elide: Text.ElideRight
                    }
                }
            }
        }
    }

    Text {
        visible: root.mode === "chains" && (!root.pulse || !root.pulse.dynamicChains || root.pulse.dynamicChains.length === 0)
        Layout.fillWidth: true
        text: qsTr("暂无产业链日线数据 —— 请先在顶部「数据同步 ▾」同步行情历史，或切换至「宏观风向」查看板块收益矩阵。")
        color: Theme.textSecondary
        font.family: Theme.fontFamily
        font.pixelSize: root.fntSmall
        wrapMode: Text.WordWrap
    }

    // ── 宏观 MER 模式：原 5 张大盘指数卡 ──────────────────────
    Flow {
        id: merFlow
        objectName: "indexCards"
        visible: root.mode === "mer"
        Layout.fillWidth: true
        Layout.preferredHeight: merFlow.implicitHeight
        Layout.minimumHeight: (root.pulse && root.pulse.cards && root.pulse.cards.length > 0) ? root.minCardH : 0
        spacing: root.pad

        Repeater {
            model: root.pulse ? root.pulse.cards : []

            Rectangle {
                id: indexCard
                required property var modelData
                readonly property bool picked: modelData.selected === true

                width: Math.min(root.width > 0 ? root.width : root.cardW, root.cardW)
                implicitHeight: Math.max(root.minCardH, cardCol.implicitHeight + 2 * root.pad)
                height: implicitHeight
                clip: true
                radius: Theme.radius
                color: indexCard.picked ? Theme.bgSurfaceLight : Theme.bgSurface
                border.width: indexCard.picked ? 2 : 1
                border.color: indexCard.picked ? Theme.primary : Theme.border

                ColumnLayout {
                    id: cardCol
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                    anchors.margins: root.pad
                    spacing: 3

                    Text {
                        Layout.fillWidth: true
                        text: indexCard.modelData.label
                        color: Theme.textPrimary
                        font.family: Theme.fontFamily
                        font.pixelSize: root.fntBase
                        font.bold: true
                        elide: Text.ElideRight
                    }

                    Text {
                        objectName: "indexCardSubtitle"
                        Layout.fillWidth: true
                        text: indexCard.modelData.subtitle || ""
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: root.fntSmall
                        elide: Text.ElideRight
                    }

                    Text {
                        Layout.fillWidth: true
                        text: indexCard.modelData.valueText
                        color: Theme.textBright
                        font.family: Theme.fontFamily
                        font.pixelSize: Math.round(19 * Theme.fontScale)
                        font.bold: true
                        elide: Text.ElideRight
                    }

                    Text {
                        Layout.fillWidth: true
                        text: indexCard.modelData.baseDate + " · " + indexCard.modelData.days + qsTr(" 天")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: root.fntSmall
                        elide: Text.ElideRight
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 4

                        Repeater {
                            model: indexCard.modelData.chgs

                            ColumnLayout {
                                id: chgCol
                                required property var modelData
                                Layout.fillWidth: true
                                Layout.minimumWidth: 0
                                spacing: 1

                                Text {
                                    Layout.fillWidth: true
                                    text: chgCol.modelData.label
                                    color: Theme.textSecondary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: Math.max(9, root.fntSmall - 1)
                                    horizontalAlignment: Text.AlignRight
                                    elide: Text.ElideRight
                                }

                                Text {
                                    Layout.fillWidth: true
                                    text: chgCol.modelData.text
                                    color: root._color(chgCol.modelData.token)
                                    font.family: Theme.fontFamily
                                    font.pixelSize: Math.max(9, root.fntSmall - 1)
                                    font.bold: true
                                    horizontalAlignment: Text.AlignRight
                                    elide: Text.ElideRight
                                }
                            }
                        }
                    }

                    Text {
                        objectName: "indexCardHint"
                        Layout.fillWidth: true
                        visible: indexCard.modelData.hint !== ""
                        text: indexCard.modelData.hint
                        color: Theme.accentYellow
                        font.family: Theme.fontFamily
                        font.pixelSize: root.fntSmall
                        elide: Text.ElideRight
                    }
                }

                MouseArea {
                    objectName: "indexCardHover"
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: if (root.pulse && typeof root.pulse.selectIndex === "function")
                        root.pulse.selectIndex(indexCard.modelData.key)

                    ToolTip.visible: containsMouse && !!indexCard.modelData.toolTipText
                    ToolTip.text: indexCard.modelData.toolTipText || ""
                    ToolTip.delay: 400
                }
            }
        }
    }

    Text {
        objectName: "cardsEmpty"
        Layout.fillWidth: true
        visible: root.mode === "mer" && (root.pulse ? root.pulse.cards.length === 0 : true)
        text: qsTr("还没有指数数据 —— 先在顶部「数据同步 ▾」补齐成交均价历史与工业指数")
        color: Theme.textSecondary
        font.family: Theme.fontFamily
        font.pixelSize: root.fntBase
        wrapMode: Text.WordWrap
    }
}
