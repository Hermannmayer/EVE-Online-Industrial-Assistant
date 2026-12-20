import QtQuick
import QtQuick.Effects

/* Fluent / 莱茵生命卡片。
   - Fluent 主题下保持原 rounded-md / 悬停上浮 + 阴影扩张 / Reveal 边框提亮。
   - 莱茵生命主题下额外呈现四角 L 型精密准星（悬停点亮为 Theme.primary）与顶部激光扫光动效。
   所有颜色与尺寸取自 Theme 单例，禁止字面量。
*/
Item {
    id: root

    default property alias contentData: content.data

    // 静止层 1，悬停升至 4（阴影扩张）
    property int baseElevation: 1
    property bool interactive: true
    //: 是否启用离屏阴影层（默认关闭，避免大量卡片常驻 GPU FBO 纹理开销）。
    property bool elevated: false
    property alias radius: bg.radius
    property alias borderWidth: bg.border.width

    implicitWidth: 240
    implicitHeight: 120

    HoverHandler {
        id: hover
        enabled: root.interactive
        onHoveredChanged: {
            if (hovered && root.interactive && Theme.isRhine && !Theme.reducedMotion)
                laserSweep.restart()
        }
    }

    // 上浮容器：布局定位 root，内部整体上移，避免与布局系统抢几何
    Item {
        id: inner
        anchors.fill: parent
        y: (hover.hovered && root.interactive) ? -Theme.spacingXs : 0

        Behavior on y {
            NumberAnimation {
                duration: Theme.reducedMotion ? 0 : Theme.durationCard
                easing.type: Easing.OutCubic
            }
        }

        Rectangle {
            id: bg
            anchors.fill: parent
            radius: Theme.radius
            color: (hover.hovered && root.interactive)
                   ? Qt.lighter(Theme.bgElevated, 1.14)
                   : Theme.bgElevated
            border.width: 1
            border.color: (hover.hovered && root.interactive)
                          ? (Theme.isRhine
                             ? Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, 0.72)
                             : Qt.lighter(Theme.border, 2.0))
                          : Qt.lighter(Theme.border, 1.45)

            Behavior on color {
                ColorAnimation {
                    duration: Theme.reducedMotion ? 0 : Theme.durationCard
                    easing.type: Easing.OutCubic
                }
            }

            layer.enabled: root.elevated
            layer.effect: MultiEffect {
                shadowEnabled: true
                shadowBlur: (hover.hovered && root.interactive)
                            ? Theme.elevationBlur(4) : Theme.elevationBlur(root.baseElevation)
                shadowVerticalOffset: (hover.hovered && root.interactive)
                                      ? Theme.elevationOffset(4) : Theme.elevationOffset(root.baseElevation)
                shadowColor: Qt.rgba(0, 0, 0, (hover.hovered && root.interactive)
                                              ? Theme.elevationAlpha(4) : Theme.elevationAlpha(root.baseElevation))
                autoPaddingEnabled: true

                Behavior on shadowBlur {
                    NumberAnimation {
                        duration: Theme.reducedMotion ? 0 : Theme.durationCard
                        easing.type: Easing.OutCubic
                    }
                }
            }
        }

        // 莱茵生命四角 L 型精密准星 + 顶部激光扫光（独立覆盖层，不污染背景阴影）
        Item {
            id: rhineChrome
            anchors.fill: bg
            visible: Theme.isRhine
            clip: true

            readonly property color reticleColor: (hover.hovered && root.interactive)
                                                  ? Theme.primary
                                                  : Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, 0.36)

            // 左上 L
            Rectangle { anchors.left: parent.left; anchors.top: parent.top; width: 7; height: 1; color: rhineChrome.reticleColor }
            Rectangle { anchors.left: parent.left; anchors.top: parent.top; width: 1; height: 7; color: rhineChrome.reticleColor }
            // 右上 L
            Rectangle { anchors.right: parent.right; anchors.top: parent.top; width: 7; height: 1; color: rhineChrome.reticleColor }
            Rectangle { anchors.right: parent.right; anchors.top: parent.top; width: 1; height: 7; color: rhineChrome.reticleColor }
            // 左下 L
            Rectangle { anchors.left: parent.left; anchors.bottom: parent.bottom; width: 7; height: 1; color: rhineChrome.reticleColor }
            Rectangle { anchors.left: parent.left; anchors.bottom: parent.bottom; width: 1; height: 7; color: rhineChrome.reticleColor }
            // 右下 L
            Rectangle { anchors.right: parent.right; anchors.bottom: parent.bottom; width: 7; height: 1; color: rhineChrome.reticleColor }
            Rectangle { anchors.right: parent.right; anchors.bottom: parent.bottom; width: 1; height: 7; color: rhineChrome.reticleColor }

            // 顶部激光扫光线
            Rectangle {
                id: laserBar
                y: 0
                x: -width
                width: Math.max(48, parent.width * 0.42)
                height: 2
                opacity: 0
                gradient: Gradient {
                    orientation: Gradient.Horizontal
                    GradientStop { position: 0.0; color: "transparent" }
                    GradientStop { position: 0.5; color: Theme.primary }
                    GradientStop { position: 1.0; color: "transparent" }
                }

                ParallelAnimation {
                    id: laserSweep
                    NumberAnimation {
                        target: laserBar
                        property: "x"
                        from: -laserBar.width
                        to: rhineChrome.width
                        duration: 380
                        easing.type: Easing.OutCubic
                    }
                    SequentialAnimation {
                        NumberAnimation { target: laserBar; property: "opacity"; from: 0.0; to: 0.95; duration: 90 }
                        NumberAnimation { target: laserBar; property: "opacity"; to: 0.0; duration: 290 }
                    }
                }
            }
        }
    }

    // 内容与背景平级，避免被当作阴影源
    Item {
        id: content
        anchors.fill: parent
        anchors.margins: Theme.spacingMd
    }
}
