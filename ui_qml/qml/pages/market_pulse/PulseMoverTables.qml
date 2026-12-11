import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../components"

/* 大盘页三张表：篮子成员表 + 异动榜（① 合格成分 / ② 全市场）。
 * 每行采用固定列结构的虚拟化 ListView，消除嵌套 Repeater 与逐像素数组重建。 */
ColumnLayout {
    id: root

    property var pulse: null
    property var tokenColorFn: null
    property int pad: Theme.spacingSm
    property int fntBase: Math.round(12 * Theme.fontScale)
    property int fntSmall: Math.round(11 * Theme.fontScale)
    property int rowH: Math.max(22, Math.round(12 * Theme.fontScale) + 10)
    property int maxTableH: Math.round(360 * Theme.fontScale)

    signal rowMenuRequested(string section, int row, var source, real mouseX, real mouseY)

    spacing: root.pad

    // ── 篮子成员表列宽（单位 px，与表头共用）──────────────
    readonly property int mW1: Math.round(84 * Theme.fontScale)
    readonly property int mW2: Math.round(104 * Theme.fontScale)
    readonly property int mW3: Math.round(78 * Theme.fontScale)
    readonly property int mW4: Math.round(74 * Theme.fontScale)
    readonly property int mW5: Math.round(52 * Theme.fontScale)
    readonly property int mFixed: mW1 + mW2 + mW3 + mW4 + mW5

    // ── 异动榜列宽（单位 px，两张异动榜共用）───────────────
    readonly property int vW1: Math.round(104 * Theme.fontScale)
    readonly property int vW2: Math.round(72 * Theme.fontScale)
    readonly property int vW3: Math.round(96 * Theme.fontScale)
    readonly property int vW4: Math.round(64 * Theme.fontScale)
    readonly property int vW5: Math.round(46 * Theme.fontScale)
    readonly property int vW6: Math.round(110 * Theme.fontScale)
    readonly property int vFixed: vW1 + vW2 + vW3 + vW4 + vW5 + vW6

    function _color(token) {
        return root.tokenColorFn ? root.tokenColorFn(token) : Theme.textSecondary
    }

    function _nameW(total, fixed) {
        return Math.max(90, total - fixed)
    }

    // ── 4. 篮子成员表 ──────────────────────────────────────
    FSection {
        objectName: "memberSection"
        title: qsTr("篮子成员 · ") + (root.pulse ? root.pulse.membersNote : "")

        Column {
            id: memberTable

            readonly property int nameW: root._nameW(width, root.mFixed)

            Layout.fillWidth: true
            spacing: 0

            Row {
                width: memberTable.width
                height: root.rowH

                Text {
                    width: memberTable.nameW
                    height: parent.height
                    text: qsTr("成分")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideRight
                }
                Text {
                    width: root.mW1
                    height: parent.height
                    text: qsTr("权重")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                    horizontalAlignment: Text.AlignRight
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideRight
                }
                Text {
                    width: root.mW2
                    height: parent.height
                    text: qsTr("现价")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                    horizontalAlignment: Text.AlignRight
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideRight
                }
                Text {
                    width: root.mW3
                    height: parent.height
                    text: qsTr("30 日涨跌")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                    horizontalAlignment: Text.AlignRight
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideRight
                }
                Text {
                    width: root.mW4
                    height: parent.height
                    text: qsTr("贡献")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                    horizontalAlignment: Text.AlignRight
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideRight
                }
                Text {
                    width: root.mW5
                    height: parent.height
                    text: qsTr("触顶")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                    horizontalAlignment: Text.AlignRight
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideRight
                }
            }

            ListView {
                id: memberList
                width: memberTable.width
                height: Math.min(root.maxTableH, Math.max(0, count * root.rowH))
                visible: count > 0
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                interactive: contentHeight > height
                model: root.pulse ? root.pulse.members : []

                ScrollBar.vertical: ScrollBar {
                    policy: ScrollBar.AsNeeded
                }

                delegate: Rectangle {
                    id: memberRow

                    required property var modelData
                    required property int index

                    width: memberList.width
                    height: root.rowH
                    color: index % 2 === 1 ? Theme.bgDark : Theme.bgSurface

                    Row {
                        anchors.fill: parent

                        Text {
                            width: memberTable.nameW
                            height: parent.height
                            text: memberRow.modelData.name
                            color: Theme.textPrimary
                            font.family: Theme.fontFamily
                            font.pixelSize: root.fntBase
                            verticalAlignment: Text.AlignVCenter
                            elide: Text.ElideRight
                        }
                        Text {
                            width: root.mW1
                            height: parent.height
                            text: memberRow.modelData.weightText
                            color: Theme.textPrimary
                            font.family: Theme.fontFamily
                            font.pixelSize: root.fntBase
                            horizontalAlignment: Text.AlignRight
                            verticalAlignment: Text.AlignVCenter
                            elide: Text.ElideRight
                        }
                        Text {
                            width: root.mW2
                            height: parent.height
                            text: memberRow.modelData.priceText
                            color: Theme.textPrimary
                            font.family: Theme.fontFamily
                            font.pixelSize: root.fntBase
                            horizontalAlignment: Text.AlignRight
                            verticalAlignment: Text.AlignVCenter
                            elide: Text.ElideRight
                        }
                        Text {
                            width: root.mW3
                            height: parent.height
                            text: memberRow.modelData.chg30Text
                            color: root._color(memberRow.modelData.chg30Token)
                            font.family: Theme.fontFamily
                            font.pixelSize: root.fntBase
                            horizontalAlignment: Text.AlignRight
                            verticalAlignment: Text.AlignVCenter
                            elide: Text.ElideRight
                        }
                        Text {
                            width: root.mW4
                            height: parent.height
                            text: memberRow.modelData.contribText
                            color: root._color(memberRow.modelData.contribToken)
                            font.family: Theme.fontFamily
                            font.pixelSize: root.fntBase
                            horizontalAlignment: Text.AlignRight
                            verticalAlignment: Text.AlignVCenter
                            elide: Text.ElideRight
                        }
                        Text {
                            width: root.mW5
                            height: parent.height
                            text: memberRow.modelData.capped ? qsTr("已触顶") : ""
                            color: Theme.accentYellow
                            font.family: Theme.fontFamily
                            font.pixelSize: root.fntSmall
                            verticalAlignment: Text.AlignVCenter
                            elide: Text.ElideRight
                        }
                    }

                    MouseArea {
                        id: memberClickArea

                        objectName: "memberRowClick"
                        anchors.fill: parent
                        acceptedButtons: Qt.LeftButton | Qt.RightButton
                        cursorShape: Qt.PointingHandCursor
                        onClicked: function (mouse) {
                            if (mouse.button === Qt.RightButton)
                                root.rowMenuRequested("member", memberRow.index, memberClickArea,
                                                      mouse.x, mouse.y)
                            else if (root.pulse)
                                root.pulse.openMember(memberRow.index)
                        }
                    }
                }
            }

            Text {
                objectName: "membersEmpty"
                width: memberTable.width
                height: root.rowH
                visible: root.pulse ? root.pulse.members.length === 0 : true
                text: qsTr("（没有成分行）")
                color: Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: root.fntSmall
                verticalAlignment: Text.AlignVCenter
            }
        }
    }

    // ── 5a. 异动榜 ① 合格成分 ─────────────────────────────
    FSection {
        objectName: "qualifiedSection"
        title: qsTr("异动榜 ① 合格成分（过准入 + 流动性门槛，可信） · ")
               + (root.pulse ? root.pulse.moversNote : "")

        Column {
            id: qualifiedTable

            readonly property int nameW: root._nameW(width, root.vFixed)

            Layout.fillWidth: true
            spacing: 0

            Row {
                width: qualifiedTable.width
                height: root.rowH

                Text {
                    width: qualifiedTable.nameW
                    height: parent.height
                    text: qsTr("物品")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideRight
                }
                Text {
                    width: root.vW1
                    height: parent.height
                    text: qsTr("现价")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                    horizontalAlignment: Text.AlignRight
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideRight
                }
                Text {
                    width: root.vW2
                    height: parent.height
                    text: qsTr("涨跌")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                    horizontalAlignment: Text.AlignRight
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideRight
                }
                Text {
                    width: root.vW3
                    height: parent.height
                    text: qsTr("日成交量")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                    horizontalAlignment: Text.AlignRight
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideRight
                }
                Text {
                    width: root.vW4
                    height: parent.height
                    text: qsTr("量比")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                    horizontalAlignment: Text.AlignRight
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideRight
                }
                Text {
                    width: root.vW5
                    height: parent.height
                    text: qsTr("流动性")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                    horizontalAlignment: Text.AlignRight
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideRight
                }
                Text {
                    width: root.vW6
                    height: parent.height
                    text: qsTr("命中指数")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                    horizontalAlignment: Text.AlignRight
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideRight
                }
            }

            ListView {
                id: qualifiedList
                width: qualifiedTable.width
                height: Math.min(root.maxTableH, Math.max(0, count * root.rowH))
                visible: count > 0
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                interactive: contentHeight > height
                model: root.pulse ? root.pulse.qualifiedMovers : []

                ScrollBar.vertical: ScrollBar {
                    policy: ScrollBar.AsNeeded
                }

                delegate: Rectangle {
                    id: qualifiedRow

                    required property var modelData
                    required property int index

                    width: qualifiedList.width
                    height: root.rowH
                    color: index % 2 === 1 ? Theme.bgDark : Theme.bgSurface

                    Row {
                        anchors.fill: parent

                        Text {
                            width: qualifiedTable.nameW
                            height: parent.height
                            text: qualifiedRow.modelData.name
                            color: Theme.textPrimary
                            font.family: Theme.fontFamily
                            font.pixelSize: root.fntBase
                            verticalAlignment: Text.AlignVCenter
                            elide: Text.ElideRight
                        }
                        Text {
                            width: root.vW1
                            height: parent.height
                            text: qualifiedRow.modelData.priceText
                            color: Theme.textPrimary
                            font.family: Theme.fontFamily
                            font.pixelSize: root.fntBase
                            horizontalAlignment: Text.AlignRight
                            verticalAlignment: Text.AlignVCenter
                            elide: Text.ElideRight
                        }
                        Text {
                            width: root.vW2
                            height: parent.height
                            text: qualifiedRow.modelData.chgText
                            color: root._color(qualifiedRow.modelData.chgToken)
                            font.family: Theme.fontFamily
                            font.pixelSize: root.fntBase
                            font.bold: true
                            horizontalAlignment: Text.AlignRight
                            verticalAlignment: Text.AlignVCenter
                            elide: Text.ElideRight
                        }
                        Text {
                            width: root.vW3
                            height: parent.height
                            text: qualifiedRow.modelData.volumeText
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: root.fntSmall
                            horizontalAlignment: Text.AlignRight
                            verticalAlignment: Text.AlignVCenter
                            elide: Text.ElideRight
                        }
                        Text {
                            width: root.vW4
                            height: parent.height
                            text: qualifiedRow.modelData.ratioText
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: root.fntSmall
                            horizontalAlignment: Text.AlignRight
                            verticalAlignment: Text.AlignVCenter
                            elide: Text.ElideRight
                        }
                        Text {
                            width: root.vW5
                            height: parent.height
                            text: qualifiedRow.modelData.thin ? qsTr("薄")
                                  : (qualifiedRow.modelData.extreme ? qsTr("极端") : "")
                            color: qualifiedRow.modelData.thin ? Theme.accentYellow : Theme.accentOrange
                            font.family: Theme.fontFamily
                            font.pixelSize: root.fntSmall
                            verticalAlignment: Text.AlignVCenter
                            elide: Text.ElideRight
                        }
                        Text {
                            width: root.vW6
                            height: parent.height
                            text: qualifiedRow.modelData.indexText
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: root.fntSmall
                            horizontalAlignment: Text.AlignRight
                            verticalAlignment: Text.AlignVCenter
                            elide: Text.ElideRight
                        }
                    }

                    MouseArea {
                        id: qualifiedClickArea

                        objectName: "qualifiedRowClick"
                        anchors.fill: parent
                        acceptedButtons: Qt.LeftButton | Qt.RightButton
                        cursorShape: Qt.PointingHandCursor
                        onClicked: function (mouse) {
                            if (mouse.button === Qt.RightButton)
                                root.rowMenuRequested("qualified", qualifiedRow.index, qualifiedClickArea,
                                                      mouse.x, mouse.y)
                            else if (root.pulse)
                                root.pulse.openMover("qualified", qualifiedRow.index)
                        }
                    }
                }
            }

            Text {
                objectName: "qualifiedEmpty"
                width: qualifiedTable.width
                height: root.rowH
                visible: root.pulse ? root.pulse.qualifiedMovers.length === 0 : true
                text: qsTr("（没有合格成分异动 —— 样本不足或都在阈值内）")
                color: Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: root.fntSmall
                verticalAlignment: Text.AlignVCenter
            }
        }
    }

    // ── 5b. 异动榜 ② 全市场 ───────────────────────────────
    FSection {
        objectName: "marketSection"
        title: qsTr("异动榜 ② 全市场（未过指数准入的也列出来，只作线索；标「极端」的是 ≥200% 的大幅波动）")

        Column {
            id: marketTable

            readonly property int nameW: root._nameW(width, root.vFixed)

            Layout.fillWidth: true
            spacing: 0

            Row {
                width: marketTable.width
                height: root.rowH

                Text {
                    width: marketTable.nameW
                    height: parent.height
                    text: qsTr("物品")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideRight
                }
                Text {
                    width: root.vW1
                    height: parent.height
                    text: qsTr("现价")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                    horizontalAlignment: Text.AlignRight
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideRight
                }
                Text {
                    width: root.vW2
                    height: parent.height
                    text: qsTr("涨跌")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                    horizontalAlignment: Text.AlignRight
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideRight
                }
                Text {
                    width: root.vW3
                    height: parent.height
                    text: qsTr("日成交量")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                    horizontalAlignment: Text.AlignRight
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideRight
                }
                Text {
                    width: root.vW4
                    height: parent.height
                    text: qsTr("量比")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                    horizontalAlignment: Text.AlignRight
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideRight
                }
                Text {
                    width: root.vW5
                    height: parent.height
                    text: qsTr("流动性")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                    horizontalAlignment: Text.AlignRight
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideRight
                }
                Text {
                    width: root.vW6
                    height: parent.height
                    text: qsTr("命中指数")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                    horizontalAlignment: Text.AlignRight
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideRight
                }
            }

            ListView {
                id: marketList
                width: marketTable.width
                height: Math.min(root.maxTableH, Math.max(0, count * root.rowH))
                visible: count > 0
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                interactive: contentHeight > height
                model: root.pulse ? root.pulse.marketMovers : []

                ScrollBar.vertical: ScrollBar {
                    policy: ScrollBar.AsNeeded
                }

                delegate: Rectangle {
                    id: marketRow

                    required property var modelData
                    required property int index

                    width: marketList.width
                    height: root.rowH
                    color: index % 2 === 1 ? Theme.bgDark : Theme.bgSurface

                    Row {
                        anchors.fill: parent

                        Text {
                            width: marketTable.nameW
                            height: parent.height
                            text: marketRow.modelData.name
                            color: Theme.textPrimary
                            font.family: Theme.fontFamily
                            font.pixelSize: root.fntBase
                            verticalAlignment: Text.AlignVCenter
                            elide: Text.ElideRight
                        }
                        Text {
                            width: root.vW1
                            height: parent.height
                            text: marketRow.modelData.priceText
                            color: Theme.textPrimary
                            font.family: Theme.fontFamily
                            font.pixelSize: root.fntBase
                            horizontalAlignment: Text.AlignRight
                            verticalAlignment: Text.AlignVCenter
                            elide: Text.ElideRight
                        }
                        Text {
                            width: root.vW2
                            height: parent.height
                            text: marketRow.modelData.chgText
                            color: root._color(marketRow.modelData.chgToken)
                            font.family: Theme.fontFamily
                            font.pixelSize: root.fntBase
                            font.bold: true
                            horizontalAlignment: Text.AlignRight
                            verticalAlignment: Text.AlignVCenter
                            elide: Text.ElideRight
                        }
                        Text {
                            width: root.vW3
                            height: parent.height
                            text: marketRow.modelData.volumeText
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: root.fntSmall
                            horizontalAlignment: Text.AlignRight
                            verticalAlignment: Text.AlignVCenter
                            elide: Text.ElideRight
                        }
                        Text {
                            width: root.vW4
                            height: parent.height
                            text: marketRow.modelData.ratioText
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: root.fntSmall
                            horizontalAlignment: Text.AlignRight
                            verticalAlignment: Text.AlignVCenter
                            elide: Text.ElideRight
                        }
                        Text {
                            width: root.vW5
                            height: parent.height
                            text: marketRow.modelData.thin ? qsTr("薄")
                                  : (marketRow.modelData.extreme ? qsTr("极端") : "")
                            color: marketRow.modelData.thin ? Theme.accentYellow : Theme.accentOrange
                            font.family: Theme.fontFamily
                            font.pixelSize: root.fntSmall
                            verticalAlignment: Text.AlignVCenter
                            elide: Text.ElideRight
                        }
                        Text {
                            width: root.vW6
                            height: parent.height
                            text: marketRow.modelData.indexText
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: root.fntSmall
                            horizontalAlignment: Text.AlignRight
                            verticalAlignment: Text.AlignVCenter
                            elide: Text.ElideRight
                        }
                    }

                    MouseArea {
                        id: marketClickArea

                        objectName: "marketRowClick"
                        anchors.fill: parent
                        acceptedButtons: Qt.LeftButton | Qt.RightButton
                        cursorShape: Qt.PointingHandCursor
                        onClicked: function (mouse) {
                            if (mouse.button === Qt.RightButton)
                                root.rowMenuRequested("market", marketRow.index, marketClickArea,
                                                      mouse.x, mouse.y)
                            else if (root.pulse)
                                root.pulse.openMover("market", marketRow.index)
                        }
                    }
                }
            }

            Text {
                objectName: "marketEmpty"
                width: marketTable.width
                height: root.rowH
                visible: root.pulse ? root.pulse.marketMovers.length === 0 : true
                text: qsTr("（全市场区没有异动数据）")
                color: Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: root.fntSmall
                verticalAlignment: Text.AlignVCenter
            }
        }
    }
}
