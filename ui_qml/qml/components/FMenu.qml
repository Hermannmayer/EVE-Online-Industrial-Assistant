import QtQuick
import QtQuick.Controls
import QtQuick.Effects

/* Fluent / 莱茵生命菜单 —— 覆盖 Qt 官方样式的表面与过渡动效。
 *
 * 声明式子项请统一使用 `FMenuItem` / `FMenuSeparator`（已完整覆盖背景、文字、勾选框与子菜单箭头）。
 */
Menu {
    id: root

    function openSoon() {
        Qt.callLater(function () {
            root.open();
        });
    }

    function popupSoon() {
        Qt.callLater(function () {
            root.popup();
        });
    }

    implicitWidth: Math.max(184, implicitContentWidth + leftPadding + rightPadding)
    topPadding: 4
    bottomPadding: 4
    leftPadding: 4
    rightPadding: 4

    enter: Transition {
        NumberAnimation {
            property: "opacity"
            from: 0.0
            to: 1.0
            duration: Theme.reducedMotion ? 0 : 120
            easing.type: Easing.OutCubic
        }
    }

    background: Item {
        implicitWidth: 184

        Rectangle {
            id: menuBg
            anchors.fill: parent
            color: Theme.bgElevated
            border.color: Theme.isRhine
                          ? Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, 0.52)
                          : Theme.border
            border.width: 1
            radius: Theme.radius

            layer.enabled: true
            layer.effect: MultiEffect {
                shadowEnabled: true
                shadowBlur: Theme.elevationBlur(3)
                shadowVerticalOffset: Theme.elevationOffset(2)
                shadowColor: Qt.rgba(0, 0, 0, Theme.elevationAlpha(3))
                autoPaddingEnabled: true
            }
        }

        // 莱茵生命顶部强调色细线与四角微缩准星
        RhineFrameChrome {
            anchors.fill: menuBg
            reticleSize: 6
            inset: 2
        }
    }

    delegate: FMenuItem {}

    palette.window: Theme.bgElevated
    palette.windowText: Theme.textPrimary
    palette.base: Theme.bgElevated
    palette.text: Theme.textPrimary
    palette.highlight: Theme.primary
    palette.highlightedText: Theme.textOnPrimary
}
