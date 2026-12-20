import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../components"

/* 宏观风向（Phase 2 #13）：
 * 用 6 大 EVE 经济板块的多周期真实涨跌幅矩阵（1日/7日/30日/90日 + 30日日均成交额）
 * 替代抽象的基期=100 折线，点选任意板块即可在下方查看代表性基准物品。
 * 禁用 Canvas、Theme.fs()、FSection、delegate 内 TapHandler。
 */
Item {
    id: root

    property var pulse: typeof pulseBridge !== "undefined" ? pulseBridge : null
    property int pad: Theme.spacingSm
    property int fntBase: Math.round(12 * Theme.fontScale)
    property int fntSmall: Math.round(11 * Theme.fontScale)
    property int rowH: Math.max(28, Math.round(12 * Theme.fontScale) + 16)

    clip: true
    property int selectedIndex: 0
    property bool showAllConstituents: false

    // 板块矩阵排序
    property string sectorSortKey: ""
    property bool sectorSortDesc: true
    // 成分明细表排序
    property string itemSortKey: "dailyIsk"
    property bool itemSortDesc: true

    signal openItemKline(int typeId, string itemName)

    function toggleSectorSort(key) {
        if (root.sectorSortKey === key) root.sectorSortDesc = !root.sectorSortDesc
        else { root.sectorSortKey = key; root.sectorSortDesc = (key !== "label") }
    }
    function sectorSortArrow(key) { return root.sectorSortKey === key ? (root.sectorSortDesc ? " ▼" : " ▲") : "" }

    function toggleItemSort(key) {
        if (root.itemSortKey === key) root.itemSortDesc = !root.itemSortDesc
        else { root.itemSortKey = key; root.itemSortDesc = (key !== "name") }
    }
    function itemSortArrow(key) { return root.itemSortKey === key ? (root.itemSortDesc ? " ▼" : " ▲") : "" }

    readonly property var _sectors: {
        const raw = (root.pulse && root.pulse.macroSectors) ? root.pulse.macroSectors : []
        const list = []
        for (let i = 0; i < raw.length; ++i) list.push(raw[i])
        const sk = root.sectorSortKey
        if (sk) {
            const desc = root.sectorSortDesc
            list.sort(function(a, b) {
                if (sk === "label") {
                    const sa = String(a.label || a.name || "")
                    const sb = String(b.label || b.name || "")
                    return desc ? sb.localeCompare(sa) : sa.localeCompare(sb)
                }
                const va = Number(a[sk] !== undefined ? a[sk] : -999999)
                const vb = Number(b[sk] !== undefined ? b[sk] : -999999)
                return desc ? (vb - va) : (va - vb)
            })
        }
        return list
    }
    readonly property var _activeSector: {
        if (root._sectors.length === 0) return null
        const idx = Math.max(0, Math.min(root.selectedIndex, root._sectors.length - 1))
        return root._sectors[idx]
    }
    readonly property var _benchmarks: {
        if (!root._activeSector) return []
        const srcList = (root.showAllConstituents && root._activeSector.allItems && root._activeSector.allItems.length > 0)
                        ? root._activeSector.allItems
                        : (root._activeSector.benchmarks || [])
        const out = []
        for (let i = 0; i < srcList.length; ++i) out.push(srcList[i])
        const sk = root.itemSortKey
        const desc = root.itemSortDesc
        if (sk) {
            out.sort(function(a, b) {
                if (sk === "name") {
                    const sa = String(a.name || "")
                    const sb = String(b.name || "")
                    return desc ? sb.localeCompare(sa) : sa.localeCompare(sb)
                }
                const va = Number(a[sk] !== undefined ? a[sk] : -999999)
                const vb = Number(b[sk] !== undefined ? b[sk] : -999999)
                return desc ? (vb - va) : (va - vb)
            })
        }
        return out
    }

    function _tokenColor(token) {
        switch (token) {
        case "ACCENT_GREEN": return Theme.accentGreen
        case "ACCENT_RED": return Theme.accentRed
        case "ACCENT_YELLOW": return Theme.accentYellow
        case "ACCENT_ORANGE": return Theme.accentOrange
        case "ACCENT_BLUE": return Theme.accentBlue
        case "ACCENT_CYAN": return Theme.accentCyan
        case "PRIMARY": return Theme.primary
        case "TEXT_BRIGHT": return Theme.textBright
        default: return Theme.textSecondary
        }
    }

    function _chgColor(text, token) {
        if (token) return root._tokenColor(token)
        const s = String(text || "").trim()
        if (s.indexOf("+") === 0) return Theme.accentGreen
        if (s.indexOf("-") === 0) return Theme.accentRed
        return Theme.textSecondary
    }

    function _isWatched(tid) {
        if (!root.pulse || !root.pulse.watchedIds || tid <= 0)
            return false
        return root.pulse.watchedIds.indexOf(tid) >= 0
    }

    Rectangle {
        anchors.fill: parent
        color: Theme.bgDark
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: root.pad
        spacing: root.pad

        // 顶部引导横幅
        Rectangle {
            objectName: "macroMatrixGuidanceBanner"
            Layout.fillWidth: true
            implicitHeight: macroGuideTxt.implicitHeight + Math.round(10 * Theme.fontScale)
            radius: Theme.radiusSmall
            color: Theme.bgSurfaceLight
            border.width: 1
            border.color: Theme.border

            Text {
                id: macroGuideTxt
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                anchors.leftMargin: root.pad
                anchors.rightMargin: root.pad
                text: qsTr("宏观风向用 6 大 EVE 经济板块的多周期真实涨跌幅（1日 / 7日 / 30日 / 90日）替代抽象的基期=100 折线，点击任意板块可在下方查看代表基准物品。")
                color: Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: root.fntSmall
                wrapMode: Text.WordWrap
            }
        }

        // 上半部：6 板块多周期收益矩阵
        FPanel {
            objectName: "macroSectorMatrixPanel"
            Layout.fillWidth: true
            implicitHeight: Math.max(Math.round(230 * Theme.fontScale), macroMatrixCol.implicitHeight + Math.round(42 * Theme.fontScale))
            title: qsTr("六大经济板块多周期收益矩阵")

            ColumnLayout {
                id: macroMatrixCol
                anchors.fill: parent
                spacing: 0

                // 可排序表头
                Row {
                    Layout.fillWidth: true
                    height: Math.round(26 * Theme.fontScale)
                    clip: true
                    readonly property int fixedW: Math.round(520 * Theme.fontScale)
                    readonly property int nameW: Math.max(140, width - fixedW)

                    Repeater {
                        model: [
                            { key: "label", label: qsTr("经济大类"), w: -1, align: Text.AlignLeft },
                            { key: "chg1", label: qsTr("1日%"), w: Math.round(90 * Theme.fontScale), align: Text.AlignHCenter },
                            { key: "chg7", label: qsTr("7日%"), w: Math.round(90 * Theme.fontScale), align: Text.AlignHCenter },
                            { key: "chg30", label: qsTr("30日%"), w: Math.round(90 * Theme.fontScale), align: Text.AlignHCenter },
                            { key: "chg90", label: qsTr("90日%"), w: Math.round(90 * Theme.fontScale), align: Text.AlignHCenter },
                            { key: "dailyIsk", label: qsTr("30日日均成交额"), w: Math.round(160 * Theme.fontScale), align: Text.AlignRight }
                        ]
                        Item {
                            required property var modelData
                            width: modelData.w < 0 ? parent.nameW : modelData.w
                            height: parent.height
                            Text {
                                anchors.fill: parent
                                text: modelData.label + root.sectorSortArrow(modelData.key)
                                color: root.sectorSortKey === modelData.key ? Theme.primary : Theme.textSecondary
                                font.family: Theme.fontFamily
                                font.pixelSize: root.fntSmall
                                font.bold: root.sectorSortKey === modelData.key
                                horizontalAlignment: modelData.align
                                verticalAlignment: Text.AlignVCenter
                            }
                            MouseArea {
                                anchors.fill: parent
                                cursorShape: Qt.PointingHandCursor
                                onClicked: root.toggleSectorSort(modelData.key)
                            }
                        }
                    }
                }

                Repeater {
                    model: root._sectors

                    Rectangle {
                        required property var modelData
                        required property int index
                        readonly property bool isSelected: root.selectedIndex === index
                        Layout.fillWidth: true
                        height: root.rowH
                        radius: Theme.radiusSmall
                        color: isSelected ? Theme.bgSurfaceLight
                                          : (secMouse.containsMouse ? Theme.bgHover : (index % 2 === 1 ? Theme.bgDark : Theme.bgSurface))
                        border.width: isSelected ? 1 : 0
                        border.color: Theme.primary

                        MouseArea {
                            id: secMouse
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: root.selectedIndex = index
                        }

                        Row {
                            anchors.fill: parent
                            anchors.leftMargin: 6
                            anchors.rightMargin: 6
                            readonly property int fixedW: Math.round(520 * Theme.fontScale)
                            readonly property int nameW: Math.max(140, width - fixedW)

                            Text {
                                width: parent.nameW; height: parent.height
                                text: modelData.label || modelData.name || "—"
                                color: isSelected ? Theme.textBright : Theme.textPrimary
                                font.family: Theme.fontFamily
                                font.pixelSize: root.fntBase
                                font.bold: true
                                verticalAlignment: Text.AlignVCenter
                                elide: Text.ElideRight
                            }

                            Repeater {
                                model: [
                                    { txt: modelData.chg1dText || "—", tok: modelData.chg1dToken || "" },
                                    { txt: modelData.chg7dText || "—", tok: modelData.chg7dToken || "" },
                                    { txt: modelData.chg30dText || "—", tok: modelData.chg30dToken || "" },
                                    { txt: modelData.chg90dText || "—", tok: modelData.chg90dToken || "" }
                                ]

                                Item {
                                    required property var modelData
                                    width: Math.round(90 * Theme.fontScale)
                                    height: root.rowH

                                    Rectangle {
                                        anchors.centerIn: parent
                                        width: Math.round(74 * Theme.fontScale)
                                        height: Math.round(22 * Theme.fontScale)
                                        radius: 4
                                        color: Theme.bgDark
                                        border.width: 1
                                        border.color: root._chgColor(modelData.txt, modelData.tok)

                                        Text {
                                            anchors.centerIn: parent
                                            text: modelData.txt
                                            color: root._chgColor(modelData.txt, modelData.tok)
                                            font.family: Theme.fontFamily
                                            font.pixelSize: root.fntSmall
                                            font.bold: true
                                        }
                                    }
                                }
                            }

                            Text {
                                width: Math.round(160 * Theme.fontScale); height: parent.height
                                text: modelData.turnover30dText || modelData.turnoverText || "—"
                                color: Theme.textPrimary
                                font.family: Theme.fontFamily
                                font.pixelSize: root.fntBase
                                horizontalAlignment: Text.AlignRight
                                verticalAlignment: Text.AlignVCenter
                            }
                        }
                    }
                }

                Text {
                    Layout.fillWidth: true
                    Layout.topMargin: root.pad
                    visible: root._sectors.length === 0
                    text: qsTr("暂无宏观板块数据 —— 请先在顶栏「更新价格」补齐市场历史，或点击「刷新产业链」。")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                }
            }
        }

        // 下半部：选中板块的代表性基准物品
        FPanel {
            objectName: "macroBenchmarksPanel"
            Layout.fillWidth: true
            Layout.fillHeight: true
            title: root._activeSector
                   ? qsTr("板块代表物品 · %1").arg(root._activeSector.label || root._activeSector.name || "")
                   : qsTr("板块代表物品")

            ColumnLayout {
                anchors.fill: parent
                spacing: 0

                // 核心篮子 vs 全部成分切换条
                RowLayout {
                    Layout.fillWidth: true
                    Layout.bottomMargin: 4
                    spacing: Math.round(6 * Theme.fontScale)

                    FButton {
                        compact: true
                        primary: !root.showAllConstituents
                        text: qsTr("核心代表篮子 (%1)").arg((root._activeSector && root._activeSector.benchmarks) ? root._activeSector.benchmarks.length : 0)
                        onClicked: root.showAllConstituents = false
                    }
                    FButton {
                        compact: true
                        primary: root.showAllConstituents
                        text: qsTr("全部成分展开 (%1)").arg((root._activeSector && root._activeSector.allItems) ? root._activeSector.allItems.length : 0)
                        onClicked: root.showAllConstituents = true
                    }
                    Text {
                        text: root._activeSector ? qsTr("板块总计 %1 种有成交物品").arg(root._activeSector.itemCount || 0) : ""
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: root.fntSmall
                    }
                    Item { Layout.fillWidth: true }
                }

                // 可排序成分表头
                Row {
                    Layout.fillWidth: true
                    height: Math.round(26 * Theme.fontScale)
                    clip: true
                    readonly property int fixedW: Math.round(560 * Theme.fontScale)
                    readonly property int nameW: Math.max(110, width - fixedW)

                    Repeater {
                        model: [
                            { key: "name", label: qsTr("物品名称"), w: -1, align: Text.AlignLeft },
                            { key: "price", label: qsTr("现价"), w: Math.round(85 * Theme.fontScale), align: Text.AlignRight },
                            { key: "chg1d", label: qsTr("1日%"), w: Math.round(62 * Theme.fontScale), align: Text.AlignRight },
                            { key: "chg7d", label: qsTr("7日%"), w: Math.round(62 * Theme.fontScale), align: Text.AlignRight },
                            { key: "chg30d", label: qsTr("30日%"), w: Math.round(62 * Theme.fontScale), align: Text.AlignRight },
                            { key: "dailyIsk", label: qsTr("日均成交额"), w: Math.round(84 * Theme.fontScale), align: Text.AlignRight },
                            { key: "weightPct", label: qsTr("权重"), w: Math.round(55 * Theme.fontScale), align: Text.AlignRight }
                        ]
                        Item {
                            required property var modelData
                            width: modelData.w < 0 ? parent.nameW : modelData.w
                            height: parent.height
                            Text {
                                anchors.fill: parent
                                text: modelData.label + root.itemSortArrow(modelData.key)
                                color: root.itemSortKey === modelData.key ? Theme.primary : Theme.textSecondary
                                font.family: Theme.fontFamily
                                font.pixelSize: root.fntSmall
                                font.bold: root.itemSortKey === modelData.key
                                horizontalAlignment: modelData.align
                                verticalAlignment: Text.AlignVCenter
                            }
                            MouseArea {
                                anchors.fill: parent
                                cursorShape: Qt.PointingHandCursor
                                onClicked: root.toggleItemSort(modelData.key)
                            }
                        }
                    }
                    Text { width: Math.round(150 * Theme.fontScale); height: parent.height; text: qsTr("操作"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                }

                Item {
                    Layout.fillWidth: true
                    Layout.fillHeight: true

                    ListView {
                        id: benchmarkList
                        anchors.fill: parent
                        clip: true
                        boundsBehavior: Flickable.StopAtBounds
                        model: root._benchmarks

                        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                        delegate: Rectangle {
                            required property var modelData
                            required property int index
                            readonly property int itemTid: Number(modelData.typeId !== undefined ? modelData.typeId : (modelData.type_id || 0))
                            readonly property string itemName: String(modelData.name || itemTid)
                            readonly property bool isWatched: root._isWatched(itemTid)
                            width: benchmarkList.width
                            height: root.rowH
                            color: index % 2 === 1 ? Theme.bgDark : Theme.bgSurface

                            Row {
                                anchors.fill: parent
                                clip: true
                                readonly property int fixedW: Math.round(560 * Theme.fontScale)
                                readonly property int nameW: Math.max(110, width - fixedW)

                                Text { width: parent.nameW; height: parent.height; text: itemName; color: Theme.textPrimary; font.family: Theme.fontFamily; font.pixelSize: root.fntBase; verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight }
                                Text { width: Math.round(85 * Theme.fontScale); height: parent.height; text: modelData.priceText || "—"; color: Theme.textPrimary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                                Text { width: Math.round(62 * Theme.fontScale); height: parent.height; text: modelData.chg1dText || "—"; color: root._chgColor(modelData.chg1dText, modelData.chg1dToken); font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                                Text { width: Math.round(62 * Theme.fontScale); height: parent.height; text: modelData.chg7dText || "—"; color: root._chgColor(modelData.chg7dText, modelData.chg7dToken); font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: true; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                                Text { width: Math.round(62 * Theme.fontScale); height: parent.height; text: modelData.chg30dText || "—"; color: root._chgColor(modelData.chg30dText, modelData.chg30dToken); font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                                Text { width: Math.round(84 * Theme.fontScale); height: parent.height; text: modelData.turnoverText || "—"; color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                                Text { width: Math.round(55 * Theme.fontScale); height: parent.height; text: modelData.weightText || "—"; color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }

                                Row {
                                    width: Math.round(150 * Theme.fontScale)
                                    height: parent.height
                                    layoutDirection: Qt.RightToLeft
                                    spacing: 2

                                    FButton {
                                        anchors.verticalCenter: parent.verticalCenter
                                        compact: true
                                        text: qsTr("问AI")
                                        onClicked: if (root.pulse && itemTid > 0 && typeof root.pulse.askAiMover === "function")
                                            root.pulse.askAiMover(itemTid, itemName)
                                    }

                                    FButton {
                                        anchors.verticalCenter: parent.verticalCenter
                                        compact: true
                                        text: isWatched ? qsTr("✓") : qsTr("+关注")
                                        contentItem: Text {
                                            text: isWatched ? qsTr("✓") : qsTr("+关注")
                                            color: isWatched ? Theme.accentGreen : Theme.textPrimary
                                            font.family: Theme.fontFamily
                                            font.pixelSize: root.fntSmall
                                            font.bold: isWatched
                                            horizontalAlignment: Text.AlignHCenter
                                            verticalAlignment: Text.AlignVCenter
                                        }
                                        onClicked: {
                                            if (root.pulse && itemTid > 0) {
                                                if (typeof root.pulse.addToWatchlistById === "function")
                                                    root.pulse.addToWatchlistById(itemTid, itemName)
                                                else if (typeof root.pulse.addToWatchlist === "function")
                                                    root.pulse.addToWatchlist(itemTid)
                                            }
                                        }
                                    }

                                    FButton {
                                        anchors.verticalCenter: parent.verticalCenter
                                        compact: true
                                        text: qsTr("看K线")
                                        onClicked: {
                                            if (root.pulse && itemTid > 0) {
                                                if (typeof root.pulse.selectKlineItem === "function")
                                                    root.pulse.selectKlineItem(itemTid)
                                                root.openItemKline(itemTid, itemName)
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }

                    Text {
                        anchors.centerIn: parent
                        visible: benchmarkList.count === 0
                        text: qsTr("该板块暂无基准物品数据")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: root.fntSmall
                    }
                }
            }
        }
    }
}
