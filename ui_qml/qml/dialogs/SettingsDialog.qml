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
    //: 惰性装载标记：首次切到对应页签再实例化，显著降低打开设置弹窗的卡顿
    property bool appearanceLoaded: false
    property bool backupLoaded: false
    property bool aiLoaded: false

    function ensureTabLoaded(idx) {
        if (idx === 1)
            appearanceLoaded = true
        else if (idx === 3)
            backupLoaded = true
        else if (idx === 4)
            aiLoaded = true
    }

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
            onCurrentIndexChanged: frame.ensureTabLoaded(currentIndex)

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
        //  Tab 2：外观（按需惰性装载）
        // ═══════════════════════════════════════════════════

        Loader {
            id: appearanceTabLoader
            Layout.fillWidth: true
            Layout.fillHeight: true
            active: frame.appearanceLoaded
            sourceComponent: Component {
        ScrollView {
            clip: true
            ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
            contentWidth: availableWidth

            ColumnLayout {
                width: parent.width
                spacing: Theme.spacingMd

                FSection {
                    title: qsTr("主题")

                    FThemeCards {
                        Layout.fillWidth: true
                        source: frame.sb ? frame.sb.themeSelector : null
                    }
                }

                FSection {
                    objectName: "rhineVisualSection"
                    title: qsTr("莱茵视觉与动效")
                    visible: Theme.isRhine

                    // 1. 强调色预设（莱茵橙 / 生命绿 / 深海蓝 / 绯红）
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Theme.spacingSm

                        Text {
                            text: qsTr("强调色:")
                            Layout.preferredWidth: Math.round(74 * Theme.fontScale)
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: Math.round(12 * Theme.fontScale)
                        }

                        Row {
                            spacing: Theme.spacingXs
                            Repeater {
                                model: Theme.rhineAccentPresets
                                delegate: Rectangle {
                                    required property var modelData
                                    readonly property bool active: Theme.rhineAccent === modelData.id
                                    width: swatchRow.implicitWidth + 16
                                    height: Math.round(26 * Theme.fontScale)
                                    radius: Theme.radiusSmall
                                    color: active ? Theme.bgSurfaceLight : Theme.bgSurface
                                    border.width: active ? 2 : 1
                                    border.color: active ? modelData.color : Theme.border

                                    Row {
                                        id: swatchRow
                                        anchors.centerIn: parent
                                        spacing: 6
                                        Rectangle {
                                            width: 10
                                            height: 10
                                            radius: 1
                                            color: modelData.color
                                            anchors.verticalCenter: parent.verticalCenter
                                        }
                                        Text {
                                            text: modelData.name
                                            color: active ? Theme.textBright : Theme.textPrimary
                                            font.family: Theme.fontFamily
                                            font.pixelSize: Math.round(11 * Theme.fontScale)
                                        }
                                    }

                                    MouseArea {
                                        anchors.fill: parent
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: Theme.setRhineOption("accent", modelData.id)
                                    }
                                }
                            }
                        }

                        Item { Layout.fillWidth: true }
                    }

                    // 2. 背景纹理（地平线 / 档案网格 / 纯净）
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Theme.spacingSm

                        Text {
                            text: qsTr("背景纹理:")
                            Layout.preferredWidth: Math.round(74 * Theme.fontScale)
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: Math.round(12 * Theme.fontScale)
                        }

                        Row {
                            spacing: Theme.spacingXs
                            Repeater {
                                model: [
                                    { id: "horizon", label: qsTr("地平线 Horizon") },
                                    { id: "grid", label: qsTr("档案网格 Grid") },
                                    { id: "clean", label: qsTr("纯净 Clean") }
                                ]
                                delegate: Rectangle {
                                    required property var modelData
                                    readonly property bool active: Theme.rhineBgMode === modelData.id
                                    width: bgOptText.implicitWidth + 16
                                    height: Math.round(26 * Theme.fontScale)
                                    radius: Theme.radiusSmall
                                    color: active ? Theme.bgSurfaceLight : Theme.bgSurface
                                    border.width: active ? 2 : 1
                                    border.color: active ? Theme.primary : Theme.border

                                    Text {
                                        id: bgOptText
                                        anchors.centerIn: parent
                                        text: modelData.label
                                        color: active ? Theme.textBright : Theme.textPrimary
                                        font.family: Theme.fontFamily
                                        font.pixelSize: Math.round(11 * Theme.fontScale)
                                    }

                                    MouseArea {
                                        anchors.fill: parent
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: Theme.setRhineOption("bg_mode", modelData.id)
                                    }
                                }
                            }
                        }

                        Item { Layout.fillWidth: true }
                    }

                    // 3. 页面转场特效（光圈 / 故障 / 关闭）
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Theme.spacingSm

                        Text {
                            text: qsTr("切页转场:")
                            Layout.preferredWidth: Math.round(74 * Theme.fontScale)
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: Math.round(12 * Theme.fontScale)
                        }

                        Row {
                            spacing: Theme.spacingXs
                            Repeater {
                                model: [
                                    { id: "iris", label: qsTr("六边形光圈 Iris") },
                                    { id: "glitch", label: qsTr("信号故障 Glitch") },
                                    { id: "none", label: qsTr("关闭") }
                                ]
                                delegate: Rectangle {
                                    required property var modelData
                                    readonly property bool active: Theme.rhineTransition === modelData.id
                                    width: trOptText.implicitWidth + 16
                                    height: Math.round(26 * Theme.fontScale)
                                    radius: Theme.radiusSmall
                                    color: active ? Theme.bgSurfaceLight : Theme.bgSurface
                                    border.width: active ? 2 : 1
                                    border.color: active ? Theme.primary : Theme.border

                                    Text {
                                        id: trOptText
                                        anchors.centerIn: parent
                                        text: modelData.label
                                        color: active ? Theme.textBright : Theme.textPrimary
                                        font.family: Theme.fontFamily
                                        font.pixelSize: Math.round(11 * Theme.fontScale)
                                    }

                                    MouseArea {
                                        anchors.fill: parent
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: Theme.setRhineOption("transition", modelData.id)
                                    }
                                }
                            }
                        }

                        Item { Layout.fillWidth: true }
                    }

                    // 4. 侧栏徽标样式（Cell / Plate）
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Theme.spacingSm

                        Text {
                            text: qsTr("Logo 边框:")
                            Layout.preferredWidth: Math.round(74 * Theme.fontScale)
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: Math.round(12 * Theme.fontScale)
                        }

                        Row {
                            spacing: Theme.spacingXs
                            Repeater {
                                model: [
                                    { id: "cell", label: qsTr("准星光晕 Cell") },
                                    { id: "plate", label: qsTr("切角铭牌 Plate") }
                                ]
                                delegate: Rectangle {
                                    required property var modelData
                                    readonly property bool active: Theme.rhineLogoStyle === modelData.id
                                    width: lgOptText.implicitWidth + 16
                                    height: Math.round(26 * Theme.fontScale)
                                    radius: Theme.radiusSmall
                                    color: active ? Theme.bgSurfaceLight : Theme.bgSurface
                                    border.width: active ? 2 : 1
                                    border.color: active ? Theme.primary : Theme.border

                                    Text {
                                        id: lgOptText
                                        anchors.centerIn: parent
                                        text: modelData.label
                                        color: active ? Theme.textBright : Theme.textPrimary
                                        font.family: Theme.fontFamily
                                        font.pixelSize: Math.round(11 * Theme.fontScale)
                                    }

                                    MouseArea {
                                        anchors.fill: parent
                                        cursorShape: Qt.PointingHandCursor
                                        onClicked: Theme.setRhineOption("logo_style", modelData.id)
                                    }
                                }
                            }
                        }

                        Item { Layout.fillWidth: true }
                    }

                    // 5. 启动仪式 & 浮窗通知开关 + 实时预览按钮
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Theme.spacingMd

                        FCheckBox {
                            objectName: "rhineSplashCheck"
                            text: qsTr("莱茵启动仪式")
                            checked: Theme.rhineSplashEnabled
                            onToggled: Theme.setRhineOption("splash_enabled", checked)
                        }

                        FCheckBox {
                            objectName: "rhineToastCheck"
                            text: qsTr("毛玻璃浮窗通知")
                            checked: Theme.rhineToastEnabled
                            onToggled: Theme.setRhineOption("toast_enabled", checked)
                        }

                        Item { Layout.fillWidth: true }

                        FButton {
                            compact: true
                            text: qsTr("预览转场")
                            onClicked: Theme.triggerTransitionPreview()
                        }

                        FButton {
                            compact: true
                            primary: true
                            text: qsTr("预览通知")
                            onClicked: Theme.triggerToastPreview(qsTr("莱茵生命终端"), qsTr("视觉与动效配置已实时同步"))
                        }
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
        }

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
        //  Tab 4：备份（只备份用户数据，按需惰性装载）
        // ═══════════════════════════════════════════════════

        Loader {
            id: backupTabLoader
            Layout.fillWidth: true
            Layout.fillHeight: true
            active: frame.backupLoaded
            sourceComponent: Component {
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

            }
        }

        // ═══════════════════════════════════════════════════
        //  页 3：AI（多协议 / 本地模型 / 能力配置，按需惰性装载）
        //  AI 的配置**只在这里做** —— 对话浮层右上角的齿轮也跳到本页，
        //  表单值由 QML 持有，打开本页时用 loadAiConfig() 回填，保存走「应用 / 确定」。
        // ═══════════════════════════════════════════════════

        Loader {
            id: aiTabLoader
            Layout.fillWidth: true
            Layout.fillHeight: true
            active: frame.aiLoaded
            sourceComponent: Component {
        Flickable {
            id: aiTabFlick
            clip: true
            contentWidth: width
            contentHeight: aiTabCol.implicitHeight + Theme.spacingLg
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

            property string lastPresetUrl: ""
            property bool promptPreviewVisible: false

            Component.onCompleted: refreshAiFields()

            function refreshAiFields() {
                if (!frame.sb)
                    return;
                const cfg = frame.sb.loadAiConfig();
                aiBaseUrlField.text = cfg.base_url || "";
                aiTabFlick.lastPresetUrl = cfg.base_url || "";
                aiModelCombo.editText = cfg.model || "";
                aiFastModelField.text = cfg.fast_model || "";
                aiKeyField.text = "";
                aiKeyField.placeholderText = cfg.api_key
                    ? qsTr("已存 %1（留空 = 不改）").arg(cfg.api_key)
                    : (cfg.requires_api_key === false ? qsTr("本地服务无需 API Key") : qsTr("sk-…"));
                aiPriceInField.text = String(cfg.price_in != null ? cfg.price_in : 1.0);
                aiPriceOutField.text = String(cfg.price_out != null ? cfg.price_out : 4.0);
                aiMaxTokensField.text = String(cfg.max_tokens || 8192);
                aiTemperatureField.text = String(cfg.temperature != null ? cfg.temperature : 0.3);
                aiContextWindowField.text = String(cfg.context_window || 0);
                aiSupportsImageCheck.checked = !!cfg.supports_image;
                aiAllowLanCheck.checked = !!cfg.allow_lan;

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

            function saveAiFields() {
                if (!frame.sb)
                    return;
                const pIn = parseFloat(aiPriceInField.text);
                const pOut = parseFloat(aiPriceOutField.text);
                const maxTok = parseInt(aiMaxTokensField.text, 10);
                const temp = parseFloat(aiTemperatureField.text);
                const ctxWin = parseInt(aiContextWindowField.text, 10);
                frame.sb.saveAiConfig(
                    aiBaseUrlField.text,
                    aiModelCombo.editText,
                    aiKeyField.text,
                    isNaN(pIn) ? 1.0 : pIn,
                    isNaN(pOut) ? 4.0 : pOut,
                    {
                        "provider": aiProviderCombo.currentValue || "custom",
                        "models": frame.aiFetchedModels.length > 0 ? frame.aiFetchedModels : [],
                        "max_tokens": isNaN(maxTok) ? 8192 : maxTok,
                        "temperature": isNaN(temp) ? 0.3 : temp,
                        "supports_image": aiSupportsImageCheck.checked,
                        "context_window": isNaN(ctxWin) ? 0 : ctxWin,
                        "allow_lan": aiAllowLanCheck.checked,
                        "fast_model": aiFastModelField.text,
                    },
                );
                aiKeyField.text = "";
            }

            function handleModelsFetched(ok, models, message) {
                aiStatusLabel.text = message;
                if (ok && models && models.length > 0) {
                    frame.aiFetchedModels = models;
                    if (!aiModelCombo.editText)
                        aiModelCombo.editText = models[0];
                }
            }

            function handleConnectionTested(ok, message) {
                aiStatusLabel.text = message;
            }

            function handleLocalProvidersDetected(found) {
                if (!found || found.length === 0) {
                    aiStatusLabel.text = qsTr("未检测到本机运行中的 Ollama (11434) 或 LM Studio (1234)");
                    return;
                }
                const first = found[0];
                const list = frame.sb ? frame.sb.aiProviders : [];
                for (let i = 0; i < list.length; ++i) {
                    if (list[i].id === first.provider) {
                        aiProviderCombo.currentIndex = i;
                        break;
                    }
                }
                aiBaseUrlField.text = first.base_url || "";
                aiTabFlick.lastPresetUrl = first.base_url || "";
                if (first.models && first.models.length > 0) {
                    frame.aiFetchedModels = first.models;
                    aiModelCombo.editText = first.models[0];
                }
                aiKeyField.text = "";
                aiKeyField.placeholderText = qsTr("本地服务无需 API Key");
                aiStatusLabel.text = qsTr("已检测到 %1，共 %2 个本地模型").arg(first.name).arg((first.models || []).length);
            }

            ColumnLayout {
                id: aiTabCol
                width: Math.max(0, aiTabFlick.width - 12)
                spacing: Theme.spacingMd

                FSection {
                    title: qsTr("AI 模型与密钥")
                    Layout.fillWidth: true
                    Layout.minimumWidth: 0

                    GridLayout {
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        columns: 2
                        columnSpacing: Theme.spacingMd
                        rowSpacing: Theme.spacingSm

                        Text {
                            text: qsTr("供应商")
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.fs(12)
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            spacing: Theme.spacingSm

                            FComboBox {
                                id: aiProviderCombo
                                objectName: "aiProvider"
                                Layout.fillWidth: true
                                Layout.minimumWidth: 0
                                textRole: "name"
                                valueRole: "id"
                                model: frame.sb ? frame.sb.aiProviders : []
                                onActivated: {
                                    const list = frame.sb ? frame.sb.aiProviders : [];
                                    const p = list[currentIndex];
                                    if (!p)
                                        return;
                                    const curUrl = (aiBaseUrlField.text || "").trim();
                                    const isKnownPreset = !curUrl || curUrl === aiTabFlick.lastPresetUrl
                                        || list.some(item => item.base_url && item.base_url === curUrl);
                                    if (p.base_url && isKnownPreset) {
                                        aiBaseUrlField.text = p.base_url;
                                        aiTabFlick.lastPresetUrl = p.base_url;
                                    }
                                    if (p.default_model && !aiModelCombo.editText.trim())
                                        aiModelCombo.editText = p.default_model;
                                    if (p.requires_key === false) {
                                        aiKeyField.placeholderText = qsTr("本地服务无需 API Key（可留空）");
                                        aiProvidersHint.text = qsTr("本地模型免密钥运行；如服务在局域网其他机器，请勾选下方「允许局域网地址」。");
                                    } else {
                                        aiKeyField.placeholderText = qsTr("留空 = 不改动已存密钥");
                                        aiProvidersHint.text = !p.supports_model_list
                                            ? qsTr("该供应商不一定提供标准 /models，获取可能失败，可直接手填模型名")
                                            : "";
                                    }
                                }
                            }

                            FButton {
                                objectName: "aiDetectLocal"
                                text: qsTr("检测本地模型")
                                compact: true
                                Layout.fillWidth: false
                                Layout.preferredWidth: implicitWidth
                                onClicked: {
                                    if (!frame.sb)
                                        return;
                                    aiStatusLabel.text = qsTr("正在探测本机 Ollama / LM Studio…");
                                    frame.sb.detectLocalAiProviders();
                                }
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
                            Layout.minimumWidth: 0
                            placeholderText: "https://api.deepseek.com/v1"
                        }

                        Text {
                            text: qsTr("主模型")
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.fs(12)
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            spacing: Theme.spacingSm

                            FComboBox {
                                id: aiModelCombo
                                objectName: "aiModelCombo"
                                Layout.fillWidth: true
                                Layout.minimumWidth: 0
                                editable: true
                                model: frame.aiFetchedModels.length > 0 ? frame.aiFetchedModels
                                                                         : (frame.sb ? frame.sb.aiModels : [])
                                onActivated: {
                                    if (!frame.sb)
                                        return;
                                    const cap = frame.sb.inferAiModelCapabilities(currentText);
                                    if (cap) {
                                        aiSupportsImageCheck.checked = !!cap.supports_image;
                                        if (cap.context_window > 0 && (!aiContextWindowField.text || aiContextWindowField.text === "0"))
                                            aiContextWindowField.text = String(cap.context_window);
                                    }
                                }
                            }

                            FButton {
                                objectName: "aiFetchModels"
                                text: frame.sb && frame.sb.aiModelsLoading ? qsTr("获取中…") : qsTr("获取模型")
                                compact: true
                                Layout.fillWidth: false
                                Layout.preferredWidth: implicitWidth
                                enabled: !frame.sb || !frame.sb.aiModelsLoading
                                onClicked: {
                                    if (!frame.sb) {
                                        aiStatusLabel.text = qsTr("没有桥");
                                        return;
                                    }
                                    aiStatusLabel.text = qsTr("正在获取模型…");
                                    frame.sb.fetchAiModels(aiBaseUrlField.text, aiKeyField.text, {
                                        "provider": aiProviderCombo.currentValue || "custom",
                                        "allow_lan": aiAllowLanCheck.checked,
                                    });
                                }
                            }
                        }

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
                            Layout.minimumWidth: 0
                            echoMode: TextInput.Password
                            placeholderText: qsTr("留空 = 不改动已存密钥")
                        }

                        Text {
                            text: qsTr("轻量模型（可选）")
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.fs(12)
                        }
                        FTextField {
                            id: aiFastModelField
                            objectName: "aiFastModel"
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            placeholderText: qsTr("留空 = 与主模型相同（用于快速摘要/标题生成）")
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
                            Layout.minimumWidth: 0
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
                            Layout.minimumWidth: 0
                            placeholderText: "4.0"
                        }

                        Text {
                            text: qsTr("上下文窗口")
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.fs(12)
                        }
                        FTextField {
                            id: aiContextWindowField
                            objectName: "aiContextWindow"
                            Layout.fillWidth: true
                            Layout.minimumWidth: 0
                            placeholderText: qsTr("0 = 自动（如 128000 / 200000）")
                        }
                    }

                    Flow {
                        Layout.fillWidth: true
                        spacing: Theme.spacingMd

                        FCheckBox {
                            id: aiSupportsImageCheck
                            objectName: "aiSupportsImage"
                            text: qsTr("支持图片输入（多模态）")
                        }

                        FCheckBox {
                            id: aiAllowLanCheck
                            objectName: "aiAllowLan"
                            text: qsTr("允许局域网地址（192.168 / 10.x）")
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        spacing: Theme.spacingSm

                        Text {
                            text: qsTr("输出上限")
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.fs(12)
                        }
                        FTextField {
                            id: aiMaxTokensField
                            objectName: "aiMaxTokens"
                            Layout.preferredWidth: 84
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
                            Layout.preferredWidth: 64
                            placeholderText: "0.3"
                        }

                        Item { Layout.fillWidth: true }

                        Text {
                            text: frame.sb ? frame.sb.aiUsageText : ""
                            color: Theme.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.fs(11)
                            elide: Text.ElideRight
                        }
                    }

                    RowLayout {
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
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
                                frame.sb.testAiConnection(
                                    aiBaseUrlField.text,
                                    aiModelCombo.editText,
                                    aiKeyField.text,
                                    {
                                        "provider": aiProviderCombo.currentValue || "custom",
                                        "allow_lan": aiAllowLanCheck.checked,
                                    }
                                );
                            }
                        }
                        FButton {
                            objectName: "aiPreviewPrompt"
                            text: aiTabFlick.promptPreviewVisible ? qsTr("收起 Prompt") : qsTr("预览 Prompt")
                            compact: true
                            onClicked: {
                                aiTabFlick.promptPreviewVisible = !aiTabFlick.promptPreviewVisible;
                                if (aiTabFlick.promptPreviewVisible && frame.sb)
                                    aiPromptPreviewArea.text = frame.sb.previewAiPrompt();
                            }
                        }

                        Item { Layout.fillWidth: true }
                    }

                    Text {
                        id: aiProvidersHint
                        Layout.fillWidth: true
                        visible: text !== ""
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
                        visible: text !== ""
                        text: ""
                        wrapMode: Text.Wrap
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fs(11)
                    }

                    Rectangle {
                        visible: aiTabFlick.promptPreviewVisible
                        Layout.fillWidth: true
                        Layout.preferredHeight: 160
                        radius: Theme.radiusSmall
                        color: Theme.bgSurface
                        border.width: 1
                        border.color: Theme.border

                        ScrollView {
                            anchors.fill: parent
                            anchors.margins: 6
                            clip: true

                            TextArea {
                                id: aiPromptPreviewArea
                                readOnly: true
                                wrapMode: TextEdit.Wrap
                                selectByMouse: true
                                color: Theme.textSecondary
                                font.family: Theme.fontFamily
                                font.pixelSize: Theme.fs(11)
                                background: null
                            }
                        }
                    }

                    Text {
                        Layout.fillWidth: true
                        text: qsTr("AI 默认只读：不会擅自修改库存、计划或订单；所有写操作均以提案卡片由你勾选确认。密钥在 Windows 上用 DPAPI 绑定当前账户加密存储。")
                        wrapMode: Text.Wrap
                        color: Theme.textSecondary
                        font.family: Theme.fontFamily
                        font.pixelSize: Theme.fs(11)
                    }
                }
            }
        }
            }
        }
    }

    /* 若用户本轮打开过「AI」页，则由「应用 / 确定」统一落盘；未访问过则无需重复写盘。 */
    function saveAiFields() {
        if (aiTabLoader.item)
            aiTabLoader.item.saveAiFields()
    }

    Component.onCompleted: {
        if (frame.sb) {
            tabBar.currentIndex = frame.sb.initialTab
            frame.ensureTabLoaded(frame.sb.initialTab)
        }
    }

    Connections {
        target: frame.sb
        function onAiModelsFetched(ok, models, message) {
            if (aiTabLoader.item)
                aiTabLoader.item.handleModelsFetched(ok, models, message)
        }
        function onAiConnectionTested(ok, message) {
            if (aiTabLoader.item)
                aiTabLoader.item.handleConnectionTested(ok, message)
        }
        function onAiLocalProvidersDetected(found) {
            if (aiTabLoader.item)
                aiTabLoader.item.handleLocalProvidersDetected(found)
        }
    }
}
