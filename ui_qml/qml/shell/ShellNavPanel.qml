import QtQuick
import QtQuick.Controls
import QtQuick.Shapes

/* 左侧导航（阶段 5 批次 6.1；莱茵生命主题适配）——
   条目来自 `shell.navItems`（Python 侧的 `NAV_TREE`，单一来源不复制到 QML）。

   设计约定：顶部始终显示应用真实 Logo（`shell.logoSource`，随深/浅色自动切换），
   不替换为文字或虚构图标；莱茵主题下在原 Logo 外围提供可切换的 `cell`（精密准星光晕）
   与 `plate`（切角工业铭牌底座）两种边框适配，并附带弹簧阻尼垂直高亮条。
*/
Item {
    id: root

    implicitWidth: 160

    property bool collapsed: false
    signal toggleCollapsed()
    readonly property int leftInset: collapsed ? 16 : Theme.spacingMd
    readonly property int activeNavIndex: {
        const items = shell.navItems || []
        for (let i = 0; i < items.length; ++i) {
            if (items[i] && items[i].key === shell.currentKey)
                return i
        }
        return -1
    }

    // ── 顶部 Logo 区域（保留原图 shell.logoSource，莱茵模式下按界面风格适配外框）──
    Item {
        id: logoSlot
        anchors.top: parent.top
        anchors.topMargin: Theme.spacingMd
        anchors.horizontalCenter: parent.horizontalCenter
        width: 132
        height: 44

        readonly property bool isPlate: Theme.rhineLogoStyle === "plate"

        // 莱茵模式 · Plate 适配框：切角工业铭牌底座 + 左侧强调色竖条
        Item {
            anchors.fill: parent
            visible: Theme.isRhine && logoSlot.isPlate

            Shape {
                anchors.fill: parent
                ShapePath {
                    strokeColor: Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, 0.52)
                    strokeWidth: 1
                    fillColor: Qt.rgba(Theme.bgSurfaceLight.r, Theme.bgSurfaceLight.g, Theme.bgSurfaceLight.b, Theme.isDark ? 0.72 : 0.85)
                    startX: 8; startY: 1
                    PathLine { x: logoSlot.width - 1; y: 1 }
                    PathLine { x: logoSlot.width - 1; y: logoSlot.height - 9 }
                    PathLine { x: logoSlot.width - 9; y: logoSlot.height - 1 }
                    PathLine { x: 1; y: logoSlot.height - 1 }
                    PathLine { x: 1; y: 8 }
                    PathLine { x: 8; y: 1 }
                }
            }

            Rectangle {
                anchors.left: parent.left
                anchors.leftMargin: 3
                anchors.verticalCenter: parent.verticalCenter
                width: 3
                height: 22
                color: Theme.primary
            }
        }

        // 莱茵模式 · Cell 适配框：柔和呼吸强调色光晕 + 四角精密 L 准星
        Item {
            id: cellFrame
            anchors.fill: parent
            visible: Theme.isRhine && !logoSlot.isPlate

            Rectangle {
                id: logoHalo
                anchors.centerIn: parent
                width: 86
                height: 40
                radius: 20
                opacity: 0.7
                gradient: RadialGradient {
                    centerX: logoHalo.width / 2
                    centerY: logoHalo.height / 2
                    centerRadius: logoHalo.width / 2
                    focalX: logoHalo.width / 2
                    focalY: logoHalo.height / 2
                    GradientStop {
                        position: 0.0
                        color: Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, Theme.isDark ? 0.22 : 0.14)
                    }
                    GradientStop { position: 1.0; color: "transparent" }
                }

                SequentialAnimation on opacity {
                    running: cellFrame.visible && !Theme.reducedMotion
                    loops: Animation.Infinite
                    NumberAnimation { to: 1.0; duration: 2200; easing.type: Easing.InOutSine }
                    NumberAnimation { to: 0.45; duration: 2200; easing.type: Easing.InOutSine }
                }
            }

            readonly property color retCol: Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, logoMouse.containsMouse ? 0.95 : 0.48)
            // 四角 L 准星
            Rectangle { anchors.left: parent.left; anchors.leftMargin: 12; anchors.top: parent.top; width: 7; height: 1; color: cellFrame.retCol }
            Rectangle { anchors.left: parent.left; anchors.leftMargin: 12; anchors.top: parent.top; width: 1; height: 7; color: cellFrame.retCol }
            Rectangle { anchors.right: parent.right; anchors.rightMargin: 12; anchors.top: parent.top; width: 7; height: 1; color: cellFrame.retCol }
            Rectangle { anchors.right: parent.right; anchors.rightMargin: 12; anchors.top: parent.top; width: 1; height: 7; color: cellFrame.retCol }
            Rectangle { anchors.left: parent.left; anchors.leftMargin: 12; anchors.bottom: parent.bottom; width: 7; height: 1; color: cellFrame.retCol }
            Rectangle { anchors.left: parent.left; anchors.leftMargin: 12; anchors.bottom: parent.bottom; width: 1; height: 7; color: cellFrame.retCol }
            Rectangle { anchors.right: parent.right; anchors.rightMargin: 12; anchors.bottom: parent.bottom; width: 7; height: 1; color: cellFrame.retCol }
            Rectangle { anchors.right: parent.right; anchors.rightMargin: 12; anchors.bottom: parent.bottom; width: 1; height: 7; color: cellFrame.retCol }
        }

        // 始终渲染应用真实 Logo（深/浅色由 shell.logoSource 自动切换）
        Image {
            id: logo
            anchors.centerIn: parent
            height: 36
            sourceSize.height: 40
            fillMode: Image.PreserveAspectFit
            smooth: true
            source: shell.logoSource
        }

        MouseArea {
            id: logoMouse
            anchors.fill: parent
            enabled: Theme.isRhine
            hoverEnabled: Theme.isRhine
            cursorShape: Theme.isRhine ? Qt.PointingHandCursor : Qt.ArrowCursor
            onClicked: Theme.setRhineOption("logo_style", logoSlot.isPlate ? "cell" : "plate")
        }
    }

    ListView {
        id: navList
        anchors.top: logoSlot.bottom
        anchors.topMargin: Theme.spacingMd
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: collapseBtn.top
        clip: true
        model: shell.navItems
        boundsBehavior: Flickable.StopAtBounds

        // 莱茵生命弹簧阻尼当前页指示条
        Rectangle {
            id: rhineNavIndicator
            z: 5
            x: 4
            width: 3
            height: 16
            radius: 1
            color: Theme.primary
            visible: Theme.isRhine && root.activeNavIndex >= 0
            y: Math.max(0, root.activeNavIndex * 28 + 6 - navList.contentY)

            Behavior on y {
                enabled: !Theme.reducedMotion
                SpringAnimation {
                    spring: 5.5
                    damping: 0.42
                    mass: 0.7
                }
            }
        }

        delegate: Item {
            required property var modelData
            width: navList.width
            height: 28

            readonly property bool isCurrent: shell.currentKey === modelData.key

            // 页面行：图标 + 文本，当前页高亮
            Rectangle {
                anchors.fill: parent
                anchors.leftMargin: 4
                anchors.rightMargin: 4
                radius: Theme.radiusSmall
                color: isCurrent
                       ? (Theme.isRhine ? Theme.tableRowSelectedBg : Theme.bgSurfaceLight)
                       : (rowMouse.containsMouse ? Theme.tableRowHoverBg : "transparent")
                border.width: (Theme.isRhine && isCurrent) ? 1 : 0
                border.color: Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, 0.42)

                Image {
                    id: rowIcon
                    anchors.left: parent.left
                    anchors.leftMargin: root.leftInset - 4
                    anchors.verticalCenter: parent.verticalCenter
                    width: 16
                    height: 16
                    sourceSize.width: 16
                    sourceSize.height: 16
                    fillMode: Image.PreserveAspectFit
                    source: modelData.icon !== "" ?
                            "image://phosphor/" + modelData.icon + "?c=" +
                            encodeURIComponent(modelData.color) + "&s=16" : ""
                }

                Text {
                    visible: !root.collapsed
                    anchors.left: rowIcon.right
                    anchors.leftMargin: 8
                    anchors.right: parent.right
                    anchors.rightMargin: 4
                    anchors.verticalCenter: parent.verticalCenter
                    text: modelData.label
                    elide: Text.ElideRight
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fs(12)
                    font.weight: (Theme.isRhine && isCurrent) ? Font.DemiBold : Font.Normal
                    color: isCurrent ? Theme.textBright : Theme.textSecondary
                }

                MouseArea {
                    id: rowMouse
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: shell.navigate(modelData.key)

                    ToolTip.visible: root.collapsed && containsMouse
                    ToolTip.text: modelData.label
                    ToolTip.delay: 300
                }
            }
        }
    }

    // 折叠/展开侧栏按钮
    Rectangle {
        id: collapseBtn
        objectName: "navCollapseButton"
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.leftMargin: 6
        anchors.rightMargin: 6
        anchors.bottom: bottomRow.top
        anchors.bottomMargin: 4
        height: 24
        radius: Theme.radiusSmall
        color: collapseHover.hovered ? Theme.tableRowHoverBg : "transparent"

        Text {
            anchors.centerIn: parent
            text: root.collapsed ? "»" : qsTr("« 收起侧栏")
            color: collapseHover.hovered ? Theme.textBright : Theme.textSecondary
            font.family: Theme.fontFamily
            font.pixelSize: Math.round(11 * Theme.fontScale)
        }

        HoverHandler {
            id: collapseHover
            cursorShape: Qt.PointingHandCursor
        }
        TapHandler {
            onTapped: root.toggleCollapsed()
        }
        ToolTip.visible: collapseHover.hovered
        ToolTip.text: root.collapsed ? qsTr("展开导航栏") : qsTr("收起导航栏以扩大工作区")
        ToolTip.delay: 350
    }

    // 底部设置入口：图标在上、文字在下，三个一组水平居中（折叠态隐藏避免溢出）
    Item {
        id: bottomRow
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: root.collapsed ? 4 : 54
        visible: !root.collapsed

        Row {
            objectName: "navActions"
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.bottom: parent.bottom
            anchors.bottomMargin: 4
            spacing: 2

            ShellNavActionButton {
                icon: shell.iconFile("hangar")
                label: qsTr("机库")
                tooltip: qsTr("机库设置：所在星系 / 设施类型 / 改装件 / 设施税 / 默认机库")
                onClicked: shell.openHangarSettings()
            }
            ShellNavActionButton {
                icon: shell.iconFile("user")
                label: qsTr("人物")
                tooltip: qsTr("人物设置")
                onClicked: shell.openCharSettings()
            }
            ShellNavActionButton {
                icon: shell.iconFile("settings")
                label: qsTr("系统")
                tooltip: qsTr("系统设置")
                onClicked: shell.openSysSettings()
            }
        }
    }
}
