import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../components"

/* LP 商店独立分析页（Phase 2 #12）。
 * 支持势力筛选、军团筛选、关键词搜索、最小日均成交额门槛、吉他卖价/买价口径切换。
 * 禁用 Canvas、Theme.fs()、FSection、delegate 内 TapHandler。
 */
Item {
    id: root
    clip: true

    property string sortKey: "iskPerLp"
    property bool sortDesc: true

    function toggleSort(key) {
        if (root.sortKey === key) {
            root.sortDesc = !root.sortDesc
        } else {
            root.sortKey = key
            root.sortDesc = (key !== "name" && key !== "corpName")
        }
    }

    function sortIndicator(key) {
        if (root.sortKey !== key) return ""
        return root.sortDesc ? " ▼" : " ▲"
    }

    property var pulse: typeof pulseBridge !== "undefined" ? pulseBridge : null
    property int pad: Theme.spacingSm
    property int fntBase: Math.round(12 * Theme.fontScale)
    property int fntSmall: Math.round(11 * Theme.fontScale)
    property int rowH: Math.max(26, Math.round(12 * Theme.fontScale) + 14)

    property string selectedFaction: ""
    property int selectedCorpId: 0
    property string searchQuery: ""
    property double minDailyIsk: 0
    property string priceMode: "sell"   // "sell" | "buy"
    property string offerType: "all"    // "all" | "item" | "bpc"

    signal openItemKline(int typeId, string itemName)

    readonly property var _rawRows: {
        if (!root.pulse) return []
        if (root.pulse.lpRows && root.pulse.lpRows.length > 0)
            return root.pulse.lpRows
        if (root.pulse.lpRates && root.pulse.lpRates.rows)
            return root.pulse.lpRates.rows
        return []
    }

    readonly property var _factionList: {
        if (root.pulse && root.pulse.lpFactions && root.pulse.lpFactions.length > 0)
            return root.pulse.lpFactions
        const seen = {}
        const out = []
        const rows = root._rawRows
        for (let i = 0; i < rows.length; ++i) {
            const f = String(rows[i].factionName || rows[i].faction || "").trim()
            if (f && !seen[f]) {
                seen[f] = true
                out.push(f)
            }
        }
        return out
    }

    readonly property var _corpEntries: {
        const out = [{ corpId: 0, label: qsTr("全部军团") }]
        const seen = {}
        if (root.pulse && root.pulse.lpCorps && root.pulse.lpCorps.length > 0) {
            const corps = root.pulse.lpCorps
            for (let i = 0; i < corps.length; ++i) {
                const c = corps[i]
                const f = String(c.factionName || c.faction || "").trim()
                if (root.selectedFaction !== "" && f !== "" && f !== root.selectedFaction)
                    continue
                const cid = Number(c.corpId !== undefined ? c.corpId : (c.corp_id || 0))
                const label = String(c.corpName || c.name || c.label || "").trim()
                if (cid > 0 && label && !seen[cid]) {
                    seen[cid] = true
                    out.push({ corpId: cid, label: label })
                }
            }
            if (out.length > 1)
                return out
        }
        const rows = root._rawRows
        for (let i = 0; i < rows.length; ++i) {
            const r = rows[i]
            const f = String(r.factionName || r.faction || "").trim()
            if (root.selectedFaction !== "" && f !== root.selectedFaction)
                continue
            const cid = Number(r.corpId !== undefined ? r.corpId : (r.corp_id || 0))
            const label = String(r.corpName || r.corp || "").trim()
            const key = cid > 0 ? String(cid) : label
            if (label && !seen[key]) {
                seen[key] = true
                out.push({ corpId: cid > 0 ? cid : 0, label: label })
            }
        }
        return out
    }

    readonly property var _corpOptions: {
        const out = []
        const entries = root._corpEntries
        for (let i = 0; i < entries.length; ++i)
            out.push(entries[i].label)
        return out
    }

    readonly property string _selectedCorpLabel: {
        if (root.selectedCorpId <= 0)
            return ""
        const entries = root._corpEntries
        for (let i = 0; i < entries.length; ++i) {
            if (entries[i].corpId === root.selectedCorpId)
                return entries[i].label
        }
        return ""
    }

    readonly property var _filteredRows: {
        const rows = root._rawRows
        const q = root.searchQuery.trim().toLowerCase()
        const out = []
        for (let i = 0; i < rows.length; ++i) {
            const r = rows[i]
            const f = String(r.factionName || r.faction || "").trim()
            const cid = Number(r.corpId !== undefined ? r.corpId : (r.corp_id || 0))
            const c = String(r.corpName || r.corp || "").trim()
            const n = String(r.itemName || r.name || "").trim()
            const ot = String(r.offerType || r.offer_type || "item").toLowerCase()
            if (root.selectedFaction !== "" && f !== root.selectedFaction)
                continue
            if (root.selectedCorpId > 0 && cid > 0 && cid !== root.selectedCorpId)
                continue
            if (root.offerType !== "all" && ot !== root.offerType)
                continue
            if (q !== "" && n.toLowerCase().indexOf(q) < 0 && c.toLowerCase().indexOf(q) < 0)
                continue
            const dailyIsk = Number(r.dailyIsk !== undefined ? r.dailyIsk : (r.daily_isk || 0))
            if (root.minDailyIsk > 0 && dailyIsk < root.minDailyIsk)
                continue
            out.push(r)
        }
        const sk = root.sortKey
        const desc = root.sortDesc
        out.sort(function(a, b) {
            if (sk === "name" || sk === "corpName") {
                const sa = String(sk === "name" ? (a.itemName || a.name || "") : (a.corpName || a.corp || ""))
                const sb = String(sk === "name" ? (b.itemName || b.name || "") : (b.corpName || b.corp || ""))
                return desc ? sb.localeCompare(sa) : sa.localeCompare(sb)
            }
            const va = Number(a[sk] !== undefined ? a[sk] : -999999999)
            const vb = Number(b[sk] !== undefined ? b[sk] : -999999999)
            return desc ? (vb - va) : (va - vb)
        })
        return out
    }

    function _syncCorpComboIndex() {
        const entries = root._corpEntries
        let targetIdx = 0
        if (root.selectedCorpId > 0) {
            for (let i = 0; i < entries.length; ++i) {
                if (entries[i].corpId === root.selectedCorpId) {
                    targetIdx = i
                    break
                }
            }
        }
        if (corpCombo.currentIndex !== targetIdx && targetIdx >= 0 && targetIdx < entries.length)
            corpCombo.currentIndex = targetIdx
    }

    function _scheduleBridgeFilter() {
        lpFilterTimer.restart()
    }

    function _applyBridgeFilter() {
        if (!root.pulse) return
        if (typeof root.pulse.filterLpStoreV2 === "function") {
            root.pulse.filterLpStoreV2(
                root.selectedFaction,
                root.selectedCorpId,
                root.minDailyIsk,
                root.priceMode,
                root.searchQuery,
                root.offerType
            )
        } else if (typeof root.pulse.filterLpStore === "function") {
            root.pulse.filterLpStore(
                root.selectedFaction,
                root._selectedCorpLabel,
                root.searchQuery,
                root.minDailyIsk,
                root.priceMode
            )
        }
    }

    Timer {
        id: lpFilterTimer
        interval: 120
        repeat: false
        onTriggered: root._applyBridgeFilter()
    }

    Connections {
        target: root.pulse
        ignoreUnknownSignals: true
        function onLpChanged() {
            Qt.callLater(root._syncCorpComboIndex)
        }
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
            objectName: "lpStoreGuidanceBanner"
            Layout.fillWidth: true
            implicitHeight: lpGuideTxt.implicitHeight + Math.round(10 * Theme.fontScale)
            radius: Theme.radiusSmall
            color: Theme.bgSurfaceLight
            border.width: 1
            border.color: Theme.border

            Text {
                id: lpGuideTxt
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                anchors.leftMargin: root.pad
                anchors.rightMargin: root.pad
                text: qsTr("LP 商店变现分析：综合考量 LP 消耗、现金 ISK、附加材料/造船 BOM 成本与吉他成交深度，帮你挑出高流动性且高净值的 LP 兑换方案。")
                color: Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: root.fntSmall
                wrapMode: Text.WordWrap
            }
        }

        // 工具栏第 1 行：刷新 + 势力筛选 + 价格口径切换
        RowLayout {
            Layout.fillWidth: true
            spacing: Math.round(6 * Theme.fontScale)

            FButton {
                objectName: "lpStoreSyncButton"
                compact: true
                primary: root._rawRows.length === 0
                text: (root.pulse && root.pulse.lpSyncBusy) ? qsTr("同步中…") : qsTr("刷新 LP 表")
                enabled: root.pulse ? !root.pulse.lpSyncBusy : false
                onClicked: if (root.pulse && typeof root.pulse.syncLpStore === "function")
                    root.pulse.syncLpStore()
            }

            Rectangle { width: 1; height: Math.round(18 * Theme.fontScale); color: Theme.border }

            FButton {
                compact: true
                primary: root.selectedFaction === ""
                text: qsTr("全部势力")
                onClicked: {
                    root.selectedFaction = ""
                    root.selectedCorpId = 0
                    Qt.callLater(root._syncCorpComboIndex)
                    root._scheduleBridgeFilter()
                }
            }

            Repeater {
                model: root._factionList.slice(0, 6)

                FButton {
                    required property string modelData
                    compact: true
                    primary: root.selectedFaction === modelData
                    text: modelData
                    onClicked: {
                        root.selectedFaction = modelData
                        root.selectedCorpId = 0
                        Qt.callLater(root._syncCorpComboIndex)
                        root._scheduleBridgeFilter()
                    }
                }
            }

            Item { Layout.fillWidth: true }

            FButton {
                compact: true
                primary: root.priceMode === "sell"
                text: qsTr("按吉他卖价")
                onClicked: {
                    root.priceMode = "sell"
                    root._scheduleBridgeFilter()
                }
            }

            FButton {
                compact: true
                primary: root.priceMode === "buy"
                text: qsTr("按吉他买价")
                onClicked: {
                    root.priceMode = "buy"
                    root._scheduleBridgeFilter()
                }
            }
        }

        // 工具栏第 2 行：自适应 Flow 布局（打开右侧 AI 助手时自动折行，绝不溢出重叠）
        Flow {
            Layout.fillWidth: true
            spacing: Math.round(6 * Theme.fontScale)

            Text {
                height: Math.round(28 * Theme.fontScale)
                verticalAlignment: Text.AlignVCenter
                text: qsTr("军团：")
                color: Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: root.fntSmall
            }

            FComboBox {
                id: corpCombo
                width: Math.round(180 * Theme.fontScale)
                model: root._corpOptions
                onActivated: (idx) => {
                    const entries = root._corpEntries
                    root.selectedCorpId = (idx > 0 && idx < entries.length) ? Number(entries[idx].corpId || 0) : 0
                    root._scheduleBridgeFilter()
                }
                onModelChanged: Qt.callLater(root._syncCorpComboIndex)
            }

            Repeater {
                model: [
                    { key: "all", label: qsTr("全部") },
                    { key: "item", label: qsTr("直接兑换") },
                    { key: "bpc", label: qsTr("蓝图造船 (BPC)") }
                ]

                FButton {
                    required property var modelData
                    objectName: "lpOfferType_" + modelData.key
                    compact: true
                    primary: root.offerType === modelData.key
                    text: modelData.label
                    onClicked: {
                        root.offerType = modelData.key
                        root._scheduleBridgeFilter()
                    }
                }
            }

            Rectangle {
                width: Math.round(180 * Theme.fontScale)
                height: Math.round(28 * Theme.fontScale)
                radius: Theme.radiusSmall
                color: Theme.bgSurface
                border.width: 1
                border.color: lpSearchInput.activeFocus ? Theme.primary : Theme.border

                TextInput {
                    id: lpSearchInput
                    anchors.left: parent.left
                    anchors.right: lpSearchClear.left
                    anchors.top: parent.top
                    anchors.bottom: parent.bottom
                    anchors.leftMargin: root.pad
                    anchors.rightMargin: 4
                    verticalAlignment: TextInput.AlignVCenter
                    color: Theme.textPrimary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                    clip: true
                    onTextChanged: {
                        root.searchQuery = text
                        lpSearchTimer.restart()
                    }

                    Text {
                        anchors.fill: parent
                        verticalAlignment: Text.AlignVCenter
                        visible: !lpSearchInput.text
                        text: qsTr("搜物品或军团…")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: root.fntSmall
                    }
                }

                Timer {
                    id: lpSearchTimer
                    interval: 180
                    repeat: false
                    onTriggered: root._scheduleBridgeFilter()
                }

                Item {
                    id: lpSearchClear
                    visible: lpSearchInput.text.length > 0
                    anchors.right: parent.right
                    anchors.rightMargin: 4
                    anchors.verticalCenter: parent.verticalCenter
                    width: Math.round(18 * Theme.fontScale)
                    height: width

                    Text {
                        anchors.centerIn: parent
                        text: "×"
                        color: lpClearMouse.containsMouse ? Theme.textBright : Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: Math.round(13 * Theme.fontScale)
                        font.bold: true
                    }

                    MouseArea {
                        id: lpClearMouse
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            lpSearchInput.text = ""
                            root.searchQuery = ""
                            root._scheduleBridgeFilter()
                        }
                    }
                }
            }

            Text {
                height: Math.round(28 * Theme.fontScale)
                verticalAlignment: Text.AlignVCenter
                text: qsTr("日均成交额：")
                color: Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: root.fntSmall
            }

            Repeater {
                model: [
                    { label: qsTr("不限"), val: 0 },
                    { label: qsTr("≥100M"), val: 1e8 },
                    { label: qsTr("≥500M"), val: 5e8 },
                    { label: qsTr("≥1B"), val: 1e9 }
                ]

                FButton {
                    required property var modelData
                    compact: true
                    primary: root.minDailyIsk === modelData.val
                    text: modelData.label
                    onClicked: {
                        root.minDailyIsk = modelData.val
                        root._scheduleBridgeFilter()
                    }
                }
            }

            Text {
                height: Math.round(28 * Theme.fontScale)
                verticalAlignment: Text.AlignVCenter
                text: qsTr("共 %1 条 · %2")
                    .arg(root._filteredRows.length)
                    .arg((root.pulse && root.pulse.lpRates && root.pulse.lpRates.updated_at)
                         ? qsTr("更新于 %1").arg(root.pulse.lpRates.updated_at)
                         : qsTr("未同步"))
                color: Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: root.fntSmall
            }
        }

        // 全宽 LP 排行榜表
        FPanel {
            objectName: "lpStoreTablePanel"
            Layout.fillWidth: true
            Layout.fillHeight: true
            title: qsTr("LP 商店全量兑换排行")

            ColumnLayout {
                anchors.fill: parent
                spacing: 0

                // 可排序表头（与全局表头排序交互一致，点击切换降序/升序）
                Row {
                    Layout.fillWidth: true
                    height: root.rowH
                    clip: true
                    readonly property int fixedW: Math.round(850 * Theme.fontScale)
                    readonly property int nameW: Math.max(120, width - fixedW)

                    Repeater {
                        model: [
                            { key: "name", label: qsTr("兑换物品"), w: -1, align: Text.AlignLeft },
                            { key: "corpName", label: qsTr("军团/势力"), w: Math.round(145 * Theme.fontScale), align: Text.AlignLeft },
                            { key: "lpCost", label: qsTr("LP消耗"), w: Math.round(75 * Theme.fontScale), align: Text.AlignRight },
                            { key: "iskCost", label: qsTr("现金ISK"), w: Math.round(80 * Theme.fontScale), align: Text.AlignRight },
                            { key: "reqCost", label: qsTr("材料成本"), w: Math.round(80 * Theme.fontScale), align: Text.AlignRight },
                            { key: "buildCost", label: qsTr("造船BOM"), w: Math.round(80 * Theme.fontScale), align: Text.AlignRight },
                            { key: "price", label: qsTr("成品市价"), w: Math.round(85 * Theme.fontScale), align: Text.AlignRight },
                            { key: "iskPerLp", label: qsTr("净 ISK/LP"), w: Math.round(85 * Theme.fontScale), align: Text.AlignRight },
                            { key: "dailyIsk", label: qsTr("日均成交额"), w: Math.round(85 * Theme.fontScale), align: Text.AlignRight }
                        ]

                        Item {
                            required property var modelData
                            width: modelData.w < 0 ? parent.nameW : modelData.w
                            height: parent.height
                            Text {
                                anchors.fill: parent
                                text: modelData.label + root.sortIndicator(modelData.key)
                                color: root.sortKey === modelData.key ? Theme.primary : Theme.textSecondary
                                font.family: Theme.fontFamily
                                font.pixelSize: root.fntSmall
                                font.bold: root.sortKey === modelData.key
                                horizontalAlignment: modelData.align
                                verticalAlignment: Text.AlignVCenter
                                elide: Text.ElideRight
                            }
                            MouseArea {
                                anchors.fill: parent
                                cursorShape: Qt.PointingHandCursor
                                onClicked: root.toggleSort(modelData.key)
                            }
                        }
                    }
                    Text { width: Math.round(135 * Theme.fontScale); height: parent.height; text: qsTr("操作"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                }

                Item {
                    Layout.fillWidth: true
                    Layout.fillHeight: true

                    ListView {
                        id: lpFullList
                        anchors.fill: parent
                        clip: true
                        boundsBehavior: Flickable.StopAtBounds
                        model: root._filteredRows

                        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                        delegate: Rectangle {
                            required property var modelData
                            required property int index
                            readonly property int itemTid: Number(modelData.typeId !== undefined ? modelData.typeId : (modelData.type_id || 0))
                            readonly property string itemName: String(modelData.itemName || modelData.name || itemTid)
                            readonly property bool isWatched: root._isWatched(itemTid)
                            readonly property bool isBpc: String(modelData.offerType || modelData.offer_type || "").toLowerCase() === "bpc"
                            width: lpFullList.width
                            height: root.rowH
                            color: index % 2 === 1 ? Theme.bgDark : Theme.bgSurface

                            Row {
                                anchors.fill: parent
                                readonly property int fixedW: Math.round(850 * Theme.fontScale)
                                readonly property int nameW: Math.max(120, width - fixedW)

                                RowLayout {
                                    width: parent.nameW
                                    height: parent.height
                                    spacing: Math.round(5 * Theme.fontScale)

                                    Rectangle {
                                        visible: isBpc
                                        implicitWidth: bpcTagTxt.implicitWidth + Math.round(8 * Theme.fontScale)
                                        implicitHeight: Math.round(18 * Theme.fontScale)
                                        radius: 3
                                        color: Theme.bgDark
                                        border.width: 1
                                        border.color: Theme.accentOrange

                                        Text {
                                            id: bpcTagTxt
                                            anchors.centerIn: parent
                                            text: qsTr("蓝图造船")
                                            color: Theme.accentOrange
                                            font.family: Theme.fontFamily
                                            font.pixelSize: Math.max(9, root.fntSmall - 2)
                                            font.bold: true
                                        }
                                    }

                                    Text {
                                        Layout.fillWidth: true
                                        height: parent.height
                                        text: itemName
                                        color: Theme.textPrimary
                                        font.family: Theme.fontFamily
                                        font.pixelSize: root.fntBase
                                        verticalAlignment: Text.AlignVCenter
                                        elide: Text.ElideRight
                                    }
                                }
                                Text {
                                    width: Math.round(145 * Theme.fontScale); height: parent.height
                                    text: (modelData.corpName || "—") + (modelData.factionName ? (" · " + modelData.factionName) : "")
                                    color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight
                                }
                                Text { width: Math.round(75 * Theme.fontScale); height: parent.height; text: modelData.lpCostText || "—"; color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                                Text { width: Math.round(80 * Theme.fontScale); height: parent.height; text: modelData.iskCostText || "—"; color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                                Text { width: Math.round(80 * Theme.fontScale); height: parent.height; text: modelData.materialCostText || "—"; color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                                Text {
                                    width: Math.round(80 * Theme.fontScale); height: parent.height
                                    text: isBpc ? (modelData.buildCostText || "—") : "—"
                                    color: isBpc ? Theme.accentOrange : Theme.textSecondary
                                    font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter
                                }
                                Text {
                                    width: Math.round(85 * Theme.fontScale); height: parent.height
                                    text: (root.priceMode === "buy" ? modelData.buyPriceText : modelData.sellPriceText) || modelData.marketPriceText || "—"
                                    color: Theme.textPrimary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter
                                }
                                Text {
                                    width: Math.round(85 * Theme.fontScale); height: parent.height
                                    text: (root.priceMode === "buy" ? modelData.buyIskPerLpText : modelData.sellIskPerLpText) || modelData.iskPerLpText || "—"
                                    color: Theme.accentGreen; font.family: Theme.fontFamily; font.pixelSize: root.fntBase; font.bold: true; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter
                                }
                                Text {
                                    width: Math.round(85 * Theme.fontScale); height: parent.height
                                    text: modelData.dailyIskText || modelData.volumeText || "—"
                                    color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter
                                }

                                Row {
                                    width: Math.round(135 * Theme.fontScale)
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
                                        text: qsTr("K线")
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
                        visible: lpFullList.count === 0
                        text: root._rawRows.length === 0
                              ? qsTr("尚未同步公开 LP 商店数据，点击上方「刷新 LP 表」开始拉取。")
                              : qsTr("当前筛选条件下没有匹配的 LP 兑换项。")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: root.fntSmall
                    }
                }
            }
        }
    }
}
