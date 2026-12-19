import QtQuick
import QtQuick.Shapes

/* 左侧导航（阶段 5 批次 6.1；界面改版第 1 步重排；莱茵生命主题增强）——
   条目来自 `shell.navItems`（Python 侧的 `NAV_TREE`，单一来源不复制到 QML）。

   - Fluent 主题下保持原 PNG 标志与原行高亮。
   - 莱茵生命主题下顶部显示双模式矢量徽标（Cell 开放六边形 / Plate 切角铭牌，点击可即时切换），
     左侧附带弹簧阻尼（SpringAnimation）的垂直高亮指示条。
*/
Item {
    id: root

    implicitWidth: 160

    readonly property int leftInset: Theme.spacingMd
    readonly property int activeNavIndex: {
        const items = shell.navItems || []
        for (let i = 0; i < items.length; ++i) {
            if (items[i] && items[i].key === shell.currentKey)
                return i
        }
        return -1
    }

    // ── 顶部标志区域（40px 固定高度，与历史布局完全对齐）──
    Item {
        id: logoSlot
        anchors.top: parent.top
        anchors.topMargin: Theme.spacingMd
        anchors.horizontalCenter: parent.horizontalCenter
        width: 132
        height: 40

        // Fluent 经典主题：保留原 PNG 图片
        Image {
            id: logo
            anchors.centerIn: parent
            height: 40
            sourceSize.height: 40
            fillMode: Image.PreserveAspectFit
            smooth: true
            visible: !Theme.isRhine
            source: shell.logoSource
        }

        // 莱茵生命主题：双模式矢量徽标（Cell / Plate）
        Item {
            id: rhineLogo
            anchors.fill: parent
            visible: Theme.isRhine

            readonly property bool isPlate: Theme.rhineLogoStyle === "plate"

            Row {
                anchors.centerIn: parent
                spacing: 8

                // 图标位（30x30 矢量徽记）
                Item {
                    id: badgeIcon
                    width: 30
                    height: 30
                    anchors.verticalCenter: parent.verticalCenter

                    // Cell 模式：开放六边形 + 脉冲核心方块
                    Item {
                        anchors.fill: parent
                        visible: !rhineLogo.isPlate

                        Shape {
                            anchors.fill: parent
                            ShapePath {
                                strokeColor: Theme.textBright
                                strokeWidth: 1.8
                                fillColor: "transparent"
                                startX: 15; startY: 2
                                PathLine { x: 26; y: 8.5 }
                                PathLine { x: 26; y: 21.5 }
                                PathLine { x: 15; y: 28 }
                                PathLine { x: 4; y: 21.5 }
                                PathLine { x: 4; y: 11 }
                            }
                            ShapePath {
                                strokeColor: Theme.primary
                                strokeWidth: 2
                                fillColor: "transparent"
                                startX: 4; startY: 8.5
                                PathLine { x: 11; y: 4.3 }
                            }
                        }

                        Rectangle {
                            id: cellCore
                            anchors.centerIn: parent
                            width: 7
                            height: 7
                            color: Theme.primary
                            rotation: 45

                            SequentialAnimation on opacity {
                                running: rhineLogo.visible && !rhineLogo.isPlate && !Theme.reducedMotion
                                loops: Animation.Infinite
                                NumberAnimation { to: 0.45; duration: 1100; easing.type: Easing.InOutSine }
                                NumberAnimation { to: 1.0; duration: 1100; easing.type: Easing.InOutSine }
                            }
                        }
                    }

                    // Plate 模式：切角铭牌 + 莱茵橙斜杠
                    Item {
                        anchors.fill: parent
                        visible: rhineLogo.isPlate

                        Shape {
                            anchors.fill: parent
                            ShapePath {
                                strokeColor: Theme.primary
                                strokeWidth: 1.5
                                fillColor: Theme.isDark ? Theme.bgSurfaceLight : Theme.textBright
                                startX: 6; startY: 2
                                PathLine { x: 28; y: 2 }
                                PathLine { x: 28; y: 24 }
                                PathLine { x: 24; y: 28 }
                                PathLine { x: 2; y: 28 }
                                PathLine { x: 2; y: 6 }
                                PathLine { x: 6; y: 2 }
                            }
                        }

                        Rectangle {
                            anchors.left: parent.left
                            anchors.leftMargin: 5
                            anchors.verticalCenter: parent.verticalCenter
                            width: 3
                            height: 14
                            color: Theme.primary
                        }

                        Text {
                            anchors.right: parent.right
                            anchors.rightMargin: 5
                            anchors.verticalCenter: parent.verticalCenter
                            text: "RL"
                            color: Theme.isDark ? Theme.textBright : Theme.bgSurface
                            font.family: "Consolas, monospace"
                            font.pixelSize: 11
                            font.bold: true
                        }
                    }
                }

                // 工业档案文字铭牌
                Column {
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 1

                    Text {
                        text: "RHINE · IND"
                        color: Theme.textBright
                        font.family: "Consolas, monospace"
                        font.pixelSize: 11
                        font.bold: true
                        font.letterSpacing: 1.2
                    }
                    Text {
                        text: rhineLogo.isPlate ? "PLATE // 01" : "CELL // 01"
                        color: Theme.primary
                        font.family: "Consolas, monospace"
                        font.pixelSize: 8
                        font.letterSpacing: 1.0
                    }
                }
            }

            MouseArea {
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: Theme.setRhineOption("logo_style", rhineLogo.isPlate ? "cell" : "plate")
            }
        }
    }

    ListView {
        id: navList
        anchors.top: logoSlot.bottom
        anchors.topMargin: Theme.spacingMd
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: bottomRow.top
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
                       ? Theme.bgSurfaceLight
                       : (rowMouse.containsMouse ? Theme.bgHover : "transparent")
                border.width: (Theme.isRhine && isCurrent) ? 1 : 0
                border.color: Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, 0.35)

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
                }
            }
        }
    }

    // 底部设置入口：图标在上、文字在下，三个一组水平居中
    Item {
        id: bottomRow
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        height: 54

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
