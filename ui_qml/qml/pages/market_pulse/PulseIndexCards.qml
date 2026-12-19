import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../components"

/* 大盘页指数卡片区：5 张大盘指数卡 + 空态提示。
 *
 * 重构要点：
 * - 去掉写死 `cardH: 130`，卡片高度由内容隐式高度驱动并加 `clip: true`，彻底消除底部文字溢出
 * - 涨跌幅区改为 `RowLayout` 均分卡片宽度（取代写死 `chgColW: 38`），避免两位数涨跌幅撞列或出框
 */
ColumnLayout {
    id: root

    property var pulse: null
    property var tokenColorFn: null
    property int pad: Theme.spacingSm
    property int fntBase: Math.round(12 * Theme.fontScale)
    property int fntSmall: Math.round(11 * Theme.fontScale)
    property int cardW: Math.round(244 * Theme.fontScale)
    property int minCardH: Math.round(142 * Theme.fontScale)

    spacing: root.pad

    function _color(token) {
        return root.tokenColorFn ? root.tokenColorFn(token) : Theme.textSecondary
    }

    Flow {
        objectName: "indexCards"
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
        visible: root.pulse ? root.pulse.cards.length === 0 : true
        text: qsTr("还没有指数数据 —— 先在顶栏点「更新价格」补成交均价历史，再点右上「刷新指数」")
        color: Theme.textSecondary
        font.family: Theme.fontFamily
        font.pixelSize: root.fntBase
        wrapMode: Text.WordWrap
    }
}
