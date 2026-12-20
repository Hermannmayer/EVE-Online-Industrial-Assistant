import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../components"

/* 大盘页表格区（一律使用 FPanel + ListView + FTableClickArea，禁用 FSection 与 delegate 内 TapHandler）。
 * - mode === "chains": 两列布局
 *     左 = 高流动性异动榜（放量上涨 / 放量下跌 / 剪刀差扩张，≤20 行）
 *     右 = 「我的产线 / 机库受影响物料」预警
 * - mode === "mer": 保留原 3 张表（篮子成员 / 合格成分异动 / 全市场异动）
 */
ColumnLayout {
    id: root
    clip: true

    property string moverSortKey: ""
    property bool moverSortDesc: true

    function toggleMoverSort(key) {
        if (root.moverSortKey === key) root.moverSortDesc = !root.moverSortDesc
        else { root.moverSortKey = key; root.moverSortDesc = (key !== "name") }
    }
    function moverSortArrow(key) { return root.moverSortKey === key ? (root.moverSortDesc ? " ▼" : " ▲") : "" }

    property var pulse: null
    property var tokenColorFn: null
    property string mode: "mer"
    property int moverTab: 0   // 0=gainers, 1=losers, 2=spread_expanders
    property int pad: Theme.spacingSm
    property int fntBase: Math.round(12 * Theme.fontScale)
    property int fntSmall: Math.round(11 * Theme.fontScale)
    property int rowH: Math.max(24, Math.round(12 * Theme.fontScale) + 12)
    property int maxTableH: Math.round(360 * Theme.fontScale)

    signal rowMenuRequested(string section, int row, var source, real mouseX, real mouseY)

    spacing: root.pad

    function _color(token) {
        return root.tokenColorFn ? root.tokenColorFn(token) : Theme.textSecondary
    }

    function _nameW(total, fixed) {
        return Math.max(90, total - fixed)
    }

    readonly property var _filteredListRaw: {
        if (!root.pulse || !root.pulse.filteredMovers)
            return []
        const fm = root.pulse.filteredMovers
        if (root.moverTab === 0)
            return (fm.pullback_materials && fm.pullback_materials.length > 0)
                   ? fm.pullback_materials : (fm.losers || [])
        if (root.moverTab === 1)
            return (fm.volume_spikes && fm.volume_spikes.length > 0)
                   ? fm.volume_spikes : (fm.gainers || [])
        return (fm.net_spread_ops && fm.net_spread_ops.length > 0)
               ? fm.net_spread_ops : (fm.spread_expanders || [])
    }

    readonly property string _moverExplanation: {
        if (root.moverTab === 0)
            return qsTr("近 7 日明显回调且流动性充足的常用原料，适合分批挂买单抄底备料")
        if (root.moverTab === 1)
            return qsTr("近 3 日成交显著放量且价格异动的高流动商品，留意补货或出货窗口")
        return qsTr("当前买一卖一扣税后仍具可观净价差的活跃商品，适合挂单做市套利")
    }

    function _parseScaledNum(raw) {
        if (typeof raw === "number")
            return isNaN(raw) ? -1e18 : raw
        const s = String(raw || "").trim().replace(/,/g, "")
        if (!s || s === "—")
            return -1e18
        const m = s.match(/(-?\d+(?:\.\d+)?)\s*([kKmMbB])?/)
        if (!m)
            return -1e18
        let v = Number(m[1])
        if (isNaN(v))
            return -1e18
        const suf = (m[2] || "").toUpperCase()
        if (suf === "B") v *= 1e9
        else if (suf === "M") v *= 1e6
        else if (suf === "K") v *= 1e3
        return v
    }

    readonly property var _filteredList: {
        const raw = root._filteredListRaw || []
        const out = []
        for (let i = 0; i < raw.length; ++i) out.push(raw[i])
        const sk = root.moverSortKey
        if (!sk) return out
        const desc = root.moverSortDesc
        out.sort(function(a, b) {
            if (sk === "name") {
                const sa = String(a.name || "")
                const sb = String(b.name || "")
                return desc ? sb.localeCompare(sa) : sa.localeCompare(sb)
            }
            const getNum = function(row, k) {
                if (row[k] !== undefined && row[k] !== null && typeof row[k] === "number" && !isNaN(row[k]))
                    return row[k]
                if (k === "priceVal") return root._parseScaledNum(row.priceVal !== undefined ? row.priceVal : (row.price !== undefined ? row.price : row.priceText))
                if (k === "chgVal") return root._parseScaledNum(row.chgVal !== undefined ? row.chgVal : (row.chg !== undefined ? row.chg : row.chgText))
                if (k === "spreadVal") return root._parseScaledNum(row.spreadVal !== undefined ? row.spreadVal : (row.spread !== undefined ? row.spread : row.spreadText))
                if (k === "volRatio") return root._parseScaledNum(row.volRatio !== undefined ? row.volRatio : row.ratioText)
                if (k === "dailyIskVal") return root._parseScaledNum(row.dailyIskVal !== undefined ? row.dailyIskVal : (row.dailyIsk !== undefined ? row.dailyIsk : row.dailyIskText))
                return root._parseScaledNum(row[k] !== undefined ? row[k] : row[k + "Text"])
            }
            const va = getNum(a, sk)
            const vb = getNum(b, sk)
            return desc ? (vb - va) : (va - vb)
        })
        return out
    }
    readonly property var _planImpacts: (root.pulse && root.pulse.planCostImpacts) ? root.pulse.planCostImpacts : []
    readonly property bool _hasPlanImpacts: root._planImpacts.length > 0

    // ── 列宽常量 ──────────────────────────────────────────────
    readonly property int mW1: Math.round(80 * Theme.fontScale)
    readonly property int mW2: Math.round(100 * Theme.fontScale)
    readonly property int mW3: Math.round(78 * Theme.fontScale)
    readonly property int mW4: Math.round(74 * Theme.fontScale)
    readonly property int mW5: Math.round(54 * Theme.fontScale)
    readonly property int mFixed: mW1 + mW2 + mW3 + mW4 + mW5

    readonly property int vW1: Math.round(98 * Theme.fontScale)
    readonly property int vW2: Math.round(72 * Theme.fontScale)
    readonly property int vW3: Math.round(88 * Theme.fontScale)
    readonly property int vW4: Math.round(62 * Theme.fontScale)
    readonly property int vW5: Math.round(48 * Theme.fontScale)
    readonly property int vW6: Math.round(104 * Theme.fontScale)
    readonly property int vFixed: vW1 + vW2 + vW3 + vW4 + vW5 + vW6

    // ═══════════════════════════════════════════════════════════
    //  chains 模式：左（高流动性异动） + 右（受影响物料预警）
    // ═══════════════════════════════════════════════════════════
    RowLayout {
        visible: root.mode === "chains"
        Layout.fillWidth: true
        spacing: root.pad

        // 左表：高流动性异动榜（带 3 个 Tab）
        FPanel {
            objectName: "filteredMoversPanel"
            Layout.fillWidth: true
            Layout.preferredWidth: 3
            implicitHeight: Math.round(320 * Theme.fontScale)
            title: qsTr("商贸机会信号（日均额 ≥ 5 亿 ISK）")

            ColumnLayout {
                anchors.fill: parent
                spacing: Math.round(4 * Theme.fontScale)

                Text {
                    Layout.fillWidth: true
                    text: root._moverExplanation
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                    elide: Text.ElideRight
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Math.round(4 * Theme.fontScale)

                    Repeater {
                        model: [qsTr("进料回调口"), qsTr("放量异动"), qsTr("高价差挂单")]

                        FButton {
                            required property var modelData
                            required property int index
                            compact: true
                            primary: root.moverTab === index
                            text: modelData
                            onClicked: root.moverTab = index
                        }
                    }

                    Item { Layout.fillWidth: true }
                }

                Row {
                    Layout.fillWidth: true
                    height: root.rowH

                    Item {
                        width: root._nameW(parent.width, Math.round(400 * Theme.fontScale))
                        height: parent.height
                        Text { anchors.fill: parent; text: qsTr("物品 / 信号") + root.moverSortArrow("name"); color: root.moverSortKey === "name" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: root.moverSortKey === "name"; verticalAlignment: Text.AlignVCenter }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.toggleMoverSort("name") }
                    }
                    Item {
                        width: Math.round(80 * Theme.fontScale)
                        height: parent.height
                        Text { anchors.fill: parent; text: qsTr("现价") + root.moverSortArrow("priceVal"); color: root.moverSortKey === "priceVal" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: root.moverSortKey === "priceVal"; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.toggleMoverSort("priceVal") }
                    }
                    Item {
                        readonly property string _colKey: root.moverTab === 2 ? "spreadVal" : "chgVal"
                        width: Math.round(70 * Theme.fontScale)
                        height: parent.height
                        Text { anchors.fill: parent; text: (root.moverTab === 2 ? qsTr("价差") : qsTr("涨跌")) + root.moverSortArrow(parent._colKey); color: root.moverSortKey === parent._colKey ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: root.moverSortKey === parent._colKey; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.toggleMoverSort(parent._colKey) }
                    }
                    Item {
                        width: Math.round(62 * Theme.fontScale)
                        height: parent.height
                        Text { anchors.fill: parent; text: qsTr("量比") + root.moverSortArrow("volRatio"); color: root.moverSortKey === "volRatio" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: root.moverSortKey === "volRatio"; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.toggleMoverSort("volRatio") }
                    }
                    Text {
                        width: Math.max(204, Math.round(204 * Theme.fontScale))
                        height: parent.height
                        text: qsTr("操作")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: root.fntSmall
                        horizontalAlignment: Text.AlignRight
                        verticalAlignment: Text.AlignVCenter
                    }
                }

                Item {
                    Layout.fillWidth: true
                    Layout.fillHeight: true

                    ListView {
                        id: filteredList
                        anchors.fill: parent
                        clip: true
                        boundsBehavior: Flickable.StopAtBounds
                        model: root._filteredList

                        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                        delegate: Rectangle {
                            required property var modelData
                            required property int index
                            readonly property int itemTid: Number(modelData.typeId !== undefined ? modelData.typeId : (modelData.type_id || 0))
                            readonly property string itemName: String(modelData.name || itemTid)
                            readonly property string sigNote: String(modelData.signalNote || "")
                            width: filteredList.width
                            height: root.rowH
                            color: index % 2 === 1 ? Theme.bgDark : Theme.bgSurface

                            Row {
                                anchors.fill: parent

                                RowLayout {
                                    width: root._nameW(parent.width, Math.round(400 * Theme.fontScale))
                                    height: parent.height
                                    spacing: Math.round(4 * Theme.fontScale)

                                    Text {
                                        Layout.fillWidth: true
                                        Layout.fillHeight: true
                                        text: itemName
                                        color: Theme.textPrimary
                                        font.family: Theme.fontFamily
                                        font.pixelSize: root.fntBase
                                        verticalAlignment: Text.AlignVCenter
                                        elide: Text.ElideRight
                                    }

                                    Rectangle {
                                        visible: sigNote !== ""
                                        Layout.alignment: Qt.AlignVCenter
                                        Layout.maximumWidth: Math.round(108 * Theme.fontScale)
                                        implicitWidth: sigNoteTxt.implicitWidth + Math.round(8 * Theme.fontScale)
                                        implicitHeight: Math.round(17 * Theme.fontScale)
                                        radius: 3
                                        color: Theme.bgSurfaceLight
                                        border.width: 1
                                        border.color: Theme.border

                                        Text {
                                            id: sigNoteTxt
                                            anchors.centerIn: parent
                                            width: Math.min(implicitWidth, Math.round(100 * Theme.fontScale))
                                            text: sigNote
                                            color: Theme.accentCyan
                                            font.family: Theme.fontFamily
                                            font.pixelSize: Math.max(9, root.fntSmall - 1)
                                            elide: Text.ElideRight
                                        }
                                    }
                                }
                                Text {
                                    width: Math.round(80 * Theme.fontScale)
                                    height: parent.height
                                    text: modelData.priceText
                                    color: Theme.textPrimary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: root.fntBase
                                    horizontalAlignment: Text.AlignRight
                                    verticalAlignment: Text.AlignVCenter
                                }
                                Text {
                                    width: Math.round(70 * Theme.fontScale)
                                    height: parent.height
                                    text: root.moverTab === 2 ? modelData.spreadText : modelData.chgText
                                    color: root._color(modelData.chgToken)
                                    font.family: Theme.fontFamily
                                    font.pixelSize: root.fntBase
                                    font.bold: true
                                    horizontalAlignment: Text.AlignRight
                                    verticalAlignment: Text.AlignVCenter
                                }
                                Text {
                                    width: Math.round(62 * Theme.fontScale)
                                    height: parent.height
                                    text: modelData.ratioText
                                    color: Theme.textSecondary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: root.fntSmall
                                    horizontalAlignment: Text.AlignRight
                                    verticalAlignment: Text.AlignVCenter
                                }
                                Row {
                                    width: Math.max(204, Math.round(204 * Theme.fontScale))
                                    height: parent.height
                                    layoutDirection: Qt.RightToLeft
                                    spacing: 2

                                    FButton {
                                        anchors.verticalCenter: parent.verticalCenter
                                        compact: true
                                        text: qsTr("问AI")
                                        onClicked: if (root.pulse && itemTid > 0)
                                            root.pulse.askAiMover(itemTid, itemName)
                                    }
                                    FButton {
                                        anchors.verticalCenter: parent.verticalCenter
                                        compact: true
                                        text: qsTr("+计划")
                                        onClicked: {
                                            if (root.pulse && itemTid > 0 && typeof root.pulse.addToPlanById === "function")
                                                root.pulse.addToPlanById(itemTid, itemName)
                                        }
                                    }
                                    FButton {
                                        readonly property bool isWatched: !!(root.pulse && root.pulse.watchedIds && itemTid > 0 && root.pulse.watchedIds.indexOf(itemTid) >= 0)
                                        anchors.verticalCenter: parent.verticalCenter
                                        compact: true
                                        text: isWatched ? qsTr("✓") : qsTr("+关注")
                                        contentItem: Text {
                                            text: parent.isWatched ? qsTr("✓") : qsTr("+关注")
                                            color: parent.isWatched ? Theme.accentGreen : Theme.textPrimary
                                            font.family: Theme.fontFamily
                                            font.pixelSize: root.fntSmall
                                            font.bold: parent.isWatched
                                            horizontalAlignment: Text.AlignHCenter
                                            verticalAlignment: Text.AlignVCenter
                                        }
                                        onClicked: {
                                            if (root.pulse && itemTid > 0) {
                                                if (typeof root.pulse.toggleWatchlistById === "function")
                                                    root.pulse.toggleWatchlistById(itemTid, itemName)
                                                else if (typeof root.pulse.addToWatchlistById === "function")
                                                    root.pulse.addToWatchlistById(itemTid, itemName)
                                                else if (typeof root.pulse.addToWatchlist === "function")
                                                    root.pulse.addToWatchlist(itemTid)
                                                else
                                                    root.pulse.openItemById(itemTid, itemName)
                                            }
                                        }
                                    }
                                    FButton {
                                        anchors.verticalCenter: parent.verticalCenter
                                        compact: true
                                        text: qsTr("K线")
                                        onClicked: {
                                            if (root.pulse && itemTid > 0) {
                                                if (typeof root.pulse.selectKlineItem === "function")
                                                    root.pulse.selectKlineItem(itemTid)
                                                else
                                                    root.pulse.openItemById(itemTid, itemName)
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }

                    FTableClickArea {
                        id: filteredClickArea
                        anchors.left: parent.left
                        anchors.top: parent.top
                        anchors.bottom: parent.bottom
                        anchors.right: parent.right
                        anchors.rightMargin: Math.max(208, Math.round(208 * Theme.fontScale))
                        owner: filteredList
                        rowHeight: root.rowH
                        cursorShape: Qt.PointingHandCursor
                        onRowClicked: (row) => {
                            const arr = root._filteredList
                            if (row >= 0 && row < arr.length && root.pulse)
                                root.pulse.openItemById(arr[row].typeId, arr[row].name)
                        }
                        onRowRightClicked: (row, _col, x, y) => {
                            const arr = root._filteredList
                            if (row >= 0 && row < arr.length) {
                                const item = arr[row]
                                moverRowMenu.targetTid = Number(item.typeId !== undefined ? item.typeId : (item.type_id || 0))
                                moverRowMenu.targetName = String(item.name || moverRowMenu.targetTid)
                                const pt = filteredClickArea.mapToItem(root, x, y)
                                moverRowMenu.popup(pt.x, pt.y)
                            }
                        }
                    }

                    Menu {
                        id: moverRowMenu
                        parent: root
                        property int targetTid: 0
                        property string targetName: ""
                        readonly property bool targetWatched: !!(root.pulse && root.pulse.watchedIds && moverRowMenu.targetTid > 0 && root.pulse.watchedIds.indexOf(moverRowMenu.targetTid) >= 0)

                        MenuItem {
                            text: qsTr("看 K 线")
                            onTriggered: {
                                if (root.pulse && moverRowMenu.targetTid > 0) {
                                    if (typeof root.pulse.selectKlineItem === "function")
                                        root.pulse.selectKlineItem(moverRowMenu.targetTid)
                                    else
                                        root.pulse.openItemById(moverRowMenu.targetTid, moverRowMenu.targetName)
                                }
                            }
                        }
                        MenuItem {
                            text: moverRowMenu.targetWatched ? qsTr("取消关注") : qsTr("加入关注")
                            onTriggered: {
                                if (root.pulse && moverRowMenu.targetTid > 0) {
                                    if (typeof root.pulse.toggleWatchlistById === "function")
                                        root.pulse.toggleWatchlistById(moverRowMenu.targetTid, moverRowMenu.targetName)
                                    else if (typeof root.pulse.addToWatchlistById === "function")
                                        root.pulse.addToWatchlistById(moverRowMenu.targetTid, moverRowMenu.targetName)
                                }
                            }
                        }
                        MenuItem {
                            text: qsTr("+计划")
                            onTriggered: {
                                if (root.pulse && moverRowMenu.targetTid > 0 && typeof root.pulse.addToPlanById === "function")
                                    root.pulse.addToPlanById(moverRowMenu.targetTid, moverRowMenu.targetName)
                            }
                        }
                        MenuItem {
                            text: qsTr("复制 Multibuy")
                            onTriggered: {
                                if (root.pulse && moverRowMenu.targetTid > 0 && typeof root.pulse.copyMultibuyById === "function")
                                    root.pulse.copyMultibuyById(moverRowMenu.targetTid, 1)
                            }
                        }
                        MenuItem {
                            text: qsTr("问 AI")
                            onTriggered: {
                                if (root.pulse && moverRowMenu.targetTid > 0 && typeof root.pulse.askAiMover === "function")
                                    root.pulse.askAiMover(moverRowMenu.targetTid, moverRowMenu.targetName)
                            }
                        }
                    }

                    Text {
                        anchors.centerIn: parent
                        visible: filteredList.count === 0
                        text: qsTr("暂无高流动性异动数据")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: root.fntSmall
                    }
                }
            }
        }

        // 右表：我的产线 / 机库受影响物料预警
        FPanel {
            objectName: "affectedAlertsPanel"
            Layout.fillWidth: true
            Layout.preferredWidth: 2
            implicitHeight: Math.round(320 * Theme.fontScale)
            title: qsTr("我的产线成本变动（近 7 日）")

            ColumnLayout {
                anchors.fill: parent
                spacing: Math.round(4 * Theme.fontScale)

                Text {
                    Layout.fillWidth: true
                    text: root._hasPlanImpacts
                          ? qsTr("根据你在「制造」页的活跃排产计划，自动反推近 7 日原料成本与毛利变动；点击主因材料直达 K 线")
                          : qsTr("你当前机库库存与活跃制造计划中，近7日涨跌 ≥ 3% 的受影响物料（估算金额变化）")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                    elide: Text.ElideRight
                }

                // ── 表头：计划成本变动视图 ──────────────────────────────
                RowLayout {
                    visible: root._hasPlanImpacts
                    Layout.fillWidth: true
                    height: root.rowH
                    spacing: Math.round(6 * Theme.fontScale)

                    Text { Layout.fillWidth: true; Layout.fillHeight: true; text: qsTr("排产计划 / 流程"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; verticalAlignment: Text.AlignVCenter }
                    Text { Layout.preferredWidth: Math.round(86 * Theme.fontScale); Layout.fillHeight: true; text: qsTr("7日原料变动"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                    Text { Layout.preferredWidth: Math.round(86 * Theme.fontScale); Layout.fillHeight: true; text: qsTr("毛利影响"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                    Text { Layout.preferredWidth: Math.round(138 * Theme.fontScale); Layout.fillHeight: true; text: qsTr("主因材料（点击看K线）"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                }

                // ── 表头：回退视图（机库/计划受影响物料） ──────────────
                Row {
                    visible: !root._hasPlanImpacts
                    Layout.fillWidth: true
                    height: root.rowH

                    Text {
                        width: root._nameW(parent.width, Math.round(230 * Theme.fontScale))
                        height: parent.height
                        text: qsTr("物料")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: root.fntSmall
                        verticalAlignment: Text.AlignVCenter
                    }
                    Text {
                        width: Math.round(68 * Theme.fontScale)
                        height: parent.height
                        text: qsTr("来源")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: root.fntSmall
                        horizontalAlignment: Text.AlignRight
                        verticalAlignment: Text.AlignVCenter
                    }
                    Text {
                        width: Math.round(66 * Theme.fontScale)
                        height: parent.height
                        text: qsTr("7日涨跌")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: root.fntSmall
                        horizontalAlignment: Text.AlignRight
                        verticalAlignment: Text.AlignVCenter
                    }
                    Text {
                        width: Math.round(96 * Theme.fontScale)
                        height: parent.height
                        text: qsTr("估算影响")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: root.fntSmall
                        horizontalAlignment: Text.AlignRight
                        verticalAlignment: Text.AlignVCenter
                    }
                }

                Item {
                    Layout.fillWidth: true
                    Layout.fillHeight: true

                    // ── per-plan impact rows ──────────────────────────────
                    ListView {
                        id: planImpactList
                        anchors.fill: parent
                        visible: root._hasPlanImpacts
                        clip: true
                        boundsBehavior: Flickable.StopAtBounds
                        model: root._planImpacts

                        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                        delegate: Rectangle {
                            required property var modelData
                            required property int index
                            readonly property int driverTid: Number(modelData.topDriverTypeId || 0)
                            readonly property string driverName: String(modelData.topDriverName || "")
                            readonly property string driverChg: String(modelData.topDriverChgText || "")
                            width: planImpactList.width
                            height: Math.max(root.rowH + 6, Math.round(32 * Theme.fontScale))
                            color: index % 2 === 1 ? Theme.bgDark : Theme.bgSurface

                            RowLayout {
                                anchors.fill: parent
                                anchors.leftMargin: 2
                                anchors.rightMargin: 2
                                spacing: Math.round(6 * Theme.fontScale)

                                ColumnLayout {
                                    Layout.fillWidth: true
                                    Layout.fillHeight: true
                                    spacing: 1

                                    Text {
                                        Layout.fillWidth: true
                                        text: modelData.planName || "—"
                                        color: Theme.textPrimary
                                        font.family: Theme.fontFamily
                                        font.pixelSize: root.fntBase
                                        font.bold: true
                                        elide: Text.ElideRight
                                    }
                                    Text {
                                        Layout.fillWidth: true
                                        visible: (modelData.runsText || "") !== ""
                                        text: modelData.runsText || ""
                                        color: Theme.textSecondary
                                        font.family: Theme.fontFamily
                                        font.pixelSize: Math.max(9, root.fntSmall - 1)
                                        elide: Text.ElideRight
                                    }
                                }

                                Text {
                                    Layout.preferredWidth: Math.round(86 * Theme.fontScale)
                                    Layout.fillHeight: true
                                    text: modelData.bomDeltaText || "—"
                                    color: root._color(modelData.bomDeltaToken || modelData.netImpactToken || "")
                                    font.family: Theme.fontFamily
                                    font.pixelSize: root.fntSmall
                                    font.bold: true
                                    horizontalAlignment: Text.AlignRight
                                    verticalAlignment: Text.AlignVCenter
                                    elide: Text.ElideRight
                                }

                                Text {
                                    Layout.preferredWidth: Math.round(86 * Theme.fontScale)
                                    Layout.fillHeight: true
                                    text: modelData.netImpactText || "—"
                                    color: root._color(modelData.netImpactToken || modelData.bomDeltaToken || "")
                                    font.family: Theme.fontFamily
                                    font.pixelSize: root.fntSmall
                                    font.bold: true
                                    horizontalAlignment: Text.AlignRight
                                    verticalAlignment: Text.AlignVCenter
                                    elide: Text.ElideRight
                                }

                                FButton {
                                    visible: driverName !== ""
                                    Layout.preferredWidth: Math.round(138 * Theme.fontScale)
                                    Layout.alignment: Qt.AlignVCenter
                                    compact: true
                                    text: qsTr("主因：%1 %2").arg(driverName).arg(driverChg)
                                    onClicked: {
                                        if (root.pulse && driverTid > 0 && typeof root.pulse.selectKlineItem === "function")
                                            root.pulse.selectKlineItem(driverTid)
                                        else if (root.pulse && driverTid > 0)
                                            root.pulse.openItemById(driverTid, driverName)
                                    }
                                }

                                Text {
                                    visible: driverName === ""
                                    Layout.preferredWidth: Math.round(138 * Theme.fontScale)
                                    Layout.fillHeight: true
                                    text: "—"
                                    color: Theme.textSecondary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: root.fntSmall
                                    horizontalAlignment: Text.AlignRight
                                    verticalAlignment: Text.AlignVCenter
                                }
                            }
                        }
                    }

                    // ── 回退列表：affectedAlerts ───────────────────────────
                    ListView {
                        id: alertList
                        anchors.fill: parent
                        visible: !root._hasPlanImpacts
                        clip: true
                        boundsBehavior: Flickable.StopAtBounds
                        model: root.pulse ? root.pulse.affectedAlerts : []

                        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                        delegate: Rectangle {
                            required property var modelData
                            required property int index
                            width: alertList.width
                            height: root.rowH
                            color: index % 2 === 1 ? Theme.bgDark : Theme.bgSurface

                            Row {
                                anchors.fill: parent

                                Text {
                                    width: root._nameW(parent.width, Math.round(230 * Theme.fontScale))
                                    height: parent.height
                                    text: modelData.name
                                    color: Theme.textPrimary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: root.fntBase
                                    verticalAlignment: Text.AlignVCenter
                                    elide: Text.ElideRight
                                }
                                Text {
                                    width: Math.round(68 * Theme.fontScale)
                                    height: parent.height
                                    text: modelData.sourceLabel || modelData.sourceText || qsTr("产线/机库")
                                    color: Theme.textSecondary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: root.fntSmall
                                    horizontalAlignment: Text.AlignRight
                                    verticalAlignment: Text.AlignVCenter
                                    elide: Text.ElideRight
                                }
                                Text {
                                    width: Math.round(66 * Theme.fontScale)
                                    height: parent.height
                                    text: modelData.chgText
                                    color: root._color(modelData.chgToken)
                                    font.family: Theme.fontFamily
                                    font.pixelSize: root.fntBase
                                    font.bold: true
                                    horizontalAlignment: Text.AlignRight
                                    verticalAlignment: Text.AlignVCenter
                                }
                                Text {
                                    width: Math.round(96 * Theme.fontScale)
                                    height: parent.height
                                    text: modelData.impactText || "—"
                                    color: root._color(modelData.impactToken || modelData.chgToken)
                                    font.family: Theme.fontFamily
                                    font.pixelSize: root.fntSmall
                                    horizontalAlignment: Text.AlignRight
                                    verticalAlignment: Text.AlignVCenter
                                    elide: Text.ElideRight
                                }
                            }
                        }
                    }

                    FTableClickArea {
                        anchors.fill: parent
                        visible: !root._hasPlanImpacts
                        owner: alertList
                        rowHeight: root.rowH
                        cursorShape: Qt.PointingHandCursor
                        onRowClicked: (row) => {
                            const arr = root.pulse ? root.pulse.affectedAlerts : []
                            if (row >= 0 && row < arr.length && root.pulse)
                                root.pulse.openItemById(arr[row].typeId, arr[row].name)
                        }
                    }

                    Text {
                        anchors.centerIn: parent
                        width: parent.width - 2 * root.pad
                        horizontalAlignment: Text.AlignHCenter
                        wrapMode: Text.WordWrap
                        visible: !root._hasPlanImpacts && alertList.count === 0
                        text: qsTr("在「制造」页添加排产计划后，此处将自动反推每张制造单的 7 日原料成本与毛利变动")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: root.fntSmall
                    }
                }
            }
        }
    }

    // ═══════════════════════════════════════════════════════════
    //  mer 模式：保留原三张表（FPanel + FTableClickArea）
    // ═══════════════════════════════════════════════════════════

    FPanel {
        objectName: "memberSection"
        visible: root.mode === "mer"
        Layout.fillWidth: true
        implicitHeight: memberCol.implicitHeight + Math.round(38 * Theme.fontScale)
        title: qsTr("篮子成员 · ") + (root.pulse ? root.pulse.membersNote : "")

        Column {
            id: memberCol
            readonly property int nameW: root._nameW(width, root.mFixed)
            anchors.fill: parent
            spacing: 0

            Row {
                width: memberCol.width
                height: root.rowH
                Text { width: memberCol.nameW; height: parent.height; text: qsTr("成分"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; verticalAlignment: Text.AlignVCenter }
                Text { width: root.mW1; height: parent.height; text: qsTr("权重"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                Text { width: root.mW2; height: parent.height; text: qsTr("现价"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                Text { width: root.mW3; height: parent.height; text: qsTr("30 日涨跌"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                Text { width: root.mW4; height: parent.height; text: qsTr("贡献"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                Text { width: root.mW5; height: parent.height; text: qsTr("触顶"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
            }

            Item {
                width: memberCol.width
                height: Math.min(root.maxTableH, Math.max(root.rowH, memberList.count * root.rowH))

                ListView {
                    id: memberList
                    anchors.fill: parent
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    interactive: contentHeight > height
                    model: root.pulse ? root.pulse.members : []
                    ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                    delegate: Rectangle {
                        required property var modelData
                        required property int index
                        width: memberList.width
                        height: root.rowH
                        color: index % 2 === 1 ? Theme.bgDark : Theme.bgSurface

                        Row {
                            anchors.fill: parent
                            Text { width: memberCol.nameW; height: parent.height; text: modelData.name; color: Theme.textPrimary; font.family: Theme.fontFamily; font.pixelSize: root.fntBase; verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight }
                            Text { width: root.mW1; height: parent.height; text: modelData.weightText; color: Theme.textPrimary; font.family: Theme.fontFamily; font.pixelSize: root.fntBase; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                            Text { width: root.mW2; height: parent.height; text: modelData.priceText; color: Theme.textPrimary; font.family: Theme.fontFamily; font.pixelSize: root.fntBase; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                            Text { width: root.mW3; height: parent.height; text: modelData.chg30Text; color: root._color(modelData.chg30Token); font.family: Theme.fontFamily; font.pixelSize: root.fntBase; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                            Text { width: root.mW4; height: parent.height; text: modelData.contribText; color: root._color(modelData.contribToken); font.family: Theme.fontFamily; font.pixelSize: root.fntBase; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                            Text { width: root.mW5; height: parent.height; text: modelData.capped ? qsTr("已触顶") : ""; color: Theme.accentYellow; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                        }
                    }
                }

                FTableClickArea {
                    id: memberClickArea
                    objectName: "memberRowClick"
                    anchors.fill: parent
                    owner: memberList
                    rowHeight: root.rowH
                    cursorShape: Qt.PointingHandCursor
                    onRowClicked: (row) => { if (root.pulse) root.pulse.openMember(row) }
                    onRowRightClicked: (row, _col, x, y) => root.rowMenuRequested("member", row, memberClickArea, x, y)
                }

                Text {
                    objectName: "membersEmpty"
                    anchors.verticalCenter: parent.verticalCenter
                    visible: memberList.count === 0
                    text: qsTr("（没有成分行）")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                }
            }
        }
    }

    FPanel {
        objectName: "qualifiedSection"
        visible: root.mode === "mer"
        Layout.fillWidth: true
        implicitHeight: qualifiedCol.implicitHeight + Math.round(38 * Theme.fontScale)
        title: qsTr("异动榜 ① 合格成分（过准入 + 流动性门槛，可信） · ") + (root.pulse ? root.pulse.moversNote : "")

        Column {
            id: qualifiedCol
            readonly property int nameW: root._nameW(width, root.vFixed)
            anchors.fill: parent
            spacing: 0

            Row {
                width: qualifiedCol.width
                height: root.rowH
                Text { width: qualifiedCol.nameW; height: parent.height; text: qsTr("物品"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; verticalAlignment: Text.AlignVCenter }
                Text { width: root.vW1; height: parent.height; text: qsTr("现价"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                Text { width: root.vW2; height: parent.height; text: qsTr("涨跌"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                Text { width: root.vW3; height: parent.height; text: qsTr("日成交量"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                Text { width: root.vW4; height: parent.height; text: qsTr("量比"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                Text { width: root.vW5; height: parent.height; text: qsTr("流动性"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                Text { width: root.vW6; height: parent.height; text: qsTr("命中指数"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
            }

            Item {
                width: qualifiedCol.width
                height: Math.min(root.maxTableH, Math.max(root.rowH, qualifiedList.count * root.rowH))

                ListView {
                    id: qualifiedList
                    anchors.fill: parent
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    interactive: contentHeight > height
                    model: root.pulse ? root.pulse.qualifiedMovers : []
                    ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                    delegate: Rectangle {
                        required property var modelData
                        required property int index
                        width: qualifiedList.width
                        height: root.rowH
                        color: index % 2 === 1 ? Theme.bgDark : Theme.bgSurface

                        Row {
                            anchors.fill: parent
                            Text { width: qualifiedCol.nameW; height: parent.height; text: modelData.name; color: Theme.textPrimary; font.family: Theme.fontFamily; font.pixelSize: root.fntBase; verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight }
                            Text { width: root.vW1; height: parent.height; text: modelData.priceText; color: Theme.textPrimary; font.family: Theme.fontFamily; font.pixelSize: root.fntBase; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                            Text { width: root.vW2; height: parent.height; text: modelData.chgText; color: root._color(modelData.chgToken); font.family: Theme.fontFamily; font.pixelSize: root.fntBase; font.bold: true; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                            Text { width: root.vW3; height: parent.height; text: modelData.volumeText; color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                            Text { width: root.vW4; height: parent.height; text: modelData.ratioText; color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                            Text { width: root.vW5; height: parent.height; text: modelData.thin ? qsTr("薄") : (modelData.extreme ? qsTr("极端") : ""); color: modelData.thin ? Theme.accentYellow : Theme.accentOrange; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                            Text { width: root.vW6; height: parent.height; text: modelData.indexText; color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight }
                        }
                    }
                }

                FTableClickArea {
                    id: qualifiedClickArea
                    objectName: "qualifiedRowClick"
                    anchors.fill: parent
                    owner: qualifiedList
                    rowHeight: root.rowH
                    cursorShape: Qt.PointingHandCursor
                    onRowClicked: (row) => { if (root.pulse) root.pulse.openMover("qualified", row) }
                    onRowRightClicked: (row, _col, x, y) => root.rowMenuRequested("qualified", row, qualifiedClickArea, x, y)
                }

                Text {
                    objectName: "qualifiedEmpty"
                    anchors.verticalCenter: parent.verticalCenter
                    visible: qualifiedList.count === 0
                    text: qsTr("（没有合格成分异动 —— 样本不足或都在阈值内）")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                }
            }
        }
    }

    FPanel {
        objectName: "marketSection"
        visible: root.mode === "mer"
        Layout.fillWidth: true
        implicitHeight: marketCol.implicitHeight + Math.round(38 * Theme.fontScale)
        title: qsTr("异动榜 ② 全市场（未过指数准入的也列出来，只作线索；标「极端」的是 ≥200% 的大幅波动）")

        Column {
            id: marketCol
            readonly property int nameW: root._nameW(width, root.vFixed)
            anchors.fill: parent
            spacing: 0

            Row {
                width: marketCol.width
                height: root.rowH
                Text { width: marketCol.nameW; height: parent.height; text: qsTr("物品"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; verticalAlignment: Text.AlignVCenter }
                Text { width: root.vW1; height: parent.height; text: qsTr("现价"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                Text { width: root.vW2; height: parent.height; text: qsTr("涨跌"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                Text { width: root.vW3; height: parent.height; text: qsTr("日成交量"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                Text { width: root.vW4; height: parent.height; text: qsTr("量比"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                Text { width: root.vW5; height: parent.height; text: qsTr("流动性"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                Text { width: root.vW6; height: parent.height; text: qsTr("命中指数"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
            }

            Item {
                width: marketCol.width
                height: Math.min(root.maxTableH, Math.max(root.rowH, marketList.count * root.rowH))

                ListView {
                    id: marketList
                    anchors.fill: parent
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    interactive: contentHeight > height
                    model: root.pulse ? root.pulse.marketMovers : []
                    ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                    delegate: Rectangle {
                        required property var modelData
                        required property int index
                        width: marketList.width
                        height: root.rowH
                        color: index % 2 === 1 ? Theme.bgDark : Theme.bgSurface

                        Row {
                            anchors.fill: parent
                            Text { width: marketCol.nameW; height: parent.height; text: modelData.name; color: Theme.textPrimary; font.family: Theme.fontFamily; font.pixelSize: root.fntBase; verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight }
                            Text { width: root.vW1; height: parent.height; text: modelData.priceText; color: Theme.textPrimary; font.family: Theme.fontFamily; font.pixelSize: root.fntBase; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                            Text { width: root.vW2; height: parent.height; text: modelData.chgText; color: root._color(modelData.chgToken); font.family: Theme.fontFamily; font.pixelSize: root.fntBase; font.bold: true; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                            Text { width: root.vW3; height: parent.height; text: modelData.volumeText; color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                            Text { width: root.vW4; height: parent.height; text: modelData.ratioText; color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                            Text { width: root.vW5; height: parent.height; text: modelData.thin ? qsTr("薄") : (modelData.extreme ? qsTr("极端") : ""); color: modelData.thin ? Theme.accentYellow : Theme.accentOrange; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                            Text { width: root.vW6; height: parent.height; text: modelData.indexText; color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight }
                        }
                    }
                }

                FTableClickArea {
                    id: marketClickArea
                    objectName: "marketRowClick"
                    anchors.fill: parent
                    owner: marketList
                    rowHeight: root.rowH
                    cursorShape: Qt.PointingHandCursor
                    onRowClicked: (row) => { if (root.pulse) root.pulse.openMover("market", row) }
                    onRowRightClicked: (row, _col, x, y) => root.rowMenuRequested("market", row, marketClickArea, x, y)
                }

                Text {
                    objectName: "marketEmpty"
                    anchors.verticalCenter: parent.verticalCenter
                    visible: marketList.count === 0
                    text: qsTr("（全市场区没有异动数据）")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                }
            }
        }
    }
}
