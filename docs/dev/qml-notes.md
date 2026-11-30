# QML 组件说明

从 QML 块注释中迁出的组件级说明：设计依据、实测陷阱与状态契约。
代码里只留两三行摘要与本节指针。

## ui_qml/qml/components/FTableClickArea.qml

表行点击区 —— 把「点到哪一行」固定在**按下那一刻**。
 *
 * 为什么不能在 delegate 里放 `TapHandler`：表（`TableView` / `ListView`）是 Flickable，
 * 甩动/惯性沉降期间内容会移动，而 `TapHandler`（配 `ReleaseWithinBounds`）是在**释放**
 * 时做命中判定——此时按下时那个 delegate 已经移开，于是该次点击被整个丢掉。
 * 实测：按住不动、让内容移动 1 行再释放，选中集为空；内容不动则正常。
 * 真实使用中「滚一下马上点」必踩，也就是用户说的「单击不到所对应的行上」。
 *
 * 本组件按位置算出 (行, 列) 并记住，释放时按**按下时**算出的值派发，与内容此后
 * 是否移动无关。
 *
 * **本项目只做桌面端（鼠标键盘），不用触摸手势**，所以一律用 `MouseArea` 而不是
 * `TapHandler`：没有手势竞技场（grab / steal）参与，内容移动不会取消点击。
 * 全项目的表行点击都走这一个组件，只有一处实现。
 *
 * **坐标不是「一种」，是两种 —— 取决于宿主是哪种表（踩过坑）**：
 *
 * | 宿主 | 内联子项挂到哪 | 事件坐标 | 要不要加 contentY |
 * |---|---|---|---|
 * | `TableView` | `contentItem`（随内容平移） | **内容坐标** | 不加 |
 * | `ListView` | 表本体（不随内容平移） | **视口坐标** | **要加** |
 *
 * 原先一律按内容坐标算（contentY 传 0）：`TableView` 是对的（早先小位移时看不出问题，
 * 位移一大行号才翻倍——实测 contentY=1000 时第 35 行被算成第 71 行）；
 * 但 `ListView` 上**只要滚过就点错行**（实测 contentY=200 时点视口 y=25 报第 1 行、
 * 应为第 11 行）。判据用「本组件是不是挂在宿主的 contentItem 下」，见 `_contentOffset`。
 *
 * 保持声明在表内还有个好处：滚动条是表自己的子项，仍画在内容之上、
 * 照常可拖，不会被本组件盖住。
 *
 * **行高必须统一**：`TableView` 用 `rowHeightProvider` 返回固定行高；`ListView` 的
 * delegate 高度固定时也适用（行间距另用 `rowSpacing` 传，见下）。
 *
 * 用法（`TableView`）：
 *     TableView {
 *         id: t
 *         rowHeightProvider: function (row) { return page.rowH }
 *
 *         FTableClickArea {
 *             anchors.fill: parent
 *             rowHeight: page.rowH
 *             columnWidth: page.colWidth          // 传 null = 整行一格
 *             onRowClicked: (row, col) => ...
 *             onRowRightClicked: (row, col, x, y) => ...
 *             onRowDoubleClicked: (row, col) => ...
 *         }
 *     }
 *
 * 用法（`ListView` 行卡片，整行一格且有间距）：
 *     ListView {
 *         id: l
 *         spacing: page.gap
 *
 *         FTableClickArea {
 *             anchors.fill: parent
 *             rowHeight: page.cardHeight
 *             rowSpacing: l.spacing
 *             columnWidth: null
 *             onRowClicked: (row, col) => ...
 *         }
 *     }

## ui_qml/qml/components/FChartStage.qml

