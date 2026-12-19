import QtQuick

/* 莱茵生命弹窗与窗口通用边框装饰层（顶部强调色扫描细线 + 四角精密 L 准星）。
 *
 * `enabled: false` 不拦截任何鼠标/键盘事件，仅在 `Theme.isRhine` 时可见。
 * 供 `FDialogFrame`、`FDialog` 及独立弹窗/工具窗复用。
 */
Item {
    id: root

    property bool showTopBar: true
    property int reticleSize: 8
    property int inset: 4

    visible: Theme.isRhine
    enabled: false
    z: 95

    readonly property color accentEdge: Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, Theme.isDark ? 0.85 : 0.75)
    readonly property color reticleColor: Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, Theme.isDark ? 0.58 : 0.48)

    // 顶部 2px 渐变强调细线
    Rectangle {
        visible: root.showTopBar
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        height: 2
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0.0; color: root.accentEdge }
            GradientStop { position: 0.45; color: Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, 0.32) }
            GradientStop { position: 1.0; color: "transparent" }
        }
    }

    // 四角 L 型精密准星
    Item {
        anchors.fill: parent
        anchors.margins: root.inset

        // 左上
        Rectangle { anchors.left: parent.left; anchors.top: parent.top; width: root.reticleSize; height: 1; color: root.reticleColor }
        Rectangle { anchors.left: parent.left; anchors.top: parent.top; width: 1; height: root.reticleSize; color: root.reticleColor }
        // 右上
        Rectangle { anchors.right: parent.right; anchors.top: parent.top; width: root.reticleSize; height: 1; color: root.reticleColor }
        Rectangle { anchors.right: parent.right; anchors.top: parent.top; width: 1; height: root.reticleSize; color: root.reticleColor }
        // 左下
        Rectangle { anchors.left: parent.left; anchors.bottom: parent.bottom; width: root.reticleSize; height: 1; color: root.reticleColor }
        Rectangle { anchors.left: parent.left; anchors.bottom: parent.bottom; width: 1; height: root.reticleSize; color: root.reticleColor }
        // 右下
        Rectangle { anchors.right: parent.right; anchors.bottom: parent.bottom; width: root.reticleSize; height: 1; color: root.reticleColor }
        Rectangle { anchors.right: parent.right; anchors.bottom: parent.bottom; width: 1; height: root.reticleSize; color: root.reticleColor }
    }
}
