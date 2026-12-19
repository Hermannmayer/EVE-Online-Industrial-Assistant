import QtQuick
import QtQuick.Controls

/* 面板内的紧凑表格 —— 查询页的详情面板与空闲态仪表盘共用。
 *
 * 升级能力：
 * - 每列均享有 `minColW` 保底宽度，窄栏下永不被压成 0px
 * - 总列宽超出面板宽度时自动开启横向滚动条（表头与表体同步横向滚动）
 * - 支持表头列间拖拽调整列宽（鼠标移到列右缘出现左右拉伸光标）
 * - 单元格文字被 `elide` 截断时，悬停自动弹出 Tooltip 展示完整内容
 */
Item {
    id: root
    clip: true

    property var headers: []
    property var rows: []
    property var ratios: []
    property var fitTexts: []
    property string emptyText: ""
    property int minColW: Math.round(52 * Theme.fontScale)
    //: 可选列宽持久化键（非空时自动读写 Theme.uiLayoutGet / uiLayoutSet）
    property string persistKey: ""
    //: 用户拖拽覆写的列宽表（key 为列下标，value 为像素宽）
    property var customWidths: ({})

    function _loadPersistedWidths() {
        if (!persistKey)
            return
        const saved = Theme.uiLayoutGet(persistKey + ".cols", null)
        if (saved && typeof saved === "object")
            customWidths = Object.assign({}, saved)
    }

    function _savePersistedWidths() {
        if (!persistKey)
            return
        Theme.uiLayoutSet(persistKey + ".cols", customWidths)
    }

    function resetColumnWidths() {
        customWidths = ({})
        _savePersistedWidths()
    }

    Component.onCompleted: _loadPersistedWidths()

    readonly property int fntSmall: Math.round(11 * Theme.fontScale)
    readonly property int fntBase: Math.round(12 * Theme.fontScale)
    readonly property int rowH: Math.max(22, fntBase + 11)
    readonly property int headerH: Math.max(20, fntSmall + 10)
    readonly property int padH: Math.round(6 * Theme.fontScale)

    FontMetrics {
        id: cellMetrics
        font.family: Theme.fontFamily
        font.pixelSize: root.fntBase
    }

    readonly property var colWidths: {
        const n = root.headers.length
        if (n === 0)
            return []
        const fit = (root.fitTexts.length === n) ? root.fitTexts : []
        const custom = root.customWidths || ({})
        const ratio = []
        const out = []
        let fixedTotal = 0
        let sum = 0
        for (let i = 0; i < n; ++i) {
            if (custom[i] !== undefined && Number(custom[i]) > 0) {
                const cw = Math.max(root.minColW, Number(custom[i]))
                out.push(cw)
                ratio.push(0)
                fixedTotal += cw
                continue
            }
            const r = (root.ratios.length === n) ? Number(root.ratios[i]) : 1.0
            if (String(fit[i] || "") !== "") {
                const fw = Math.max(root.minColW, cellMetrics.advanceWidth(String(fit[i])) + 2 * root.padH + 4)
                out.push(fw)
                ratio.push(0)
                fixedTotal += fw
            } else {
                out.push(0)
                ratio.push(r > 0 ? r : 1.0)
                sum += ratio[i]
            }
        }
        const rest = root.width - fixedTotal
        for (let m = 0; m < n; ++m) {
            if (out[m] === 0) {
                const proportional = (sum > 0 && rest > 0) ? (rest * ratio[m] / sum) : 0
                // 窄栏保底：至少 minColW，超出部分交由横向滚动展示
                out[m] = Math.max(root.minColW, proportional)
            }
        }
        return out
    }

    readonly property var colOffsets: {
        const out = []
        let x = 0
        for (let i = 0; i < root.colWidths.length; ++i) {
            out.push(x)
            x += root.colWidths[i]
        }
        return out
    }

    readonly property real totalContentW: {
        let sum = 0
        for (let i = 0; i < root.colWidths.length; ++i)
            sum += root.colWidths[i]
        return Math.max(root.width, sum)
    }

    Flickable {
        id: hFlick
        anchors.fill: parent
        contentWidth: root.totalContentW
        contentHeight: height
        flickableDirection: Flickable.HorizontalFlick
        boundsBehavior: Flickable.StopAtBounds
        clip: true
        interactive: root.totalContentW > root.width + 1

        ScrollBar.horizontal: ScrollBar {
            policy: root.totalContentW > root.width + 1 ? ScrollBar.AsNeeded : ScrollBar.AlwaysOff
        }

        Column {
            width: root.totalContentW
            height: hFlick.height
            spacing: 0

            // ── 表头 ──────────────────────────────────────────────
            Item {
                width: parent.width
                height: root.headerH
                visible: root.headers.length > 0

                Repeater {
                    model: root.headers

                    Item {
                        id: headCell
                        required property int index
                        required property var modelData
                        x: root.colOffsets[index] !== undefined ? root.colOffsets[index] : 0
                        width: root.colWidths[index] !== undefined ? root.colWidths[index] : root.minColW
                        height: parent.height

                        Text {
                            anchors.fill: parent
                            anchors.leftMargin: root.padH
                            anchors.rightMargin: root.padH + 3
                            verticalAlignment: Text.AlignVCenter
                            horizontalAlignment: Text.AlignLeft
                            text: String(headCell.modelData)
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: root.fntSmall
                            elide: Text.ElideRight
                        }

                        // 列宽拖拽手柄
                        MouseArea {
                            anchors.right: parent.right
                            anchors.top: parent.top
                            anchors.bottom: parent.bottom
                            width: 6
                            cursorShape: Qt.SplitHCursor
                            hoverEnabled: true
                            property real startX: 0
                            property real startW: 0

                            Rectangle {
                                anchors.centerIn: parent
                                width: 1
                                height: parent.height - 6
                                color: parent.containsMouse || parent.pressed ? Theme.primary : Theme.border
                                opacity: parent.containsMouse || parent.pressed ? 0.9 : 0.35
                            }

                            onPressed: function(mouse) {
                                startX = mapToItem(root, mouse.x, 0).x
                                startW = headCell.width
                            }
                            onPositionChanged: function(mouse) {
                                if (!pressed)
                                    return
                                const curX = mapToItem(root, mouse.x, 0).x
                                const nextW = Math.max(root.minColW, startW + (curX - startX))
                                const copy = Object.assign({}, root.customWidths)
                                copy[headCell.index] = Math.round(nextW)
                                root.customWidths = copy
                            }
                            onReleased: root._savePersistedWidths()
                            onDoubleClicked: root.resetColumnWidths()
                        }
                    }
                }

                Rectangle {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.bottom: parent.bottom
                    height: 1
                    color: Theme.tableHeaderBorder
                }
            }

            // ── 表体 ──────────────────────────────────────────────
            Item {
                width: parent.width
                height: Math.max(0, parent.height - (root.headers.length > 0 ? root.headerH : 0))

                Text {
                    x: hFlick.contentX + Theme.spacingSm
                    y: Math.max(0, (parent.height - implicitHeight) / 2)
                    width: Math.max(40, root.width - 2 * Theme.spacingSm)
                    visible: root.rows.length === 0 && root.emptyText !== ""
                    text: root.emptyText
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                }

                ListView {
                    id: body
                    anchors.fill: parent
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    model: root.rows
                    ScrollBar.vertical: ScrollBar {
                        policy: ScrollBar.AsNeeded
                    }

                    delegate: Item {
                        id: rowItem
                        required property int index
                        required property var modelData
                        width: body.width
                        height: root.rowH

                        HoverHandler { id: ptHover }

                        Rectangle {
                            anchors.fill: parent
                            color: ptHover.hovered
                                   ? Theme.tableRowHoverBg
                                   : (Theme.isRhine && rowItem.index % 2 === 1
                                      ? Qt.rgba(Theme.bgSurfaceLight.r, Theme.bgSurfaceLight.g, Theme.bgSurfaceLight.b, 0.35)
                                      : "transparent")
                        }

                        Rectangle {
                            visible: Theme.isRhine && ptHover.hovered
                            anchors.left: parent.left
                            anchors.top: parent.top
                            anchors.bottom: parent.bottom
                            width: 2
                            color: Theme.primary
                        }

                        readonly property var cells: rowItem.modelData && rowItem.modelData.cells
                                                     ? rowItem.modelData.cells : []

                        Repeater {
                            model: rowItem.cells

                            Item {
                                id: cellItem
                                required property int index
                                required property var modelData

                                x: root.colOffsets[index] !== undefined ? root.colOffsets[index] : 0
                                width: root.colWidths[index] !== undefined ? root.colWidths[index] : root.minColW
                                height: rowItem.height

                                readonly property string cellColor: (cellItem.modelData && cellItem.modelData.color)
                                                                    ? String(cellItem.modelData.color)
                                                                    : String(Theme.textPrimary)
                                readonly property real barPos: (cellItem.modelData && cellItem.modelData.barPos)
                                                               ? Number(cellItem.modelData.barPos) : 0
                                readonly property string cellTextStr: cellItem.modelData ? String(cellItem.modelData.text) : ""
                                readonly property string cellTipStr: (cellItem.modelData && cellItem.modelData.tooltip)
                                                                     ? String(cellItem.modelData.tooltip) : cellTextStr

                                Rectangle {
                                    visible: cellItem.barPos > 0
                                    anchors.left: parent.left
                                    anchors.verticalCenter: parent.verticalCenter
                                    width: Math.max(1, Math.round((parent.width - root.padH) * cellItem.barPos))
                                    height: Math.max(3, Math.round(parent.height * 0.42))
                                    radius: Theme.radiusSmall
                                    color: (cellItem.modelData && cellItem.modelData.barColor)
                                           ? String(cellItem.modelData.barColor) : cellItem.cellColor
                                    opacity: 0.32
                                }

                                Text {
                                    id: cellText
                                    anchors.fill: parent
                                    anchors.leftMargin: root.padH
                                    anchors.rightMargin: root.padH
                                    verticalAlignment: Text.AlignVCenter
                                    horizontalAlignment: (cellItem.modelData && cellItem.modelData.align === "right")
                                                         ? Text.AlignRight : Text.AlignLeft
                                    text: cellItem.cellTextStr
                                    color: cellItem.cellColor
                                    font.family: Theme.fontFamily
                                    font.pixelSize: root.fntBase
                                    elide: Text.ElideRight
                                }

                                HoverHandler { id: cellHover }

                                ToolTip.visible: cellHover.hovered && (cellText.truncated || (cellItem.modelData && !!cellItem.modelData.tooltip))
                                ToolTip.text: cellItem.cellTipStr
                                ToolTip.delay: 350
                            }
                        }
                    }
                }
            }
        }
    }
}
