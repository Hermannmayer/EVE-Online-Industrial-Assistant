import QtQuick

/* 莱茵生命页面切换转场遮罩（轻量级淡出方案，零 Shape / ShaderEffect / MultiEffect）。
 *
 * 保留既有对外 API（mode / statusLabel / active / trigger(tag)），
 * 仅使用 <= 120ms 的单层 opacity 渐变，消除 SVG 双线六边形光圈与故障位移重绘开销。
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
        root.statusLabel = (root.mode === "glitch" ? "SIGNAL RESYNC // " : "RHINE LAB · ") + cleanTag
        root.active = true
        fadeLayer.opacity = 1.0
        fadeAnim.restart()
    }

    Rectangle {
        id: fadeLayer
        anchors.fill: parent
        opacity: 0
        color: Qt.rgba(Theme.bgDark.r, Theme.bgDark.g, Theme.bgDark.b, Theme.isDark ? 0.90 : 0.88)

        Rectangle {
            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right
            height: 2
            color: root.mode === "glitch" ? Theme.accentCyan : Theme.primary
            opacity: 0.72
        }
    }

    NumberAnimation {
        id: fadeAnim
        target: fadeLayer
        property: "opacity"
        from: 1.0
        to: 0.0
        duration: 120
        easing.type: Easing.OutCubic
        onStopped: {
            root.active = false
            fadeLayer.opacity = 0
        }
    }
}
