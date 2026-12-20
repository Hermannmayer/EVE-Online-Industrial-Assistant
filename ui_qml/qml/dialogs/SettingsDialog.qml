import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import "../components"

/* 系统设置对话框：左侧导航栏（常规 / 主题 / AI / 备份）+ 右侧懒加载卡片区。
 *
 * 设计要点：
 * - 非当前分组首次切换时才实例化 Loader，并惰性触发后端读取，消除打开卡顿。
 * - 主题与备份选项即时落盘生效；常规与 AI 为表单分组，经底部「应用 / 确定」统一保存。
 * - AI 主模型与轻量模型使用独立 FTextField + 本地字符串状态，下拉 FMenu 仅在用户点击时写入，
 *   彻底避免刷新模型列表冲掉已填自定义模型名。
 */

FDialogFrame {
    id: frame

    readonly property var sb: typeof bridge !== "undefined" ? bridge : null
    property int currentNavIndex: 0
    property var aiFetchedModels: []

    //: 惰性装载标记（兼容 tests/test_stability_perf_ux.py）
    property bool appearanceLoaded: false
    property bool backupLoaded: false
    property bool aiLoaded: false

    //: 表单脏状态追踪（常规 & AI）
    property bool generalDirty: false
    property bool aiDirty: false
    readonly property bool hasDirty: generalDirty || aiDirty

    function ensureTabLoaded(idx) {
        if (idx === 1) {
            appearanceLoaded = true;
        } else if (idx === 2) {
            aiLoaded = true;
            if (frame.sb)
                frame.sb.ensure_ai_loaded();
        } else if (idx === 3) {
            backupLoaded = true;
            if (frame.sb)
                frame.sb.ensure_backup_loaded();
        }
    }

    function selectNav(idx) {
        currentNavIndex = idx;
        ensureTabLoaded(idx);
    }

    function saveAiFields() {
        if (aiTabLoader.item) {
            aiTabLoader.item.saveAiFields();
            aiDirty = false;
        }
    }

    dlg: frame.sb
    applyVisible: true
    applyText: frame.hasDirty ? qsTr("应用 *") : qsTr("应用")

    onApplyRequested: {
        frame.saveAiFields();
        if (frame.sb)
            frame.sb.apply();
        frame.generalDirty = false;
    }
    onAcceptRequested: {
        frame.saveAiFields();
        frame.generalDirty = false;
    }

    RowLayout {
        Layout.fillWidth: true
        Layout.fillHeight: true
        spacing: Theme.spacingMd

        // ═══════════════════════════════════════════════════
        //  左侧导航栏（156px）
        // ═══════════════════════════════════════════════════

        Rectangle {
            id: navRail
            objectName: "settingsTabs"
            Layout.preferredWidth: Math.round(156 * Theme.fontScale)
            Layout.fillHeight: true
            radius: Theme.radius
            color: Theme.bgSurface
            border.width: 1
            border.color: Theme.border

            property int currentIndex: frame.currentNavIndex

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: Theme.spacingSm
                spacing: Theme.spacingXs

                Text {
                    Layout.fillWidth: true
                    Layout.leftMargin: Theme.spacingSm
                    Layout.topMargin: Theme.spacingXs
                    Layout.bottomMargin: Theme.spacingXs
                    text: qsTr("系统设置")
                    color: Theme.textSecondary
                    font.family: Theme.fontFamily
                    font.pixelSize: Math.round(11 * Theme.fontScale)
                    font.weight: Font.DemiBold
                }

                Repeater {
                    model: [
                        { idx: 0, label: qsTr("常规"), icon: "gear-six", dirty: frame.generalDirty, live: false },
                        { idx: 1, label: qsTr("主题"), icon: "palette", dirty: false, live: true },
                        { idx: 2, label: qsTr("AI"), icon: "sparkle", dirty: frame.aiDirty, live: false },
                        { idx: 3, label: qsTr("备份"), icon: "database", dirty: false, live: true }
                    ]

                    delegate: Rectangle {
                        id: navItem
                        required property var modelData
                        readonly property bool active: frame.currentNavIndex === modelData.idx

                        Layout.fillWidth: true
                        Layout.preferredHeight: Math.round(36 * Theme.fontScale)
                        radius: Theme.radiusSmall
                        color: active
                               ? Theme.tableRowSelectedBg
                               : (navMouse.containsMouse ? Theme.tableRowHoverBg : "transparent")
                        border.width: active ? 1 : 0
                        border.color: Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, 0.35)

                        // 左侧选中指示条
                        Rectangle {
                            visible: navItem.active
                            anchors.left: parent.left
                            anchors.top: parent.top
                            anchors.bottom: parent.bottom
                            anchors.topMargin: 6
                            anchors.bottomMargin: 6
                            width: 3
                            radius: 1
                            color: Theme.primary
                        }

                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: Theme.spacingMd
                            anchors.rightMargin: Theme.spacingSm
                            spacing: Theme.spacingSm

                            Text {
                                Layout.fillWidth: true
                                text: navItem.modelData.label
                                color: navItem.active ? Theme.textBright : Theme.textPrimary
                                font.family: Theme.fontFamily
                                font.pixelSize: Math.round(13 * Theme.fontScale)
                                font.weight: navItem.active ? Font.DemiBold : Font.Normal
                                elide: Text.ElideRight
                            }

                            // 未保存红/橙点
                            Rectangle {
                                visible: !!navItem.modelData.dirty
                                width: 6
                                height: 6
                                radius: 3
                                color: Theme.primary
                            }
                        }

                        MouseArea {
                            id: navMouse
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: frame.selectNav(navItem.modelData.idx)
                        }
                    }
                }

                Item { Layout.fillHeight: true }

                Rectangle {
                    Layout.fillWidth: true
                    visible: frame.hasDirty
                    height: Math.round(28 * Theme.fontScale)
                    radius: Theme.radiusSmall
                    color: Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, 0.14)
                    border.width: 1
                    border.color: Qt.rgba(Theme.primary.r, Theme.primary.g, Theme.primary.b, 0.35)

                    RowLayout {
                        anchors.centerIn: parent
                        spacing: 6
                        Rectangle {
                            width: 6
                            height: 6
                            radius: 3
                            color: Theme.primary
                        }
                        Text {
                            text: qsTr("有未保存修改")
                            color: Theme.textBright
                            font.family: Theme.fontFamily
                            font.pixelSize: Math.round(11 * Theme.fontScale)
                        }
                    }
                }
            }
        }

        // ═══════════════════════════════════════════════════
        //  右侧内容区（StackLayout + 懒加载 Loader）
        // ═══════════════════════════════════════════════════

        StackLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumWidth: 0
            currentIndex: frame.currentNavIndex

            // ───────────────────────────────────────────────
            //  0: 常规
            // ───────────────────────────────────────────────
            ScrollView {
                clip: true
                ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                contentWidth: availableWidth

                ColumnLayout {
                    width: parent.width
                    spacing: Theme.spacingMd

                    Text {
                        text: qsTr("常规")
                        color: Theme.textBright
                        font.family: Theme.fontFamily
                        font.pixelSize: Math.round(16 * Theme.fontScale)
                        font.weight: Font.DemiBold
                    }

                    // 价格自动更新
                    FCard {
                        Layout.fillWidth: true
                        implicitHeight: priceCol.implicitHeight + Theme.spacingMd * 2
                        interactive: false

                        ColumnLayout {
                            id: priceCol
                            anchors.fill: parent
                            spacing: Theme.spacingSm

                            Text {
                                text: qsTr("价格自动更新")
                                color: Theme.textBright
                                font.family: Theme.fontFamily
                                font.pixelSize: Math.round(13 * Theme.fontScale)
                                font.weight: Font.DemiBold
                            }

                            FCheckBox {
                                objectName: "autoUpdateCheck"
                                text: qsTr("启用自动更新")
                                checked: frame.sb ? frame.sb.autoUpdate : false
                                onToggled: {
                                    if (frame.sb)
                                        frame.sb.setAutoUpdate(checked);
                                    frame.generalDirty = true;
                                }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: Theme.spacingSm

                                Text {
                                    text: qsTr("更新间隔")
                                    Layout.preferredWidth: Math.round(76 * Theme.fontScale)
                                    color: Theme.textSecondary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: Math.round(12 * Theme.fontScale)
                                }

                                FSpinBox {
                                    objectName: "intervalSpin"
                                    Layout.preferredWidth: Math.round(132 * Theme.fontScale)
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
                                    onValueModified: {
                                        if (frame.sb)
                                            frame.sb.setInterval(value);
                                        frame.generalDirty = true;
                                    }
                                }

                                Item { Layout.fillWidth: true }
                            }
                        }
                    }

                    // 界面字号
                    FCard {
                        Layout.fillWidth: true
                        implicitHeight: fontCol.implicitHeight + Theme.spacingMd * 2
                        interactive: false

                        ColumnLayout {
                            id: fontCol
                            anchors.fill: parent
                            spacing: Theme.spacingSm

                            Text {
                                text: qsTr("界面字号")
                                color: Theme.textBright
                                font.family: Theme.fontFamily
                                font.pixelSize: Math.round(13 * Theme.fontScale)
                                font.weight: Font.DemiBold
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: Theme.spacingSm

                                Text {
                                    text: qsTr("全局字号")
                                    Layout.preferredWidth: Math.round(76 * Theme.fontScale)
                                    color: Theme.textSecondary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: Math.round(12 * Theme.fontScale)
                                }

                                FSpinBox {
                                    objectName: "fontSizeSpin"
                                    Layout.preferredWidth: Math.round(108 * Theme.fontScale)
                                    from: frame.sb ? frame.sb.fontSizeMin : 10
                                    to: frame.sb ? frame.sb.fontSizeMax : 20
                                    value: frame.sb ? frame.sb.fontSize : 13
                                    textFromValue: function (v) {
                                        return v + " px";
                                    }
                                    valueFromText: function (t) {
                                        const n = parseInt(t, 10);
                                        return isNaN(n) ? 13 : Math.max(10, Math.min(20, n));
                                    }
                                    onValueModified: {
                                        if (frame.sb)
                                            frame.sb.setFontSize(value);
                                        frame.generalDirty = true;
                                    }
                                }

                                Text {
                                    text: qsTr("范围 10–20 px")
                                    color: Theme.textSecondary
                                    font.family: Theme.fontFamily
                                    font.pixelSize: Math.round(11 * Theme.fontScale)
                                }

                                Item { Layout.fillWidth: true }
                            }
                        }
                    }

                    // 工具
                    FCard {
                        Layout.fillWidth: true
                        implicitHeight: toolsCol.implicitHeight + Theme.spacingMd * 2
                        interactive: false

                        ColumnLayout {
                            id: toolsCol
                            anchors.fill: parent
                            spacing: Theme.spacingSm

                            Text {
                                text: qsTr("工具")
                                color: Theme.textBright
                                font.family: Theme.fontFamily
                                font.pixelSize: Math.round(13 * Theme.fontScale)
                                font.weight: Font.DemiBold
                            }

                            RowLayout {
                                spacing: Theme.spacingSm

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

                                Item { Layout.fillWidth: true }
                            }
                        }
                    }

                    Item { Layout.fillHeight: true }
                }
            }

            // ───────────────────────────────────────────────
            //  1: 主题（惰性装载）
            // ───────────────────────────────────────────────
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

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: Theme.spacingSm

                                Text {
                                    text: qsTr("主题")
                                    color: Theme.textBright
                                    font.family: Theme.fontFamily
                                    font.pixelSize: Math.round(16 * Theme.fontScale)
                                    font.weight: Font.DemiBold
                                }

                                Rectangle {
                                    implicitWidth: liveBadgeTheme.implicitWidth + 12
                                    implicitHeight: liveBadgeTheme.implicitHeight + 4
                                    radius: height / 2
                                    color: Qt.rgba(Theme.accentGreen.r, Theme.accentGreen.g, Theme.accentGreen.b, 0.16)
                                    border.width: 1
                                    border.color: Qt.rgba(Theme.accentGreen.r, Theme.accentGreen.g, Theme.accentGreen.b, 0.45)

                                    Text {
                                        id: liveBadgeTheme
                                        anchors.centerIn: parent
                                        text: qsTr("实时生效")
                                        color: Theme.accentGreen
                                        font.family: Theme.fontFamily
                                        font.pixelSize: Math.round(10 * Theme.fontScale)
                                    }
                                }

                                Item { Layout.fillWidth: true }
                            }

                            // 2 列主题卡片（深色主题 / 浅色主题）
                            FCard {
                                Layout.fillWidth: true
                                implicitHeight: cardsCol.implicitHeight + Theme.spacingMd * 2
                                interactive: false

                                ColumnLayout {
                                    id: cardsCol
                                    anchors.fill: parent
                                    spacing: Theme.spacingSm

                                    Text {
                                        text: qsTr("外观模式")
                                        color: Theme.textBright
                                        font.family: Theme.fontFamily
                                        font.pixelSize: Math.round(13 * Theme.fontScale)
                                        font.weight: Font.DemiBold
                                    }

                                    FThemeCards {
                                        Layout.fillWidth: true
                                        source: frame.sb ? frame.sb.themeSelector : null
                                    }
                                }
                            }

                            // 视觉与动效
                            FCard {
                                objectName: "rhineVisualSection"
                                Layout.fillWidth: true
                                implicitHeight: visualCol.implicitHeight + Theme.spacingMd * 2
                                interactive: false

                                ColumnLayout {
                                    id: visualCol
                                    anchors.fill: parent
                                    spacing: Theme.spacingSm

                                    Text {
                                        text: qsTr("视觉与动效")
                                        color: Theme.textBright
                                        font.family: Theme.fontFamily
                                        font.pixelSize: Math.round(13 * Theme.fontScale)
                                        font.weight: Font.DemiBold
                                    }

                                    // 强调色
                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: Theme.spacingSm

                                        Text {
                                            text: qsTr("强调色")
                                            Layout.preferredWidth: Math.round(72 * Theme.fontScale)
                                            color: Theme.textSecondary
                                            font.family: Theme.fontFamily
                                            font.pixelSize: Math.round(12 * Theme.fontScale)
                                        }

                                        Flow {
                                            Layout.fillWidth: true
                                            spacing: Theme.spacingXs

                                            Repeater {
                                                model: Theme.rhineAccentPresets
                                                delegate: Rectangle {
                                                    required property var modelData
                                                    readonly property bool active: Theme.rhineAccent === modelData.id
                                                    width: swatchRow.implicitWidth + 16
                                                    height: Math.round(28 * Theme.fontScale)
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
                                    }

                                    // 背景纹理
                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: Theme.spacingSm

                                        Text {
                                            text: qsTr("背景纹理")
                                            Layout.preferredWidth: Math.round(72 * Theme.fontScale)
                                            color: Theme.textSecondary
                                            font.family: Theme.fontFamily
                                            font.pixelSize: Math.round(12 * Theme.fontScale)
                                        }

                                        Flow {
                                            Layout.fillWidth: true
                                            spacing: Theme.spacingXs

                                            Repeater {
                                                model: [
                                                    { id: "horizon", label: qsTr("地平线") },
                                                    { id: "grid", label: qsTr("网格") },
                                                    { id: "clean", label: qsTr("纯净") }
                                                ]
                                                delegate: Rectangle {
                                                    required property var modelData
                                                    readonly property bool active: Theme.rhineBgMode === modelData.id
                                                    width: bgOptText.implicitWidth + 20
                                                    height: Math.round(28 * Theme.fontScale)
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
                                    }

                                    // 切页转场
                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: Theme.spacingSm

                                        Text {
                                            text: qsTr("切页转场")
                                            Layout.preferredWidth: Math.round(72 * Theme.fontScale)
                                            color: Theme.textSecondary
                                            font.family: Theme.fontFamily
                                            font.pixelSize: Math.round(12 * Theme.fontScale)
                                        }

                                        Flow {
                                            Layout.fillWidth: true
                                            spacing: Theme.spacingXs

                                            Repeater {
                                                model: [
                                                    { id: "iris", label: qsTr("光圈") },
                                                    { id: "glitch", label: qsTr("故障") },
                                                    { id: "none", label: qsTr("关闭") }
                                                ]
                                                delegate: Rectangle {
                                                    required property var modelData
                                                    readonly property bool active: Theme.rhineTransition === modelData.id
                                                    width: trOptText.implicitWidth + 20
                                                    height: Math.round(28 * Theme.fontScale)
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
                                    }

                                    // Logo 样式
                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: Theme.spacingSm

                                        Text {
                                            text: qsTr("Logo 样式")
                                            Layout.preferredWidth: Math.round(72 * Theme.fontScale)
                                            color: Theme.textSecondary
                                            font.family: Theme.fontFamily
                                            font.pixelSize: Math.round(12 * Theme.fontScale)
                                        }

                                        Flow {
                                            Layout.fillWidth: true
                                            spacing: Theme.spacingXs

                                            Repeater {
                                                model: [
                                                    { id: "cell", label: qsTr("光晕") },
                                                    { id: "plate", label: qsTr("铭牌") }
                                                ]
                                                delegate: Rectangle {
                                                    required property var modelData
                                                    readonly property bool active: Theme.rhineLogoStyle === modelData.id
                                                    width: lgOptText.implicitWidth + 20
                                                    height: Math.round(28 * Theme.fontScale)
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
                                    }

                                    // 开关与预览
                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: Theme.spacingMd

                                        FCheckBox {
                                            objectName: "rhineSplashCheck"
                                            text: qsTr("启动动画")
                                            checked: Theme.rhineSplashEnabled
                                            onToggled: Theme.setRhineOption("splash_enabled", checked)
                                        }

                                        FCheckBox {
                                            objectName: "rhineToastCheck"
                                            text: qsTr("浮窗通知")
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
                                            onClicked: Theme.triggerToastPreview(qsTr("浮窗通知"), qsTr("视觉与动效设置已生效"))
                                        }
                                    }
                                }
                            }

                            Item { Layout.fillHeight: true }
                        }
                    }
                }
            }

            // ───────────────────────────────────────────────
            //  2: AI（惰性装载，分组卡片 + 独立 FTextField 修复模型保存丢失）
            // ───────────────────────────────────────────────
            Loader {
                id: aiTabLoader
                Layout.fillWidth: true
                Layout.fillHeight: true
                active: frame.aiLoaded
                sourceComponent: Component {
                    ScrollView {
                        id: aiTabScroll
                        clip: true
                        ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                        contentWidth: availableWidth

                        property string aiModelText: ""
                        property string aiFastModelText: ""
                        property string lastPresetUrl: ""
                        property bool promptPreviewVisible: false
                        property bool initializing: true

                        Component.onCompleted: refreshAiFields()

                        function refreshAiFields() {
                            if (!frame.sb)
                                return;
                            initializing = true;
                            const cfg = frame.sb.loadAiConfig();
                            aiBaseUrlField.text = cfg.base_url || "";
                            aiTabScroll.lastPresetUrl = cfg.base_url || "";
                            aiTabScroll.setModelText(cfg.model || "");
                            aiTabScroll.setFastModelText(cfg.fast_model || "");
                            aiKeyField.text = "";
                            aiKeyField.placeholderText = cfg.api_key
                                ? qsTr("已存 %1（留空不改）").arg(cfg.api_key)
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
                            initializing = false;
                            frame.aiDirty = false;
                        }

                        function setModelText(val) {
                            const s = String(val || "");
                            aiTabScroll.aiModelText = s;
                            if (aiModelField.text !== s)
                                aiModelField.text = s;
                        }

                        function setFastModelText(val) {
                            const s = String(val || "");
                            aiTabScroll.aiFastModelText = s;
                            if (aiFastModelField.text !== s)
                                aiFastModelField.text = s;
                        }

                        function markDirty() {
                            if (!initializing)
                                frame.aiDirty = true;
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
                                aiTabScroll.aiModelText,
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
                                    "fast_model": aiTabScroll.aiFastModelText,
                                }
                            );
                            aiKeyField.text = "";
                            frame.aiDirty = false;
                        }

                        function availableModels() {
                            return frame.aiFetchedModels.length > 0
                                ? frame.aiFetchedModels
                                : (frame.sb ? frame.sb.aiModels : []);
                        }

                        function applyModelSelection(modelName) {
                            aiTabScroll.setModelText(modelName);
                            markDirty();
                            if (!frame.sb)
                                return;
                            const cap = frame.sb.inferAiModelCapabilities(modelName);
                            if (cap) {
                                aiSupportsImageCheck.checked = !!cap.supports_image;
                                if (cap.context_window > 0 && (!aiContextWindowField.text || aiContextWindowField.text === "0"))
                                    aiContextWindowField.text = String(cap.context_window);
                            }
                        }

                        function handleModelsFetched(ok, models, message) {
                            aiStatusLabel.text = message;
                            if (ok && models && models.length > 0) {
                                frame.aiFetchedModels = models;
                                // 仅当当前模型为空时才自动填入第一项，绝不覆盖用户已填模型名
                                if (!aiTabScroll.aiModelText.trim()) {
                                    aiTabScroll.setModelText(models[0]);
                                    markDirty();
                                }
                            }
                        }

                        function handleConnectionTested(ok, message) {
                            aiStatusLabel.text = message;
                        }

                        function handleLocalProvidersDetected(found) {
                            if (!found || found.length === 0) {
                                aiStatusLabel.text = qsTr("未检测到本机 Ollama (11434) 或 LM Studio (1234)");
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
                            aiTabScroll.lastPresetUrl = first.base_url || "";
                            if (first.models && first.models.length > 0) {
                                frame.aiFetchedModels = first.models;
                                if (!aiTabScroll.aiModelText.trim())
                                    aiTabScroll.setModelText(first.models[0]);
                            }
                            aiKeyField.text = "";
                            aiKeyField.placeholderText = qsTr("本地服务无需 API Key");
                            aiStatusLabel.text = qsTr("已检测到 %1，共 %2 个本地模型").arg(first.name).arg((first.models || []).length);
                            markDirty();
                        }

                        ColumnLayout {
                            width: Math.max(0, aiTabScroll.availableWidth - 4)
                            spacing: Theme.spacingMd

                            Text {
                                text: qsTr("AI")
                                color: Theme.textBright
                                font.family: Theme.fontFamily
                                font.pixelSize: Math.round(16 * Theme.fontScale)
                                font.weight: Font.DemiBold
                            }

                            // ── 卡片 1：连接与模型 ──
                            FCard {
                                Layout.fillWidth: true
                                Layout.minimumWidth: 0
                                implicitHeight: connCol.implicitHeight + Theme.spacingMd * 2
                                interactive: false

                                ColumnLayout {
                                    id: connCol
                                    anchors.fill: parent
                                    spacing: Theme.spacingSm

                                    Text {
                                        text: qsTr("连接与模型")
                                        color: Theme.textBright
                                        font.family: Theme.fontFamily
                                        font.pixelSize: Math.round(13 * Theme.fontScale)
                                        font.weight: Font.DemiBold
                                    }

                                    GridLayout {
                                        Layout.fillWidth: true
                                        Layout.minimumWidth: 0
                                        columns: 2
                                        columnSpacing: Theme.spacingMd
                                        rowSpacing: Theme.spacingSm

                                        // 供应商
                                        Text {
                                            text: qsTr("供应商")
                                            color: Theme.textSecondary
                                            font.family: Theme.fontFamily
                                            font.pixelSize: Math.round(12 * Theme.fontScale)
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
                                                    const isKnownPreset = !curUrl || curUrl === aiTabScroll.lastPresetUrl
                                                        || list.some(item => item.base_url && item.base_url === curUrl);
                                                    if (p.base_url && isKnownPreset) {
                                                        aiBaseUrlField.text = p.base_url;
                                                        aiTabScroll.lastPresetUrl = p.base_url;
                                                    }
                                                    if (p.default_model && !aiTabScroll.aiModelText.trim())
                                                        aiTabScroll.setModelText(p.default_model);
                                                    if (p.requires_key === false) {
                                                        aiKeyField.placeholderText = qsTr("本地服务无需 API Key");
                                                        aiProvidersHint.text = qsTr("本地模型免密钥运行；如服务在局域网其他机器，请勾选允许局域网地址。");
                                                    } else {
                                                        aiKeyField.placeholderText = qsTr("留空不改");
                                                        aiProvidersHint.text = !p.supports_model_list
                                                            ? qsTr("该供应商可能不提供 /models 接口，可直接填写模型名")
                                                            : "";
                                                    }
                                                    aiTabScroll.markDirty();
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
                                                    aiStatusLabel.text = qsTr("正在检测本机模型…");
                                                    frame.sb.detectLocalAiProviders();
                                                }
                                            }
                                        }

                                        // Base URL
                                        Text {
                                            text: qsTr("Base URL")
                                            color: Theme.textSecondary
                                            font.family: Theme.fontFamily
                                            font.pixelSize: Math.round(12 * Theme.fontScale)
                                        }
                                        FTextField {
                                            id: aiBaseUrlField
                                            objectName: "aiBaseUrl"
                                            Layout.fillWidth: true
                                            Layout.minimumWidth: 0
                                            placeholderText: "https://api.deepseek.com/v1"
                                            onTextEdited: aiTabScroll.markDirty()
                                        }

                                        // API Key
                                        Text {
                                            text: qsTr("API Key")
                                            color: Theme.textSecondary
                                            font.family: Theme.fontFamily
                                            font.pixelSize: Math.round(12 * Theme.fontScale)
                                        }
                                        FTextField {
                                            id: aiKeyField
                                            objectName: "aiKey"
                                            Layout.fillWidth: true
                                            Layout.minimumWidth: 0
                                            echoMode: TextInput.Password
                                            placeholderText: qsTr("留空不改")
                                            onTextEdited: aiTabScroll.markDirty()
                                        }

                                        // 主模型（独立 FTextField，彻底脱离 ComboBox.model）
                                        Text {
                                            text: qsTr("主模型")
                                            color: Theme.textSecondary
                                            font.family: Theme.fontFamily
                                            font.pixelSize: Math.round(12 * Theme.fontScale)
                                        }
                                        RowLayout {
                                            Layout.fillWidth: true
                                            Layout.minimumWidth: 0
                                            spacing: Theme.spacingSm

                                            FTextField {
                                                id: aiModelField
                                                objectName: "aiModel"
                                                Layout.fillWidth: true
                                                Layout.minimumWidth: 0
                                                placeholderText: qsTr("手动输入或从列表选择")
                                                onTextEdited: {
                                                    aiTabScroll.aiModelText = text;
                                                    aiTabScroll.markDirty();
                                                }
                                            }

                                            FButton {
                                                id: aiPickModelBtn
                                                objectName: "aiPickModel"
                                                text: qsTr("选择 ▾")
                                                compact: true
                                                Layout.fillWidth: false
                                                Layout.preferredWidth: implicitWidth
                                                enabled: aiTabScroll.availableModels().length > 0
                                                onClicked: aiModelMenu.popup(0, aiPickModelBtn.height)

                                                FMenu {
                                                    id: aiModelMenu
                                                    Repeater {
                                                        model: aiTabScroll.availableModels()
                                                        delegate: FMenuItem {
                                                            required property var modelData
                                                            text: String(modelData)
                                                            onTriggered: aiTabScroll.applyModelSelection(String(modelData))
                                                        }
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
                                                    if (!frame.sb)
                                                        return;
                                                    aiStatusLabel.text = qsTr("正在获取模型…");
                                                    frame.sb.fetchAiModels(aiBaseUrlField.text, aiKeyField.text, {
                                                        "provider": aiProviderCombo.currentValue || "custom",
                                                        "allow_lan": aiAllowLanCheck.checked,
                                                    });
                                                }
                                            }
                                        }

                                        // 轻量模型（同样使用独立 FTextField + FMenu 选择）
                                        Text {
                                            text: qsTr("轻量模型")
                                            color: Theme.textSecondary
                                            font.family: Theme.fontFamily
                                            font.pixelSize: Math.round(12 * Theme.fontScale)
                                        }
                                        RowLayout {
                                            Layout.fillWidth: true
                                            Layout.minimumWidth: 0
                                            spacing: Theme.spacingSm

                                            FTextField {
                                                id: aiFastModelField
                                                objectName: "aiFastModel"
                                                Layout.fillWidth: true
                                                Layout.minimumWidth: 0
                                                placeholderText: qsTr("留空同主模型")
                                                onTextEdited: {
                                                    aiTabScroll.aiFastModelText = text;
                                                    aiTabScroll.markDirty();
                                                }
                                            }

                                            FButton {
                                                id: aiPickFastModelBtn
                                                objectName: "aiPickFastModel"
                                                text: qsTr("选择 ▾")
                                                compact: true
                                                Layout.fillWidth: false
                                                Layout.preferredWidth: implicitWidth
                                                enabled: aiTabScroll.availableModels().length > 0
                                                onClicked: aiFastModelMenu.popup(0, aiPickFastModelBtn.height)

                                                FMenu {
                                                    id: aiFastModelMenu
                                                    Repeater {
                                                        model: aiTabScroll.availableModels()
                                                        delegate: FMenuItem {
                                                            required property var modelData
                                                            text: String(modelData)
                                                            onTriggered: {
                                                                aiTabScroll.setFastModelText(String(modelData));
                                                                aiTabScroll.markDirty();
                                                            }
                                                        }
                                                    }
                                                }
                                            }
                                        }
                                    }

                                    Text {
                                        id: aiProvidersHint
                                        Layout.fillWidth: true
                                        visible: text !== ""
                                        text: ""
                                        wrapMode: Text.Wrap
                                        color: Theme.textSecondary
                                        font.family: Theme.fontFamily
                                        font.pixelSize: Math.round(11 * Theme.fontScale)
                                    }
                                }
                            }

                            // ── 卡片 2：参数配置 ──
                            FCard {
                                Layout.fillWidth: true
                                Layout.minimumWidth: 0
                                implicitHeight: paramCol.implicitHeight + Theme.spacingMd * 2
                                interactive: false

                                ColumnLayout {
                                    id: paramCol
                                    anchors.fill: parent
                                    spacing: Theme.spacingSm

                                    Text {
                                        text: qsTr("参数配置")
                                        color: Theme.textBright
                                        font.family: Theme.fontFamily
                                        font.pixelSize: Math.round(13 * Theme.fontScale)
                                        font.weight: Font.DemiBold
                                    }

                                    GridLayout {
                                        Layout.fillWidth: true
                                        columns: 4
                                        columnSpacing: Theme.spacingMd
                                        rowSpacing: Theme.spacingSm

                                        Text {
                                            text: qsTr("输出上限")
                                            color: Theme.textSecondary
                                            font.family: Theme.fontFamily
                                            font.pixelSize: Math.round(12 * Theme.fontScale)
                                        }
                                        FTextField {
                                            id: aiMaxTokensField
                                            objectName: "aiMaxTokens"
                                            Layout.fillWidth: true
                                            placeholderText: "8192"
                                            onTextEdited: aiTabScroll.markDirty()
                                        }

                                        Text {
                                            text: qsTr("温度")
                                            color: Theme.textSecondary
                                            font.family: Theme.fontFamily
                                            font.pixelSize: Math.round(12 * Theme.fontScale)
                                        }
                                        FTextField {
                                            id: aiTemperatureField
                                            objectName: "aiTemperature"
                                            Layout.fillWidth: true
                                            placeholderText: "0.3"
                                            onTextEdited: aiTabScroll.markDirty()
                                        }

                                        Text {
                                            text: qsTr("输入价 / 百万")
                                            color: Theme.textSecondary
                                            font.family: Theme.fontFamily
                                            font.pixelSize: Math.round(12 * Theme.fontScale)
                                        }
                                        FTextField {
                                            id: aiPriceInField
                                            objectName: "aiPriceIn"
                                            Layout.fillWidth: true
                                            placeholderText: "1.0"
                                            onTextEdited: aiTabScroll.markDirty()
                                        }

                                        Text {
                                            text: qsTr("输出价 / 百万")
                                            color: Theme.textSecondary
                                            font.family: Theme.fontFamily
                                            font.pixelSize: Math.round(12 * Theme.fontScale)
                                        }
                                        FTextField {
                                            id: aiPriceOutField
                                            objectName: "aiPriceOut"
                                            Layout.fillWidth: true
                                            placeholderText: "4.0"
                                            onTextEdited: aiTabScroll.markDirty()
                                        }

                                        Text {
                                            text: qsTr("上下文窗口")
                                            color: Theme.textSecondary
                                            font.family: Theme.fontFamily
                                            font.pixelSize: Math.round(12 * Theme.fontScale)
                                        }
                                        FTextField {
                                            id: aiContextWindowField
                                            objectName: "aiContextWindow"
                                            Layout.fillWidth: true
                                            placeholderText: qsTr("0 = 自动")
                                            onTextEdited: aiTabScroll.markDirty()
                                        }

                                        Item { Layout.columnSpan: 2; Layout.fillWidth: true }
                                    }

                                    Flow {
                                        Layout.fillWidth: true
                                        spacing: Theme.spacingMd

                                        FCheckBox {
                                            id: aiSupportsImageCheck
                                            objectName: "aiSupportsImage"
                                            text: qsTr("支持图片输入（多模态）")
                                            onToggled: aiTabScroll.markDirty()
                                        }

                                        FCheckBox {
                                            id: aiAllowLanCheck
                                            objectName: "aiAllowLan"
                                            text: qsTr("允许局域网地址")
                                            onToggled: aiTabScroll.markDirty()
                                        }
                                    }
                                }
                            }

                            // ── 卡片 3：用量与诊断 ──
                            FCard {
                                Layout.fillWidth: true
                                Layout.minimumWidth: 0
                                implicitHeight: diagCol.implicitHeight + Theme.spacingMd * 2
                                interactive: false

                                ColumnLayout {
                                    id: diagCol
                                    anchors.fill: parent
                                    spacing: Theme.spacingSm

                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: Theme.spacingSm

                                        Text {
                                            text: qsTr("用量与诊断")
                                            color: Theme.textBright
                                            font.family: Theme.fontFamily
                                            font.pixelSize: Math.round(13 * Theme.fontScale)
                                            font.weight: Font.DemiBold
                                        }

                                        Item { Layout.fillWidth: true }

                                        Text {
                                            text: frame.sb ? frame.sb.aiUsageText : ""
                                            color: Theme.textSecondary
                                            font.family: Theme.fontFamily
                                            font.pixelSize: Math.round(11 * Theme.fontScale)
                                            elide: Text.ElideRight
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
                                                if (!frame.sb)
                                                    return;
                                                aiStatusLabel.text = qsTr("正在测试…");
                                                frame.sb.testAiConnection(
                                                    aiBaseUrlField.text,
                                                    aiTabScroll.aiModelText,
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
                                            text: aiTabScroll.promptPreviewVisible ? qsTr("收起 Prompt") : qsTr("预览 Prompt")
                                            compact: true
                                            onClicked: {
                                                aiTabScroll.promptPreviewVisible = !aiTabScroll.promptPreviewVisible;
                                                if (aiTabScroll.promptPreviewVisible && frame.sb)
                                                    aiPromptPreviewArea.text = frame.sb.previewAiPrompt();
                                            }
                                        }

                                        Item { Layout.fillWidth: true }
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
                                        font.pixelSize: Math.round(11 * Theme.fontScale)
                                    }

                                    Rectangle {
                                        visible: aiTabScroll.promptPreviewVisible
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: 150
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
                                                font.pixelSize: Math.round(11 * Theme.fontScale)
                                                background: null
                                            }
                                        }
                                    }

                                    Text {
                                        Layout.fillWidth: true
                                        text: qsTr("默认只读，写操作需经确认。密钥按系统账户加密保存。")
                                        wrapMode: Text.Wrap
                                        color: Theme.textSecondary
                                        font.family: Theme.fontFamily
                                        font.pixelSize: Math.round(11 * Theme.fontScale)
                                    }
                                }
                            }

                            Item { Layout.fillHeight: true }
                        }
                    }
                }
            }

            // ───────────────────────────────────────────────
            //  3: 备份（惰性装载）
            // ───────────────────────────────────────────────
            Loader {
                id: backupTabLoader
                Layout.fillWidth: true
                Layout.fillHeight: true
                active: frame.backupLoaded
                sourceComponent: Component {
                    ScrollView {
                        clip: true
                        ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                        contentWidth: availableWidth

                        ColumnLayout {
                            width: parent.width
                            spacing: Theme.spacingMd

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: Theme.spacingSm

                                Text {
                                    text: qsTr("备份")
                                    color: Theme.textBright
                                    font.family: Theme.fontFamily
                                    font.pixelSize: Math.round(16 * Theme.fontScale)
                                    font.weight: Font.DemiBold
                                }

                                Rectangle {
                                    implicitWidth: liveBadgeBackup.implicitWidth + 12
                                    implicitHeight: liveBadgeBackup.implicitHeight + 4
                                    radius: height / 2
                                    color: Qt.rgba(Theme.accentGreen.r, Theme.accentGreen.g, Theme.accentGreen.b, 0.16)
                                    border.width: 1
                                    border.color: Qt.rgba(Theme.accentGreen.r, Theme.accentGreen.g, Theme.accentGreen.b, 0.45)

                                    Text {
                                        id: liveBadgeBackup
                                        anchors.centerIn: parent
                                        text: qsTr("实时生效")
                                        color: Theme.accentGreen
                                        font.family: Theme.fontFamily
                                        font.pixelSize: Math.round(10 * Theme.fontScale)
                                    }
                                }

                                Item { Layout.fillWidth: true }
                            }

                            FCard {
                                Layout.fillWidth: true
                                implicitHeight: autoBackupCol.implicitHeight + Theme.spacingMd * 2
                                interactive: false

                                ColumnLayout {
                                    id: autoBackupCol
                                    anchors.fill: parent
                                    spacing: Theme.spacingSm

                                    Text {
                                        text: qsTr("自动备份")
                                        color: Theme.textBright
                                        font.family: Theme.fontFamily
                                        font.pixelSize: Math.round(13 * Theme.fontScale)
                                        font.weight: Font.DemiBold
                                    }

                                    Text {
                                        Layout.fillWidth: true
                                        text: qsTr("仅备份用户数据（计划 / 机库 / 库存 / 蓝图 / ESI 令牌），不含行情与 SDE 缓存。")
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
                                            text: qsTr("保留份数")
                                            color: Theme.textSecondary
                                            font.family: Theme.fontFamily
                                            font.pixelSize: Math.round(12 * Theme.fontScale)
                                        }

                                        FComboBox {
                                            objectName: "backupKeepCombo"
                                            Layout.preferredWidth: Math.round(110 * Theme.fontScale)
                                            model: frame.sb ? frame.sb.backupKeepOptions : []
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
                                            color: Theme.textSecondary
                                            font.family: Theme.fontFamily
                                            font.pixelSize: Math.round(12 * Theme.fontScale)
                                        }

                                        Item { Layout.fillWidth: true }
                                    }

                                    RowLayout {
                                        spacing: Theme.spacingSm

                                        FButton {
                                            objectName: "backupNowButton"
                                            primary: true
                                            text: frame.sb && frame.sb.backupBusy ? qsTr("处理中…") : qsTr("立即备份")
                                            enabled: !frame.sb || !frame.sb.backupBusy
                                            onClicked: if (frame.sb)
                                                frame.sb.backupNow()
                                        }

                                        FButton {
                                            objectName: "exportNowButton"
                                            text: qsTr("导出数据…")
                                            enabled: !frame.sb || !frame.sb.backupBusy
                                            onClicked: if (frame.sb)
                                                frame.sb.exportNow()
                                        }

                                        FButton {
                                            objectName: "openBackupFolderButton"
                                            text: qsTr("打开备份目录")
                                            onClicked: if (frame.sb)
                                                frame.sb.openBackupFolder()
                                        }

                                        Item { Layout.fillWidth: true }
                                    }
                                }
                            }

                            FCard {
                                Layout.fillWidth: true
                                implicitHeight: restoreCol.implicitHeight + Theme.spacingMd * 2
                                interactive: false

                                ColumnLayout {
                                    id: restoreCol
                                    anchors.fill: parent
                                    spacing: Theme.spacingSm

                                    Text {
                                        text: qsTr("还原备份")
                                        color: Theme.textBright
                                        font.family: Theme.fontFamily
                                        font.pixelSize: Math.round(13 * Theme.fontScale)
                                        font.weight: Font.DemiBold
                                    }

                                    RowLayout {
                                        Layout.fillWidth: true
                                        spacing: Theme.spacingSm

                                        FComboBox {
                                            id: backupRestoreCombo
                                            objectName: "backupRestoreCombo"
                                            Layout.fillWidth: true
                                            model: {
                                                if (!frame.sb)
                                                    return [];
                                                return frame.sb.backupLabels.length > 0
                                                    ? frame.sb.backupLabels
                                                    : frame.sb.backupItems;
                                            }
                                        }

                                        FButton {
                                            objectName: "restoreNowButton"
                                            text: qsTr("还原")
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
                            }

                            Item { Layout.fillHeight: true }
                        }
                    }
                }
            }
        }
    }

    Component.onCompleted: {
        if (frame.sb)
            frame.selectNav(frame.sb.initialTab);
    }

    Connections {
        target: frame.sb
        function onTabRequested(idx) {
            frame.generalDirty = false;
            frame.aiDirty = false;
            frame.selectNav(idx);
            if (aiTabLoader.item)
                aiTabLoader.item.refreshAiFields();
        }
        function onAiModelsFetched(ok, models, message) {
            if (aiTabLoader.item)
                aiTabLoader.item.handleModelsFetched(ok, models, message);
        }
        function onAiConnectionTested(ok, message) {
            if (aiTabLoader.item)
                aiTabLoader.item.handleConnectionTested(ok, message);
        }
        function onAiLocalProvidersDetected(found) {
            if (aiTabLoader.item)
                aiTabLoader.item.handleLocalProvidersDetected(found);
        }
    }
}
