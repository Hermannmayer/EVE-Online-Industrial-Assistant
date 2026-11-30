import QtQuick
import QtQuick.Layouts
import "../components"

/* AI 配置对话框（P3）—— 模型与密钥 / 用量。
 *
 * 为什么自包含而不是复用 `FDialogFrame`：那个框假设「有表格 + 选中 + 确定」，
 * 而这里是一组表单字段 + 三个动作（测试连接 / 预览 Prompt / 保存），
 * 硬套进去要给它加一堆 `visible: false` 的洞。
 *
 * **密钥不回显**：输入框是空的，占位提示显示已存的打码值（`sk-…abcd`）。
 * 留空 = 不改动已存密钥（见 `AiBridge.saveConfig` 的口径）。
 */
Rectangle {
    id: root

    objectName: "aiSettingsDialog"
    /* 桥名不叫 bridge：那是**页面级**的 context property，本对话框挂在外壳上，
       外壳注入的是 ai。留一个 typeof 兜底给测试 / 快照工具。 */
    property var aiBridge: (typeof bridge !== "undefined") ? bridge : null
    property bool opened: false

    /* 关闭一律走信号 —— 组件不自己改 `opened`（那是父级的绑定，直接赋值会打断它，
       表现为「关一次之后就再也打不开」）。 */
    signal closeRequested()

    visible: opened
    color: "transparent"
    z: 200

    /* 遮罩：点空白处关闭（与 Esc 同义） */
    Rectangle {
        anchors.fill: parent
        color: Theme.bgDark
        opacity: 0.55

        MouseArea {
            anchors.fill: parent
            onClicked: root.closeRequested()
        }
    }

    Rectangle {
        id: panel
        anchors.centerIn: parent
        width: Math.round(520 * Theme.fontScale)
        height: Math.round(430 * Theme.fontScale)
        radius: Theme.radius
        color: Theme.bgSurface
        border.width: 1
        border.color: Theme.border

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: Theme.spacingLg
            spacing: Theme.spacingMd

            Text {
                objectName: "aiSettingsTitle"
                text: qsTr("AI 配置")
                color: Theme.textPrimary
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fs(15)
                font.weight: Font.DemiBold
            }

            GridLayout {
                Layout.fillWidth: true
                columns: 2
                columnSpacing: Theme.spacingMd
                rowSpacing: Theme.spacingSm

                Text {
                    text: qsTr("Base URL"); color: Theme.textSecondary
                    font.family: Theme.fontFamily; font.pixelSize: Theme.fs(12)
                }
                FTextField {
                    id: baseUrlField
                    objectName: "aiSettingsBaseUrl"
                    Layout.fillWidth: true
                    placeholderText: "https://api.deepseek.com/v1"
                }

                Text {
                    text: qsTr("模型"); color: Theme.textSecondary
                    font.family: Theme.fontFamily; font.pixelSize: Theme.fs(12)
                }
                FTextField {
                    id: modelField
                    objectName: "aiSettingsModel"
                    Layout.fillWidth: true
                    placeholderText: "deepseek-chat"
                }

                Text {
                    text: qsTr("API Key"); color: Theme.textSecondary
                    font.family: Theme.fontFamily; font.pixelSize: Theme.fs(12)
                }
                FTextField {
                    id: keyField
                    objectName: "aiSettingsKey"
                    Layout.fillWidth: true
                    echoMode: TextInput.Password
                    placeholderText: qsTr("留空 = 不改动已存密钥")
                }

                Text {
                    text: qsTr("输入价 / 百万"); color: Theme.textSecondary
                    font.family: Theme.fontFamily; font.pixelSize: Theme.fs(12)
                }
                FTextField {
                    id: priceInField
                    objectName: "aiSettingsPriceIn"
                    Layout.fillWidth: true
                    placeholderText: "1.0"
                }

                Text {
                    text: qsTr("输出价 / 百万"); color: Theme.textSecondary
                    font.family: Theme.fontFamily; font.pixelSize: Theme.fs(12)
                }
                FTextField {
                    id: priceOutField
                    objectName: "aiSettingsPriceOut"
                    Layout.fillWidth: true
                    placeholderText: "4.0"
                }
            }

            Text {
                id: statusLabel
                objectName: "aiSettingsStatus"
                Layout.fillWidth: true
                text: ""
                wrapMode: Text.Wrap
                color: Theme.textSecondary
                font.family: Theme.fontFamily
                font.pixelSize: Theme.fs(11)
            }

            Item {
                Layout.fillHeight: true
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.spacingSm

                FButton {
                    objectName: "aiSettingsTest"
                    text: qsTr("测试连接")
                    compact: true
                    onClicked: {
                        statusLabel.text = qsTr("正在测试…");
                        statusLabel.text = root.aiBridge
                            ? root.aiBridge.testConnection(baseUrlField.text, modelField.text, keyField.text)
                            : qsTr("没有桥");
                    }
                }
                FButton {
                    objectName: "aiSettingsPreview"
                    text: qsTr("预览 Prompt")
                    compact: true
                    onClicked: statusLabel.text = root.aiBridge
                        ? root.aiBridge.previewPrompt().slice(0, 400)
                        : ""
                }

                Item {
                    Layout.fillWidth: true
                }

                FButton {
                    objectName: "aiSettingsCancel"
                    text: qsTr("取消")
                    compact: true
                    onClicked: root.closeRequested()
                }
                FButton {
                    objectName: "aiSettingsSave"
                    text: qsTr("保存")
                    compact: true
                    primary: true
                    onClicked: {
                        if (!root.aiBridge) {
                            statusLabel.text = qsTr("没有桥");
                            return
                        }
                        const ok = root.aiBridge.saveConfig(
                            baseUrlField.text,
                            modelField.text,
                            keyField.text,
                            parseFloat(priceInField.text) || 1.0,
                            parseFloat(priceOutField.text) || 4.0,
                        );
                        statusLabel.text = ok ? qsTr("已保存") : qsTr("保存失败，看日志");
                        if (ok)
                            keyField.text = "";
                    }
                }
            }
        }
    }

    /* 打开时回填已存配置（密钥只回填打码值，输入框留空） */
    function refreshFromBridge() {
        if (!root.aiBridge)
            return;
        const cfg = root.aiBridge.loadConfig();
        baseUrlField.text = cfg.base_url || "";
        modelField.text = cfg.model || "";
        keyField.text = "";
        keyField.placeholderText = cfg.api_key ? qsTr("已存 %1（留空 = 不改）").arg(cfg.api_key) : qsTr("sk-…");
        priceInField.text = String(cfg.price_in || 1.0);
        priceOutField.text = String(cfg.price_out || 4.0);
        statusLabel.text = "";
    }

    onOpenedChanged: {
        if (opened)
            refreshFromBridge();
    }

    Keys.onEscapePressed: root.closeRequested()
}
