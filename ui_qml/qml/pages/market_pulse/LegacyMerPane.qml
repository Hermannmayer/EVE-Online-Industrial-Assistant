import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../../components"

/* 宏观 MER 5 指数独立视图（自 MarketPulsePane.qml 拆出以支持按需懒加载）。 */
ColumnLayout {
    id: root

    property var pulse: null
    property var tokenColorFn: null
    property var chartSeriesFn: null
    property int pad: Theme.spacingSm
    property int fntBase: Math.round(12 * Theme.fontScale)
    property int fntSmall: Math.round(11 * Theme.fontScale)
    property int rowH: Math.max(24, Math.round(12 * Theme.fontScale) + 12)
    property real viewportHeight: Math.round(640 * Theme.fontScale)
    property int chartPanelHeight: Math.round(340 * Theme.fontScale)
    property int pinnedIndex: -1
    property var pinnedDetail: ({})
    property var rangeDetail: ({})

    signal pointClicked(int index)
    signal rangeSelected(int from, int to)
    signal heightCommitted(int h)
    signal rowMenuRequested(string section, int row, var source, real mouseX, real mouseY)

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

    function clearSelection() {
        if (merChartPanel) merChartPanel.clearSelection()
    }

    spacing: root.pad

    Rectangle {
        objectName: "merGuidanceBanner"
        Layout.fillWidth: true
        implicitHeight: merGuideText.implicitHeight + Math.round(10 * Theme.fontScale)
        radius: Theme.radiusSmall
        color: Theme.bgSurfaceLight
        border.width: 1
        border.color: Theme.border

        Text {
            id: merGuideText
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            anchors.leftMargin: root.pad
            anchors.rightMargin: root.pad
            text: qsTr("五大宏观指数（CCP 月报口径），用于观察全服通胀与矿价周期。")
            color: Theme.textSecondary
            font.family: Theme.fontFamily
            font.pixelSize: root.fntSmall
            wrapMode: Text.WordWrap
        }
    }

    FPanel {
        objectName: "diagnosisPanel"
        Layout.fillWidth: true
        implicitHeight: diagCol.implicitHeight + 2 * root.pad

        ColumnLayout {
            id: diagCol
            anchors.fill: parent
            spacing: 4

            RowLayout {
                Layout.fillWidth: true
                Text {
                    text: qsTr("市场诊断")
                    color: Theme.textPrimary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntBase
                    font.bold: true
                }
                Text {
                    Layout.fillWidth: true
                    text: qsTr("（规则推导，仅供参考）")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                    elide: Text.ElideRight
                }
            }

            Repeater {
                model: root.pulse ? root.pulse.diagnosis : []

                Text {
                    required property var modelData
                    Layout.fillWidth: true
                    text: "· " + modelData.text
                    color: root._tokenColor(modelData.token)
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntSmall
                    wrapMode: Text.WordWrap
                    lineHeight: 1.25
                }
            }
        }
    }

    PulseIndexCards {
        Layout.fillWidth: true
        mode: "mer"
        pulse: root.pulse
        tokenColorFn: root.tokenColorFn
        pad: root.pad
        fntBase: root.fntBase
        fntSmall: root.fntSmall
    }

    PulseChartPanel {
        id: merChartPanel
        Layout.fillWidth: true
        mode: "mer"
        pulse: root.pulse
        tokenColorFn: root.tokenColorFn
        chartSeriesFn: root.chartSeriesFn
        pad: root.pad
        fntBase: root.fntBase
        fntSmall: root.fntSmall
        viewportHeight: root.viewportHeight
        chartPanelHeight: root.chartPanelHeight
        pinnedIndex: root.pinnedIndex
        pinnedDetail: root.pinnedDetail
        rangeDetail: root.rangeDetail
        onPointClicked: (index) => root.pointClicked(index)
        onRangeSelected: (from, to) => root.rangeSelected(from, to)
        onHeightCommitted: (h) => root.heightCommitted(h)
    }

    FPanel {
        objectName: "breadthSection"
        Layout.fillWidth: true
        implicitHeight: breadthCol.implicitHeight + Math.round(38 * Theme.fontScale)
        title: qsTr("量价 / 广度")

        ColumnLayout {
            id: breadthCol
            anchors.fill: parent
            spacing: 4

            RowLayout {
                Layout.fillWidth: true
                spacing: 2 * root.pad

                Text {
                    objectName: "turnoverText"
                    text: root.pulse ? root.pulse.turnoverText : ""
                    color: Theme.textPrimary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntBase
                }
                Text {
                    objectName: "advDeclText"
                    text: root.pulse ? root.pulse.advDeclText : ""
                    color: Theme.textPrimary
                    font.family: Theme.fontFamily
                    font.pixelSize: root.fntBase
                }
                Item { Layout.fillWidth: true }
            }

            Text {
                objectName: "divergenceText"
                Layout.fillWidth: true
                visible: text !== ""
                text: root.pulse ? root.pulse.divergenceText : ""
                color: root._tokenColor(root.pulse ? root.pulse.divergenceToken : "")
                font.family: Theme.fontFamily
                font.pixelSize: root.fntBase
                wrapMode: Text.WordWrap
            }
        }
    }

    PulseMoverTables {
        Layout.fillWidth: true
        mode: "mer"
        pulse: root.pulse
        tokenColorFn: root.tokenColorFn
        pad: root.pad
        fntBase: root.fntBase
        fntSmall: root.fntSmall
        rowH: root.rowH
        onRowMenuRequested: (section, row, source, mouseX, mouseY) => {
            root.rowMenuRequested(section, row, source, mouseX, mouseY)
        }
    }

    FPanel {
        objectName: "dataStatusSection"
        Layout.fillWidth: true
        implicitHeight: statusCol.implicitHeight + Math.round(38 * Theme.fontScale)
        title: qsTr("数据状态")

        ColumnLayout {
            id: statusCol
            anchors.fill: parent
            spacing: 4

            Flow {
                Layout.fillWidth: true
                spacing: root.pad

                Repeater {
                    model: root.pulse ? root.pulse.statusRows : []
                    Text {
                        required property var modelData
                        text: modelData.text
                        color: root._tokenColor(modelData.token)
                        font.family: Theme.fontFamily
                        font.pixelSize: root.fntSmall
                    }
                }
            }

            Text {
                objectName: "statusHint"
                Layout.fillWidth: true
                visible: text !== ""
                text: root.pulse ? root.pulse.statusHint : ""
                color: Theme.accentYellow
                font.family: Theme.fontFamily
                font.pixelSize: root.fntSmall
                wrapMode: Text.WordWrap
            }
        }
    }
}
