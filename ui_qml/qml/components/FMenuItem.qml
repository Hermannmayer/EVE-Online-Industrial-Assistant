import QtQuick
import QtQuick.Controls
import QtQuick.Shapes

/* Fluent / 莱茵生命菜单项 —— 压零不可见项高度并完整适配表面、文字、勾选框与子菜单箭头。
 *
 * 声明式写入 `FMenu` 的 `FMenuItem` 不会走 `Menu.delegate`，因此必须在这里显式覆盖
 * `background` / `contentItem` / `indicator` / `arrow`，彻底摆脱 Qt FluentWinUI3
 * 的中性灰默认渲染。
 */
MenuItem {
    id: root

    height: visible ? implicitHeight : 0
    implicitHeight: Math.max(28, Math.round(30 * Theme.fontScale))
    leftPadding: root.checkable ? 28 : Theme.spacingMd
    rightPadding: root.subMenu ? 26 : Theme.spacingMd
    topPadding: 0
    bottomPadding: 0

    // 勾选指示器（如工具栏区域多选菜单）
    indicator: Rectangle {
        visible: root.checkable
        x: 8
        anchors.verticalCenter: parent.verticalCenter
        width: 14
        height: 14
        radius: Theme.radiusSmall
        color: root.checked ? Theme.primary : "transparent"
        border.width: root.checked ? 0 : 1
        border.color: root.highlighted ? Theme.primary : Theme.border

        Shape {
            anchors.centerIn: parent
            width: 10
            height: 10
            visible: root.checked

            ShapePath {
                strokeColor: Theme.textOnPrimary
                strokeWidth: 1.8
                fillColor: "transparent"
                capStyle: ShapePath.RoundCap
                joinStyle: ShapePath.RoundJoin
                startX: 1; startY: 5
                PathLine { x: 4; y: 8 }
                PathLine { x: 9; y: 2 }
            }
        }
    }

    // 二级子菜单箭头
    arrow: Shape {
        visible: root.subMenu
        x: root.width - width - 8
        anchors.verticalCenter: parent.verticalCenter
        width: 10
        height: 10

        ShapePath {
            strokeColor: root.highlighted ? Theme.primary : Theme.textSecondary
            strokeWidth: 1.6
            fillColor: "transparent"
            capStyle: ShapePath.RoundCap
            joinStyle: ShapePath.RoundJoin
            startX: 3; startY: 2
            PathLine { x: 7; y: 5 }
            PathLine { x: 3; y: 8 }
        }
    }

    contentItem: Text {
        leftPadding: root.checkable ? 20 : 0
        rightPadding: root.subMenu ? 14 : 0
        text: root.text
        font.family: Theme.fontFamily
        font.pixelSize: Theme.fs(12)
        font.weight: (Theme.isRhine && root.highlighted) ? Font.DemiBold : Font.Normal
        color: !root.enabled
               ? Theme.textSecondary
               : (root.highlighted ? Theme.textBright : Theme.textPrimary)
        opacity: root.enabled ? 1.0 : 0.48
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }

    background: Rectangle {
        radius: Theme.radiusSmall
        color: root.highlighted ? Theme.tableRowHoverBg : "transparent"
        border.width: (Theme.isRhine && root.highlighted) ? 1 : 0
        border.color: Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, 0.35)

        // 莱茵悬停左侧强调色竖条
        Rectangle {
            visible: Theme.isRhine && root.highlighted
            anchors.left: parent.left
            anchors.top: parent.top
            anchors.bottom: parent.bottom
            anchors.topMargin: 4
            anchors.bottomMargin: 4
            width: 3
            radius: 1
            color: Theme.primary
        }
    }
}
