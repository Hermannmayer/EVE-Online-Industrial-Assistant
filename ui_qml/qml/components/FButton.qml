import QtQuick
import QtQuick.Controls
import QtQuick.Effects

/* Fluent / 莱茵生命按钮。
   - Fluent 主题下保持原几何、阴影、按压缩放与焦点环。
   - 莱茵生命主题下增加悬停激光微光与点击中心水波纹扩散。
*/
Button {
    id: root

    property bool primary: false
    //: 紧一档尺寸（页面工具栏用）。默认 false = 历史几何，改动面为零。
    property bool compact: false
    //: 放大一档尺寸（页面主操作用）。默认 false = 历史几何，改动面为零。
    property bool large: false
    //: 是否启用离屏阴影层（默认关闭，避免大量按钮常驻 GPU FBO 纹理开销）。
    property bool elevated: false

    TextMetrics {
        id: labelMetrics
        font.family: Theme.fontFamily
        font.pixelSize: root.large ? Theme.fs(14) : (root.compact ? Theme.fs(11) : Theme.fs(13))
        font.weight: Font.DemiBold
        text: root.text
    }

    readonly property int sidePad: root.large
                                   ? Theme.spacingLg + Theme.spacingSm
                                   : (root.compact ? Theme.spacingSm + 2 : Theme.spacingLg)
    readonly property int minWidth: root.compact ? 0 : 88

    topPadding: root.compact ? 2 : 4
    bottomPadding: root.compact ? 2 : 4
    leftPadding: root.sidePad
    rightPadding: root.sidePad

    implicitHeight: root.large
                    ? Math.max(36, Math.round(40 * Theme.fontScale))
                    : (root.compact ? Math.max(24, Math.ceil(labelMetrics.height) + 6) : Math.max(30, Math.ceil(labelMetrics.height) + 10))
    implicitWidth: Math.max(root.minWidth, Math.ceil(labelMetrics.width) + root.sidePad * 2)

    // active:scale-[0.97]
    scale: down ? 0.97 : 1.0
    Behavior on scale {
        NumberAnimation {
            duration: Theme.reducedMotion ? 0 : Theme.durationFast
            easing.type: Easing.OutCubic
        }
    }

    onPressed: {
        if (Theme.isRhine && !Theme.reducedMotion)
            btnRippleAnim.restart()
    }

    HoverHandler {
        id: hover
        onHoveredChanged: {
            if (hovered && Theme.isRhine && !Theme.reducedMotion)
                btnLaserAnim.restart()
        }
    }

    background: Item {
        anchors.fill: parent

        // hover:-translate-y-0.5（2px）
        Rectangle {
            id: surface
            anchors.fill: parent
            y: (hover.hovered && !root.down) ? -2 : 0

            radius: Theme.radius
            color: root.primary
                   ? (root.down ? Qt.darker(Theme.primary, 1.25)
                                : (hover.hovered ? Qt.darker(Theme.primary, 1.12) : Theme.primary))
                   : (root.down ? Theme.bgSurfaceLight
                                : (hover.hovered ? Theme.bgHover : Theme.bgSurface))
            border.width: root.primary ? 0 : 1
            border.color: hover.hovered
                          ? (Theme.isRhine ? Theme.primary : Qt.lighter(Theme.border, 1.6))
                          : Theme.border

            Behavior on y {
                NumberAnimation {
                    duration: Theme.reducedMotion ? 0 : Theme.durationFast
                    easing.type: Easing.OutCubic
                }
            }
            Behavior on color {
                ColorAnimation {
                    duration: Theme.reducedMotion ? 0 : Theme.durationFast
                    easing.type: Easing.OutCubic
                }
            }

            layer.enabled: root.elevated
            layer.effect: MultiEffect {
                shadowEnabled: !root.down
                shadowBlur: hover.hovered ? Theme.controlBlur(4) : Theme.controlBlur(1)
                shadowVerticalOffset: hover.hovered ? Theme.controlOffset(4) : Theme.controlOffset(1)
                shadowColor: Qt.rgba(0, 0, 0, hover.hovered
                                             ? Theme.controlAlpha(4) : Theme.controlAlpha(1))
                autoPaddingEnabled: true

                Behavior on shadowBlur {
                    NumberAnimation {
                        duration: Theme.reducedMotion ? 0 : Theme.durationFast
                        easing.type: Easing.OutCubic
                    }
                }
            }
        }

        // 莱茵主题交互动效层（顶部扫光 + 点击中心水波纹）
        Item {
            anchors.fill: surface
            visible: Theme.isRhine
            clip: true

            Rectangle {
                id: btnLaser
                y: 0
                x: -width
                width: Math.max(28, parent.width * 0.45)
                height: 2
                opacity: 0
                gradient: Gradient {
                    orientation: Gradient.Horizontal
                    GradientStop { position: 0.0; color: "transparent" }
                    GradientStop { position: 0.5; color: root.primary ? Theme.textOnPrimary : Theme.primary }
                    GradientStop { position: 1.0; color: "transparent" }
                }

                ParallelAnimation {
                    id: btnLaserAnim
                    NumberAnimation { target: btnLaser; property: "x"; from: -btnLaser.width; to: surface.width; duration: 300; easing.type: Easing.OutCubic }
                    SequentialAnimation {
                        NumberAnimation { target: btnLaser; property: "opacity"; from: 0.0; to: 0.85; duration: 70 }
                        NumberAnimation { target: btnLaser; property: "opacity"; to: 0.0; duration: 230 }
                    }
                }
            }

            Rectangle {
                id: btnRipple
                anchors.centerIn: parent
                width: Math.max(surface.width, surface.height)
                height: width
                radius: width / 2
                color: root.primary
                       ? Qt.rgba(Theme.textOnPrimary.r, Theme.textOnPrimary.g, Theme.textOnPrimary.b, 0.28)
                       : Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, 0.24)
                scale: 0.1
                opacity: 0

                ParallelAnimation {
                    id: btnRippleAnim
                    NumberAnimation { target: btnRipple; property: "scale"; from: 0.1; to: 1.35; duration: 280; easing.type: Easing.OutCubic }
                    NumberAnimation { target: btnRipple; property: "opacity"; from: 0.7; to: 0.0; duration: 280; easing.type: Easing.OutQuad }
                }
            }
        }

        // focus:ring-2 focus:ring-offset-2
        Rectangle {
            anchors.fill: surface
            anchors.margins: -Theme.focusRingOffset
            radius: surface.radius + Theme.focusRingOffset
            color: "transparent"
            border.width: Theme.focusRingWidth
            border.color: Theme.primary
            visible: root.visualFocus
        }
    }

    contentItem: Text {
        id: label
        text: root.text
        font.family: Theme.fontFamily
        font.pixelSize: root.large ? Theme.fs(14) : (root.compact ? Theme.fs(11) : Theme.fs(13))
        font.weight: Font.DemiBold
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        color: root.primary ? Theme.textOnPrimary : Theme.textPrimary
        opacity: root.enabled ? 1.0 : 0.4
    }
}
