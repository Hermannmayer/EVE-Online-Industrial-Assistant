import QtQuick
import QtQuick.Shapes

/* 莱茵生命页面切换转场遮罩（Iris 双线六边形光圈 / Glitch 信号故障扫描）。
 *
 * 覆盖在 `contentArea` 上方（`enabled: false` 不拦截鼠标点击），
 * 单次播放约 280~340ms，利落炫酷但不拖慢切页节奏。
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
        if (root.mode === "glitch") {
            root.statusLabel = "SIGNAL RESYNC // " + cleanTag
            irisAnim.stop()
            glitchAnim.restart()
        } else {
            root.statusLabel = "RHINE LAB · " + cleanTag
            glitchAnim.stop()
            irisAnim.restart()
        }
    }

    // ── 模式 1：IRIS（双线六边形光圈 + 中央遥测胶囊）──
    Item {
        id: irisLayer
        anchors.fill: parent
        visible: root.mode === "iris"
        opacity: 0

        Rectangle {
            anchors.fill: parent
            color: Qt.rgba(Theme.bgDark.r, Theme.bgDark.g, Theme.bgDark.b, Theme.isDark ? 0.42 : 0.28)
        }

        Item {
            id: hexAperture
            anchors.centerIn: parent
            width: Math.min(parent.width, parent.height) * 0.44
            height: width
            scale: 1.45
            rotation: -14

            Shape {
                anchors.fill: parent
                readonly property real cx: width / 2
                readonly property real cy: height / 2
                readonly property real rOuter: width * 0.44
                readonly property real rInner: width * 0.36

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
            color: Qt.rgba(Theme.bgSurface.r, Theme.bgSurface.g, Theme.bgSurface.b, 0.94)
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

        ParallelAnimation {
            NumberAnimation { target: irisLayer; property: "opacity"; from: 0.0; to: 1.0; duration: 90; easing.type: Easing.OutQuad }
            NumberAnimation { target: hexAperture; property: "scale"; from: 1.45; to: 0.92; duration: 150; easing.type: Easing.OutCubic }
            NumberAnimation { target: hexAperture; property: "rotation"; from: -16; to: 0; duration: 150; easing.type: Easing.OutCubic }
        }
        PauseAnimation { duration: 60 }
        ParallelAnimation {
            NumberAnimation { target: irisLayer; property: "opacity"; to: 0.0; duration: 140; easing.type: Easing.InQuad }
            NumberAnimation { target: hexAperture; property: "scale"; to: 0.78; duration: 140; easing.type: Easing.InCubic }
        }
    }

    // ── 模式 2：GLITCH（扫描线 + 橙/青色差错位条 + SIGNAL RESYNC）──
    Item {
        id: glitchLayer
        anchors.fill: parent
        visible: root.mode === "glitch"
        opacity: 0

        property real shiftA: 0
        property real shiftB: 0

        Rectangle {
            anchors.fill: parent
            color: Qt.rgba(Theme.bgDark.r, Theme.bgDark.g, Theme.bgDark.b, Theme.isDark ? 0.32 : 0.20)
        }

        // 橙色色差条 1
        Rectangle {
            x: glitchLayer.shiftA
            y: parent.height * 0.24
            width: parent.width
            height: 3
            color: Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, 0.72)
        }

        // 青色色差条 2
        Rectangle {
            x: -glitchLayer.shiftB
            y: parent.height * 0.24 + 5
            width: parent.width * 0.78
            height: 2
            color: Qt.rgba(Theme.accentCyan.r, Theme.accentCyan.g, Theme.accentCyan.b, 0.78)
        }

        // 宽频故障切片条
        Rectangle {
            x: glitchLayer.shiftB * 1.4
            y: parent.height * 0.56
            width: parent.width * 0.66
            height: 18
            color: Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, 0.16)
            border.width: 1
            border.color: Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, 0.55)
        }

        // 底部青色扫描线
        Rectangle {
            x: -glitchLayer.shiftA * 1.2
            y: parent.height * 0.76
            width: parent.width
            height: 2
            color: Qt.rgba(Theme.accentCyan.r, Theme.accentCyan.g, Theme.accentCyan.b, 0.65)
        }

        // SIGNAL RESYNC 标签
        Rectangle {
            anchors.centerIn: parent
            width: glitchText.implicitWidth + 28
            height: 28
            radius: 2
            color: Qt.rgba(Theme.bgSurface.r, Theme.bgSurface.g, Theme.bgSurface.b, 0.94)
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

        ParallelAnimation {
            NumberAnimation { target: glitchLayer; property: "opacity"; from: 0.0; to: 1.0; duration: 55 }
            NumberAnimation { target: glitchLayer; property: "shiftA"; from: -28; to: 18; duration: 75 }
            NumberAnimation { target: glitchLayer; property: "shiftB"; from: 24; to: -16; duration: 75 }
        }
        ParallelAnimation {
            NumberAnimation { target: glitchLayer; property: "shiftA"; to: -12; duration: 65 }
            NumberAnimation { target: glitchLayer; property: "shiftB"; to: 14; duration: 65 }
        }
        ParallelAnimation {
            NumberAnimation { target: glitchLayer; property: "opacity"; to: 0.0; duration: 130; easing.type: Easing.InQuad }
            NumberAnimation { target: glitchLayer; property: "shiftA"; to: 0; duration: 130 }
            NumberAnimation { target: glitchLayer; property: "shiftB"; to: 0; duration: 130 }
        }
    }
}
