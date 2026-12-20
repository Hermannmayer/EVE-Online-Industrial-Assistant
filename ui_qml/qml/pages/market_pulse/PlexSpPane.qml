import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../components"

/* PLEX · 脑浆 · 技能点（SP）独立视图（自 MarketPulsePane.qml 拆出以支持按需懒加载）。 */
ColumnLayout {
    id: root

    property var pulse: typeof pulseBridge !== "undefined" ? pulseBridge
                      : (typeof bridge !== "undefined" ? bridge : null)
    property var tokenColorFn: null
    property int pad: Theme.spacingSm
    property int fntBase: Math.round(12 * Theme.fontScale)
    property int fntSmall: Math.round(11 * Theme.fontScale)
    property int rowH: Math.max(24, Math.round(12 * Theme.fontScale) + 12)
    property real viewportHeight: Math.round(640 * Theme.fontScale)

    property string lpChartMode: "plex"   // "plex" | "brain"
    property int lpChartHeight: Math.round(360 * Theme.fontScale)
    property bool lpChartExpanded: false
    property string spRemapMode: "mapped"     // "mapped" | "balanced"
    property int spImplantBonus: 4            // 0 | 3 | 4 | 5
    property int spBiologyLevel: 5            // 0..5
    property string spTier: "5to50m"          // "lt5m" | "5to50m" | "50to80m" | "gt80m"
    property int spMonthlyPlex: (root.pulse && root.pulse.spMonthlyPlex !== undefined)
                                ? Number(root.pulse.spMonthlyPlex) : 500

    property string spSortKey: "iskPer10kSp"
    property bool spSortDesc: false

    readonly property var _trainingProfile: (root.pulse && root.pulse.barometer && root.pulse.barometer.trainingProfile)
                                            ? root.pulse.barometer.trainingProfile : null

    function _tokenColor(token) {
        if (root.tokenColorFn)
            return root.tokenColorFn(token)
        switch (token) {
        case "PRIMARY": return Theme.primary
        case "ACCENT_GREEN": return Theme.accentGreen
        case "ACCENT_RED": return Theme.accentRed
        case "ACCENT_YELLOW": return Theme.accentYellow
        case "ACCENT_ORANGE": return Theme.accentOrange
        case "ACCENT_PURPLE": return Theme.accentPurple
        case "ACCENT_CYAN": return Theme.accentCyan
        case "TEXT_BRIGHT": return Theme.textBright
        default: return Theme.textSecondary
        }
    }

    function _commitSpProfile() {
        if (root.pulse && typeof root.pulse.setSpProfile === "function")
            root.pulse.setSpProfile(root.spRemapMode, root.spImplantBonus, root.spBiologyLevel, root.spTier)
    }

    function toggleSpSort(key) {
        if (root.spSortKey === key) root.spSortDesc = !root.spSortDesc
        else { root.spSortKey = key; root.spSortDesc = (key === "spGain") }
    }

    function spSortArrow(key) {
        return root.spSortKey === key ? (root.spSortDesc ? " ▼" : " ▲") : ""
    }

    readonly property var sortedSpCostTable: {
        const raw = (root.pulse && root.pulse.barometer && root.pulse.barometer.spCostTable)
                    ? root.pulse.barometer.spCostTable : []
        const out = []
        for (let i = 0; i < raw.length; ++i) out.push(raw[i])
        const sk = root.spSortKey
        const desc = root.spSortDesc
        out.sort(function(a, b) {
            if (sk === "method") {
                const sa = String(a.method || "")
                const sb = String(b.method || "")
                return desc ? sb.localeCompare(sa) : sa.localeCompare(sb)
            }
            const parseNum = function(row, k) {
                const rawVal = row ? row[k] : undefined
                if (rawVal === undefined || rawVal === null || rawVal === "" || rawVal === "—")
                    return NaN
                const n = Number(rawVal)
                return isNaN(n) ? NaN : n
            }
            const va = parseNum(a, sk)
            const vb = parseNum(b, sk)
            const aBad = isNaN(va)
            const bBad = isNaN(vb)
            if (aBad && bBad) return 0
            if (aBad) return 1
            if (bBad) return -1
            return desc ? (vb - va) : (va - vb)
        })
        return out
    }

    spacing: root.pad

    Rectangle {
        objectName: "lpBrainGuidanceBanner"
        Layout.fillWidth: true
        implicitHeight: lpGuideText.implicitHeight + Math.round(10 * Theme.fontScale)
        radius: Theme.radiusSmall
        color: Theme.bgSurfaceLight
        border.width: 1
        border.color: Theme.border

        Text {
            id: lpGuideText
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            anchors.leftMargin: root.pad
            anchors.rightMargin: root.pad
            text: qsTr("PLEX 月卡、技能提取/注入盈亏与 SP 获取成本对比。")
            color: Theme.textSecondary
            font.family: Theme.fontFamily
            font.pixelSize: root.fntSmall
            wrapMode: Text.WordWrap
        }
    }

    // 顶部 4 张晴雨表卡片：PLEX & 月卡 / 技能提取器 / 大型技能注入器 / 技能农场月净盈亏
    RowLayout {
        Layout.fillWidth: true
        spacing: root.pad

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: Math.round(106 * Theme.fontScale)
            radius: Theme.radius
            color: Theme.bgSurface
            border.width: 1
            border.color: Theme.border
            clip: true

            ColumnLayout {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: parent.top
                anchors.margins: root.pad
                spacing: 3

                Text {
                    Layout.fillWidth: true
                    text: qsTr("PLEX 全服现价 & 500 PLEX 月卡成本")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                    elide: Text.ElideRight
                }
                Text {
                    Layout.fillWidth: true
                    text: root.pulse && root.pulse.barometer ? (root.pulse.barometer.plexPriceText || "—") : "—"
                    color: Theme.textBright
                    font.family: Theme.fontFamily
                    font.pixelSize: Math.round(18 * Theme.fontScale)
                    font.bold: true
                    elide: Text.ElideRight
                }
                Text {
                    Layout.fillWidth: true
                    text: qsTr("月卡 500 PLEX：%1").arg(root.pulse && root.pulse.barometer ? (root.pulse.barometer.omegaMonthlyText || "—") : "—")
                    color: Theme.textPrimary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                    elide: Text.ElideRight
                }
                Text {
                    Layout.fillWidth: true
                    text: {
                        const b = root.pulse ? root.pulse.barometer : null
                        const c7 = b ? (b.plexChg7Text || "—") : "—"
                        const p90 = b ? (b.plexPct90dText || "—") : "—"
                        const p365 = b ? (b.plexPct365dText || "—") : "—"
                        return qsTr("7日: %1 · 90日分位 %2 · 年分位 %3").arg(c7).arg(p90).arg(p365)
                    }
                    color: root._tokenColor(root.pulse && root.pulse.barometer ? root.pulse.barometer.plexChg7Token : "")
                    font.family: Theme.fontFamily
                    font.pixelSize: Math.max(9, root.fntSmall - 1)
                    elide: Text.ElideRight
                }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: Math.round(106 * Theme.fontScale)
            radius: Theme.radius
            color: Theme.bgSurface
            border.width: 1
            border.color: Theme.border
            clip: true

            ColumnLayout {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: parent.top
                anchors.margins: root.pad
                spacing: 3

                Text {
                    Layout.fillWidth: true
                    text: qsTr("技能提取器（脑抽）")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                    elide: Text.ElideRight
                }
                Text {
                    Layout.fillWidth: true
                    text: root.pulse && root.pulse.barometer ? (root.pulse.barometer.extractorPriceText || "—") : "—"
                    color: Theme.textPrimary
                    font.family: Theme.fontFamily
                    font.pixelSize: Math.round(18 * Theme.fontScale)
                    font.bold: true
                    elide: Text.ElideRight
                }
                Text {
                    Layout.fillWidth: true
                    text: qsTr("7日: %1").arg(root.pulse && root.pulse.barometer ? (root.pulse.barometer.extractorChg7Text || "—") : "—")
                    color: root._tokenColor(root.pulse && root.pulse.barometer ? root.pulse.barometer.extractorChg7Token : "")
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                    elide: Text.ElideRight
                }
                Text {
                    Layout.fillWidth: true
                    text: qsTr("Jita 成交均价")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: Math.round(106 * Theme.fontScale)
            radius: Theme.radius
            color: Theme.bgSurface
            border.width: 1
            border.color: Theme.border
            clip: true

            ColumnLayout {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: parent.top
                anchors.margins: root.pad
                spacing: 3

                Text {
                    Layout.fillWidth: true
                    text: qsTr("大型技能注入器（脑浆）")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                    elide: Text.ElideRight
                }
                Text {
                    Layout.fillWidth: true
                    text: root.pulse && root.pulse.barometer ? (root.pulse.barometer.injectorPriceText || "—") : "—"
                    color: Theme.textPrimary
                    font.family: Theme.fontFamily
                    font.pixelSize: Math.round(18 * Theme.fontScale)
                    font.bold: true
                    elide: Text.ElideRight
                }
                Text {
                    Layout.fillWidth: true
                    text: qsTr("7日: %1").arg(root.pulse && root.pulse.barometer ? (root.pulse.barometer.injectorChg7Text || "—") : "—")
                    color: root._tokenColor(root.pulse && root.pulse.barometer ? root.pulse.barometer.injectorChg7Token : "")
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                    elide: Text.ElideRight
                }
                Text {
                    Layout.fillWidth: true
                    text: qsTr("Jita 成交均价")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: Math.round(112 * Theme.fontScale)
            radius: Theme.radius
            color: Theme.bgSurface
            border.width: 1
            border.color: Theme.border
            clip: true

            ColumnLayout {
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.top: parent.top
                anchors.margins: root.pad
                spacing: 3

                Text {
                    Layout.fillWidth: true
                    text: qsTr("单号单月拔脑毛利 & 盈亏平衡 PLEX")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                    elide: Text.ElideRight
                }
                Text {
                    Layout.fillWidth: true
                    text: {
                        const b = root.pulse ? root.pulse.barometer : null
                        if (!b) return "—"
                        return b.singleSlotMonthlyGrossText || b.netYieldText || "—"
                    }
                    color: {
                        const b = root.pulse ? root.pulse.barometer : null
                        if (!b) return Theme.textSecondary
                        return root._tokenColor(b.singleSlotMonthlyGrossToken || b.netYieldToken || "")
                    }
                    font.family: Theme.fontFamily
                    font.pixelSize: Math.round(18 * Theme.fontScale)
                    font.bold: true
                    elide: Text.ElideRight
                }
                Text {
                    Layout.fillWidth: true
                    text: qsTr("单管扣税净利：%1").arg(root.pulse && root.pulse.barometer ? (root.pulse.barometer.netYieldText || "—") : "—")
                    color: root._tokenColor(root.pulse && root.pulse.barometer ? root.pulse.barometer.netYieldToken : "")
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                    elide: Text.ElideRight
                }
                Text {
                    Layout.fillWidth: true
                    text: qsTr("单月盈亏平衡 PLEX：%1")
                          .arg(root.pulse && root.pulse.barometer ? (root.pulse.barometer.breakevenPlexText || "—") : "—")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: Math.max(9, root.fntSmall - 1)
                    elide: Text.ElideRight
                }
            }
        }
    }

    // 计价口径说明 + 会计学税率快捷条
    Rectangle {
        objectName: "spPriceBasisTaxBar"
        Layout.fillWidth: true
        implicitHeight: Math.round(32 * Theme.fontScale)
        radius: Theme.radiusSmall
        color: Theme.bgSurfaceLight
        border.width: 1
        border.color: Theme.border

        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: root.pad
            anchors.rightMargin: root.pad
            spacing: Math.round(8 * Theme.fontScale)

            Text {
                Layout.fillWidth: true
                text: (root.pulse && root.pulse.barometer && root.pulse.barometer.priceBasisText)
                      ? root.pulse.barometer.priceBasisText
                      : qsTr("脑抽/脑浆按吉他均价 · 可调会计学等级")
                color: Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: root.fntSmall
                elide: Text.ElideRight
            }

            Text {
                text: qsTr("会计学税率：")
                color: Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: root.fntSmall
            }

            Repeater {
                model: [0, 4, 5]

                FButton {
                    required property int modelData
                    objectName: "taxAccountingBtn_Lv" + modelData
                    compact: true
                    primary: (root.pulse && root.pulse.taxAccountingLevel !== undefined
                              ? Number(root.pulse.taxAccountingLevel) : 5) === modelData
                    text: qsTr("会计学 Lv%1").arg(modelData)
                    onClicked: {
                        if (root.pulse && typeof root.pulse.setTaxSkills === "function") {
                            const brokerLv = (root.pulse.taxBrokerLevel !== undefined) ? Number(root.pulse.taxBrokerLevel) : 5
                            root.pulse.setTaxSkills(modelData, brokerLv)
                        }
                    }
                }
            }
        }
    }

    // 我的 PLEX / 脑抽 / 脑浆 持仓成本与市价浮盈对比
    FPanel {
        id: spHoldingsPanel
        objectName: "spHoldingsPanel"
        Layout.fillWidth: true
        implicitHeight: spHoldingsCol.implicitHeight + Math.round(38 * Theme.fontScale)
        title: qsTr("我的持仓成本 vs 市场现价")
        readonly property var hData: (root.pulse && root.pulse.spHoldings) ? root.pulse.spHoldings : ({})

        function _commitHoldings() {
            if (!root.pulse || typeof root.pulse.setSpHoldings !== "function")
                return
            root.pulse.setSpHoldings(
                parseInt(plexQtyIn.text) || 0,
                parseFloat(plexCostIn.text) || 0,
                parseInt(extQtyIn.text) || 0,
                parseFloat(extCostIn.text) || 0,
                parseInt(injQtyIn.text) || 0,
                parseFloat(injCostIn.text) || 0
            )
        }

        function _syncHoldingsFields() {
            const h = spHoldingsPanel.hData || ({})
            if (!plexQtyIn.activeFocus) plexQtyIn.text = String(h.plexQty || 0)
            if (!plexCostIn.activeFocus) plexCostIn.text = (h.plexCost > 0) ? String(Math.round(h.plexCost)) : ""
            if (!extQtyIn.activeFocus) extQtyIn.text = String(h.extQty || 0)
            if (!extCostIn.activeFocus) extCostIn.text = (h.extCost > 0) ? String(Math.round(h.extCost)) : ""
            if (!injQtyIn.activeFocus) injQtyIn.text = String(h.injQty || 0)
            if (!injCostIn.activeFocus) injCostIn.text = (h.injCost > 0) ? String(Math.round(h.injCost)) : ""
        }

        Component.onCompleted: spHoldingsPanel._syncHoldingsFields()

        Connections {
            target: root.pulse
            ignoreUnknownSignals: true
            function onBarometerChanged() {
                spHoldingsPanel._syncHoldingsFields()
            }
        }

        ColumnLayout {
            id: spHoldingsCol
            anchors.fill: parent
            spacing: Math.round(6 * Theme.fontScale)

            RowLayout {
                Layout.fillWidth: true
                spacing: Math.round(8 * Theme.fontScale)

                Text {
                    text: qsTr("合计扣税浮盈/亏：")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                }
                Text {
                    text: spHoldingsPanel.hData.totalPnlText || "—"
                    color: root._tokenColor(spHoldingsPanel.hData.totalPnlToken || "")
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntBase
                    font.bold: true
                }
                Text {
                    visible: !!(root.pulse && root.pulse.barometer && root.pulse.barometer.plexRange365dText && root.pulse.barometer.plexRange365dText !== "—")
                    text: qsTr("· PLEX 年内区间：%1").arg(root.pulse && root.pulse.barometer ? (root.pulse.barometer.plexRange365dText || "—") : "—")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                }
                Item { Layout.fillWidth: true }
                FButton {
                    objectName: "loadSpHoldingsBtn"
                    compact: true
                    text: qsTr("从机库读取持仓")
                    onClicked: if (root.pulse && typeof root.pulse.loadSpHoldingsFromAssets === "function")
                        root.pulse.loadSpHoldingsFromAssets()
                }
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: Math.round(8 * Theme.fontScale)

                // PLEX
                Rectangle {
                    id: plexCard
                    Layout.fillWidth: true
                    implicitHeight: Math.round(54 * Theme.fontScale)
                    radius: Theme.radiusSmall
                    color: Theme.bgDark
                    border.width: 1
                    border.color: Theme.border
                    readonly property var r0: (spHoldingsPanel.hData.rows && spHoldingsPanel.hData.rows.length > 0) ? spHoldingsPanel.hData.rows[0] : ({})

                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: Math.round(5 * Theme.fontScale)
                        spacing: 2
                        RowLayout {
                            Layout.fillWidth: true
                            Text { text: qsTr("PLEX"); color: Theme.textBright; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: true }
                            Item { Layout.fillWidth: true }
                            Text { text: (plexCard.r0.pnlTotalText || "—") + " (" + (plexCard.r0.pnlPctText || "—") + ")"; color: root._tokenColor(plexCard.r0.pnlToken || ""); font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: true }
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 4
                            Text { text: qsTr("量"); color: Theme.textSecondary; font.pixelSize: root.fntSmall }
                            TextField {
                                id: plexQtyIn
                                Layout.preferredWidth: Math.round(62 * Theme.fontScale)
                                implicitHeight: Math.round(22 * Theme.fontScale)
                                font.pixelSize: root.fntSmall
                                color: Theme.textPrimary
                                background: Rectangle { color: Theme.bgSurface; border.color: Theme.border; radius: 3 }
                                onEditingFinished: spHoldingsPanel._commitHoldings()
                            }
                            Text { text: qsTr("均价"); color: Theme.textSecondary; font.pixelSize: root.fntSmall }
                            TextField {
                                id: plexCostIn
                                Layout.fillWidth: true
                                implicitHeight: Math.round(22 * Theme.fontScale)
                                font.pixelSize: root.fntSmall
                                color: Theme.textPrimary
                                placeholderText: qsTr("ISK")
                                background: Rectangle { color: Theme.bgSurface; border.color: Theme.border; radius: 3 }
                                onEditingFinished: spHoldingsPanel._commitHoldings()
                            }
                        }
                    }
                }

                // 技能提取器
                Rectangle {
                    id: extCard
                    Layout.fillWidth: true
                    implicitHeight: Math.round(54 * Theme.fontScale)
                    radius: Theme.radiusSmall
                    color: Theme.bgDark
                    border.width: 1
                    border.color: Theme.border
                    readonly property var r1: (spHoldingsPanel.hData.rows && spHoldingsPanel.hData.rows.length > 1) ? spHoldingsPanel.hData.rows[1] : ({})

                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: Math.round(5 * Theme.fontScale)
                        spacing: 2
                        RowLayout {
                            Layout.fillWidth: true
                            Text { text: qsTr("技能提取器"); color: Theme.textBright; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: true }
                            Item { Layout.fillWidth: true }
                            Text { text: (extCard.r1.pnlTotalText || "—") + " (" + (extCard.r1.pnlPctText || "—") + ")"; color: root._tokenColor(extCard.r1.pnlToken || ""); font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: true }
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 4
                            Text { text: qsTr("量"); color: Theme.textSecondary; font.pixelSize: root.fntSmall }
                            TextField {
                                id: extQtyIn
                                Layout.preferredWidth: Math.round(54 * Theme.fontScale)
                                implicitHeight: Math.round(22 * Theme.fontScale)
                                font.pixelSize: root.fntSmall
                                color: Theme.textPrimary
                                background: Rectangle { color: Theme.bgSurface; border.color: Theme.border; radius: 3 }
                                onEditingFinished: spHoldingsPanel._commitHoldings()
                            }
                            Text { text: qsTr("均价"); color: Theme.textSecondary; font.pixelSize: root.fntSmall }
                            TextField {
                                id: extCostIn
                                Layout.fillWidth: true
                                implicitHeight: Math.round(22 * Theme.fontScale)
                                font.pixelSize: root.fntSmall
                                color: Theme.textPrimary
                                placeholderText: qsTr("ISK")
                                background: Rectangle { color: Theme.bgSurface; border.color: Theme.border; radius: 3 }
                                onEditingFinished: spHoldingsPanel._commitHoldings()
                            }
                        }
                    }
                }

                // 大型技能注入器
                Rectangle {
                    id: injCard
                    Layout.fillWidth: true
                    implicitHeight: Math.round(54 * Theme.fontScale)
                    radius: Theme.radiusSmall
                    color: Theme.bgDark
                    border.width: 1
                    border.color: Theme.border
                    readonly property var r2: (spHoldingsPanel.hData.rows && spHoldingsPanel.hData.rows.length > 2) ? spHoldingsPanel.hData.rows[2] : ({})

                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: Math.round(5 * Theme.fontScale)
                        spacing: 2
                        RowLayout {
                            Layout.fillWidth: true
                            Text { text: qsTr("大型技能注入器"); color: Theme.textBright; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: true }
                            Item { Layout.fillWidth: true }
                            Text { text: (injCard.r2.pnlTotalText || "—") + " (" + (injCard.r2.pnlPctText || "—") + ")"; color: root._tokenColor(injCard.r2.pnlToken || ""); font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: true }
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 4
                            Text { text: qsTr("量"); color: Theme.textSecondary; font.pixelSize: root.fntSmall }
                            TextField {
                                id: injQtyIn
                                Layout.preferredWidth: Math.round(54 * Theme.fontScale)
                                implicitHeight: Math.round(22 * Theme.fontScale)
                                font.pixelSize: root.fntSmall
                                color: Theme.textPrimary
                                background: Rectangle { color: Theme.bgSurface; border.color: Theme.border; radius: 3 }
                                onEditingFinished: spHoldingsPanel._commitHoldings()
                            }
                            Text { text: qsTr("均价"); color: Theme.textSecondary; font.pixelSize: root.fntSmall }
                            TextField {
                                id: injCostIn
                                Layout.fillWidth: true
                                implicitHeight: Math.round(22 * Theme.fontScale)
                                font.pixelSize: root.fntSmall
                                color: Theme.textPrimary
                                placeholderText: qsTr("ISK")
                                background: Rectangle { color: Theme.bgSurface; border.color: Theme.border; radius: 3 }
                                onEditingFinished: spHoldingsPanel._commitHoldings()
                            }
                        }
                    }
                }
            }
        }
    }

    FChartStage {
        Layout.fillWidth: true
        stageHeight: root.lpChartExpanded
                     ? Math.max(Math.round(520 * Theme.fontScale), Math.round(root.viewportHeight * 0.85))
                     : root.lpChartHeight
        minHeight: Math.round(280 * Theme.fontScale)
        maxHeight: Math.max(Math.round(640 * Theme.fontScale), Math.round(root.viewportHeight * 0.92))
        resizable: true
        expanded: root.lpChartExpanded
        onHeightEdited: (h) => {
            root.lpChartExpanded = false
            root.lpChartHeight = h
        }
        onExpandRequested: root.lpChartExpanded = true
        onCollapseRequested: root.lpChartExpanded = false
        title: root.lpChartMode === "brain"
               ? qsTr("脑浆提取扣税净利走势")
               : qsTr("PLEX 日K线走势")
        note: root.pulse && root.pulse.barometer ? (root.pulse.barometer.note || "") : ""

        ColumnLayout {
            anchors.fill: parent
            spacing: Math.round(4 * Theme.fontScale)

            RowLayout {
                Layout.fillWidth: true
                spacing: Math.round(4 * Theme.fontScale)

                FButton {
                    compact: true
                    primary: root.lpChartMode === "plex"
                    text: qsTr("PLEX 日K线")
                    onClicked: root.lpChartMode = "plex"
                }
                FButton {
                    compact: true
                    primary: root.lpChartMode === "brain"
                    text: qsTr("脑浆利润走势")
                    onClicked: root.lpChartMode = "brain"
                }

                Row {
                    visible: root.lpChartMode === "brain"
                    spacing: Math.round(3 * Theme.fontScale)
                    Repeater {
                        model: [
                            { key: "tube", label: qsTr("单管净利") },
                            { key: "monthly_gross", label: qsTr("月毛利") },
                            { key: "monthly_net", label: qsTr("月净利(含月卡)") }
                        ]
                        FButton {
                            required property var modelData
                            compact: true
                            primary: (root.pulse ? root.pulse.brainChartMode : "tube") === modelData.key
                            text: modelData.label
                            onClicked: if (root.pulse && typeof root.pulse.setBrainChartMode === "function")
                                root.pulse.setBrainChartMode(modelData.key)
                        }
                    }
                    Repeater {
                        model: [1, 3, 5, 10]
                        FButton {
                            required property int modelData
                            visible: (root.pulse ? root.pulse.brainChartMode : "tube") !== "tube"
                            compact: true
                            primary: (root.pulse ? root.pulse.spCharCount : 1) === modelData
                            text: qsTr("%1号").arg(modelData)
                            onClicked: if (root.pulse && typeof root.pulse.setSpCharCount === "function")
                                root.pulse.setSpCharCount(modelData)
                        }
                    }
                }

                Item { width: Math.round(6 * Theme.fontScale) }

                Repeater {
                    model: [
                        { days: 90, label: qsTr("近 90 天") },
                        { days: 180, label: qsTr("近 180 天") },
                        { days: 365, label: qsTr("近 1 年 (365天)") }
                    ]

                    FButton {
                        required property var modelData
                        objectName: "barometerRange_" + modelData.days
                        compact: true
                        primary: (root.pulse ? root.pulse.barometerDays : 365) === modelData.days
                        text: modelData.label
                        onClicked: if (root.pulse) root.pulse.setBarometerDays(modelData.days)
                    }
                }

                Item { Layout.fillWidth: true }
            }

            FLineChart {
                Layout.fillWidth: true
                Layout.fillHeight: true
                series: {
                    const b = root.pulse ? root.pulse.barometer : null
                    if (!b) return []
                    if (root.lpChartMode === "brain") {
                        if (b.brainProfitSeries && b.brainProfitSeries.length > 0)
                            return b.brainProfitSeries
                        if (b.brainProfitBars && b.brainProfitBars.length > 0) {
                            const pts = []
                            for (let i = 0; i < b.brainProfitBars.length; ++i)
                                pts.push({ x: i, y: Number(b.brainProfitBars[i] || 0) })
                            return [{ label: qsTr("脑浆净利（ISK）"), color: Theme.accentGreen, points: pts }]
                        }
                        return []
                    }
                    return b.spreadSeries || []
                }
                xLabels: root.pulse && root.pulse.barometer ? (root.pulse.barometer.xLabels || []) : []
                candles: (root.lpChartMode === "plex" && root.pulse && root.pulse.barometer)
                         ? (root.pulse.barometer.plexCandles || []) : []
                dailyBars: []
                relativePct: false
                rebaseToViewport: false
                zoomable: true
                emptyText: qsTr("暂无 PLEX / 脑浆走势数据，请先通过「数据同步」更新")
            }
        }
    }

    // 角色训练配置条（属性分配 / 脑插 / 生物学 / 角色 SP）
    Rectangle {
        objectName: "spProfileConfigBar"
        Layout.fillWidth: true
        implicitHeight: spProfileCol.implicitHeight + 2 * root.pad
        radius: Theme.radiusSmall
        color: Theme.bgSurface
        border.width: 1
        border.color: Theme.border

        ColumnLayout {
            id: spProfileCol
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: root.pad
            spacing: Math.round(6 * Theme.fontScale)

            Flow {
                Layout.fillWidth: true
                spacing: Math.round(8 * Theme.fontScale)

                // 属性分配
                Row {
                    spacing: Math.round(3 * Theme.fontScale)
                    Text {
                        height: Math.round(24 * Theme.fontScale)
                        verticalAlignment: Text.AlignVCenter
                        text: qsTr("属性分配：")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: root.fntSmall
                    }
                    Repeater {
                        model: [
                            { key: "mapped", label: qsTr("专精 27/21") },
                            { key: "balanced", label: qsTr("均衡 20/20") }
                        ]
                        FButton {
                            required property var modelData
                            compact: true
                            primary: root.spRemapMode === modelData.key
                            text: modelData.label
                            onClicked: {
                                root.spRemapMode = modelData.key
                                root._commitSpProfile()
                            }
                        }
                    }
                }

                // 脑插
                Row {
                    spacing: Math.round(3 * Theme.fontScale)
                    Text {
                        height: Math.round(24 * Theme.fontScale)
                        verticalAlignment: Text.AlignVCenter
                        text: qsTr("脑插：")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: root.fntSmall
                    }
                    Repeater {
                        model: [
                            { val: 0, label: qsTr("无") },
                            { val: 3, label: "+3" },
                            { val: 4, label: "+4" },
                            { val: 5, label: "+5" }
                        ]
                        FButton {
                            required property var modelData
                            compact: true
                            primary: root.spImplantBonus === modelData.val
                            text: modelData.label
                            onClicked: {
                                root.spImplantBonus = modelData.val
                                root._commitSpProfile()
                            }
                        }
                    }
                }

                // 生物学
                Row {
                    spacing: Math.round(3 * Theme.fontScale)
                    Text {
                        height: Math.round(24 * Theme.fontScale)
                        verticalAlignment: Text.AlignVCenter
                        text: qsTr("生物学：")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: root.fntSmall
                    }
                    Repeater {
                        model: [0, 1, 2, 3, 4, 5]
                        FButton {
                            required property int modelData
                            compact: true
                            primary: root.spBiologyLevel === modelData
                            text: "Lv" + modelData
                            onClicked: {
                                root.spBiologyLevel = modelData
                                root._commitSpProfile()
                            }
                        }
                    }
                }

                // 角色 SP 档位
                Row {
                    spacing: Math.round(3 * Theme.fontScale)
                    Text {
                        height: Math.round(24 * Theme.fontScale)
                        verticalAlignment: Text.AlignVCenter
                        text: qsTr("角色 SP：")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: root.fntSmall
                    }
                    Repeater {
                        model: [
                            { key: "lt5m", label: "<5M" },
                            { key: "5to50m", label: "5–50M" },
                            { key: "50to80m", label: "50–80M" },
                            { key: "gt80m", label: ">80M" }
                        ]
                        FButton {
                            required property var modelData
                            compact: true
                            primary: root.spTier === modelData.key
                            text: modelData.label
                            onClicked: {
                                root.spTier = modelData.key
                                root._commitSpProfile()
                            }
                        }
                    }
                }
            }

            // 单月订阅成本预设
            RowLayout {
                objectName: "spMonthlyPlexRow"
                Layout.fillWidth: true
                spacing: Math.round(6 * Theme.fontScale)

                Text {
                    height: Math.round(24 * Theme.fontScale)
                    verticalAlignment: Text.AlignVCenter
                    text: qsTr("单月订阅成本：")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                }

                Repeater {
                    model: [
                        { val: 500, label: qsTr("500 PLEX (原价)") },
                        { val: 325, label: qsTr("325 PLEX (年卡折合)") },
                        { val: 200, label: qsTr("200 PLEX (MCT折合)") }
                    ]
                    FButton {
                        required property var modelData
                        objectName: "spMonthlyPlexBtn_" + modelData.val
                        compact: true
                        primary: root.spMonthlyPlex === modelData.val
                        text: modelData.label
                        onClicked: {
                            root.spMonthlyPlex = modelData.val
                            if (root.pulse && typeof root.pulse.setSpMonthlyPlex === "function")
                                root.pulse.setSpMonthlyPlex(modelData.val)
                        }
                    }
                }

                Item { Layout.fillWidth: true }
            }

            // 动态计算结果摘要
            RowLayout {
                Layout.fillWidth: true
                spacing: Math.round(16 * Theme.fontScale)

                Text {
                    text: qsTr("训练速度：%1").arg(root._trainingProfile && root._trainingProfile.spPerHourText ? root._trainingProfile.spPerHourText : "—")
                    color: Theme.textPrimary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                    font.bold: true
                }
                Text {
                    text: qsTr("月产 SP：%1").arg(root._trainingProfile && root._trainingProfile.monthlySpText ? root._trainingProfile.monthlySpText : "—")
                    color: Theme.textPrimary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                    font.bold: true
                }
                Text {
                    text: qsTr("月可提取：%1").arg(root._trainingProfile && root._trainingProfile.monthlyExtractionsText ? root._trainingProfile.monthlyExtractionsText : "—")
                    color: Theme.accentGreen
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                    font.bold: true
                }
                Item { Layout.fillWidth: true }
            }
        }
    }

    // SP 获取成本与加速器对照表（精简 5 列：获取方式 / 获得 SP / 当前市价 / 折合 ISK/万SP / 相比月卡溢价）
    FPanel {
        objectName: "spCostTablePanel"
        Layout.fillWidth: true
        implicitHeight: Math.max(Math.round(140 * Theme.fontScale), spTableCol.implicitHeight + Math.round(38 * Theme.fontScale))
        title: qsTr("SP 获取成本与加速器对照表")

        ColumnLayout {
            id: spTableCol
            anchors.fill: parent
            spacing: 0

            RowLayout {
                Layout.fillWidth: true
                height: root.rowH
                spacing: Math.round(6 * Theme.fontScale)
                clip: true

                Item {
                    Layout.fillWidth: true
                    Layout.minimumWidth: Math.round(180 * Theme.fontScale)
                    Layout.fillHeight: true
                    Text { anchors.fill: parent; text: qsTr("获取方式") + root.spSortArrow("method"); color: root.spSortKey === "method" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: root.spSortKey === "method"; verticalAlignment: Text.AlignVCenter }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.toggleSpSort("method") }
                }
                Item {
                    Layout.preferredWidth: Math.round(92 * Theme.fontScale)
                    Layout.fillHeight: true
                    Text { anchors.fill: parent; text: qsTr("获得 SP") + root.spSortArrow("spGain"); color: root.spSortKey === "spGain" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: root.spSortKey === "spGain"; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.toggleSpSort("spGain") }
                }
                Item {
                    Layout.preferredWidth: Math.round(108 * Theme.fontScale)
                    Layout.fillHeight: true
                    Text { anchors.fill: parent; text: qsTr("当前市价") + root.spSortArrow("unitPrice"); color: root.spSortKey === "unitPrice" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: root.spSortKey === "unitPrice"; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.toggleSpSort("unitPrice") }
                }
                Item {
                    Layout.preferredWidth: Math.round(122 * Theme.fontScale)
                    Layout.fillHeight: true
                    Text { anchors.fill: parent; text: qsTr("折合 ISK/万SP") + root.spSortArrow("iskPer10kSp"); color: root.spSortKey === "iskPer10kSp" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: root.spSortKey === "iskPer10kSp"; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.toggleSpSort("iskPer10kSp") }
                }
                Item {
                    Layout.preferredWidth: Math.round(108 * Theme.fontScale)
                    Layout.fillHeight: true
                    Text { anchors.fill: parent; text: qsTr("相比月卡溢价") + root.spSortArrow("premiumVsOmegaPct"); color: root.spSortKey === "premiumVsOmegaPct" ? Theme.primary : Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: root.spSortKey === "premiumVsOmegaPct"; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.toggleSpSort("premiumVsOmegaPct") }
                }
            }

            Repeater {
                model: root.sortedSpCostTable

                Rectangle {
                    required property var modelData
                    required property int index
                    readonly property bool isRec: modelData.recommended === true
                    Layout.fillWidth: true
                    height: root.rowH
                    color: isRec ? Theme.bgSurfaceLight : (index % 2 === 1 ? Theme.bgDark : Theme.bgSurface)
                    border.width: isRec ? 1 : 0
                    border.color: Theme.accentGreen

                    RowLayout {
                        anchors.fill: parent
                        spacing: Math.round(6 * Theme.fontScale)

                        Item {
                            Layout.fillWidth: true
                            Layout.minimumWidth: Math.round(180 * Theme.fontScale)
                            Layout.fillHeight: true

                            HoverHandler { id: methodHover }
                            ToolTip.visible: methodHover.hovered && (modelData.method || "") !== ""
                            ToolTip.text: (modelData.method || "") + ((modelData.note || "") ? ("\n" + modelData.note) : "")

                            RowLayout {
                                anchors.fill: parent
                                spacing: Math.round(6 * Theme.fontScale)

                                Text {
                                    Layout.fillWidth: true
                                    Layout.fillHeight: true
                                    text: modelData.method || "—"
                                    color: isRec ? Theme.textBright : Theme.textPrimary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: root.fntBase
                                    font.bold: isRec
                                    verticalAlignment: Text.AlignVCenter
                                    elide: Text.ElideRight
                                }

                                Rectangle {
                                    visible: isRec
                                    Layout.alignment: Qt.AlignVCenter
                                    implicitWidth: recBadgeTxt.implicitWidth + Math.round(8 * Theme.fontScale)
                                    implicitHeight: Math.round(18 * Theme.fontScale)
                                    radius: 3
                                    color: Theme.bgDark
                                    border.width: 1
                                    border.color: Theme.accentGreen

                                    Text {
                                        id: recBadgeTxt
                                        anchors.centerIn: parent
                                        text: qsTr("最划算")
                                        color: Theme.accentGreen
                                        font.family: Theme.fontFamily
                                        font.pixelSize: Math.max(9, root.fntSmall - 1)
                                        font.bold: true
                                    }
                                }
                            }
                        }

                        Text { Layout.preferredWidth: Math.round(92 * Theme.fontScale); Layout.fillHeight: true; text: modelData.spGainText || "—"; color: Theme.textSecondary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                        Text { Layout.preferredWidth: Math.round(108 * Theme.fontScale); Layout.fillHeight: true; text: modelData.unitPriceText || modelData.priceText || "—"; color: Theme.textPrimary; font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                        Text { Layout.preferredWidth: Math.round(122 * Theme.fontScale); Layout.fillHeight: true; text: modelData.iskPer10kText || modelData.costPer100kText || "—"; color: Theme.accentGreen; font.family: Theme.fontFamily; font.pixelSize: root.fntBase; font.bold: true; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                        Text { Layout.preferredWidth: Math.round(108 * Theme.fontScale); Layout.fillHeight: true; text: modelData.premiumVsOmegaText || "—"; color: root._tokenColor(modelData.premiumToken || ""); font.family: Theme.fontFamily; font.pixelSize: root.fntSmall; font.bold: isRec; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                    }
                }
            }

            Text {
                Layout.fillWidth: true
                Layout.topMargin: Math.round(6 * Theme.fontScale)
                visible: !(root.pulse && root.pulse.barometer && root.pulse.barometer.spCostTable && root.pulse.barometer.spCostTable.length > 0)
                text: qsTr("暂无 SP 成本数据，请先通过「数据同步」更新")
                color: Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: root.fntSmall
            }
        }
    }
}
