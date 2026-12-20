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
        if (root.pulse && typeof root.pulse.setLpSortBy === "function") {
            root.pulse.setLpSortBy(key === "liquidity" ? "liquidity" : "isk_per_lp")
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

    // 窄屏紧凑列模式（右侧打开 AI 抽屉或小窗时自动折叠次要列）
    readonly property bool isCompact: width < Math.round(920 * Theme.fontScale)

    // 常用军团收藏状态（带桥接防御）
    readonly property var _favoriteCorps: (root.pulse && root.pulse.favoriteLpCorps) ? root.pulse.favoriteLpCorps : []
    property bool localFavOnly: false
    readonly property bool _favOnly: (root.pulse && root.pulse.lpFavOnly !== undefined) ? Boolean(root.pulse.lpFavOnly) : root.localFavOnly

    // BPC 拆料与机库缺口展开状态
    property int expandedBpcTid: 0
    property string expandedBpcName: ""
    property var expandedBpcBreakdown: null
    property string bpcSortKey: "missing_cost"
    property bool bpcSortDesc: true

    function toggleBpcSort(key) {
        if (root.bpcSortKey === key) {
            root.bpcSortDesc = !root.bpcSortDesc
        } else {
            root.bpcSortKey = key
            root.bpcSortDesc = (key !== "name")
        }
    }

    function bpcSortIndicator(key) {
        if (root.bpcSortKey !== key) return ""
        return root.bpcSortDesc ? " ▼" : " ▲"
    }

    readonly property var _sortedBpcMaterials: {
        const raw = (root.expandedBpcBreakdown && root.expandedBpcBreakdown.materials)
                    ? root.expandedBpcBreakdown.materials : []
        const out = []
        for (let i = 0; i < raw.length; ++i)
            out.push(raw[i])
        const sk = root.bpcSortKey
        const desc = root.bpcSortDesc
        out.sort(function(a, b) {
            if (sk === "name") {
                const sa = String(a.name || a.type_id || "")
                const sb = String(b.name || b.type_id || "")
                return desc ? sb.localeCompare(sa) : sa.localeCompare(sb)
            }
            const va = Number(a[sk] !== undefined ? a[sk] : -999999999)
            const vb = Number(b[sk] !== undefined ? b[sk] : -999999999)
            return desc ? (vb - va) : (va - vb)
        })
        return out
    }

    function _isFavCorp(corpName) {
        const cn = String(corpName || "").trim()
        if (!cn) return false
        const favs = root._favoriteCorps
        for (let i = 0; i < favs.length; ++i) {
            if (String(favs[i]).trim() === cn)
                return true
        }
        return false
    }

    function _toggleFavCorp(corpName) {
        const cn = String(corpName || "").trim()
        if (!cn || !root.pulse) return
        if (typeof root.pulse.toggleFavoriteLpCorp === "function")
            root.pulse.toggleFavoriteLpCorp(cn)
    }

    function _setFavOnly(val) {
        root.localFavOnly = val
        if (root.pulse && typeof root.pulse.setLpFavOnly === "function")
            root.pulse.setLpFavOnly(val)
    }

    function _openBpcBreakdown(tid, itemName) {
        if (root.expandedBpcTid === tid && root.expandedBpcBreakdown !== null) {
            root.expandedBpcTid = 0
            root.expandedBpcName = ""
            root.expandedBpcBreakdown = null
            return
        }
        root.expandedBpcTid = tid
        root.expandedBpcName = itemName
        if (root.pulse && tid > 0 && typeof root.pulse.getLpBpcBreakdown === "function") {
            root.expandedBpcBreakdown = root.pulse.getLpBpcBreakdown(tid, 1) || {}
        } else {
            root.expandedBpcBreakdown = { product_name: itemName, materials: [], total_missing_cost: 0, multibuy_text: "" }
        }
    }

    function _fmtIsk(val) {
        const n = Number(val || 0)
        if (!isFinite(n) || n === 0) return "—"
        const abs = Math.abs(n)
        if (abs >= 1e9) return (n / 1e9).toFixed(2) + "B"
        if (abs >= 1e6) return (n / 1e6).toFixed(2) + "M"
        if (abs >= 1e3) return (n / 1e3).toFixed(1) + "K"
        return n.toFixed(0)
    }

    property string selectedFaction: ""
    property int selectedCorpId: 0
    property string searchDraft: ""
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
            if (root._favOnly && !root._isFavCorp(c))
                continue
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
            const getNum = function(row, k) {
                if (k === "liquidity")
                    return Number(row.liquidityScore !== undefined ? row.liquidityScore : -999999999)
                return Number(row[k] !== undefined ? row[k] : -999999999)
            }
            const va = getNum(a, sk)
            const vb = getNum(b, sk)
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

        // 工具栏第 1 行：提示 + 全部势力筛选（Flow 自动换行，不截断）+ 价格口径切换
        Flow {
            Layout.fillWidth: true
            spacing: Math.round(6 * Theme.fontScale)

            Text {
                height: Math.round(28 * Theme.fontScale)
                verticalAlignment: Text.AlignVCenter
                text: qsTr("LP 表由顶部「数据同步 ▾」统一更新")
                color: Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: root.fntSmall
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
                model: root._factionList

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

            Rectangle { width: 1; height: Math.round(18 * Theme.fontScale); color: Theme.border }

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

            FButton {
                objectName: "lpFavOnlyButton"
                compact: true
                primary: root._favOnly
                text: qsTr("★ 常用军团")
                onClicked: root._setFavOnly(!root._favOnly)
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

            FButton {
                objectName: "lpStarCorpButton"
                visible: root._selectedCorpLabel !== ""
                compact: true
                primary: root._isFavCorp(root._selectedCorpLabel)
                text: root._isFavCorp(root._selectedCorpLabel) ? qsTr("★ 已收藏") : qsTr("☆ 收藏军团")
                onClicked: root._toggleFavCorp(root._selectedCorpLabel)
            }

            FButton {
                objectName: "lpSortLiquidityButton"
                compact: true
                primary: root.sortKey === "liquidity"
                text: qsTr("综合流动性") + root.sortIndicator("liquidity")
                onClicked: root.toggleSort("liquidity")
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
                        root.searchDraft = text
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
                    onTriggered: {
                        root.searchQuery = root.searchDraft
                        root._applyBridgeFilter()
                    }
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
                            lpSearchTimer.stop()
                            lpSearchInput.text = ""
                            root.searchDraft = ""
                            root.searchQuery = ""
                            root._applyBridgeFilter()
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
            title: qsTr("LP 商店全量兑换排行") + (root.isCompact ? qsTr("（紧凑模式）") : "")

            Flickable {
                id: lpTableHScroll
                anchors.fill: parent
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                readonly property int minTableW: root.isCompact
                                                 ? Math.round(620 * Theme.fontScale)
                                                 : Math.round(1210 * Theme.fontScale)
                contentWidth: Math.max(width, minTableW)
                contentHeight: height
                flickableDirection: Flickable.HorizontalFlick
                ScrollBar.horizontal: ScrollBar { policy: ScrollBar.AsNeeded }

                ColumnLayout {
                    width: lpTableHScroll.contentWidth
                    height: lpTableHScroll.height
                    spacing: 0

                    // 可排序表头（与全局表头排序交互一致，点击切换降序/升序）
                    Row {
                        Layout.fillWidth: true
                        height: root.rowH
                        clip: true
                        readonly property int fixedW: root.isCompact
                                                      ? Math.round(455 * Theme.fontScale)
                                                      : Math.round(1055 * Theme.fontScale)
                        readonly property int nameW: Math.max(120, width - fixedW)

                        Repeater {
                            model: [
                                { key: "name", label: qsTr("兑换物品"), w: -1, align: Text.AlignLeft, compact: true },
                                { key: "corpName", label: qsTr("军团/势力"), w: Math.round(135 * Theme.fontScale), align: Text.AlignLeft, compact: false },
                                { key: "lpCost", label: qsTr("LP消耗"), w: Math.round(70 * Theme.fontScale), align: Text.AlignRight, compact: false },
                                { key: "iskCost", label: qsTr("现金ISK"), w: Math.round(72 * Theme.fontScale), align: Text.AlignRight, compact: false },
                                { key: "reqCost", label: qsTr("材料成本"), w: Math.round(72 * Theme.fontScale), align: Text.AlignRight, compact: false },
                                { key: "buildCost", label: qsTr("造船BOM"), w: Math.round(72 * Theme.fontScale), align: Text.AlignRight, compact: false },
                                { key: "price", label: qsTr("成品市价"), w: Math.round(78 * Theme.fontScale), align: Text.AlignRight, compact: false },
                                { key: "iskPerLp", label: qsTr("挂单净利"), w: Math.round(78 * Theme.fontScale), align: Text.AlignRight, compact: true },
                                { key: "instantIskPerLp", label: qsTr("吃单净利"), w: Math.round(78 * Theme.fontScale), align: Text.AlignRight, compact: false },
                                { key: "liquidity", label: qsTr("流动性"), w: Math.round(68 * Theme.fontScale), align: Text.AlignRight, compact: true },
                                { key: "dailyIsk", label: qsTr("日均成交额"), w: Math.round(78 * Theme.fontScale), align: Text.AlignRight, compact: true }
                            ]

                            Item {
                                required property var modelData
                                visible: !root.isCompact || modelData.compact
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
                        Text {
                            width: Math.max(230, Math.round(230 * Theme.fontScale))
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
                            id: lpFullList
                            anchors.fill: parent
                            clip: true
                            boundsBehavior: Flickable.StopAtBounds
                            model: root._filteredRows

                            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                            delegate: Rectangle {
                                id: lpRowDelegate
                                required property var modelData
                                required property int index
                                readonly property int itemTid: Number(modelData.typeId !== undefined ? modelData.typeId : (modelData.type_id || 0))
                                readonly property string itemName: String(modelData.itemName || modelData.name || itemTid)
                                readonly property string corpNameStr: String(modelData.corpName || modelData.corp || "")
                                readonly property bool isWatched: root._isWatched(itemTid)
                                readonly property bool isBpc: String(modelData.offerType || modelData.offer_type || "").toLowerCase() === "bpc"
                                width: lpFullList.width
                                height: root.rowH
                                color: (isBpc && root.expandedBpcTid === itemTid)
                                       ? Theme.bgSurfaceLight
                                       : (index % 2 === 1 ? Theme.bgDark : Theme.bgSurface)

                                MouseArea {
                                    anchors.fill: parent
                                    acceptedButtons: Qt.RightButton | Qt.LeftButton
                                    onClicked: (mouse) => {
                                        if (mouse.button === Qt.RightButton) {
                                            lpRowMenu.targetTid = lpRowDelegate.itemTid
                                            lpRowMenu.targetName = lpRowDelegate.itemName
                                            lpRowMenu.targetIsBpc = lpRowDelegate.isBpc
                                            lpRowMenu.targetCorp = lpRowDelegate.corpNameStr
                                            const pt = lpRowDelegate.mapToItem(root, mouse.x, mouse.y)
                                            lpRowMenu.x = pt.x
                                            lpRowMenu.y = pt.y
                                            lpRowMenu.popupSoon()
                                        } else if (lpRowDelegate.isBpc && lpRowDelegate.itemTid > 0) {
                                            root._openBpcBreakdown(lpRowDelegate.itemTid, lpRowDelegate.itemName)
                                        }
                                    }
                                }

                                Row {
                                    anchors.fill: parent
                                    readonly property int fixedW: root.isCompact
                                                                  ? Math.round(455 * Theme.fontScale)
                                                                  : Math.round(1055 * Theme.fontScale)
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
                                        visible: !root.isCompact
                                        width: Math.round(135 * Theme.fontScale); height: parent.height
                                        text: (modelData.corpName || "—") + (modelData.factionName ? (" · " + modelData.factionName) : "")
                                        color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight
                                    }
                                    Text { visible: !root.isCompact; width: Math.round(70 * Theme.fontScale); height: parent.height; text: modelData.lpCostText || "—"; color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                                    Text { visible: !root.isCompact; width: Math.round(72 * Theme.fontScale); height: parent.height; text: modelData.iskCostText || "—"; color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                                    Text { visible: !root.isCompact; width: Math.round(72 * Theme.fontScale); height: parent.height; text: modelData.materialCostText || "—"; color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                                    Text {
                                        visible: !root.isCompact
                                        width: Math.round(72 * Theme.fontScale); height: parent.height
                                        text: isBpc ? (modelData.buildCostText || "—") : "—"
                                        color: isBpc ? Theme.accentOrange : Theme.textSecondary
                                        font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter
                                    }
                                    Text {
                                        visible: !root.isCompact
                                        width: Math.round(78 * Theme.fontScale); height: parent.height
                                        text: (root.priceMode === "buy" ? modelData.buyPriceText : modelData.sellPriceText) || modelData.marketPriceText || "—"
                                        color: Theme.textPrimary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter
                                    }
                                    // 挂单净利（orderIskPerLpText 优先）
                                    Text {
                                        width: Math.round(78 * Theme.fontScale); height: parent.height
                                        text: modelData.orderIskPerLpText
                                              || (root.priceMode === "buy" ? modelData.buyIskPerLpText : modelData.sellIskPerLpText)
                                              || modelData.iskPerLpText || "—"
                                        color: Theme.accentGreen; font.family: Theme.fontFamily; font.pixelSize: root.fntBase; font.bold: true; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter
                                    }
                                    // 吃单净利（instantIskPerLpText）
                                    Text {
                                        visible: !root.isCompact
                                        width: Math.round(78 * Theme.fontScale); height: parent.height
                                        text: modelData.instantIskPerLpText || modelData.buyIskPerLpText || "—"
                                        color: Theme.accentCyan; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter
                                    }
                                    // 综合流动性评分
                                    Text {
                                        width: Math.round(68 * Theme.fontScale); height: parent.height
                                        text: modelData.liquidityScoreText || (modelData.liquidityScore !== undefined ? String(Math.round(Number(modelData.liquidityScore))) : "—")
                                        color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter
                                    }
                                    Text {
                                        width: Math.round(78 * Theme.fontScale); height: parent.height
                                        text: modelData.dailyIskText || modelData.volumeText || "—"
                                        color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter
                                    }

                                    Row {
                                        width: Math.max(230, Math.round(230 * Theme.fontScale))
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
                                            text: qsTr("+计划")
                                            onClicked: {
                                                if (root.pulse && itemTid > 0 && typeof root.pulse.addToPlanById === "function")
                                                    root.pulse.addToPlanById(itemTid, itemName)
                                            }
                                        }

                                        FButton {
                                            visible: isBpc
                                            anchors.verticalCenter: parent.verticalCenter
                                            compact: true
                                            primary: root.expandedBpcTid === itemTid
                                            text: qsTr("拆料")
                                            onClicked: root._openBpcBreakdown(itemTid, itemName)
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
                                                    if (typeof root.pulse.toggleWatchlistById === "function")
                                                        root.pulse.toggleWatchlistById(itemTid, itemName)
                                                    else if (typeof root.pulse.addToWatchlistById === "function")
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
                                  ? qsTr("尚未同步公开 LP 商店数据，请在顶部「数据同步 ▾」同步 LP 目录。")
                                  : qsTr("当前筛选条件下没有匹配的 LP 兑换项。")
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: root.fntSmall
                        }
                    }
                }
            }
        }

        // 可展开 BPC 拆料与机库缺口面板
        FPanel {
            objectName: "lpBpcBreakdownPanel"
            visible: root.expandedBpcTid > 0 && root.expandedBpcBreakdown !== null
            Layout.fillWidth: true
            implicitHeight: Math.min(Math.round(250 * Theme.fontScale), bpcCol.implicitHeight + Math.round(42 * Theme.fontScale))
            title: qsTr("BPC 拆料与机库缺口 · %1").arg((root.expandedBpcBreakdown && root.expandedBpcBreakdown.product_name) ? root.expandedBpcBreakdown.product_name : root.expandedBpcName)

            ColumnLayout {
                id: bpcCol
                anchors.fill: parent
                spacing: Math.round(4 * Theme.fontScale)

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Math.round(8 * Theme.fontScale)

                    Text {
                        text: qsTr("缺口总估值：%1 ISK").arg(root._fmtIsk(root.expandedBpcBreakdown ? root.expandedBpcBreakdown.total_missing_cost : 0))
                        color: Theme.accentOrange
                        font.family: Theme.fontFamily
                        font.pixelSize: root.fntSmall
                        font.bold: true
                    }

                    Item { Layout.fillWidth: true }

                    FButton {
                        objectName: "lpBpcCopyMultibuyButton"
                        compact: true
                        text: qsTr("复制缺口 Multibuy")
                        enabled: !!(root.expandedBpcBreakdown && root.expandedBpcBreakdown.multibuy_text && String(root.expandedBpcBreakdown.multibuy_text).trim() !== "")
                        onClicked: {
                            if (root.pulse && root.expandedBpcBreakdown && typeof root.pulse.copyMultibuyText === "function")
                                root.pulse.copyMultibuyText(String(root.expandedBpcBreakdown.multibuy_text || ""))
                        }
                    }

                    FButton {
                        objectName: "lpBpcAddPlanButton"
                        compact: true
                        primary: true
                        text: qsTr("加入制造计划")
                        onClicked: {
                            const bd = root.expandedBpcBreakdown
                            const targetTid = (bd && Number(bd.product_type_id || 0) > 0) ? Number(bd.product_type_id) : root.expandedBpcTid
                            const targetName = (bd && bd.product_name) ? String(bd.product_name) : root.expandedBpcName
                            if (root.pulse && targetTid > 0 && typeof root.pulse.addToPlanById === "function")
                                root.pulse.addToPlanById(targetTid, targetName)
                        }
                    }

                    FButton {
                        compact: true
                        text: qsTr("收起")
                        onClicked: {
                            root.expandedBpcTid = 0
                            root.expandedBpcName = ""
                            root.expandedBpcBreakdown = null
                        }
                    }
                }

                // 可排序拆料表头
                Row {
                    Layout.fillWidth: true
                    height: Math.round(22 * Theme.fontScale)
                    readonly property int fixedW: Math.round(360 * Theme.fontScale)
                    readonly property int nameW: Math.max(120, width - fixedW)

                    Repeater {
                        model: [
                            { key: "name", label: qsTr("材料名称"), w: -1, align: Text.AlignLeft },
                            { key: "required_qty", label: qsTr("需求量"), w: Math.round(72 * Theme.fontScale), align: Text.AlignRight },
                            { key: "in_hangar_qty", label: qsTr("机库库存"), w: Math.round(72 * Theme.fontScale), align: Text.AlignRight },
                            { key: "missing_qty", label: qsTr("缺口数量"), w: Math.round(72 * Theme.fontScale), align: Text.AlignRight },
                            { key: "unit_price", label: qsTr("单价"), w: Math.round(72 * Theme.fontScale), align: Text.AlignRight },
                            { key: "missing_cost", label: qsTr("缺口成本"), w: Math.round(72 * Theme.fontScale), align: Text.AlignRight }
                        ]

                        Item {
                            required property var modelData
                            width: modelData.w < 0 ? parent.nameW : modelData.w
                            height: parent.height

                            Text {
                                anchors.fill: parent
                                text: modelData.label + root.bpcSortIndicator(modelData.key)
                                color: root.bpcSortKey === modelData.key ? Theme.primary : Theme.textSecondary
                                font.family: Theme.fontFamily
                                font.pixelSize: root.fntSmall
                                font.bold: root.bpcSortKey === modelData.key
                                horizontalAlignment: modelData.align
                                verticalAlignment: Text.AlignVCenter
                                elide: Text.ElideRight
                            }

                            MouseArea {
                                anchors.fill: parent
                                cursorShape: Qt.PointingHandCursor
                                onClicked: root.toggleBpcSort(modelData.key)
                            }
                        }
                    }
                }

                ListView {
                    id: bpcMatList
                    Layout.fillWidth: true
                    Layout.preferredHeight: Math.min(Math.round(130 * Theme.fontScale), Math.max(Math.round(24 * Theme.fontScale), count * Math.round(24 * Theme.fontScale)))
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    model: root._sortedBpcMaterials
                    ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                    delegate: Rectangle {
                        required property var modelData
                        required property int index
                        readonly property double missingQty: Number(modelData.missing_qty || 0)
                        width: bpcMatList.width
                        height: Math.round(24 * Theme.fontScale)
                        color: index % 2 === 1 ? Theme.bgDark : Theme.bgSurface

                        Row {
                            anchors.fill: parent
                            readonly property int fixedW: Math.round(360 * Theme.fontScale)
                            readonly property int nameW: Math.max(120, width - fixedW)
                            Text { width: parent.nameW; height: parent.height; text: String(modelData.name || modelData.type_id || "—"); color: Theme.textPrimary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight }
                            Text { width: Math.round(72 * Theme.fontScale); height: parent.height; text: String(modelData.required_qty !== undefined ? modelData.required_qty : "—"); color: Theme.textPrimary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                            Text { width: Math.round(72 * Theme.fontScale); height: parent.height; text: String(modelData.in_hangar_qty !== undefined ? modelData.in_hangar_qty : "0"); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                            Text { width: Math.round(72 * Theme.fontScale); height: parent.height; text: String(modelData.missing_qty !== undefined ? modelData.missing_qty : "0"); color: missingQty > 0 ? Theme.accentRed : Theme.accentGreen; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: missingQty > 0; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                            Text { width: Math.round(72 * Theme.fontScale); height: parent.height; text: root._fmtIsk(modelData.unit_price); color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                            Text { width: Math.round(72 * Theme.fontScale); height: parent.height; text: root._fmtIsk(modelData.missing_cost); color: missingQty > 0 ? Theme.accentOrange : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                        }
                    }
                }

                Text {
                    visible: bpcMatList.count === 0
                    Layout.fillWidth: true
                    text: qsTr("暂无该蓝图 BOM 拆料数据（请先同步蓝图与市场数据）。")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                }
            }
        }
    }

    // 统一右键菜单（禁止 delegate 内 TapHandler）
    FMenu {
        id: lpRowMenu
        property int targetTid: 0
        property string targetName: ""
        property bool targetIsBpc: false
        property string targetCorp: ""
        readonly property bool targetWatched: root._isWatched(lpRowMenu.targetTid)

        FMenuItem {
            text: qsTr("看 K 线")
            onTriggered: {
                if (root.pulse && lpRowMenu.targetTid > 0) {
                    if (typeof root.pulse.selectKlineItem === "function")
                        root.pulse.selectKlineItem(lpRowMenu.targetTid)
                    root.openItemKline(lpRowMenu.targetTid, lpRowMenu.targetName)
                }
            }
        }
        FMenuItem {
            text: lpRowMenu.targetWatched ? qsTr("取消关注") : qsTr("加入关注")
            onTriggered: {
                if (root.pulse && lpRowMenu.targetTid > 0) {
                    if (typeof root.pulse.toggleWatchlistById === "function")
                        root.pulse.toggleWatchlistById(lpRowMenu.targetTid, lpRowMenu.targetName)
                    else if (typeof root.pulse.addToWatchlistById === "function")
                        root.pulse.addToWatchlistById(lpRowMenu.targetTid, lpRowMenu.targetName)
                }
            }
        }
        FMenuItem {
            text: qsTr("+计划")
            onTriggered: {
                if (root.pulse && lpRowMenu.targetTid > 0 && typeof root.pulse.addToPlanById === "function")
                    root.pulse.addToPlanById(lpRowMenu.targetTid, lpRowMenu.targetName)
            }
        }
        FMenuItem {
            text: qsTr("复制 Multibuy")
            onTriggered: {
                if (root.pulse && lpRowMenu.targetTid > 0 && typeof root.pulse.copyMultibuyById === "function")
                    root.pulse.copyMultibuyById(lpRowMenu.targetTid, 1)
            }
        }
        FMenuSeparator {
            visible: lpRowMenu.targetIsBpc || lpRowMenu.targetCorp !== ""
        }
        FMenuItem {
            visible: lpRowMenu.targetIsBpc
            text: qsTr("拆料看缺口")
            onTriggered: root._openBpcBreakdown(lpRowMenu.targetTid, lpRowMenu.targetName)
        }
        FMenuItem {
            visible: lpRowMenu.targetCorp !== ""
            text: root._isFavCorp(lpRowMenu.targetCorp) ? qsTr("取消收藏该军团") : qsTr("★ 收藏该军团")
            onTriggered: root._toggleFavCorp(lpRowMenu.targetCorp)
        }
        FMenuSeparator {}
        FMenuItem {
            text: qsTr("问 AI")
            onTriggered: {
                if (root.pulse && lpRowMenu.targetTid > 0 && typeof root.pulse.askAiMover === "function")
                    root.pulse.askAiMover(lpRowMenu.targetTid, lpRowMenu.targetName)
            }
        }
    }
}
