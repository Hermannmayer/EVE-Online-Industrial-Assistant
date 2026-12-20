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

    property string moverSortKey: "chg"
    property bool moverSortDesc: true
    property string planImpactSortKey: ""
    property bool planImpactSortDesc: true
    property string alertSortKey: ""
    property bool alertSortDesc: true
    property string memberSortKey: ""
    property bool memberSortDesc: true
    property string qualifiedSortKey: ""
    property bool qualifiedSortDesc: true
    property string marketSortKey: ""
    property bool marketSortDesc: true

    function toggleMoverSort(key) {
        if (root.moverSortKey === key) root.moverSortDesc = !root.moverSortDesc
        else { root.moverSortKey = key; root.moverSortDesc = (key !== "name") }
    }
    function moverSortArrow(key) { return root.moverSortKey === key ? (root.moverSortDesc ? " ▼" : " ▲") : "" }

    function togglePlanImpactSort(key) {
        if (root.planImpactSortKey === key) root.planImpactSortDesc = !root.planImpactSortDesc
        else { root.planImpactSortKey = key; root.planImpactSortDesc = (key !== "planName" && key !== "topDriverName") }
    }
    function planImpactSortArrow(key) { return root.planImpactSortKey === key ? (root.planImpactSortDesc ? " ▼" : " ▲") : "" }

    function toggleAlertSort(key) {
        if (root.alertSortKey === key) root.alertSortDesc = !root.alertSortDesc
        else { root.alertSortKey = key; root.alertSortDesc = (key !== "name" && key !== "source") }
    }
    function alertSortArrow(key) { return root.alertSortKey === key ? (root.alertSortDesc ? " ▼" : " ▲") : "" }

    function toggleMemberSort(key) {
        if (root.memberSortKey === key) root.memberSortDesc = !root.memberSortDesc
        else { root.memberSortKey = key; root.memberSortDesc = (key !== "name") }
    }
    function memberSortArrow(key) { return root.memberSortKey === key ? (root.memberSortDesc ? " ▼" : " ▲") : "" }

    function toggleQualifiedSort(key) {
        if (root.qualifiedSortKey === key) root.qualifiedSortDesc = !root.qualifiedSortDesc
        else { root.qualifiedSortKey = key; root.qualifiedSortDesc = (key !== "name" && key !== "index") }
    }
    function qualifiedSortArrow(key) { return root.qualifiedSortKey === key ? (root.qualifiedSortDesc ? " ▼" : " ▲") : "" }

    function toggleMarketSort(key) {
        if (root.marketSortKey === key) root.marketSortDesc = !root.marketSortDesc
        else { root.marketSortKey = key; root.marketSortDesc = (key !== "name" && key !== "index") }
    }
    function marketSortArrow(key) { return root.marketSortKey === key ? (root.marketSortDesc ? " ▼" : " ▲") : "" }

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

    function _openRowMenuForItem(item, sourceArea, x, y) {
        if (!item) return
        const tid = Number(item.typeId !== undefined ? item.typeId : (item.type_id || 0))
        if (tid <= 0) return
        moverRowMenu.targetTid = tid
        moverRowMenu.targetName = String(item.name || tid)
        const pt = sourceArea.mapToItem(root, x, y)
        moverRowMenu.x = pt.x
        moverRowMenu.y = pt.y
        moverRowMenu.popupSoon()
    }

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
        if (raw === null || raw === undefined)
            return NaN
        if (typeof raw === "number")
            return isNaN(raw) ? NaN : raw
        const s = String(raw || "").trim().replace(/,/g, "")
        if (!s || s === "—")
            return NaN
        const m = s.match(/(-?\d+(?:\.\d+)?)\s*([kKmMbBtT])?/)
        if (!m)
            return NaN
        let v = Number(m[1])
        if (isNaN(v))
            return NaN
        const suf = (m[2] || "").toUpperCase()
        if (suf === "T") v *= 1e12
        else if (suf === "B") v *= 1e9
        else if (suf === "M") v *= 1e6
        else if (suf === "K") v *= 1e3
        return v
    }

    function _sortWithNanBottom(raw, sk, desc, isTextKey, getText, getNum) {
        const out = []
        for (let i = 0; raw && i < raw.length; ++i) out.push(raw[i])
        if (!sk || out.length <= 1) return out
        out.sort(function(a, b) {
            if (isTextKey(sk)) {
                const sa = String(getText(a, sk) || "")
                const sb = String(getText(b, sk) || "")
                return desc ? sb.localeCompare(sa) : sa.localeCompare(sb)
            }
            const va = getNum(a, sk)
            const vb = getNum(b, sk)
            const aBad = (va === null || va === undefined || isNaN(va))
            const bBad = (vb === null || vb === undefined || isNaN(vb))
            if (aBad && bBad) return 0
            if (aBad) return 1
            if (bBad) return -1
            return desc ? (vb - va) : (va - vb)
        })
        return out
    }

    readonly property var _filteredList: root._sortWithNanBottom(
        root._filteredListRaw,
        root.moverSortKey,
        root.moverSortDesc,
        function(k) { return k === "name" },
        function(row, k) { return row[k] || "" },
        function(row, k) {
            if (k === "chg")
                k = root.moverTab === 2 ? "spreadVal" : "chgVal"
            if (row[k] !== undefined && row[k] !== null && typeof row[k] === "number" && !isNaN(row[k]))
                return row[k]
            if (k === "priceVal") return root._parseScaledNum(row.priceVal !== undefined && row.priceVal !== null ? row.priceVal : (row.price !== undefined ? row.price : row.priceText))
            if (k === "chgVal") return root._parseScaledNum(row.chgVal !== undefined && row.chgVal !== null ? row.chgVal : (row.chg !== undefined ? row.chg : row.chgText))
            if (k === "spreadVal") return root._parseScaledNum(row.spreadVal !== undefined && row.spreadVal !== null ? row.spreadVal : (row.spread !== undefined ? row.spread : row.spreadText))
            if (k === "volRatio") return root._parseScaledNum(row.volRatio !== undefined && row.volRatio !== null ? row.volRatio : row.ratioText)
            if (k === "dailyIskVal") return root._parseScaledNum(row.dailyIskVal !== undefined && row.dailyIskVal !== null ? row.dailyIskVal : (row.dailyIsk !== undefined ? row.dailyIsk : row.dailyIskText))
            return root._parseScaledNum(row[k] !== undefined ? row[k] : row[k + "Text"])
        }
    )

    readonly property var _planImpacts: (root.pulse && root.pulse.planCostImpacts) ? root.pulse.planCostImpacts : []
    readonly property bool _hasPlanImpacts: root._planImpacts.length > 0

    readonly property var _sortedPlanImpacts: root._sortWithNanBottom(
        root._planImpacts,
        root.planImpactSortKey,
        root.planImpactSortDesc,
        function(k) { return k === "planName" || k === "topDriverName" },
        function(row, k) { return row[k] || "" },
        function(row, k) {
            if (k === "bomDelta") return root._parseScaledNum(row.bomDeltaVal !== undefined ? row.bomDeltaVal : (row.bomDelta !== undefined ? row.bomDelta : row.bomDeltaText))
            if (k === "netImpact") return root._parseScaledNum(row.netImpactVal !== undefined ? row.netImpactVal : (row.netImpact !== undefined ? row.netImpact : row.netImpactText))
            return root._parseScaledNum(row[k] !== undefined ? row[k] : row[k + "Text"])
        }
    )

    readonly property var _sortedAlerts: root._sortWithNanBottom(
        root.pulse ? root.pulse.affectedAlerts : [],
        root.alertSortKey,
        root.alertSortDesc,
        function(k) { return k === "name" || k === "source" },
        function(row, k) { return k === "source" ? (row.sourceLabel || row.sourceText || "") : (row[k] || "") },
        function(row, k) {
            if (k === "chg") return root._parseScaledNum(row.chgVal !== undefined ? row.chgVal : (row.chg !== undefined ? row.chg : row.chgText))
            if (k === "impact") return root._parseScaledNum(row.impactVal !== undefined ? row.impactVal : (row.impact !== undefined ? row.impact : row.impactText))
            return root._parseScaledNum(row[k] !== undefined ? row[k] : row[k + "Text"])
        }
    )

    readonly property var _sortedMembers: root._sortWithNanBottom(
        root.pulse ? root.pulse.members : [],
        root.memberSortKey,
        root.memberSortDesc,
        function(k) { return k === "name" },
        function(row, k) { return row[k] || "" },
        function(row, k) {
            if (k === "weight") return root._parseScaledNum(row.weightVal !== undefined ? row.weightVal : (row.weight !== undefined ? row.weight : row.weightText))
            if (k === "price") return root._parseScaledNum(row.priceVal !== undefined ? row.priceVal : (row.price !== undefined ? row.price : row.priceText))
            if (k === "chg30") return root._parseScaledNum(row.chg30Val !== undefined ? row.chg30Val : (row.chg30 !== undefined ? row.chg30 : row.chg30Text))
            if (k === "contrib") return root._parseScaledNum(row.contribVal !== undefined ? row.contribVal : (row.contrib !== undefined ? row.contrib : row.contribText))
            if (k === "capped") return row.capped ? 1 : 0
            return root._parseScaledNum(row[k] !== undefined ? row[k] : row[k + "Text"])
        }
    )

    readonly property var _sortedQualifiedMovers: root._sortWithNanBottom(
        root.pulse ? root.pulse.qualifiedMovers : [],
        root.qualifiedSortKey,
        root.qualifiedSortDesc,
        function(k) { return k === "name" || k === "index" },
        function(row, k) { return k === "index" ? (row.indexText || "") : (row[k] || "") },
        function(row, k) {
            if (k === "price") return root._parseScaledNum(row.priceVal !== undefined ? row.priceVal : (row.price !== undefined ? row.price : row.priceText))
            if (k === "chg") return root._parseScaledNum(row.chgVal !== undefined ? row.chgVal : (row.chg !== undefined ? row.chg : row.chgText))
            if (k === "volume") return root._parseScaledNum(row.volumeVal !== undefined ? row.volumeVal : (row.volume !== undefined ? row.volume : row.volumeText))
            if (k === "ratio") return root._parseScaledNum(row.ratioVal !== undefined ? row.ratioVal : (row.ratio !== undefined ? row.ratio : row.ratioText))
            if (k === "thin") return row.thin ? 1 : (row.extreme ? 2 : 0)
            return root._parseScaledNum(row[k] !== undefined ? row[k] : row[k + "Text"])
        }
    )

    readonly property var _sortedMarketMovers: root._sortWithNanBottom(
        root.pulse ? root.pulse.marketMovers : [],
        root.marketSortKey,
        root.marketSortDesc,
        function(k) { return k === "name" || k === "index" },
        function(row, k) { return k === "index" ? (row.indexText || "") : (row[k] || "") },
        function(row, k) {
            if (k === "price") return root._parseScaledNum(row.priceVal !== undefined ? row.priceVal : (row.price !== undefined ? row.price : row.priceText))
            if (k === "chg") return root._parseScaledNum(row.chgVal !== undefined ? row.chgVal : (row.chg !== undefined ? row.chg : row.chgText))
            if (k === "volume") return root._parseScaledNum(row.volumeVal !== undefined ? row.volumeVal : (row.volume !== undefined ? row.volume : row.volumeText))
            if (k === "ratio") return root._parseScaledNum(row.ratioVal !== undefined ? row.ratioVal : (row.ratio !== undefined ? row.ratio : row.ratioText))
            if (k === "thin") return row.thin ? 1 : (row.extreme ? 2 : 0)
            return root._parseScaledNum(row[k] !== undefined ? row[k] : row[k + "Text"])
        }
    )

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
                        width: root._nameW(parent.width, Math.round(80 * Theme.fontScale) + Math.round(70 * Theme.fontScale) + Math.round(62 * Theme.fontScale) + Math.max(204, Math.round(204 * Theme.fontScale)))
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
                        width: Math.round(70 * Theme.fontScale)
                        height: parent.height
                        Text { anchors.fill: parent; text: (root.moverTab === 2 ? qsTr("价差") : qsTr("涨跌")) + root.moverSortArrow("chg"); color: root.moverSortKey === "chg" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: root.moverSortKey === "chg"; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.toggleMoverSort("chg") }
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
                                    width: root._nameW(parent.width, Math.round(80 * Theme.fontScale) + Math.round(70 * Theme.fontScale) + Math.round(62 * Theme.fontScale) + Math.max(204, Math.round(204 * Theme.fontScale)))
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
                            if (row >= 0 && row < arr.length)
                                root._openRowMenuForItem(arr[row], filteredClickArea, x, y)
                        }
                    }

                    FMenu {
                        id: moverRowMenu
                        parent: root
                        property int targetTid: 0
                        property string targetName: ""
                        readonly property bool targetWatched: !!(root.pulse && root.pulse.watchedIds && moverRowMenu.targetTid > 0 && root.pulse.watchedIds.indexOf(moverRowMenu.targetTid) >= 0)

                        FMenuItem {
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
                        FMenuItem {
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
                        FMenuItem {
                            text: qsTr("+计划")
                            onTriggered: {
                                if (root.pulse && moverRowMenu.targetTid > 0 && typeof root.pulse.addToPlanById === "function")
                                    root.pulse.addToPlanById(moverRowMenu.targetTid, moverRowMenu.targetName)
                            }
                        }
                        FMenuItem {
                            text: qsTr("复制 Multibuy")
                            onTriggered: {
                                if (root.pulse && moverRowMenu.targetTid > 0 && typeof root.pulse.copyMultibuyById === "function")
                                    root.pulse.copyMultibuyById(moverRowMenu.targetTid, 1)
                            }
                        }
                        FMenuSeparator {}
                        FMenuItem {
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
                          ? qsTr("活跃排产计划近 7 日原料成本与毛利变动；点击主因材料查看 K 线。")
                          : qsTr("机库与活跃排产中近 7 日涨跌 ≥ 3% 的物料。")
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

                    Item {
                        Layout.fillWidth: true; Layout.fillHeight: true
                        Text { anchors.fill: parent; text: qsTr("排产计划 / 流程") + root.planImpactSortArrow("planName"); color: root.planImpactSortKey === "planName" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: root.planImpactSortKey === "planName"; verticalAlignment: Text.AlignVCenter }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.togglePlanImpactSort("planName") }
                    }
                    Item {
                        Layout.preferredWidth: Math.round(86 * Theme.fontScale); Layout.fillHeight: true
                        Text { anchors.fill: parent; text: qsTr("7日原料变动") + root.planImpactSortArrow("bomDelta"); color: root.planImpactSortKey === "bomDelta" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: root.planImpactSortKey === "bomDelta"; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.togglePlanImpactSort("bomDelta") }
                    }
                    Item {
                        Layout.preferredWidth: Math.round(86 * Theme.fontScale); Layout.fillHeight: true
                        Text { anchors.fill: parent; text: qsTr("毛利影响") + root.planImpactSortArrow("netImpact"); color: root.planImpactSortKey === "netImpact" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: root.planImpactSortKey === "netImpact"; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.togglePlanImpactSort("netImpact") }
                    }
                    Item {
                        Layout.preferredWidth: Math.round(138 * Theme.fontScale); Layout.fillHeight: true
                        Text { anchors.fill: parent; text: qsTr("主因材料（点击看K线）") + root.planImpactSortArrow("topDriverName"); color: root.planImpactSortKey === "topDriverName" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: root.planImpactSortKey === "topDriverName"; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.togglePlanImpactSort("topDriverName") }
                    }
                }

                // ── 表头：回退视图（机库/计划受影响物料） ──────────────
                Row {
                    visible: !root._hasPlanImpacts
                    Layout.fillWidth: true
                    height: root.rowH

                    Item {
                        width: root._nameW(parent.width, Math.round(230 * Theme.fontScale))
                        height: parent.height
                        Text { anchors.fill: parent; text: qsTr("物料") + root.alertSortArrow("name"); color: root.alertSortKey === "name" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: root.alertSortKey === "name"; verticalAlignment: Text.AlignVCenter }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.toggleAlertSort("name") }
                    }
                    Item {
                        width: Math.round(68 * Theme.fontScale)
                        height: parent.height
                        Text { anchors.fill: parent; text: qsTr("来源") + root.alertSortArrow("source"); color: root.alertSortKey === "source" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: root.alertSortKey === "source"; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.toggleAlertSort("source") }
                    }
                    Item {
                        width: Math.round(66 * Theme.fontScale)
                        height: parent.height
                        Text { anchors.fill: parent; text: qsTr("7日涨跌") + root.alertSortArrow("chg"); color: root.alertSortKey === "chg" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: root.alertSortKey === "chg"; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.toggleAlertSort("chg") }
                    }
                    Item {
                        width: Math.round(96 * Theme.fontScale)
                        height: parent.height
                        Text { anchors.fill: parent; text: qsTr("估算影响") + root.alertSortArrow("impact"); color: root.alertSortKey === "impact" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: root.alertSortKey === "impact"; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.toggleAlertSort("impact") }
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
                        model: root._sortedPlanImpacts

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
                        model: root._sortedAlerts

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
                            const arr = root._sortedAlerts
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
                        text: qsTr("在「制造」页添加排产计划后自动计算原料成本与毛利变动。")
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
                Item {
                    width: memberCol.nameW; height: parent.height
                    Text { anchors.fill: parent; text: qsTr("成分") + root.memberSortArrow("name"); color: root.memberSortKey === "name" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: root.memberSortKey === "name"; verticalAlignment: Text.AlignVCenter }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.toggleMemberSort("name") }
                }
                Item {
                    width: root.mW1; height: parent.height
                    Text { anchors.fill: parent; text: qsTr("权重") + root.memberSortArrow("weight"); color: root.memberSortKey === "weight" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: root.memberSortKey === "weight"; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.toggleMemberSort("weight") }
                }
                Item {
                    width: root.mW2; height: parent.height
                    Text { anchors.fill: parent; text: qsTr("现价") + root.memberSortArrow("price"); color: root.memberSortKey === "price" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: root.memberSortKey === "price"; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.toggleMemberSort("price") }
                }
                Item {
                    width: root.mW3; height: parent.height
                    Text { anchors.fill: parent; text: qsTr("30 日涨跌") + root.memberSortArrow("chg30"); color: root.memberSortKey === "chg30" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: root.memberSortKey === "chg30"; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.toggleMemberSort("chg30") }
                }
                Item {
                    width: root.mW4; height: parent.height
                    Text { anchors.fill: parent; text: qsTr("贡献") + root.memberSortArrow("contrib"); color: root.memberSortKey === "contrib" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: root.memberSortKey === "contrib"; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.toggleMemberSort("contrib") }
                }
                Item {
                    width: root.mW5; height: parent.height
                    Text { anchors.fill: parent; text: qsTr("触顶") + root.memberSortArrow("capped"); color: root.memberSortKey === "capped" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: root.memberSortKey === "capped"; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.toggleMemberSort("capped") }
                }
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
                    model: root._sortedMembers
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
                    onRowClicked: (row) => {
                        const arr = root._sortedMembers
                        if (root.pulse && row >= 0 && row < arr.length) {
                            const item = arr[row]
                            const tid = Number(item.typeId !== undefined ? item.typeId : (item.type_id || 0))
                            if (tid > 0 && typeof root.pulse.openItemById === "function")
                                root.pulse.openItemById(tid, item.name || "")
                            else
                                root.pulse.openMember(row)
                        }
                    }
                    onRowRightClicked: (row, _col, x, y) => {
                        const arr = root._sortedMembers
                        if (row >= 0 && row < arr.length)
                            root._openRowMenuForItem(arr[row], memberClickArea, x, y)
                    }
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
        title: qsTr("合格成分异动 · ") + (root.pulse ? root.pulse.moversNote : "")

        Column {
            id: qualifiedCol
            readonly property int nameW: root._nameW(width, root.vFixed)
            anchors.fill: parent
            spacing: 0

            Row {
                width: qualifiedCol.width
                height: root.rowH
                Item {
                    width: qualifiedCol.nameW; height: parent.height
                    Text { anchors.fill: parent; text: qsTr("物品") + root.qualifiedSortArrow("name"); color: root.qualifiedSortKey === "name" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: root.qualifiedSortKey === "name"; verticalAlignment: Text.AlignVCenter }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.toggleQualifiedSort("name") }
                }
                Item {
                    width: root.vW1; height: parent.height
                    Text { anchors.fill: parent; text: qsTr("现价") + root.qualifiedSortArrow("price"); color: root.qualifiedSortKey === "price" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: root.qualifiedSortKey === "price"; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.toggleQualifiedSort("price") }
                }
                Item {
                    width: root.vW2; height: parent.height
                    Text { anchors.fill: parent; text: qsTr("涨跌") + root.qualifiedSortArrow("chg"); color: root.qualifiedSortKey === "chg" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: root.qualifiedSortKey === "chg"; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.toggleQualifiedSort("chg") }
                }
                Item {
                    width: root.vW3; height: parent.height
                    Text { anchors.fill: parent; text: qsTr("日成交量") + root.qualifiedSortArrow("volume"); color: root.qualifiedSortKey === "volume" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: root.qualifiedSortKey === "volume"; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.toggleQualifiedSort("volume") }
                }
                Item {
                    width: root.vW4; height: parent.height
                    Text { anchors.fill: parent; text: qsTr("量比") + root.qualifiedSortArrow("ratio"); color: root.qualifiedSortKey === "ratio" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: root.qualifiedSortKey === "ratio"; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.toggleQualifiedSort("ratio") }
                }
                Item {
                    width: root.vW5; height: parent.height
                    Text { anchors.fill: parent; text: qsTr("流动性") + root.qualifiedSortArrow("thin"); color: root.qualifiedSortKey === "thin" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: root.qualifiedSortKey === "thin"; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.toggleQualifiedSort("thin") }
                }
                Item {
                    width: root.vW6; height: parent.height
                    Text { anchors.fill: parent; text: qsTr("命中指数") + root.qualifiedSortArrow("index"); color: root.qualifiedSortKey === "index" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: root.qualifiedSortKey === "index"; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.toggleQualifiedSort("index") }
                }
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
                    model: root._sortedQualifiedMovers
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
                    onRowClicked: (row) => {
                        const arr = root._sortedQualifiedMovers
                        if (root.pulse && row >= 0 && row < arr.length) {
                            const item = arr[row]
                            const tid = Number(item.typeId !== undefined ? item.typeId : (item.type_id || 0))
                            if (tid > 0 && typeof root.pulse.openItemById === "function")
                                root.pulse.openItemById(tid, item.name || "")
                            else
                                root.pulse.openMover("qualified", row)
                        }
                    }
                    onRowRightClicked: (row, _col, x, y) => {
                        const arr = root._sortedQualifiedMovers
                        if (row >= 0 && row < arr.length)
                            root._openRowMenuForItem(arr[row], qualifiedClickArea, x, y)
                    }
                }

                Text {
                    objectName: "qualifiedEmpty"
                    anchors.verticalCenter: parent.verticalCenter
                    visible: qualifiedList.count === 0
                    text: qsTr("暂无合格成分异动")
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
        title: qsTr("全市场异动")

        Column {
            id: marketCol
            readonly property int nameW: root._nameW(width, root.vFixed)
            anchors.fill: parent
            spacing: 0

            Row {
                width: marketCol.width
                height: root.rowH
                Item {
                    width: marketCol.nameW; height: parent.height
                    Text { anchors.fill: parent; text: qsTr("物品") + root.marketSortArrow("name"); color: root.marketSortKey === "name" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: root.marketSortKey === "name"; verticalAlignment: Text.AlignVCenter }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.toggleMarketSort("name") }
                }
                Item {
                    width: root.vW1; height: parent.height
                    Text { anchors.fill: parent; text: qsTr("现价") + root.marketSortArrow("price"); color: root.marketSortKey === "price" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: root.marketSortKey === "price"; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.toggleMarketSort("price") }
                }
                Item {
                    width: root.vW2; height: parent.height
                    Text { anchors.fill: parent; text: qsTr("涨跌") + root.marketSortArrow("chg"); color: root.marketSortKey === "chg" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: root.marketSortKey === "chg"; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.toggleMarketSort("chg") }
                }
                Item {
                    width: root.vW3; height: parent.height
                    Text { anchors.fill: parent; text: qsTr("日成交量") + root.marketSortArrow("volume"); color: root.marketSortKey === "volume" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: root.marketSortKey === "volume"; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.toggleMarketSort("volume") }
                }
                Item {
                    width: root.vW4; height: parent.height
                    Text { anchors.fill: parent; text: qsTr("量比") + root.marketSortArrow("ratio"); color: root.marketSortKey === "ratio" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: root.marketSortKey === "ratio"; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.toggleMarketSort("ratio") }
                }
                Item {
                    width: root.vW5; height: parent.height
                    Text { anchors.fill: parent; text: qsTr("流动性") + root.marketSortArrow("thin"); color: root.marketSortKey === "thin" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: root.marketSortKey === "thin"; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.toggleMarketSort("thin") }
                }
                Item {
                    width: root.vW6; height: parent.height
                    Text { anchors.fill: parent; text: qsTr("命中指数") + root.marketSortArrow("index"); color: root.marketSortKey === "index" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: root.marketSortKey === "index"; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.toggleMarketSort("index") }
                }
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
                    model: root._sortedMarketMovers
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
                    onRowClicked: (row) => {
                        const arr = root._sortedMarketMovers
                        if (root.pulse && row >= 0 && row < arr.length) {
                            const item = arr[row]
                            const tid = Number(item.typeId !== undefined ? item.typeId : (item.type_id || 0))
                            if (tid > 0 && typeof root.pulse.openItemById === "function")
                                root.pulse.openItemById(tid, item.name || "")
                            else
                                root.pulse.openMover("market", row)
                        }
                    }
                    onRowRightClicked: (row, _col, x, y) => {
                        const arr = root._sortedMarketMovers
                        if (row >= 0 && row < arr.length)
                            root._openRowMenuForItem(arr[row], marketClickArea, x, y)
                    }
                }

                Text {
                    objectName: "marketEmpty"
                    anchors.verticalCenter: parent.verticalCenter
                    visible: marketList.count === 0
                    text: qsTr("暂无全市场异动数据")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                }
            }
        }
    }
}
