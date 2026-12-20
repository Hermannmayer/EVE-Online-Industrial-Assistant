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

    readonly property var _filteredList: {
        if (!root.pulse || !root.pulse.filteredMovers)
            return []
        const fm = root.pulse.filteredMovers
        if (root.moverTab === 1) return fm.losers || []
        if (root.moverTab === 2) return fm.spread_expanders || []
        return fm.gainers || []
    }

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
            title: qsTr("高流动性异动榜（≤20 条）")

            ColumnLayout {
                anchors.fill: parent
                spacing: Math.round(4 * Theme.fontScale)

                Text {
                    Layout.fillWidth: true
                    text: qsTr("近3日放量异动（日成交额 ≥ 2亿 ISK，已过滤冷门杂货；点行或「K线」看走势）")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                    elide: Text.ElideRight
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Math.round(4 * Theme.fontScale)

                    Repeater {
                        model: [qsTr("放量上涨"), qsTr("放量下跌"), qsTr("剪刀差扩张")]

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

                    Text {
                        width: root._nameW(parent.width, Math.round(350 * Theme.fontScale))
                        height: parent.height
                        text: qsTr("物品")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: root.fntSmall
                        verticalAlignment: Text.AlignVCenter
                    }
                    Text {
                        width: Math.round(80 * Theme.fontScale)
                        height: parent.height
                        text: qsTr("现价")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: root.fntSmall
                        horizontalAlignment: Text.AlignRight
                        verticalAlignment: Text.AlignVCenter
                    }
                    Text {
                        width: Math.round(70 * Theme.fontScale)
                        height: parent.height
                        text: root.moverTab === 2 ? qsTr("价差") : qsTr("涨跌")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: root.fntSmall
                        horizontalAlignment: Text.AlignRight
                        verticalAlignment: Text.AlignVCenter
                    }
                    Text {
                        width: Math.round(62 * Theme.fontScale)
                        height: parent.height
                        text: qsTr("量比")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: root.fntSmall
                        horizontalAlignment: Text.AlignRight
                        verticalAlignment: Text.AlignVCenter
                    }
                    Text {
                        width: Math.round(138 * Theme.fontScale)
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
                            width: filteredList.width
                            height: root.rowH
                            color: index % 2 === 1 ? Theme.bgDark : Theme.bgSurface

                            Row {
                                anchors.fill: parent

                                Text {
                                    width: root._nameW(parent.width, Math.round(350 * Theme.fontScale))
                                    height: parent.height
                                    text: itemName
                                    color: Theme.textPrimary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: root.fntBase
                                    verticalAlignment: Text.AlignVCenter
                                    elide: Text.ElideRight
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
                                    width: Math.round(138 * Theme.fontScale)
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
                                        readonly property bool isWatched: !!(root.pulse && root.pulse.watchedIds && itemTid > 0 && root.pulse.watchedIds.indexOf(itemTid) >= 0)
                                        anchors.verticalCenter: parent.verticalCenter
                                        compact: true
                                        text: isWatched ? qsTr("已关注") : qsTr("+关注")
                                        contentItem: Text {
                                            text: parent.isWatched ? qsTr("已关注") : qsTr("+关注")
                                            color: parent.isWatched ? Theme.accentGreen : Theme.textPrimary
                                            font.family: Theme.fontFamily
                                            font.pixelSize: root.fntSmall
                                            font.bold: parent.isWatched
                                            horizontalAlignment: Text.AlignHCenter
                                            verticalAlignment: Text.AlignVCenter
                                        }
                                        onClicked: {
                                            if (root.pulse && itemTid > 0) {
                                                if (typeof root.pulse.addToWatchlistById === "function")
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
                        anchors.left: parent.left
                        anchors.top: parent.top
                        anchors.bottom: parent.bottom
                        anchors.right: parent.right
                        anchors.rightMargin: Math.round(142 * Theme.fontScale)
                        owner: filteredList
                        rowHeight: root.rowH
                        cursorShape: Qt.PointingHandCursor
                        onRowClicked: (row) => {
                            const arr = root._filteredList
                            if (row >= 0 && row < arr.length && root.pulse)
                                root.pulse.openItemById(arr[row].typeId, arr[row].name)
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
            title: qsTr("我的产线 / 机库受影响物料")

            ColumnLayout {
                anchors.fill: parent
                spacing: Math.round(4 * Theme.fontScale)

                Text {
                    Layout.fillWidth: true
                    text: qsTr("你当前机库库存与活跃制造计划中，近7日涨跌 ≥ 3% 的受影响物料（估算金额变化）")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                    elide: Text.ElideRight
                }

                Row {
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

                    ListView {
                        id: alertList
                        anchors.fill: parent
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
                        visible: alertList.count === 0
                        text: qsTr("当前产线/机库无受波动影响的物料")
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
