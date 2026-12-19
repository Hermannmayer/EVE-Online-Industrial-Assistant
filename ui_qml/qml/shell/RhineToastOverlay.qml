import QtQuick
import QtQuick.Effects

/* 莱茵生命毛玻璃浮窗通知（右上角堆叠，最多 3 条）。
 *
 * 视觉特征：
 * - 左侧强调色竖条 + 入场双波纹脉冲；
 * - 脉冲状态方块 + 等宽遥测头标；
 * - 底部自动倒计时进度条（鼠标悬停自动暂停）；
 * - 点击触发水波纹扩散并平滑收起。
 */
Item {
    id: root

    visible: Theme.isRhine && Theme.rhineToastEnabled && toastModel.count > 0
    width: Math.round(310 * Theme.fontScale)
    height: toastCol.implicitHeight

    property int _seq: 0

    function showToast(title, message) {
        if (!Theme.isRhine || !Theme.rhineToastEnabled)
            return
        const cleanMsg = String(message || "").trim()
        if (cleanMsg === "")
            return
        const cleanTitle = String(title || "莱茵生命终端").trim()
        // 避免短时间内完全相同文案重复刷屏
        if (toastModel.count > 0) {
            const top = toastModel.get(0)
            if (top.message === cleanMsg && top.title === cleanTitle)
                return
        }
        if (toastModel.count >= 3)
            toastModel.remove(toastModel.count - 1)
        root._seq += 1
        toastModel.insert(0, {
            toastId: root._seq,
            title: cleanTitle,
            message: cleanMsg
        })
    }

    function dismissById(tid) {
        for (let i = 0; i < toastModel.count; ++i) {
            if (toastModel.get(i).toastId === tid) {
                toastModel.remove(i)
                return
            }
        }
    }

    ListModel {
        id: toastModel
    }

    Column {
        id: toastCol
        anchors.left: parent.left
        anchors.right: parent.right
        spacing: Theme.spacingSm

        Repeater {
            model: toastModel

            delegate: Item {
                id: cardRoot
                required property int toastId
                required property string title
                required property string message

                width: toastCol.width
                height: cardBody.implicitHeight + 20
                opacity: 0
                x: Theme.reducedMotion ? 0 : 28

                property bool closing: false

                function closeNow() {
                    if (closing)
                        return
                    closing = true
                    exitAnim.start()
                }

                Component.onCompleted: enterAnim.start()

                ParallelAnimation {
                    id: enterAnim
                    NumberAnimation {
                        target: cardRoot
                        property: "opacity"
                        from: 0.0
                        to: 1.0
                        duration: Theme.reducedMotion ? 0 : 220
                        easing.type: Easing.OutCubic
                    }
                    NumberAnimation {
                        target: cardRoot
                        property: "x"
                        from: Theme.reducedMotion ? 0 : 28
                        to: 0
                        duration: Theme.reducedMotion ? 0 : 240
                        easing.type: Easing.OutCubic
                    }
                }

                ParallelAnimation {
                    id: exitAnim
                    NumberAnimation {
                        target: cardRoot
                        property: "opacity"
                        to: 0.0
                        duration: Theme.reducedMotion ? 0 : 180
                        easing.type: Easing.InQuad
                    }
                    NumberAnimation {
                        target: cardRoot
                        property: "x"
                        to: Theme.reducedMotion ? 0 : 24
                        duration: Theme.reducedMotion ? 0 : 180
                        easing.type: Easing.InQuad
                    }
                    onFinished: root.dismissById(cardRoot.toastId)
                }

                // 自动消失倒计时（悬停暂停）
                NumberAnimation {
                    id: lifeProgress
                    target: progressFill
                    property: "width"
                    from: toastSurface.width
                    to: 0
                    duration: 3600
                    running: !hoverHandler.hovered && !cardRoot.closing && root.visible
                    paused: hoverHandler.hovered
                    onFinished: cardRoot.closeNow()
                }

                HoverHandler {
                    id: hoverHandler
                }

                // 毛玻璃底座卡片
                Rectangle {
                    id: toastSurface
                    anchors.fill: parent
                    radius: Theme.radius
                    color: Qt.rgba(Theme.bgSurface.r, Theme.bgSurface.g, Theme.bgSurface.b, Theme.isDark ? 0.93 : 0.96)
                    border.width: 1
                    border.color: hoverHandler.hovered ? Theme.primary : Theme.border
                    clip: true

                    layer.enabled: true
                    layer.effect: MultiEffect {
                        shadowEnabled: true
                        shadowBlur: Theme.elevationBlur(3)
                        shadowVerticalOffset: Theme.elevationOffset(2)
                        shadowColor: Qt.rgba(0, 0, 0, Theme.elevationAlpha(3))
                        autoPaddingEnabled: true
                    }

                    // 左侧莱茵强调色竖条
                    Rectangle {
                        id: accentBar
                        anchors.left: parent.left
                        anchors.top: parent.top
                        anchors.bottom: parent.bottom
                        width: 3
                        color: Theme.primary
                    }

                    // 左侧双波纹入场光晕
                    Rectangle {
                        id: barRipple1
                        x: -6
                        anchors.verticalCenter: parent.verticalCenter
                        width: 16
                        height: 16
                        radius: 8
                        color: "transparent"
                        border.width: 1.5
                        border.color: Theme.primary
                        opacity: 0
                        scale: 0.5

                        ParallelAnimation {
                            running: root.visible && !Theme.reducedMotion
                            NumberAnimation { target: barRipple1; property: "scale"; from: 0.5; to: 3.4; duration: 680; easing.type: Easing.OutCubic }
                            NumberAnimation { target: barRipple1; property: "opacity"; from: 0.7; to: 0.0; duration: 680; easing.type: Easing.OutQuad }
                        }
                    }

                    Rectangle {
                        id: barRipple2
                        x: -6
                        anchors.verticalCenter: parent.verticalCenter
                        width: 16
                        height: 16
                        radius: 8
                        color: "transparent"
                        border.width: 1
                        border.color: Theme.accentCyan
                        opacity: 0
                        scale: 0.5

                        SequentialAnimation {
                            running: root.visible && !Theme.reducedMotion
                            PauseAnimation { duration: 150 }
                            ParallelAnimation {
                                NumberAnimation { target: barRipple2; property: "scale"; from: 0.5; to: 3.8; duration: 720; easing.type: Easing.OutCubic }
                                NumberAnimation { target: barRipple2; property: "opacity"; from: 0.55; to: 0.0; duration: 720; easing.type: Easing.OutQuad }
                            }
                        }
                    }

                    // 点击水波纹反馈
                    Rectangle {
                        id: clickRipple
                        width: 24
                        height: 24
                        radius: 12
                        color: Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, 0.25)
                        opacity: 0
                        scale: 0.2
                        visible: opacity > 0.01

                        ParallelAnimation {
                            id: clickRippleAnim
                            NumberAnimation { target: clickRipple; property: "scale"; from: 0.2; to: 14.0; duration: 260; easing.type: Easing.OutCubic }
                            NumberAnimation { target: clickRipple; property: "opacity"; from: 0.65; to: 0.0; duration: 260; easing.type: Easing.OutQuad }
                            onFinished: cardRoot.closeNow()
                        }
                    }

                    // 内容区
                    Column {
                        id: cardBody
                        anchors.left: accentBar.right
                        anchors.leftMargin: 10
                        anchors.right: parent.right
                        anchors.rightMargin: 10
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: 3

                        Row {
                            width: parent.width
                            spacing: 6

                            // 脉冲状态方块
                            Rectangle {
                                id: pulseDot
                                width: 6
                                height: 6
                                color: Theme.primary
                                anchors.verticalCenter: parent.verticalCenter

                                SequentialAnimation on opacity {
                                    running: root.visible && !Theme.reducedMotion && !cardRoot.closing
                                    loops: Animation.Infinite
                                    NumberAnimation { to: 0.25; duration: 550; easing.type: Easing.InOutQuad }
                                    NumberAnimation { to: 1.0; duration: 550; easing.type: Easing.InOutQuad }
                                }
                            }

                            Text {
                                text: cardRoot.title
                                color: Theme.textBright
                                font.family: Theme.fontFamily
                                font.pixelSize: Math.round(11 * Theme.fontScale)
                                font.bold: true
                                elide: Text.ElideRight
                                width: parent.width - 78
                            }

                            Text {
                                text: "RHINE-IO"
                                color: Theme.textSecondary
                                font.family: "Consolas, monospace"
                                font.pixelSize: 9
                                font.letterSpacing: 0.8
                                anchors.verticalCenter: parent.verticalCenter
                            }
                        }

                        Text {
                            width: parent.width
                            text: cardRoot.message
                            color: Theme.textPrimary
                            font.family: Theme.fontFamily
                            font.pixelSize: Math.round(11 * Theme.fontScale)
                            wrapMode: Text.Wrap
                            maximumLineCount: 2
                            elide: Text.ElideRight
                        }
                    }

                    // 底部倒计时细条
                    Rectangle {
                        id: progressFill
                        anchors.left: parent.left
                        anchors.bottom: parent.bottom
                        width: toastSurface.width
                        height: 2
                        color: Theme.primary
                        opacity: 0.85
                    }

                    MouseArea {
                        anchors.fill: parent
                        cursorShape: Qt.PointingHandCursor
                        onClicked: mouse => {
                            if (Theme.reducedMotion) {
                                cardRoot.closeNow()
                                return
                            }
                            clickRipple.x = mouse.x - clickRipple.width / 2
                            clickRipple.y = mouse.y - clickRipple.height / 2
                            clickRippleAnim.restart()
                        }
                    }
                }
            }
        }
    }
}
