import QtQuick
import QtQuick.Controls

/* Fluent / 莱茵生命菜单分隔线 —— 不可见时高度压零，显式使用主题色绘制。 */
MenuSeparator {
    id: root

    height: visible ? implicitHeight : 0
    implicitHeight: 9
    padding: 0
    topPadding: 4
    bottomPadding: 4
    leftPadding: 8
    rightPadding: 8

    contentItem: Item {
        implicitHeight: 1

        Rectangle {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            height: 1
            color: Theme.border
        }

        Rectangle {
            visible: Theme.isRhine
            anchors.left: parent.left
            anchors.verticalCenter: parent.verticalCenter
            width: 14
            height: 1
            color: Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, 0.65)
        }
    }
}