图表舞台 —— 大盘主图与物品走势共用的「大图」容器：标题 + 内容 + 底部拖高条 + 放大/还原。

 * 为什么要单独抽：`FPanel` 只负责「标题 + 一块内容」，高度由调用方写死；而大盘主图与
 * 物品走势都要求「图要够大、用户能自己拖高度、能一键放大」。拖拽逻辑若在两张页面上各写
 * 一份，就是两份会漂移的几何与两套边界值（与 `FLineChart` 抽出来的理由相同：骨架第二次
 * 出现就该收敛）。本组件只管舞台，**不碰图表** —— 图表由调用方塞进 `contentData`。

 * 用法（**高度真源是 `stageHeight`**；`Layout.preferredHeight` 必须绑它，拖拽才逐帧跟手）：
 *
 *     FChartStage {
 *         id: stage
 *         Layout.fillWidth: true
 *         Layout.preferredHeight: stage.stageHeight
 *         // 初始值 / 放大 / 还原都**命令式**写 stageHeight；不要写 `stageHeight: 某个页面属性`
 *         // —— 拖动时组件内部会赋值 stageHeight，那条外部绑定会被打断，之后页面再改高度就不同步。
 *         Component.onCompleted: stage.stageHeight = prefs.mainChartHeight
 *         onHeightEdited: (h) => prefs.mainChartHeight = h
 *         onExpandRequested: stage.stageHeight = Math.round(viewportHeight * 0.92)
 *         onCollapseRequested: stage.stageHeight = prefs.mainChartHeight
 *
 *         FLineChart { anchors.fill: parent; series: … }
 *     }

 * ⚠️ 拖拽条必须 `preventStealing: true`：本组件会被放进整页的 `Flickable`（内容区是一条
 * 纵向滚动），不写这一句时按下后稍微一动，Flickable 就把鼠标从拖拽条手里抢走 ——
 * 表现是「拖一下变成页面在滚，高度纹丝不动」。

 * ⚠️ 内部**不用** `Layout.*`：标题行/内容/拖拽条是锚点定位的，换成 `ColumnLayout` 后
 * 内容区的 `anchors.fill` 会被布局系统静默忽略（`FPanel` 头部记过同一个坑：整块图表
 * 塌成一条 20px 的线）。

 * ⚠️ 字号/间距一律乘 `Theme.fontScale`，**不要用 `Theme.fs()`**：它是 Slot，QML 的绑定
 * 不追踪 Slot 内部读到的属性，改全局字号后不会重算（见 `theme_bridge.fontScale` 注释）。

## ui_qml/qml/dialogs/ImportReviewDialog.qml

粘贴导入预览对话框（阶段 4b-3）。
 *
 * 对照原 Widgets 版：
 * 工具栏（导入模式 / 贸易中心 / 全选 / 材料倍率）+ 预览表 + 统计行 + 确定导入。
 *
 * 表格是**自绘**的（`FSummaryTable` 只能只读渲染，这里每行带复选框、可编辑数量、
 * 成本价控件），列标题与列宽都取自桥的 `columns`（width=0 的列吃满剩余），
 * 表头与行用同一组宽度，改列宽只需改桥里那一处。
 *
 * **行区用 Flickable + Column + Repeater，不用 ListView**：`FTableClickArea` 要求
 * 声明成 Flickable 的内联子项（Flickable 的 componentComplete 会把声明子项塞进
 * contentData，事件坐标才是内容坐标）。ListView 不这么做 —— 实测内联子项的 parent
 * 是 ListView 本体、尺寸按视口算，滚动后按 y 算出的行号全错。顺带：原版 QTableWidget
 * 也是「每行都建控件、不做虚拟化」，行数与开销与这里同量级。
 *
 * **行点击一律走 `FTableClickArea`**（不用 TapHandler，理由见该组件头部）；它声明在行
 * 之前并置 `z: -1`，行里除复选框与两个微调框外的区域都点得到它。选中语义（普通=只选它 /
 * Ctrl=切换 / Shift=从锚点连选区间）在桥的 `updateSelection` 里，修饰键也在 Python 侧读
 * （`FTableClickArea` 只发行列号）；QML 只持有 `selRows` / `selAnchor` 这两个 UI 状态，
 * 点一下就把它们原样带回桥、再把桥返回的新值写回。
 *
 * **勾选不重建行模型**（2026-09-27）：复选框点一下只调桥的 `setChecked`，桥改勾选态 + 打
 * `checkRevision` 心跳，复选框按心跳（以及 `Component.onCompleted`）回读 `isChecked(index)`。
 * 原先桥每次勾选都发 `stateChanged`，而它正是 `rows` 的通知信号 —— 行区 `Repeater` 整体重建
 * （探针实测：点一下 60/60 个行代理全换），而且是在**这个复选框自己的 `onToggled` 里**换掉
 * 的：正在处理信号的对象被同步销毁，下面那句回读会踩在已销毁的对象上（qFatal 家族，
 * 见 `ui_qml/bridge/hangar_settings_bridge.py` 里 `pickSystem` 那段记录）。全选 / 取消全选是
 * 批量，同样只走心跳。
 *
 * 与原版的差异见 `ui_qml/bridge/review_bridge.py` 的文件头。
