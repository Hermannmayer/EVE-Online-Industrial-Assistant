import QtQuick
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

                            implicitWidth: segLabel.implicitWidth + 2 * Math.round(14 * Theme.fontScale)
                            implicitHeight: Math.round(32 * Theme.fontScale)
                            radius: Theme.radiusSmall
                            color: seg.active ? Theme.primary
                                              : (segMouse.containsMouse ? Theme.bgHover : "transparent")

                            Text {
                                id: segLabel
                                anchors.centerIn: parent
                                text: seg.modelData
                                color: seg.active ? Theme.textOnPrimary : Theme.textSecondary
                                font.family: Theme.fontFamily
                                font.pixelSize: container.fntBase
                                font.bold: seg.active
                            }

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

            // Tab 2: PLEX 与 SP
            Loader {
                id: plexSpLoader
                objectName: "plexSpLoader"
                asynchronous: false
                active: container._plexVisited
                sourceComponent: Component {
                    MarketPulsePane {
                        initialView: "plex_sp"
                        hideTopViewTabs: true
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
                        onOpenItemKline: (_tid, _name) => {
                            container.tabIndex = 0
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
                        onOpenItemKline: (_tid, _name) => {
                            container.tabIndex = 0
                        }
                    }
                }
            }

            // Tab 5: AI 投资建议（保留 objectName: "investmentPane"）
            Item {
                id: investmentPane
                objectName: "investmentPane"

                AiInvestmentPane {
                    anchors.fill: parent
                    pulse: container.pulse
                    onOpenItemKline: (_tid, _name) => {
                        container.tabIndex = 0
                    }
                }
            }
        }
    }
}
