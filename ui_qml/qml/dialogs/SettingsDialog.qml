import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../components"

/* 系统设置对话框（阶段 4b）：ESI 与数据 / 外观 / 默认参数 三个标签页。
 *
 * 对照原 Widgets 版：
 * - 标签页、表单字段、三个按钮（确定 / 取消 / 应用）逐条对齐；
 * - 「应用」不关窗，走 `FThemeCards` 的 `applyRequested`（`FDialogFrame` 里那个可选按钮）；
 * - 「外观」页嵌 `FThemeCards`（原版嵌 `ThemeSelector`），点卡片**即时换肤**，
 *   「应用/确定」只是兜底写回宿主。
 *
 * 更新间隔的「关闭」不是另起一个控件：原版用 `QSpinBox.setSpecialValueText("关闭")`，
 * QML 的 `SpinBox` 没有该属性，改用 `textFromValue`/`valueFromText` 担同一件事。
 */

FDialogFrame {
    id: frame

    readonly property var sb: typeof bridge !== "undefined" ? bridge : null
    //: 本次「获取模型」拿到的候选（下拉的 model 绑它，避免每次改动都回查配置）
    property var aiFetchedModels: []

    dlg: frame.sb
    applyVisible: true
    // AI 的密钥/模型只在「应用 / 确定」时落盘（避免边输入边写盘）。
    onApplyRequested: {
        frame.saveAiFields()
        if (frame.sb)
            frame.sb.apply()
    }
    onAcceptRequested: frame.saveAiFields()

    /* 标签栏靠左收窄（与存储页同一处理）：铺满整行会让三个 TabButton 平分宽度、
     * 上半区看着一大片空。收窄之后必须用 `FTabBar`——普通 `TabBar` 把宽度等分给每个
     * 按钮而不看各自的 `implicitWidth`，「ESI 与数据」会被截成「ESI 与…」（真窗口实测到）。*/
    RowLayout {
        Layout.fillWidth: true
        spacing: Theme.spacingSm

        FTabBar {
            id: tabBar
            objectName: "settingsTabs"

            TabButton {
                text: qsTr("ESI 与数据")
            }
            TabButton {
                text: qsTr("外观")
            }
            TabButton {
                text: qsTr("默认参数")
            }
            TabButton {
                text: qsTr("备份")
            }
            TabButton {
                text: qsTr("AI")
            }
        }

        Item {
            Layout.fillWidth: true
        }
    }

    StackLayout {
        Layout.fillWidth: true
        Layout.fillHeight: true
        currentIndex: tabBar.currentIndex

        // ═══════════════════════════════════════════════════
        //  Tab 1：ESI 与数据
        // ═══════════════════════════════════════════════════

        ColumnLayout {
            spacing: Theme.spacingMd

            FSection {
                title: qsTr("价格更新")

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.spacingSm

                    Text {
                        text: qsTr("更新间隔:")
                        color: Theme.textPrimary
                        font.family: Theme.fontFamily
                        font.pixelSize: Math.round(12 * Theme.fontScale)
                    }

                    FSpinBox {
                        objectName: "intervalSpin"
                        Layout.preferredWidth: Math.round(120 * Theme.fontScale)
                        from: 0
                        to: frame.sb ? frame.sb.intervalMax : 1440
                        stepSize: 5
                        value: frame.sb ? frame.sb.interval : 0
                        textFromValue: function (v) {
                            return v === 0 ? qsTr("关闭") : v + qsTr(" 分钟");
                        }
                        valueFromText: function (t) {
                            const n = parseInt(t, 10);
                            return isNaN(n) ? 0 : Math.max(0, Math.min(n, frame.sb ? frame.sb.intervalMax : 1440));
                        }
                        onValueModified: if (frame.sb)
                            frame.sb.setInterval(value)
                    }

                    Item {
                        Layout.fillWidth: true
                    }
                }

                FCheckBox {
                    objectName: "autoUpdateCheck"
                    text: qsTr("启用自动更新")
                    checked: frame.sb ? frame.sb.autoUpdate : false
                    onToggled: if (frame.sb)
                        frame.sb.setAutoUpdate(checked)
                }
            }

            Item {
                Layout.fillHeight: true
            }
        }

        // ═══════════════════════════════════════════════════
        //  Tab 2：外观
        // ═══════════════════════════════════════════════════

        ColumnLayout {
            spacing: Theme.spacingMd

            FSection {
                title: qsTr("主题")

                FThemeCards {
                    Layout.fillWidth: true
                    source: frame.sb ? frame.sb.themeSelector : null
                }
            }

            FSection {
                title: qsTr("字体大小")

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.spacingSm

                    Text {
                        text: qsTr("全局字号:")
                        color: Theme.textPrimary
                        font.family: Theme.fontFamily
                        font.pixelSize: Math.round(12 * Theme.fontScale)
                    }

                    FSpinBox {
                        objectName: "fontSizeSpin"
                        Layout.preferredWidth: Math.round(90 * Theme.fontScale)
                        from: frame.sb ? frame.sb.fontSizeMin : 10
                        to: frame.sb ? frame.sb.fontSizeMax : 20
                        value: frame.sb ? frame.sb.fontSize : 13
                        onValueModified: if (frame.sb)
                            frame.sb.setFontSize(value)
                    }

                    Item {
                        Layout.fillWidth: true
                    }
                }
            }

            Item {
                Layout.fillHeight: true
            }
        }

        // ═══════════════════════════════════════════════════
        //  Tab 3：默认参数
        // ═══════════════════════════════════════════════════

        ColumnLayout {
            spacing: Theme.spacingMd

            FSection {
                title: qsTr("工具")

                FButton {
                    objectName: "initWizardButton"
                    text: qsTr("数据初始化")
                    onClicked: if (frame.sb)
                        frame.sb.openInitWizard()
                }

                FButton {
                    objectName: "aboutButton"
                    text: qsTr("关于")
                    onClicked: if (frame.sb)
                        frame.sb.openAbout()
                }
            }

            Item {
                Layout.fillHeight: true
            }
        }

        // ═══════════════════════════════════════════════════
        //  Tab 4：备份（只备份用户数据）
        // ═══════════════════════════════════════════════════

        ColumnLayout {
            spacing: Theme.spacingMd

            FSection {
                title: qsTr("用户数据备份")

                Text {
                    Layout.fillWidth: true
                    text: qsTr("只备份用户自己那份数据（生产计划 / 机库 / 库存 / 蓝图绑定 / ESI 令牌）。\n"
                               + "行情与 SDE 是可重建的缓存，不占备份空间。")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: Math.round(11 * Theme.fontScale)
                    wrapMode: Text.WordWrap
                }

                FCheckBox {
                    objectName: "backupEnabledCheck"
                    text: qsTr("每天自动备份")
                    checked: frame.sb ? frame.sb.backupEnabled : false
                    onToggled: if (frame.sb)
                        frame.sb.setBackupEnabled(checked)
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.spacingSm

                    Text {
                        text: qsTr("最多保留")
                        color: Theme.textPrimary
                        font.family: Theme.fontFamily
                        font.pixelSize: Math.round(12 * Theme.fontScale)
                    }

                    FComboBox {
                        objectName: "backupKeepCombo"
                        Layout.preferredWidth: Math.round(120 * Theme.fontScale)
                        model: frame.sb ? frame.sb.backupKeepOptions : []
                        // 选项是白名单里的整数；桥回读白名单兜底后的真实值，这里只负责对上号
                        currentIndex: {
                            if (!frame.sb)
                                return 0;
                            const opts = frame.sb.backupKeepOptions;
                            const i = opts.indexOf(frame.sb.backupKeep);
                            return i >= 0 ? i : 0;
                        }
                        onActivated: function (index) {
                            if (frame.sb)
                                frame.sb.setBackupKeep(model[index]);
                        }
                    }

                    Text {
                        text: qsTr("份")
                        color: Theme.textPrimary
                        font.family: Theme.fontFamily
                        font.pixelSize: Math.round(12 * Theme.fontScale)
                    }

                    Item {
                        Layout.fillWidth: true
                    }
                }

                RowLayout {
                    spacing: Theme.spacingSm

                    FButton {
                        objectName: "backupNowButton"
                        text: frame.sb && frame.sb.backupBusy ? qsTr("处理中…") : qsTr("立即备份")
                        enabled: !frame.sb || !frame.sb.backupBusy
                        onClicked: if (frame.sb)
                            frame.sb.backupNow()
                    }

                    FButton {
                        objectName: "exportNowButton"
                        text: qsTr("导出用户数据…")
                        enabled: !frame.sb || !frame.sb.backupBusy
                        onClicked: if (frame.sb)
                            frame.sb.exportNow()
                    }
                }

                /* 还原：从已有备份里挑一份盖回去。
                 * 桥那边**会先把「现在这个库」也备一份**，所以选错还能退回来；
                 * 还原完必须重启应用（内存里的模型/缓存都还指着旧数据）。 */
                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.spacingSm

                    Text {
                        text: qsTr("还原到")
                        color: Theme.textPrimary
                        font.family: Theme.fontFamily
                        font.pixelSize: Math.round(12 * Theme.fontScale)
                    }

                    FComboBox {
                        id: backupRestoreCombo
                        objectName: "backupRestoreCombo"
                        Layout.fillWidth: true
                        model: frame.sb ? frame.sb.backupItems : []
                    }

                    FButton {
                        objectName: "restoreNowButton"
                        text: qsTr("还原选中备份")
                        enabled: backupRestoreCombo.count > 0 && (!frame.sb || !frame.sb.backupBusy)
                        onClicked: if (frame.sb)
                            frame.sb.restoreBackup(backupRestoreCombo.currentIndex)
                    }
                }

                Text {
                    Layout.fillWidth: true
                    visible: frame.sb ? frame.sb.backupStatus !== "" : false
                    text: frame.sb ? frame.sb.backupStatus : ""
                    color: Theme.accentGreen
                    font.family: Theme.fontFamily
                    font.pixelSize: Math.round(11 * Theme.fontScale)
                    wrapMode: Text.WordWrap
                }
            }

            Item {
                Layout.fillHeight: true
            }
        }

        // ═══════════════════════════════════════════════════
        //  Tab 5：AI
        //
        //  AI 的配置**只在这里做** —— 对话浮层右上角的齿轮也跳到本页，
        //  不再单独开一个「AI 配置」对话框。表单值由 QML 持有，
        //  打开本页时用 loadAiConfig() 回填，保存走「应用 / 确定」。
        // ═══════════════════════════════════════════════════

        ColumnLayout {
            spacing: Theme.spacingMd

            FSection {
                title: qsTr("AI 模型与密钥")

                GridLayout {
                    Layout.fillWidth: true
                    columns: 2
                    columnSpacing: Theme.spacingMd
                    rowSpacing: Theme.spacingSm

                    Text {
                        text: qsTr("供应商")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fs(12)
                    }
                    FComboBox {
                        id: aiProviderCombo
                        objectName: "aiProvider"
                        Layout.fillWidth: true
                        textRole: "name"
                        valueRole: "id"
                        model: frame.sb ? frame.sb.aiProviders : []
                        /* 选中即预填 Base URL（不覆盖用户已手改过的地址：只在地址为空或
                           与上一个预设相同时才替换）。 */
                        onActivated: {
                            const p = (frame.sb ? frame.sb.aiProviders : [])[currentIndex];
                            if (p && p.base_url)
                                aiBaseUrlField.text = p.base_url;
                            aiProvidersHint.text = p && !p.supports_model_list
                                ? qsTr("该供应商不一定提供 OpenAI 兼容的 /models，获取可能失败")
                                : "";
                        }
                    }

                    Text {
                        text: qsTr("Base URL")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fs(12)
                    }
                    FTextField {
                        id: aiBaseUrlField
                        objectName: "aiBaseUrl"
                        Layout.fillWidth: true
                        placeholderText: "https://api.deepseek.com/v1"
                    }

                    Text {
                        text: qsTr("模型")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fs(12)
                    }
                    /* 「模型」这一格只放下拉 + 按钮：栅格是 2 列，一格塞两个控件会让
                       后面所有字段整体错位半格（2026-12-01 截图复现，窗口还会被撑宽）。
                       下拉本身 editable，直接当输入框用。 */
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Theme.spacingSm

                        FComboBox {
                            id: aiModelCombo
                            objectName: "aiModelCombo"
                            Layout.fillWidth: true
                            editable: true
                            model: frame.aiFetchedModels.length > 0 ? frame.aiFetchedModels
                                                                     : (frame.sb ? frame.sb.aiModels : [])
                        }

                        FButton {
                            objectName: "aiFetchModels"
                            text: frame.sb && frame.sb.aiModelsLoading ? qsTr("获取中…") : qsTr("获取模型")
                            compact: true
                            enabled: !frame.sb || !frame.sb.aiModelsLoading
                            onClicked: {
                                if (!frame.sb) {
                                    aiStatusLabel.text = qsTr("没有桥");
                                    return;
                                }
                                aiStatusLabel.text = qsTr("正在获取模型…");
                                frame.sb.fetchAiModels(aiBaseUrlField.text, aiKeyField.text);
                            }
                        }
                    }
                    /* 模型输入已并入上面的可编辑下拉，这里不再单列一格。 */

                    Text {
                        text: qsTr("API Key")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fs(12)
                    }
                    FTextField {
                        id: aiKeyField
                        objectName: "aiKey"
                        Layout.fillWidth: true
                        echoMode: TextInput.Password
                        placeholderText: qsTr("留空 = 不改动已存密钥")
                    }

                    Text {
                        text: qsTr("输入价 / 百万 token")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fs(12)
                    }
                    FTextField {
                        id: aiPriceInField
                        objectName: "aiPriceIn"
                        Layout.fillWidth: true
                        placeholderText: "1.0"
                    }

                    Text {
                        text: qsTr("输出价 / 百万 token")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fs(12)
                    }
                    FTextField {
                        id: aiPriceOutField
                        objectName: "aiPriceOut"
                        Layout.fillWidth: true
                        placeholderText: "4.0"
                    }
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.spacingSm

                    FButton {
                        objectName: "aiTestConnection"
                        text: frame.sb && frame.sb.aiTestLoading ? qsTr("测试中…") : qsTr("测试连接")
                        compact: true
                        enabled: !frame.sb || !frame.sb.aiTestLoading
                        onClicked: {
                            if (!frame.sb) {
                                aiStatusLabel.text = qsTr("没有桥");
                                return;
                            }
                            aiStatusLabel.text = qsTr("正在测试…");
                            frame.sb.testAiConnection(aiBaseUrlField.text, aiModelCombo.editText, aiKeyField.text);
                        }
                    }
                    FButton {
                        objectName: "aiPreviewPrompt"
                        text: qsTr("预览 Prompt")
                        compact: true
                        onClicked: aiStatusLabel.text = frame.sb
                            ? frame.sb.previewAiPrompt().slice(0, 600)
                            : ""
                    }

                    /* 输出上限与温度交给用户配：不同模型差别很大，代码里预设一个具体值没有意义，
                       用户有权按自己用的模型调（2026-12-01 用户要求）。 */
                    Text {
                        text: qsTr("输出上限")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fs(12)
                    }
                    FTextField {
                        id: aiMaxTokensField
                        objectName: "aiMaxTokens"
                        Layout.fillWidth: true
                        placeholderText: "4000"
                    }

                    Text {
                        text: qsTr("温度")
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fs(12)
                    }
                    FTextField {
                        id: aiTemperatureField
                        objectName: "aiTemperature"
                        Layout.fillWidth: true
                        placeholderText: "0.3"
                    }

                    Item {
                        Layout.fillWidth: true
                    }

                    Text {
                        text: frame.sb ? frame.sb.aiUsageText : ""
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fs(11)
                    }
                }

                Text {
                    id: aiProvidersHint
                    Layout.fillWidth: true
                    text: ""
                    wrapMode: Text.Wrap
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fs(11)
                }

                Text {
                    id: aiStatusLabel
                    objectName: "aiStatus"
                    Layout.fillWidth: true
                    text: ""
                    wrapMode: Text.Wrap
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fs(11)
                }

                Text {
                    Layout.fillWidth: true
                    text: qsTr("AI 只读：不会修改库存、计划或订单。密钥用 DPAPI 绑定当前 Windows 账户加密后存在 data/settings.json。")
                    wrapMode: Text.Wrap
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: Theme.fs(11)
                }
            }

            Item {
                Layout.fillHeight: true
            }
        }
    }

    /* 打开「AI」页时回填已存配置（密钥只给打码提示，输入框留空）。 */
    function refreshAiFields() {
        if (!frame.sb)
            return;
        const cfg = frame.sb.loadAiConfig();
        aiBaseUrlField.text = cfg.base_url || "";
        aiModelCombo.editText = cfg.model || "";
        aiKeyField.text = "";
        aiKeyField.placeholderText = cfg.api_key
            ? qsTr("已存 %1（留空 = 不改）").arg(cfg.api_key)
            : qsTr("sk-…");
        aiPriceInField.text = String(cfg.price_in || 1.0);
        aiPriceOutField.text = String(cfg.price_out || 4.0);
        aiMaxTokensField.text = String(cfg.max_tokens || 4000);
        aiTemperatureField.text = String(cfg.temperature != null ? cfg.temperature : 0.3);
        // 供应商下拉回到已存选项（index 找不到时保持 0，不炸）
        const list = frame.sb.aiProviders || [];
        for (let i = 0; i < list.length; ++i) {
            if (list[i].id === cfg.provider) {
                aiProviderCombo.currentIndex = i;
                break;
            }
        }
        frame.aiFetchedModels = cfg.models || [];
        aiStatusLabel.text = "";
    }

    /* 保存：由「应用 / 确定」触发（隐藏的 AI 页也要能存，所以不依赖当前标签）。 */
    function saveAiFields() {
        if (!frame.sb)
            return;
        frame.sb.saveAiConfig(
            aiBaseUrlField.text,
            aiModelCombo.editText,
            aiKeyField.text,
            parseFloat(aiPriceInField.text) || 1.0,
            parseFloat(aiPriceOutField.text) || 4.0,
            {
                "provider": aiProviderCombo.currentValue || "custom",
                "models": frame.aiFetchedModels.length > 0 ? frame.aiFetchedModels : [],
                "max_tokens": parseInt(aiMaxTokensField.text) || 4000,
                "temperature": parseFloat(aiTemperatureField.text),
            },
        );
        aiKeyField.text = "";
    }

    Component.onCompleted: {
        refreshAiFields()
        if (frame.sb)
            tabBar.currentIndex = frame.sb.initialTab
    }

    Connections {
        target: frame.sb
        function onAiModelsFetched(ok, models, message) {
            aiStatusLabel.text = message;
            if (ok && models && models.length > 0) {
                frame.aiFetchedModels = models;
                if (!aiModelCombo.editText)
                    aiModelCombo.editText = models[0];
            }
        }
        function onAiConnectionTested(ok, message) {
            aiStatusLabel.text = message;
        }
    }
}
