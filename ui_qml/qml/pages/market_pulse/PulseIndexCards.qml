import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../components"

/* 大盘页指数卡片区：5 张大盘指数卡 + 空态提示。 */
ColumnLayout {
    id: root

    property var pulse: null
    property var tokenColorFn: null
    property int pad: Theme.spacingSm
    property int fntBase: Math.round(12 * Theme.fontScale)
    property int fntSmall: Math.round(11 * Theme.fontScale)
    property int cardW: Math.round(226 * Theme.fontScale)
    property int cardH: Math.round(130 * Theme.fontScale)
    property int chgColW: Math.round(38 * Theme.fontScale)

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

                width: root.cardW
                height: root.cardH
                radius: Theme.radius
                color: indexCard.picked ? Theme.bgSurfaceLight : Theme.bgSurface
                border.width: indexCard.picked ? 2 : 1
                border.color: indexCard.picked ? Theme.primary : Theme.border

                Column {
                    anchors.fill: parent
                    anchors.margins: root.pad
                    spacing: 2

                    Text {
                        width: parent.width
                        text: indexCard.modelData.label
                        color: Theme.textPrimary
                        font.family: Theme.fontFamily
                        font.pixelSize: root.fntBase
                        font.bold: true
                        elide: Text.ElideRight
                    }

                    Text {
                        objectName: "indexCardSubtitle"
                        width: parent.width
                        text: indexCard.modelData.subtitle || ""
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: root.fntSmall
                        elide: Text.ElideRight
                    }

                    Text {
                        text: indexCard.modelData.valueText
                        color: Theme.textBright
                        font.family: Theme.fontFamily
                        font.pixelSize: Math.round(19 * Theme.fontScale)
                        font.bold: true
                    }

                    Text {
                        width: parent.width
                        text: indexCard.modelData.baseDate + " · " + indexCard.modelData.days + qsTr(" 天")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: root.fntSmall
                        elide: Text.ElideRight
                    }

                    Row {
                        spacing: 2

                        Repeater {
                            model: indexCard.modelData.chgs

                            Column {
                                id: chgCol

                                required property var modelData

                                width: root.chgColW

                                Text {
                                    width: parent.width
                                    text: chgCol.modelData.label
                                    color: Theme.textSecondary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: root.fntSmall
                                    horizontalAlignment: Text.AlignRight
                                }

                                Text {
                                    width: parent.width
                                    text: chgCol.modelData.text
                                    color: root._color(chgCol.modelData.token)
                                    font.family: Theme.fontFamily
                                    font.pixelSize: root.fntSmall
                                    font.bold: true
                                    horizontalAlignment: Text.AlignRight
                                }
                            }
                        }
                    }

                    Text {
                        objectName: "indexCardHint"
                        width: parent.width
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
