import QtQuick
import QtQuick.Window
import QtQuick.Shapes

/* 启动画面（阶段 7 批次 7.2；莱茵生命启动仪式升级）——
   本文件只 import QtQuick 基础模块 + Window + Shapes，**严格不 import QtQuick.Controls**
   以保证首帧启动速度不受 Fluent 控件样式解析拖慢。

   - 莱茵主题且启用启动仪式时：展示莱茵生命技术档案终端（四角 L 准星 + 顶部遥测条 +
     入场闪白过曝揭幕 + 双轨反向旋转缺口准星 + 六边形内框 + 打字机英文遥测副标题 +
     SKIP / ESC 跳过入场动画）。
   - Fluent 主题或关闭启动仪式时：保留经典简洁圆环进度条。
   - 状态全部来自桥 `splash`，保持 `splashStepRepeater` 等 objectName 完整兼容。
*/
Window {
    id: root

    width: 360
    height: 470
    minimumWidth: root.width
    maximumWidth: root.width
    minimumHeight: root.height
    maximumHeight: root.height

    flags: Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
    color: "transparent"
    title: qsTr("EVE 商人助手")
    visible: false // 由 Python 侧 show()

    readonly property var b: (typeof splash !== "undefined" && splash) ? splash : null
    readonly property int progressValue: root.b ? root.b.progress : 0
    readonly property bool rhineCeremony: Theme.isRhine && Theme.rhineSplashEnabled

    // 旋转角：30ms 一拍、每拍 +5°（只在窗口可见时运转）
    property int angle: 0
    property int typeLen: 0
    property bool skippedIntro: false
    readonly property string fullTelemetry: root.progressValue >= 100
                                            ? "SYSTEM ONLINE // ACCESS GRANTED"
                                            : "INITIALIZING INDUSTRIAL KERNEL..."

    function skipCeremony() {
        root.skippedIntro = true
        introFlashAnim.stop()
        flashVeil.opacity = 0
        root.typeLen = root.fullTelemetry.length
    }

    onVisibleChanged: {
        if (visible && root.rhineCeremony && !Theme.reducedMotion && !root.skippedIntro) {
            root.typeLen = 0
            introFlashAnim.restart()
        } else if (visible) {
            flashVeil.opacity = 0
            root.typeLen = root.fullTelemetry.length
        }
    }

    onFullTelemetryChanged: {
        if (root.skippedIntro || Theme.reducedMotion)
            root.typeLen = root.fullTelemetry.length
        else if (root.typeLen > root.fullTelemetry.length)
            root.typeLen = root.fullTelemetry.length
    }

    Timer {
        interval: 30
        running: root.visible && !Theme.reducedMotion
        repeat: true
        onTriggered: root.angle = (root.angle + 5) % 360
    }

    Timer {
        interval: 36
        running: root.visible && root.rhineCeremony && !Theme.reducedMotion && root.typeLen < root.fullTelemetry.length
        repeat: true
        onTriggered: root.typeLen = Math.min(root.fullTelemetry.length, root.typeLen + 1)
    }

    // ── 主面板 ──
    Rectangle {
        id: panel
        anchors.fill: parent
        anchors.margins: 1
        radius: root.rhineCeremony ? 4 : 14
        color: Theme.bgSurface
        border.width: 1
        border.color: root.rhineCeremony
                      ? Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, 0.55)
                      : Theme.border
        clip: true
        focus: root.visible

        Keys.onEscapePressed: root.skipCeremony()

        // 莱茵主题档案底纹网格（零 Canvas）
        Item {
            anchors.fill: parent
            visible: root.rhineCeremony
            opacity: Theme.isDark ? 0.22 : 0.35

            Repeater {
                model: 4
                delegate: Rectangle {
                    required property int index
                    x: (index + 1) * 72
                    y: 0
                    width: 1
                    height: panel.height
                    color: Theme.border
                }
            }
            Repeater {
                model: 5
                delegate: Rectangle {
                    required property int index
                    x: 0
                    y: (index + 1) * 78
                    width: panel.width
                    height: 1
                    color: Theme.border
                }
            }
        }

        // 莱茵顶部遥测标题栏
        Item {
            id: rhineHeader
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            height: 28
            visible: root.rhineCeremony

            Rectangle {
                anchors.fill: parent
                color: Qt.rgba(Theme.bgDark.r, Theme.bgDark.g, Theme.bgDark.b, 0.72)
            }
            Rectangle {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom
                height: 1
                color: Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, 0.45)
            }

            Row {
                anchors.left: parent.left
                anchors.leftMargin: 12
                anchors.verticalCenter: parent.verticalCenter
                spacing: 6

                Rectangle {
                    width: 6
                    height: 6
                    color: Theme.primary
                    anchors.verticalCenter: parent.verticalCenter
                }
                Text {
                    text: "PANEL 01 · INDUSTRIAL TERMINAL"
                    color: Theme.textSecondary
                    font.family: "Consolas, monospace"
                    font.pixelSize: 9
                    font.letterSpacing: 1.1
                }
            }

            Text {
                anchors.right: parent.right
                anchors.rightMargin: 12
                anchors.verticalCenter: parent.verticalCenter
                text: "RHINE LAB"
                color: Theme.primary
                font.family: "Consolas, monospace"
                font.pixelSize: 9
                font.bold: true
                font.letterSpacing: 1.2
            }
        }

        // 四角 L 型精密准星（仅莱茵模式）
        Item {
            anchors.fill: parent
            anchors.margins: 6
            visible: root.rhineCeremony

            // 左上
            Rectangle { anchors.left: parent.left; anchors.top: parent.top; width: 10; height: 2; color: Theme.primary }
            Rectangle { anchors.left: parent.left; anchors.top: parent.top; width: 2; height: 10; color: Theme.primary }
            // 右上
            Rectangle { anchors.right: parent.right; anchors.top: parent.top; width: 10; height: 2; color: Theme.primary }
            Rectangle { anchors.right: parent.right; anchors.top: parent.top; width: 2; height: 10; color: Theme.primary }
            // 左下
            Rectangle { anchors.left: parent.left; anchors.bottom: parent.bottom; width: 10; height: 2; color: Theme.primary }
            Rectangle { anchors.left: parent.left; anchors.bottom: parent.bottom; width: 2; height: 10; color: Theme.primary }
            // 右下
            Rectangle { anchors.right: parent.right; anchors.bottom: parent.bottom; width: 10; height: 2; color: Theme.primary }
            Rectangle { anchors.right: parent.right; anchors.bottom: parent.bottom; width: 2; height: 10; color: Theme.primary }
        }

        Column {
            id: content
            anchors.top: root.rhineCeremony ? rhineHeader.bottom : panel.top
            anchors.topMargin: root.rhineCeremony ? 8 : 12
            anchors.horizontalCenter: panel.horizontalCenter
            spacing: 6

            // ── 中央指示器（莱茵双轨缺口准星 + 六边形光圈 / Fluent 经典圆环）──
            Item {
                id: loader
                width: 222
                height: 222
                anchors.horizontalCenter: parent.horizontalCenter

                readonly property real discRadius: Math.min(width, height) / 2 - 4

                Rectangle {
                    id: disc
                    anchors.fill: parent
                    anchors.margins: 4
                    radius: width / 2
                    border.width: 1
                    border.color: root.rhineCeremony
                                  ? Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, 0.35)
                                  : Theme.border
                    gradient: RadialGradient {
                        centerX: disc.width / 2
                        centerY: disc.height / 2
                        centerRadius: disc.width / 2
                        focalX: disc.width / 2
                        focalY: disc.height / 2
                        GradientStop { position: 0.0; color: Theme.bgSurfaceLight }
                        GradientStop { position: 0.75; color: Theme.bgDark }
                        GradientStop { position: 1.0; color: Theme.bgSurface }
                    }
                }

                // 莱茵模式：外环反向旋转缺口准星（青色虚线弧）
                Item {
                    id: outerReticle
                    anchors.centerIn: parent
                    width: loader.discRadius * 2
                    height: width
                    visible: root.rhineCeremony
                    rotation: -root.angle * 0.6

                    Shape {
                        anchors.fill: parent
                        ShapePath {
                            strokeColor: Theme.accentCyan
                            strokeWidth: 1.5
                            strokeStyle: ShapePath.DashLine
                            dashPattern: [6, 5]
                            fillColor: "transparent"
                            PathAngleArc {
                                centerX: outerReticle.width / 2
                                centerY: outerReticle.height / 2
                                radiusX: loader.discRadius * 0.90
                                radiusY: loader.discRadius * 0.90
                                startAngle: -145
                                sweepAngle: 250
                            }
                        }
                    }
                }

                // 内圈基准环（0.78R，2px）
                Rectangle {
                    anchors.centerIn: parent
                    width: loader.discRadius * 2 * 0.78
                    height: width
                    radius: width / 2
                    color: "transparent"
                    border.width: 2
                    border.color: Theme.bgSurfaceLight
                }

                // 莱茵模式：内六边形几何框
                Shape {
                    id: innerHex
                    anchors.centerIn: parent
                    width: loader.discRadius * 1.18
                    height: width
                    visible: root.rhineCeremony

                    ShapePath {
                        strokeColor: Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, 0.55)
                        strokeWidth: 1.2
                        fillColor: "transparent"
                        startX: innerHex.width * 0.96; startY: innerHex.height * 0.50
                        PathLine { x: innerHex.width * 0.73; y: innerHex.height * 0.90 }
                        PathLine { x: innerHex.width * 0.27; y: innerHex.height * 0.90 }
                        PathLine { x: innerHex.width * 0.04; y: innerHex.height * 0.50 }
                        PathLine { x: innerHex.width * 0.27; y: innerHex.height * 0.10 }
                        PathLine { x: innerHex.width * 0.73; y: innerHex.height * 0.10 }
                        PathLine { x: innerHex.width * 0.96; y: innerHex.height * 0.50 }
                    }
                }

                // 旋转主进度弧
                Item {
                    id: arcHolder
                    anchors.centerIn: parent
                    width: loader.discRadius * 2
                    height: width
                    rotation: root.angle

                    Shape {
                        anchors.fill: parent
                        ShapePath {
                            strokeColor: Theme.primary
                            strokeWidth: root.rhineCeremony ? 4 : 6
                            fillColor: "transparent"
                            capStyle: root.rhineCeremony ? ShapePath.FlatCap : ShapePath.RoundCap
                            PathAngleArc {
                                centerX: arcHolder.width / 2
                                centerY: arcHolder.height / 2
                                radiusX: loader.discRadius * 0.78
                                radiusY: loader.discRadius * 0.78
                                startAngle: 0
                                sweepAngle: root.rhineCeremony ? -120 : -90
                            }
                        }
                    }
                }

                // 中央进度百分比 + 莱茵遥测标签
                Column {
                    anchors.centerIn: parent
                    spacing: 2

                    Text {
                        anchors.horizontalCenter: parent.horizontalCenter
                        text: root.progressValue + "%"
                        color: Theme.textBright
                        font.family: root.rhineCeremony ? "Consolas, monospace" : Theme.fontFamily
                        font.pixelSize: Math.round((root.rhineCeremony ? 36 : 40) * Theme.fontScale)
                        font.bold: true
                    }

                    Text {
                        anchors.horizontalCenter: parent.horizontalCenter
                        visible: root.rhineCeremony
                        text: "SYNC // ACTIVE"
                        color: Theme.primary
                        font.family: "Consolas, monospace"
                        font.pixelSize: 9
                        font.letterSpacing: 1.4
                    }
                }
            }

            // 莱茵打字机英文遥测副标题
            Text {
                anchors.horizontalCenter: parent.horizontalCenter
                visible: root.rhineCeremony
                text: root.fullTelemetry.slice(0, root.typeLen) + (root.typeLen < root.fullTelemetry.length ? "_" : "")
                color: Theme.accentCyan
                font.family: "Consolas, monospace"
                font.pixelSize: 9
                font.letterSpacing: 1.0
            }

            Text {
                id: stageText
                anchors.horizontalCenter: parent.horizontalCenter
                text: root.b ? root.b.stage : ""
                color: Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: Math.round(11 * Theme.fontScale)
            }

            // 莱茵底部实心进度条
            Rectangle {
                anchors.horizontalCenter: parent.horizontalCenter
                width: 248
                height: 3
                radius: 1
                visible: root.rhineCeremony
                color: Theme.bgSurfaceLight

                Rectangle {
                    anchors.left: parent.left
                    anchors.top: parent.top
                    anchors.bottom: parent.bottom
                    width: Math.round(parent.width * Math.max(0, Math.min(100, root.progressValue)) / 100.0)
                    color: Theme.primary
                }
            }

            Item {
                width: 1
                height: 4
            }

            // 步骤网格：每行两组「图标 + 中文名」
            Grid {
                id: stepGrid
                anchors.horizontalCenter: parent.horizontalCenter
                columns: 2
                columnSpacing: 18
                rowSpacing: 3

                Repeater {
                    id: stepRepeater
                    objectName: "splashStepRepeater"
                    model: root.b ? root.b.steps : []

                    delegate: Row {
                        required property var modelData
                        spacing: 10

                        Image {
                            width: 14
                            height: 14
                            sourceSize.width: 14
                            sourceSize.height: 14
                            fillMode: Image.PreserveAspectFit
                            source: "image://phosphor/"
                                    + (modelData.state === "ready" ? "check"
                                       : modelData.state === "missing" ? "x" : "circle")
                                    + "?c="
                                    + encodeURIComponent(Theme.hex(
                                          modelData.state === "ready" ? Theme.accentGreen
                                        : modelData.state === "missing" ? Theme.accentRed
                                        : Theme.primary))
                                    + "&s=14"
                        }

                        Text {
                            text: modelData.name
                            color: Theme.textPrimary
                            font.family: Theme.fontFamily
                            font.pixelSize: Math.round(11 * Theme.fontScale)
                        }
                    }
                }
            }
        }

        // 提示行固定在底部
        Text {
            id: messageText
            anchors.bottom: panel.bottom
            anchors.bottomMargin: 14
            anchors.horizontalCenter: panel.horizontalCenter
            text: root.b ? root.b.message : ""
            color: Theme.textSecondary
            font.family: Theme.fontFamily
            font.pixelSize: Math.round(10 * Theme.fontScale)
        }

        // 右下角 SKIP [ESC] 按钮（仅莱茵启动仪式可见）
        Rectangle {
            id: skipBadge
            anchors.right: panel.right
            anchors.rightMargin: 12
            anchors.bottom: panel.bottom
            anchors.bottomMargin: 10
            width: skipLabel.implicitWidth + 12
            height: 18
            radius: 2
            visible: root.rhineCeremony
            color: skipMa.containsMouse ? Theme.bgHover : "transparent"
            border.width: 1
            border.color: skipMa.containsMouse ? Theme.primary : Theme.border

            Text {
                id: skipLabel
                anchors.centerIn: parent
                text: "SKIP [ESC]"
                color: skipMa.containsMouse ? Theme.primary : Theme.textSecondary
                font.family: "Consolas, monospace"
                font.pixelSize: 8
                font.letterSpacing: 0.8
            }

            MouseArea {
                id: skipMa
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: root.skipCeremony()
            }
        }

        // 入场瞬时过曝闪白幕布（莱茵 6 幕仪式转场感）
        Rectangle {
            id: flashVeil
            anchors.fill: parent
            color: Theme.isDark ? Theme.textBright : Theme.primary
            opacity: 0
            visible: opacity > 0.01

            SequentialAnimation {
                id: introFlashAnim
                NumberAnimation { target: flashVeil; property: "opacity"; from: 0.0; to: 0.72; duration: 90; easing.type: Easing.OutQuad }
                NumberAnimation { target: flashVeil; property: "opacity"; to: 0.0; duration: 280; easing.type: Easing.OutCubic }
            }
        }
    }
}
