import QtQuick
import QtQuick.Shapes

/* 莱茵生命页面切换转场遮罩（Iris 双线六边形光圈 / Glitch 信号故障扫描）。
 *
 * 覆盖在 `contentArea` 上方（`enabled: false` 不拦截鼠标点击）。
 * 切页瞬间在第 0 帧立即落下一层近不透明的莱茵暗幕（`opacity: 1.0`），先把新页内容完整遮住，
 * 再以 220~250ms 利落揭幕，彻底避免「新页内容先闪出来、动效滞后播放」的割裂感。
 */
Item {
    id: root

    property string mode: Theme.rhineTransition
    property string statusLabel: "RHINE LAB · SYNCING"
    property bool active: false

    visible: active && Theme.isRhine && mode !== "none"
    enabled: false
    clip: true

    function trigger(tag) {
        if (!Theme.isRhine || Theme.reducedMotion || Theme.rhineTransition === "none")
            return
        root.mode = Theme.rhineTransition
        const cleanTag = (tag && String(tag).trim() !== "") ? String(tag).trim().toUpperCase() : "SYNCING"
        // 先立即拉起遮罩（第 0 帧满不透明），确保新页面首帧被完全兜住后再揭幕
        root.active = true
        if (root.mode === "glitch") {
            root.statusLabel = "SIGNAL RESYNC // " + cleanTag
            irisAnim.stop()
            irisLayer.opacity = 0
            glitchLayer.opacity = 1.0
            glitchLayer.shiftA = -24
            glitchLayer.shiftB = 22
            glitchAnim.restart()
        } else {
            root.statusLabel = "RHINE LAB · " + cleanTag
            glitchAnim.stop()
            glitchLayer.opacity = 0
            irisLayer.opacity = 1.0
            hexAperture.scale = 1.08
            hexAperture.rotation = -10
            irisAnim.restart()
        }
    }

    // ── 模式 1：IRIS（不透明莱茵幕布 + 双线六边形光圈揭幕）──
    Item {
        id: irisLayer
        anchors.fill: parent
        visible: root.mode === "iris"
        opacity: 0

        // 近不透明幕布：切页首帧完全盖住新页面，再随动效平滑揭开
        Rectangle {
            anchors.fill: parent
            color: Qt.rgba(Theme.bgDark.r, Theme.bgDark.g, Theme.bgDark.b, Theme.isDark ? 0.96 : 0.94)
        }

        // 幕布上下细装饰线（强化闸门揭幕质感）
        Rectangle {
            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right
            height: 2
            color: Theme.primary
            opacity: 0.72
        }
        Rectangle {
            anchors.bottom: parent.bottom
            anchors.left: parent.left
            anchors.right: parent.right
            height: 1
            color: Theme.accentCyan
            opacity: 0.45
        }

        Item {
            id: hexAperture
            anchors.centerIn: parent
            width: Math.min(parent.width, parent.height) * 0.42
            height: width
            scale: 1.08
            rotation: -10

            Shape {
                anchors.fill: parent

                // 外六边形（实线莱茵强调色）
                ShapePath {
                    strokeColor: Theme.primary
                    strokeWidth: 2
                    fillColor: "transparent"
                    startX: hexAperture.width / 2 + hexAperture.width * 0.44
                    startY: hexAperture.height / 2
                    PathLine { x: hexAperture.width / 2 + hexAperture.width * 0.22; y: hexAperture.height / 2 + hexAperture.width * 0.381 }
                    PathLine { x: hexAperture.width / 2 - hexAperture.width * 0.22; y: hexAperture.height / 2 + hexAperture.width * 0.381 }
                    PathLine { x: hexAperture.width / 2 - hexAperture.width * 0.44; y: hexAperture.height / 2 }
                    PathLine { x: hexAperture.width / 2 - hexAperture.width * 0.22; y: hexAperture.height / 2 - hexAperture.width * 0.381 }
                    PathLine { x: hexAperture.width / 2 + hexAperture.width * 0.22; y: hexAperture.height / 2 - hexAperture.width * 0.381 }
                    PathLine { x: hexAperture.width / 2 + hexAperture.width * 0.44; y: hexAperture.height / 2 }
                }

                // 内六边形（青色虚线副环）
                ShapePath {
                    strokeColor: Theme.accentCyan
                    strokeWidth: 1.2
                    strokeStyle: ShapePath.DashLine
                    dashPattern: [6, 5]
                    fillColor: "transparent"
                    startX: hexAperture.width / 2 + hexAperture.width * 0.35
                    startY: hexAperture.height / 2
                    PathLine { x: hexAperture.width / 2 + hexAperture.width * 0.175; y: hexAperture.height / 2 + hexAperture.width * 0.303 }
                    PathLine { x: hexAperture.width / 2 - hexAperture.width * 0.175; y: hexAperture.height / 2 + hexAperture.width * 0.303 }
                    PathLine { x: hexAperture.width / 2 - hexAperture.width * 0.35; y: hexAperture.height / 2 }
                    PathLine { x: hexAperture.width / 2 - hexAperture.width * 0.175; y: hexAperture.height / 2 - hexAperture.width * 0.303 }
                    PathLine { x: hexAperture.width / 2 + hexAperture.width * 0.175; y: hexAperture.height / 2 - hexAperture.width * 0.303 }
                    PathLine { x: hexAperture.width / 2 + hexAperture.width * 0.35; y: hexAperture.height / 2 }
                }
            }
        }

        // 中央技术铭牌
        Rectangle {
            anchors.centerIn: parent
            width: irisText.implicitWidth + 28
            height: 28
            radius: 2
            color: Qt.rgba(Theme.bgSurface.r, Theme.bgSurface.g, Theme.bgSurface.b, 0.96)
            border.width: 1
            border.color: Theme.primary

            Row {
                anchors.centerIn: parent
                spacing: 8
                Rectangle {
                    width: 6
                    height: 6
                    color: Theme.primary
                    anchors.verticalCenter: parent.verticalCenter
                }
                Text {
                    id: irisText
                    text: root.statusLabel
                    color: Theme.textBright
                    font.family: "Consolas, monospace"
                    font.pixelSize: 11
                    font.bold: true
                    font.letterSpacing: 1.4
                }
            }
        }
    }

    SequentialAnimation {
        id: irisAnim
        onStarted: root.active = true
        onStopped: {
            root.active = false
            irisLayer.opacity = 0
        }

        // 阶段 1（90ms）：幕布满不透明稳住画面，六边形光圈快速校准对焦
        ParallelAnimation {
            NumberAnimation { target: hexAperture; property: "scale"; from: 1.08; to: 0.95; duration: 90; easing.type: Easing.OutCubic }
            NumberAnimation { target: hexAperture; property: "rotation"; from: -10; to: 0; duration: 90; easing.type: Easing.OutCubic }
        }
        // 阶段 2（160ms）：光圈张开 + 幕布平滑揭幕，露出新页面
        ParallelAnimation {
            NumberAnimation { target: irisLayer; property: "opacity"; from: 1.0; to: 0.0; duration: 160; easing.type: Easing.OutCubic }
            NumberAnimation { target: hexAperture; property: "scale"; to: 1.22; duration: 160; easing.type: Easing.OutCubic }
        }
    }

    // ── 模式 2：GLITCH（不透明幕布 + 扫描线 + 橙/青色差错位揭幕）──
    Item {
        id: glitchLayer
        anchors.fill: parent
        visible: root.mode === "glitch"
        opacity: 0

        property real shiftA: 0
        property real shiftB: 0

        Rectangle {
            anchors.fill: parent
            color: Qt.rgba(Theme.bgDark.r, Theme.bgDark.g, Theme.bgDark.b, Theme.isDark ? 0.96 : 0.94)
        }

        // 橙色色差条 1
        Rectangle {
            x: glitchLayer.shiftA
            y: parent.height * 0.24
            width: parent.width
            height: 3
            color: Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, 0.78)
        }

        // 青色色差条 2
        Rectangle {
            x: -glitchLayer.shiftB
            y: parent.height * 0.24 + 5
            width: parent.width * 0.78
            height: 2
            color: Qt.rgba(Theme.accentCyan.r, Theme.accentCyan.g, Theme.accentCyan.b, 0.82)
        }

        // 宽频故障切片条
        Rectangle {
            x: glitchLayer.shiftB * 1.4
            y: parent.height * 0.56
            width: parent.width * 0.66
            height: 18
            color: Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, 0.18)
            border.width: 1
            border.color: Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, 0.60)
        }

        // 底部青色扫描线
        Rectangle {
            x: -glitchLayer.shiftA * 1.2
            y: parent.height * 0.76
            width: parent.width
            height: 2
            color: Qt.rgba(Theme.accentCyan.r, Theme.accentCyan.g, Theme.accentCyan.b, 0.70)
        }

        // SIGNAL RESYNC 标签
        Rectangle {
            anchors.centerIn: parent
            width: glitchText.implicitWidth + 28
            height: 28
            radius: 2
            color: Qt.rgba(Theme.bgSurface.r, Theme.bgSurface.g, Theme.bgSurface.b, 0.96)
            border.width: 1
            border.color: Theme.accentCyan

            Text {
                id: glitchText
                anchors.centerIn: parent
                text: root.statusLabel
                color: Theme.textBright
                font.family: "Consolas, monospace"
                font.pixelSize: 11
                font.bold: true
                font.letterSpacing: 1.5
            }
        }
    }

    SequentialAnimation {
        id: glitchAnim
        onStarted: root.active = true
        onStopped: {
            root.active = false
            glitchLayer.opacity = 0
            glitchLayer.shiftA = 0
            glitchLayer.shiftB = 0
        }

        // 阶段 1（80ms）：满不透明幕布下快速色差脉冲校准
        ParallelAnimation {
            NumberAnimation { target: glitchLayer; property: "shiftA"; from: -24; to: 16; duration: 40 }
            NumberAnimation { target: glitchLayer; property: "shiftB"; from: 22; to: -14; duration: 40 }
        }
        ParallelAnimation {
            NumberAnimation { target: glitchLayer; property: "shiftA"; to: -8; duration: 40 }
            NumberAnimation { target: glitchLayer; property: "shiftB"; to: 10; duration: 40 }
        }
        // 阶段 2（140ms）：幕布平滑揭开，露出新页面
        ParallelAnimation {
            NumberAnimation { target: glitchLayer; property: "opacity"; from: 1.0; to: 0.0; duration: 140; easing.type: Easing.OutCubic }
            NumberAnimation { target: glitchLayer; property: "shiftA"; to: 0; duration: 140 }
            NumberAnimation { target: glitchLayer; property: "shiftB"; to: 0; duration: 140 }
        }
    }
}
