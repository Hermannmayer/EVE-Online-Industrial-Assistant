import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../components"

/* 大盘页顶部卡片区：
 * - mode === "chains": 3 张动态产业链卡（T1/T2/Faction）+ 1 张 PLEX/脑浆晴雨表卡（含 7d 剪刀差与「问 AI」）
 * - mode === "mer":    保留原 CCP MER 5 张大盘指数卡
 * ⚠️ 禁用 Theme.fs()；卡片高度由隐式高度驱动并加 clip。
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

    // ── 产业链模式：3 张动态链卡 + 1 张经济晴雨表卡 ──────────
    RowLayout {
        objectName: "chainCardsRow"
        visible: root.mode === "chains"
        Layout.fillWidth: true
        spacing: root.pad

        Repeater {
            model: (root.pulse && root.pulse.dynamicChains) ? root.pulse.dynamicChains.slice(0, 3) : []

            Rectangle {
                id: chainCard
                required property var modelData
                readonly property bool picked: modelData.selected === true

                Layout.fillWidth: true
                Layout.preferredHeight: Math.max(root.minCardH, chainCardCol.implicitHeight + 2 * root.pad)
                clip: true
                radius: Theme.radius
                color: chainCard.picked ? Theme.bgSurfaceLight : Theme.bgSurface
                border.width: chainCard.picked ? 2 : 1
                border.color: chainCard.picked ? (modelData.color || Theme.primary) : Theme.border

                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    onClicked: if (root.pulse)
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
                            text: chainCard.modelData.label
                            color: Theme.textPrimary
                            font.family: Theme.fontFamily
                            font.pixelSize: root.fntBase
                            font.bold: true
                            elide: Text.ElideRight
                        }

                        FButton {
                            compact: true
                            text: qsTr("问AI")
                            onClicked: if (root.pulse)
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
                        text: qsTr("7日剪刀差（成品 %1 · 原料 %2）")
                              .arg(chainCard.modelData.outputChg7Text || "—")
                              .arg(chainCard.modelData.inputChg7Text || "—")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: root.fntSmall
                        elide: Text.ElideRight
                    }
                }
            }
        }

        // 第 4 张：PLEX / 脑浆晴雨表卡
        Rectangle {
            objectName: "barometerCard"
            Layout.fillWidth: true
            Layout.preferredHeight: Math.max(root.minCardH, baroCol.implicitHeight + 2 * root.pad)
            clip: true
            radius: Theme.radius
            color: Theme.bgSurface
            border.width: 1
            border.color: Theme.border

            MouseArea {
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: if (root.pulse)
                    root.pulse.setActiveView("lp_brain")
            }

            ColumnLayout {
                id: baroCol
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: parent.top
                anchors.margins: root.pad
                spacing: Math.round(4 * Theme.fontScale)

                RowLayout {
                    Layout.fillWidth: true

                    Text {
                        Layout.fillWidth: true
                        text: qsTr("PLEX / 脑浆晴雨表")
                        color: Theme.textPrimary
                        font.family: Theme.fontFamily
                        font.pixelSize: root.fntBase
                        font.bold: true
                        elide: Text.ElideRight
                    }

                    FButton {
                        compact: true
                        text: qsTr("详情")
                        onClicked: if (root.pulse)
                            root.pulse.setActiveView("lp_brain")
                    }
                }

                Text {
                    Layout.fillWidth: true
                    text: root.pulse && root.pulse.barometer ? root.pulse.barometer.plexPriceText : "—"
                    color: Theme.textBright
                    font.family: Theme.fontFamily
                    font.pixelSize: Math.round(20 * Theme.fontScale)
                    font.bold: true
                    elide: Text.ElideRight
                }

                Text {
                    Layout.fillWidth: true
                    text: qsTr("PLEX 7日: %1").arg(root.pulse && root.pulse.barometer ? root.pulse.barometer.plexChg7Text : "—")
                    color: root._color(root.pulse && root.pulse.barometer ? root.pulse.barometer.plexChg7Token : "")
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                    elide: Text.ElideRight
                }

                Text {
                    Layout.fillWidth: true
                    text: qsTr("脑浆净收益: %1").arg(root.pulse && root.pulse.barometer ? root.pulse.barometer.netYieldText : "—")
                    color: root._color(root.pulse && root.pulse.barometer ? root.pulse.barometer.netYieldToken : "")
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                    elide: Text.ElideRight
                }
            }
        }
    }

    Text {
        visible: root.mode === "chains" && (!root.pulse || !root.pulse.dynamicChains || root.pulse.dynamicChains.length === 0)
        Layout.fillWidth: true
        text: qsTr("暂无产业链日线数据 —— 请先运行「刷新指数」或切换至「宏观 MER」查看基础五指数。")
        color: Theme.textSecondary
        font.family: Theme.fontFamily
        font.pixelSize: root.fntSmall
        wrapMode: Text.WordWrap
    }

    // ── 宏观 MER 模式：原 5 张大盘指数卡 ──────────────────────
    Flow {
        objectName: "indexCards"
        visible: root.mode === "mer"
        Layout.fillWidth: true
        spacing: root.pad

        Repeater {
            model: root.pulse ? root.pulse.cards : []

            Rectangle {
                id: indexCard
                required property var modelData
                readonly property bool picked: modelData.selected === true

                width: Math.min(root.width > 0 ? root.width : root.cardW, root.cardW)
                height: Math.max(root.minCardH, cardCol.implicitHeight + 2 * root.pad)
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
                    onClicked: if (root.pulse)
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
        text: qsTr("还没有指数数据 —— 先在顶栏点「更新价格」补成交均价历史，再点右上「刷新指数」")
        color: Theme.textSecondary
        font.family: Theme.fontFamily
        font.pixelSize: root.fntBase
        wrapMode: Text.WordWrap
    }
}
