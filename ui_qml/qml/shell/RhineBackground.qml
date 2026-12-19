import QtQuick
import QtQuick.Shapes

/* 莱茵生命背景视觉层（Horizon 地平线 / Grid 档案网格 / Clean 纯净）。
 *
 * 纯矢量 + 矩形实现（零 Canvas，保证离屏截图与 RHI 渲染完全可见），
 * 仅在 `Theme.isRhine && Theme.rhineBgMode !== "clean"` 时激活，
 * 所有动画自动跟随 `visible` 与 `Theme.reducedMotion` 启停。
 */
Item {
    id: root

    visible: Theme.isRhine && Theme.rhineBgMode !== "clean"
    enabled: false
    clip: true

    readonly property bool isHorizon: Theme.rhineBgMode === "horizon"
    readonly property bool isGrid: Theme.rhineBgMode === "grid"
    readonly property color lineColor: Theme.isDark
                                       ? Qt.rgba(Theme.border.r, Theme.border.g, Theme.border.b, 0.36)
                                       : Qt.rgba(Theme.border.r, Theme.border.g, Theme.border.b, 0.65)
    readonly property color accentSoft: Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, Theme.isDark ? 0.24 : 0.16)
    readonly property color accentLine: Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, Theme.isDark ? 0.42 : 0.32)

    // ── 模式 1：HORIZON（旭日辉光 + 透视地平线网格 + 右侧高度标尺）──
    Item {
        id: horizonLayer
        anchors.fill: parent
        visible: root.isHorizon

        // 柔和地平线旭日辉光（呼吸动效）
        Rectangle {
            id: sunGlow
            width: Math.min(parent.width, parent.height) * 0.72
            height: width
            radius: width / 2
            x: parent.width - width * 0.62
            y: parent.height - height * 0.56
            opacity: 0.75

            gradient: RadialGradient {
                centerX: sunGlow.width / 2
                centerY: sunGlow.height / 2
                centerRadius: sunGlow.width / 2
                focalX: sunGlow.width / 2
                focalY: sunGlow.height / 2
                GradientStop {
                    position: 0.0
                    color: Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, Theme.isDark ? 0.20 : 0.14)
                }
                GradientStop {
                    position: 0.48
                    color: Qt.rgba(Theme.accentCyan.r, Theme.accentCyan.g, Theme.accentCyan.b, Theme.isDark ? 0.06 : 0.04)
                }
                GradientStop {
                    position: 1.0
                    color: "transparent"
                }
            }

            SequentialAnimation on opacity {
                running: root.visible && horizonLayer.visible && !Theme.reducedMotion
                loops: Animation.Infinite
                NumberAnimation { to: 1.0; duration: 3600; easing.type: Easing.InOutSine }
                NumberAnimation { to: 0.62; duration: 3600; easing.type: Easing.InOutSine }
            }
        }

        // 旭日几何双环准星
        Shape {
            anchors.centerIn: sunGlow
            width: sunGlow.width * 0.52
            height: width
            vendorExtensionsEnabled: false

            ShapePath {
                strokeColor: root.accentLine
                strokeWidth: 1
                fillColor: "transparent"
                PathAngleArc {
                    centerX: sunGlow.width * 0.26
                    centerY: sunGlow.width * 0.26
                    radiusX: sunGlow.width * 0.22
                    radiusY: sunGlow.width * 0.22
                    startAngle: -165
                    sweepAngle: 210
                }
            }
            ShapePath {
                strokeColor: root.lineColor
                strokeWidth: 1
                strokeStyle: ShapePath.DashLine
                dashPattern: [4, 6]
                fillColor: "transparent"
                PathAngleArc {
                    centerX: sunGlow.width * 0.26
                    centerY: sunGlow.width * 0.26
                    radiusX: sunGlow.width * 0.15
                    radiusY: sunGlow.width * 0.15
                    startAngle: 20
                    sweepAngle: 260
                }
            }
        }

        // 地平线基准横线
        Rectangle {
            id: horizonAxis
            anchors.left: parent.left
            anchors.right: parent.right
            y: Math.round(parent.height * 0.68)
            height: 1
            color: root.accentLine
        }

        // 透视纬度横线（近密远疏）
        Repeater {
            model: [0.72, 0.77, 0.83, 0.91]
            delegate: Rectangle {
                required property real modelData
                anchors.left: parent.left
                anchors.right: parent.right
                y: Math.round(horizonLayer.height * modelData)
                height: 1
                color: root.lineColor
            }
        }

        // 透视辐射经线
        Shape {
            id: perspectiveRays
            anchors.fill: parent
            readonly property real vx: width * 0.72
            readonly property real vy: height * 0.68

            ShapePath {
                strokeColor: root.lineColor
                strokeWidth: 1
                fillColor: "transparent"
                startX: perspectiveRays.vx; startY: perspectiveRays.vy
                PathLine { x: 0; y: perspectiveRays.height }
            }
            ShapePath {
                strokeColor: root.lineColor
                strokeWidth: 1
                fillColor: "transparent"
                startX: perspectiveRays.vx; startY: perspectiveRays.vy
                PathLine { x: perspectiveRays.width * 0.25; y: perspectiveRays.height }
            }
            ShapePath {
                strokeColor: root.lineColor
                strokeWidth: 1
                fillColor: "transparent"
                startX: perspectiveRays.vx; startY: perspectiveRays.vy
                PathLine { x: perspectiveRays.width * 0.52; y: perspectiveRays.height }
            }
            ShapePath {
                strokeColor: root.lineColor
                strokeWidth: 1
                fillColor: "transparent"
                startX: perspectiveRays.vx; startY: perspectiveRays.vy
                PathLine { x: perspectiveRays.width * 0.80; y: perspectiveRays.height }
            }
            ShapePath {
                strokeColor: root.lineColor
                strokeWidth: 1
                fillColor: "transparent"
                startX: perspectiveRays.vx; startY: perspectiveRays.vy
                PathLine { x: perspectiveRays.width; y: perspectiveRays.height * 0.92 }
            }
        }

        // 右侧垂直高度标尺
        Column {
            anchors.right: parent.right
            anchors.rightMargin: 12
            anchors.verticalCenter: parent.verticalCenter
            spacing: 14

            Repeater {
                model: 12
                delegate: Row {
                    required property int index
                    anchors.right: parent.right
                    spacing: 4
                    Rectangle {
                        width: (index % 3 === 0) ? 14 : 6
                        height: 1
                        color: (index % 3 === 0) ? root.accentLine : root.lineColor
                        anchors.verticalCenter: parent.verticalCenter
                    }
                }
            }
        }

        // 右下角面板编号水印
        Row {
            anchors.right: parent.right
            anchors.rightMargin: 18
            anchors.bottom: parent.bottom
            anchors.bottomMargin: 12
            spacing: 8

            Rectangle {
                width: 6
                height: 6
                color: Theme.primary
                opacity: 0.72
                anchors.verticalCenter: parent.verticalCenter
            }
            Text {
                text: "PANEL 07 · HORIZON // RHINE LAB"
                color: Qt.rgba(Theme.textSecondary.r, Theme.textSecondary.g, Theme.textSecondary.b, 0.55)
                font.family: "Consolas, monospace"
                font.pixelSize: 10
                font.letterSpacing: 1.4
            }
        }
    }

    // ── 模式 2：GRID（实验室档案坐标网格 + 对角斜线高亮格）──
    Item {
        id: gridLayer
        anchors.fill: parent
        visible: root.isGrid

        // 纵向分栏线 + A/B/C/D 索引
        Repeater {
            model: ["A", "B", "C", "D"]
            delegate: Item {
                required property string modelData
                required property int index
                x: Math.round(gridLayer.width * (index / 4.0))
                y: 0
                width: Math.round(gridLayer.width / 4.0)
                height: gridLayer.height

                Rectangle {
                    anchors.left: parent.left
                    anchors.top: parent.top
                    anchors.bottom: parent.bottom
                    width: 1
                    visible: index > 0
                    color: root.lineColor
                }

                Text {
                    anchors.left: parent.left
                    anchors.leftMargin: 10
                    anchors.top: parent.top
                    anchors.topMargin: 8
                    text: "COL-" + modelData
                    color: Qt.rgba(Theme.textSecondary.r, Theme.textSecondary.g, Theme.textSecondary.b, 0.42)
                    font.family: "Consolas, monospace"
                    font.pixelSize: 10
                    font.letterSpacing: 1.0
                }
            }
        }

        // 横向分栏线 + 01/02/03 索引
        Repeater {
            model: ["01", "02", "03"]
            delegate: Item {
                required property string modelData
                required property int index
                x: 0
                y: Math.round(gridLayer.height * (index / 3.0))
                width: gridLayer.width
                height: Math.round(gridLayer.height / 3.0)

                Rectangle {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.top: parent.top
                    height: 1
                    visible: index > 0
                    color: root.lineColor
                }

                Text {
                    anchors.right: parent.right
                    anchors.rightMargin: 10
                    anchors.top: parent.top
                    anchors.topMargin: 8
                    text: "ROW-" + modelData
                    color: Qt.rgba(Theme.textSecondary.r, Theme.textSecondary.g, Theme.textSecondary.b, 0.42)
                    font.family: "Consolas, monospace"
                    font.pixelSize: 10
                    font.letterSpacing: 1.0
                }
            }
        }

        // 右下角莱茵强调斜线高亮格
        Item {
            id: hatchCell
            x: Math.round(gridLayer.width * 0.75)
            y: Math.round(gridLayer.height * (2.0 / 3.0))
            width: Math.round(gridLayer.width * 0.25)
            height: Math.round(gridLayer.height / 3.0)
            clip: true

            Rectangle {
                anchors.fill: parent
                color: Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, Theme.isDark ? 0.05 : 0.04)
                border.width: 1
                border.color: root.accentLine
            }

            Shape {
                anchors.fill: parent
                ShapePath {
                    strokeColor: root.accentSoft
                    strokeWidth: 1
                    fillColor: "transparent"
                    startX: 0; startY: hatchCell.height * 0.35
                    PathLine { x: hatchCell.width * 0.35; y: 0 }
                }
                ShapePath {
                    strokeColor: root.accentSoft
                    strokeWidth: 1
                    fillColor: "transparent"
                    startX: 0; startY: hatchCell.height * 0.75
                    PathLine { x: hatchCell.width * 0.75; y: 0 }
                }
                ShapePath {
                    strokeColor: root.accentSoft
                    strokeWidth: 1
                    fillColor: "transparent"
                    startX: hatchCell.width * 0.15; startY: hatchCell.height
                    PathLine { x: hatchCell.width; y: hatchCell.height * 0.15 }
                }
                ShapePath {
                    strokeColor: root.accentSoft
                    strokeWidth: 1
                    fillColor: "transparent"
                    startX: hatchCell.width * 0.55; startY: hatchCell.height
                    PathLine { x: hatchCell.width; y: hatchCell.height * 0.55 }
                }
            }

            Text {
                anchors.right: parent.right
                anchors.rightMargin: 12
                anchors.bottom: parent.bottom
                anchors.bottomMargin: 10
                text: "ARCHIVE SHEET // D-03"
                color: Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, 0.72)
                font.family: "Consolas, monospace"
                font.pixelSize: 10
                font.letterSpacing: 1.2
            }
        }
    }
}
