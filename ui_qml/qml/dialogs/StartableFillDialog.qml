import QtQuick
import QtQuick.Layouts
import "../components"

/* 「从库存填充」挑选框（E：动作式）。
 *
 * 与「可开工」第三视图（P2）的区别：那是**看**榜单，这里是**做** —— 勾选后
 * 一次性落成 pending 计划行。两个入口共用 services.bom_expander.reverse_lookup，
 * 不另写一套口径。
 *
 * 整行可点（不依赖 FCheckBox 的 API）：一个方形指示块 + MouseArea，
 * 少一层组件依赖，样式也不会和表格行打架。
 */
Rectangle {
    id: root

    objectName: "startableFillDialog"
    /* 名字不叫 bridge：那是页面级的 context property，本框挂在外壳层时也能兜住 */
    property var hostBridge: (typeof bridge !== "undefined") ? bridge : null

    visible: hostBridge ? hostBridge.startableFillOpen : false
    color: "transparent"
    z: 200

    signal closeRequested()

    Rectangle {
        anchors.fill: parent
        color: Theme.bgDark
        opacity: 0.55

        MouseArea {
            anchors.fill: parent
            onClicked: root.closeRequested()
        }
    }

    Rectangle {
        anchors.centerIn: parent
        width: Math.round(560 * Theme.fontScale)
        height: Math.round(440 * Theme.fontScale)
        radius: Theme.radius
        color: Theme.bgSurface
        border.width: 1
        border.color: Theme.border

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: Theme.spacingLg
            spacing: Theme.spacingSm

            Text {
                objectName: "startableFillTitle"
                text: qsTr("从库存填充生产计划")
                color: Theme.textPrimary
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fs(15)
                font.weight: Font.DemiBold
            }

            Text {
                objectName: "startableFillSummary"
                text: root.hostBridge ? root.hostBridge.startableFillSummary : ""
                color: Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fs(11)
            }

            ListView {
                objectName: "startableFillList"
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                spacing: 1
                model: root.hostBridge ? root.hostBridge.startableFillRows : []

                delegate: Rectangle {
                    id: rowItem
                    required property int index
                    required property var modelData

                    width: ListView.view.width
                    height: Math.round(30 * Theme.fontScale)
                    color: rowHover.containsMouse ? Theme.bgHover : "transparent"

                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 4
                        anchors.rightMargin: 4
                        spacing: Theme.spacingSm

                        /* 选中指示块：不需要 FCheckBox 也能一眼看出勾没勾 */
                        Rectangle {
                            Layout.preferredWidth: Math.round(14 * Theme.fontScale)
                            Layout.preferredHeight: Layout.preferredWidth
                            radius: 3
                            color: rowItem.modelData.selected ? Theme.primary : "transparent"
                            border.width: 1
                            border.color: rowItem.modelData.selected ? Theme.primary : Theme.border
                        }

                        Text {
                            text: rowItem.modelData.name
                            Layout.fillWidth: true
                            elide: Text.ElideRight
                            color: Theme.textPrimary
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.fs(12)
                        }
                        Text {
                            text: qsTr("可跑 %1").arg(rowItem.modelData.runs)
                            Layout.preferredWidth: 70
                            horizontalAlignment: Text.AlignRight
                            color: Theme.accentGreen
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.fs(12)
                        }
                        Text {
                            text: qsTr("ME %1").arg(rowItem.modelData.me_level)
                            Layout.preferredWidth: 60
                            horizontalAlignment: Text.AlignRight
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.fs(11)
                        }
                    }

                    MouseArea {
                        id: rowHover
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: if (root.hostBridge) root.hostBridge.toggleStartableFillRow(rowItem.index)
                    }
                }
            }

            Text {
                objectName: "startableFillEmpty"
                Layout.fillWidth: true
                visible: !root.hostBridge || (root.hostBridge.startableFillRows || []).length === 0
                text: qsTr("当前材料机库里没有能立刻开工的蓝图。先去「仓库管理」看看缺什么料。")
                wrapMode: Text.Wrap
                color: Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fs(11)
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spacingSm

                Item {
                    Layout.fillWidth: true
                }
                FButton {
                    objectName: "startableFillCancel"
                    text: qsTr("取消")
                    compact: true
                    onClicked: root.closeRequested()
                }
                FButton {
                    objectName: "startableFillConfirm"
                    text: qsTr("生成计划行")
                    compact: true
                    primary: true
                    onClicked: {
                        if (root.hostBridge)
                            root.hostBridge.fillPlansFromStock();
                        root.closeRequested();
                    }
                }
            }
        }
    }

    Keys.onEscapePressed: root.closeRequested()
}
