import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "market_pulse"

/* 市场监控页 —— 6 页签容器（只做分页签与桥接联动，不画业务）。
 *   0. 产业链大盘  → MarketPulsePane.qml (initialView: "chains", hideTopViewTabs: true)
 *   1. 关注物品    → WatchlistPage.qml   (切入时及 onWatchlistChanged 时自动 refresh)
 *   2. PLEX 与 SP  → MarketPulsePane.qml (initialView: "plex_sp", hideTopViewTabs: true)
 *   3. LP 商店     → market_pulse/LpStorePane.qml
 *   4. 宏观风向    → market_pulse/MacroMatrixPane.qml
 *   5. AI 投资建议 → market_pulse/AiInvestmentPane.qml (包裹在 objectName: "investmentPane" 中)
 *
 * 保留关键 objectName：monitorStack / pulseLoader / watchLoader / investmentPane。
 * 禁用 Canvas、Theme.fs()、FSection、delegate 内 TapHandler。
 */
Item {
    id: container
    clip: true

    readonly property var pulse: typeof pulseBridge !== "undefined" ? pulseBridge : null
    readonly property var watch: typeof bridge !== "undefined" ? bridge : null

    readonly property int fntBase: Math.round(12 * Theme.fontScale)
    readonly property int pad: Theme.spacingSm

    //: 当前页签下标：0=产业链大盘, 1=关注物品, 2=PLEX与SP, 3=LP商店, 4=宏观风向, 5=AI投资建议
    property int tabIndex: 0

    // Load-Once Keep-Alive：每个页签仅首次访问时加载，之后常驻内存，彻底消除反复销毁重建导致的 0.5-1s 卡顿
    property bool _watchVisited: false
    property bool _plexVisited: false
    property bool _lpVisited: false
    property bool _macroVisited: false
    property bool _aiVisited: false
    property bool _watchDirty: false

    onTabIndexChanged: {
        if (tabIndex === 1) {
            if (!_watchVisited) {
                _watchVisited = true
            } else if (_watchDirty && container.watch && typeof container.watch.refresh === "function") {
                _watchDirty = false
                container.watch.refresh()
            }
        } else if (tabIndex === 2) {
            _plexVisited = true
        } else if (tabIndex === 3) {
            _lpVisited = true
        } else if (tabIndex === 4) {
            _macroVisited = true
        } else if (tabIndex === 5) {
            _aiVisited = true
        }
    }

    Connections {
        target: container.pulse
        ignoreUnknownSignals: true
        function onWatchlistChanged() {
            if (container.tabIndex === 1 && container.watch && typeof container.watch.refresh === "function") {
                container._watchDirty = false
                container.watch.refresh()
            } else {
                container._watchDirty = true
            }
        }
    }

    Rectangle {
        anchors.fill: parent
        color: Theme.pageBg
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        // ── 6 分段页签（左对齐紧凑控件）──────────────────────────
        RowLayout {
            objectName: "monitorTabStripRow"
            Layout.fillWidth: true
            Layout.leftMargin: 2 * container.pad
            Layout.rightMargin: 2 * container.pad
            Layout.topMargin: container.pad
            spacing: container.pad

            Rectangle {
                objectName: "monitorTabStrip"
                implicitWidth: segRow.implicitWidth + 4
                implicitHeight: segRow.implicitHeight + 4
                radius: Theme.radius
                color: Theme.bgSurface
                border.width: 1
                border.color: Theme.border

                Row {
                    id: segRow
                    anchors.centerIn: parent
                    spacing: 2

                    Repeater {
                        model: [
                            qsTr("产业链大盘"),
                            qsTr("关注物品"),
                            qsTr("PLEX 与 SP"),
                            qsTr("LP 商店"),
                            qsTr("宏观风向"),
                            qsTr("AI 投资建议")
                        ]

                        Rectangle {
                            id: seg
                            required property int index
                            required property string modelData

                            readonly property bool active: container.tabIndex === seg.index
                            readonly property int alertCount: (seg.index === 5 && container.pulse && container.pulse.aiAlertCount > 0)
                                                              ? Number(container.pulse.aiAlertCount) : 0
                            readonly property string alertSummary: (seg.index === 5 && container.pulse && container.pulse.aiAlertSummary)
                                                                   ? String(container.pulse.aiAlertSummary) : ""

                            implicitWidth: segContentRow.implicitWidth + 2 * Math.round(14 * Theme.fontScale)
                            implicitHeight: Math.round(32 * Theme.fontScale)
                            radius: Theme.radiusSmall
                            color: seg.active ? Theme.primary
                                              : (segMouse.containsMouse ? Theme.bgHover : "transparent")

                            Row {
                                id: segContentRow
                                anchors.centerIn: parent
                                spacing: Math.round(5 * Theme.fontScale)

                                Text {
                                    id: segLabel
                                    anchors.verticalCenter: parent.verticalCenter
                                    text: seg.modelData
                                    color: seg.active ? Theme.textOnPrimary : Theme.textSecondary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: container.fntBase
                                    font.bold: seg.active
                                }

                                // 0-Token 事件驱动告警红点与计数徽标
                                Rectangle {
                                    objectName: "aiAlertBadge"
                                    visible: seg.alertCount > 0
                                    anchors.verticalCenter: parent.verticalCenter
                                    implicitWidth: Math.max(Math.round(16 * Theme.fontScale), aiAlertCntTxt.implicitWidth + Math.round(8 * Theme.fontScale))
                                    implicitHeight: Math.round(16 * Theme.fontScale)
                                    radius: Math.round(8 * Theme.fontScale)
                                    color: Theme.accentRed

                                    Text {
                                        id: aiAlertCntTxt
                                        anchors.centerIn: parent
                                        text: seg.alertCount > 99 ? "99+" : String(seg.alertCount)
                                        color: "#ffffff"
                                        font.family: Theme.fontFamily
                                        font.pixelSize: Math.max(9, Math.round(10 * Theme.fontScale))
                                        font.bold: true
                                    }
                                }
                            }

                            ToolTip.visible: segMouse.containsMouse && seg.alertCount > 0 && seg.alertSummary !== ""
                            ToolTip.text: seg.alertSummary

                            MouseArea {
                                id: segMouse
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: container.tabIndex = seg.index
                            }
                        }
                    }
                }
            }

            Item {
                Layout.fillWidth: true
            }
        }

        // ── 6 个子视图 ─────────────────────────────────────────
        StackLayout {
            objectName: "monitorStack"
            Layout.fillWidth: true
            Layout.fillHeight: true
            currentIndex: container.tabIndex

            // Tab 0: 产业链大盘
            Loader {
                id: pulseLoader
                objectName: "pulseLoader"
                asynchronous: false
                sourceComponent: Component {
                    MarketPulsePane {
                        initialView: "chains"
                        hideTopViewTabs: true
                    }
                }
            }

            // Tab 1: 关注物品
            Loader {
                id: watchLoader
                objectName: "watchLoader"
                asynchronous: false
                active: container._watchVisited
                source: "WatchlistPage.qml"
                onLoaded: {
                    if (container.watch && typeof container.watch.refresh === "function")
                        container.watch.refresh()
                }
            }

            // Tab 2: PLEX 与 SP（直连独立 PlexSpPane，避免重复实例化完整 MarketPulsePane）
            Loader {
                id: plexSpLoader
                objectName: "plexSpLoader"
                asynchronous: false
                active: container._plexVisited
                sourceComponent: Component {
                    Rectangle {
                        color: Theme.bgDark
                        clip: true

                        ColumnLayout {
                            anchors.fill: parent
                            spacing: 0

                            RowLayout {
                                objectName: "plexSpToolbar"
                                Layout.fillWidth: true
                                Layout.margins: container.pad
                                spacing: container.pad

                                Text {
                                    text: qsTr("PLEX 与技能点（SP）")
                                    color: Theme.textBright
                                    font.family: Theme.fontFamily
                                    font.pixelSize: Math.round(15 * Theme.fontScale)
                                    font.bold: true
                                    verticalAlignment: Text.AlignVCenter
                                }

                                Item { Layout.fillWidth: true }

                                Text {
                                    text: qsTr("行情与历史由顶部「数据同步」统一更新")
                                    color: Theme.textSecondary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: Math.round(11 * Theme.fontScale)
                                }
                            }

                            Flickable {
                                id: plexSpScroll
                                objectName: "plexSpScroll"
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                clip: true
                                boundsBehavior: Flickable.StopAtBounds
                                contentWidth: width
                                contentHeight: plexSpContent.y + plexSpContent.implicitHeight + container.pad

                                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                                PlexSpPane {
                                    id: plexSpContent
                                    x: container.pad
                                    y: container.pad
                                    width: plexSpScroll.width - 2 * container.pad
                                    pulse: container.pulse
                                    pad: container.pad
                                    fntBase: container.fntBase
                                    fntSmall: Math.round(11 * Theme.fontScale)
                                    rowH: Math.max(24, Math.round(12 * Theme.fontScale) + 12)
                                    viewportHeight: plexSpScroll.height
                                }
                            }

                            Rectangle {
                                objectName: "plexSpStatusBar"
                                Layout.fillWidth: true
                                implicitHeight: Math.max(28, Math.round(11 * Theme.fontScale) + 14)
                                color: Theme.bgSurface

                                Text {
                                    anchors.fill: parent
                                    anchors.leftMargin: 2 * container.pad
                                    anchors.rightMargin: 2 * container.pad
                                    text: container.pulse ? container.pulse.statusText : ""
                                    color: Theme.textSecondary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: Math.round(11 * Theme.fontScale)
                                    verticalAlignment: Text.AlignVCenter
                                    elide: Text.ElideRight
                                }
                            }
                        }
                    }
                }
            }

            // Tab 3: LP 商店
            Loader {
                id: lpStoreLoader
                objectName: "lpStoreLoader"
                asynchronous: false
                active: container._lpVisited
                sourceComponent: Component {
                    LpStorePane {
                        pulse: container.pulse
                        onOpenItemKline: (tid, _name) => {
                            container.tabIndex = 0
                            if (container.pulse && tid > 0 && typeof container.pulse.selectKlineItem === "function")
                                container.pulse.selectKlineItem(tid)
                        }
                    }
                }
            }

            // Tab 4: 宏观风向
            Loader {
                id: macroMatrixLoader
                objectName: "macroMatrixLoader"
                asynchronous: false
                active: container._macroVisited
                sourceComponent: Component {
                    MacroMatrixPane {
                        pulse: container.pulse
                        onOpenItemKline: (tid, _name) => {
                            container.tabIndex = 0
                            if (container.pulse && tid > 0 && typeof container.pulse.selectKlineItem === "function")
                                container.pulse.selectKlineItem(tid)
                        }
                    }
                }
            }

            // Tab 5: AI 投资建议（保留 objectName: "investmentPane"，按需懒加载）
            Item {
                id: investmentPane
                objectName: "investmentPane"

                Loader {
                    id: aiLoader
                    objectName: "aiLoader"
                    anchors.fill: parent
                    asynchronous: false
                    active: container._aiVisited
                    sourceComponent: Component {
                        AiInvestmentPane {
                            pulse: container.pulse
                            onOpenItemKline: (tid, _name) => {
                                container.tabIndex = 0
                                if (container.pulse && tid > 0 && typeof container.pulse.selectKlineItem === "function")
                                    container.pulse.selectKlineItem(tid)
                            }
                        }
                    }
                }
            }
        }
    }
}
