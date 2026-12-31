# 实现说明附录

本页收集从代码注释中迁出的**成体系说明**：推导过程、实测反例、与旧实现的对照。
代码里只保留摘要与该模块的指针。

> **架构迁移提示**：旧版 `ui_qml/` 桌面端已整体移除；下文涉及的桥接/worker 描述仅作算法历史对照，现行实现位于 `web/src/`、`api/routes/` 与 `services/`。

---

## 计划净口径与并行数寻优（`services/plan_rebuild._finalize_runs`）

把本轮收齐的 demand 折算成 runs（**每条产线的流程数**）+ 顺带定并行数，净口径不多造。
**六条口径缺一不可，下面每条错法都实测过。**

1. **扣的是「首个引用母项机库」里这个成品自己的库存**（`first_mother.mat_hangar_id`，按母项 id
   取的快照 `stocks`），不是原材料库存 —— 原材料库存由下游
   `plan_aggregator.aggregate_procurement` / `plan_execution.check_materials` 扣一次。
2. **库存按 `per_run` 整批取整**：`available // per_run` 表示这堆库存能顶掉几个「线·轮」。
   直接拿 `available` 当轮数是量纲混用（上一轮就是这么错的：6 件库存被当成 6 轮）。
3. **先扣再摊并行数**。`runs` 的语义是「每条产线的流程数」（见 `services/char_capacity.py`），
   整批产出 = `runs × parallels × per_run`。所以毛需求先表达成「线·轮」数
   `total_runs = ceil(demand / per_run)`，减去库存顶掉的线·轮得到净需求 `remaining_lines`，
   **再**拿净需求去定并行数与每条线的轮数。

   ⚠️ 三种写法都是错的，别再退回去：

   - `ceil(demand/(parallels*per_run)) - covered`（先除再扣）→ 扣的量和被减的量纲不一致，
     实测 18 需 / 6 有 / 3 线 会算出 `3×0`，把其实缺的 12 个当成不用生产；
   - `total_runs - covered_lines` 直接当 `runs`（不摊 parallels）→ parallels > 1 时整批产出
     被放大 parallels 倍，实测同例会排 12 轮 → 3×12=36 个，比「净需求 12」多造 24 个；
   - 沿用既有 `parallels` 不寻优 → 实测同例 `5×3 = 15`，仍比净需求 12 多造 3 个。

4. `covered_lines` 夹取 `min(..., total_runs)`：库存大于需求时算不出负的 covered 反向多排。
5. `demand > 0` 时 `runs` 至少 1（有需求就得开工，库存再够也排一轮）；
   `demand <= 0` 直接 0 —— 凭空排一轮产出和「3×0」是同一类错。

**并行数寻优**（`remaining_lines > 0` 就做 —— 不看 `covered_lines` 是否 > 0；只有 `parallels > 1`
才循环）。触发条件只看净需求：没有库存的下子项同样会把 `4×5` 多出来的 2 个留着（用户报的正是它），
必须一起修。在「不超过用户既有 `parallels`」的范围内试 `p = 1..parallels`，
`r = ceil(remaining_lines / p)`：

- **「多几个」的容忍度 = 一轮的整批产量 `parallels × per_run`（件）**：先排除超出容忍度的候选
  （数学上永远有候选落在里面：`p*r - remaining_lines < p ≤ parallels`，所以这是保险分支）；
- 容忍度内的候选里取**每条线轮数最少**（`r` 小 = 工期短），同轮数才比超出件数，
  最后才比并行数（`-p` 小 = 并行数大的优先：尽量用上用户已有的线，但绝不超过它）。

实测（`per_run=1`）：

| 输入 | 结果 | 说明 |
|---|---|---|
| `net=12, parallels=5` | `P=4, runs=3` | `4×3=12` 零多余；`P=5` 是 `5×3=15` 多 3，被同轮数下的件数次键淘汰 |
| `net=13, parallels=5` | `P=5, runs=3` | `5×3=15`，多 2 ≤ 一轮整批 5 件；**不是** `P=1, runs=13` —— 后者虽零多余，却把 13 轮压在一条线上、工期 13 倍 |
| `net=12, parallels=3` | `P=3, runs=4` | `3×4=12` |
| `net=1360, parallels=1` | `1×1360` | 单线不走循环 |
| `net<=0` | 保留既有 `parallels`，`runs=1` | 库存全顶住 |

**为什么不会重复计库存**：`runs` 在这里已经吃掉了成品库存，于是下游看到的 `demand` 与排产出的量
都是**净需求**（342：2040 需 − 680 有 → 排 `1×1360`，采购表里那 680 件不再出现在 need 里）。
下游不会再扣同一份库存：`aggregate_procurement` 只对 `blueprint_materials` 里的**原材料**扣库存，
而子项成品的 type_id 早已被 `self_made_type_ids` 排除在待采购之外 —— 同一份库存只扣一次。

算法本体在 `plan_net_runs`（纯函数，两个并行对话框共用同一口径）；`_finalize_runs` 只负责取
`stocks` 口径的库存快照并把结果写回节点。

---

## 查询页仪表盘桥（`ui_qml/bridge/query_dashboard_bridge.py`）

四块内容，全部同步取数（**构造期不起任何线程**：桥一旦生命周期短，线程还没结束进程就退不出去）。

1. **产线详情** `occupancyByChar` —— 每人物一块，块内制造 / 科研 / 反应各一行。块尾给「待下线 N」
   （该人物该线型的 `status=='ready'` 计划数）与「空 N」（剩余产线）。聚合走
   `services.char_capacity.char_line_usage`，块数据走 `ui_qml.bridge.occupancy`
   （工业页「人物占用情况」对话框渲染同一块面板，两边共用一份；口径不同 —— 仪表盘只算
   **正在生产**，那个对话框算**已规划**）。另有 `occupancyRows` 保留与 `launcher_bridge` 同形状输出。
2. **资产折线图** `assetPlot` / `assetSeries` / `reloadAssets()` —— 数据源
   `services.asset_snapshot_service`（5 条线）。几何全部复用 `ui_qml/bridge/price_chart_bridge.py`
   的纯函数（`nice_range` / `axis_values` / `map_values` / `pick_indices`）：x 按下标均分，
   y 用筛选后可见线的合并最值，下界**不贴 0**（资产不从 0 起，贴 0 会把波动压平）。
   颜色在 **Python 侧**算好，随 `series[].color` 下发 —— QML 不准自己
   读 `Theme` 取折线色。
3. **资产表** `assetSummaryRows` —— 5 行「最新值 + 相对区间首点的变化量 / 百分比」。
4. **挂单列表** `buyOrderRows` / `sellOrderRows` / `readOrders` —— 读游戏导出的本地文件
   （`Documents\EVE\logs\Marketlogs\`，目录固定），解析走 `services.order_export`，
   落 `user.db.open_orders`（`INSERT OR REPLACE`，order_id 主键 → 重复导入幂等）。
   **全量展示不截断**；每张表按自己挂单的最优价排（卖升 / 买降），「位次」列是**与本地行情最优价**
   的全市场判定（用户 2026-10-17 报障：原实现只是角色自己挂单内部排名）：优于→首位、同价→并列最优、
   劣于→不在首位、无行情/过期→无法判定；行内标红只用于「不在首位」。默认吃本地缓存，
   「刷新行情」按钮才实时拉 ESI（显式动作，不随页面打开自动请求）。

   导入后弹「订单变动」确认框（`ui_qml.bridge.order_change_bridge`）：列出本次消失 / 数量变少的订单，
   逐条选「买到了 / 卖完了」或「手动撤销」；点应用后由 `applyOrderChanges` 增减钱包余额
   （卖出 +、买入 −，**不扣税费**）、落 `order_events` 台账、清掉已结束的挂单、回写资产快照。

**刷新生命周期**：本桥不自建定时器。QML 空闲态可见时调一次 `refresh()`，另有一个只在可见时运行的
60s `Timer` 也调它 —— 因此 `refresh()` 必须幂等且便宜：先算一份「计划字段集 + 机库库存 + 角色技能 +
快照/挂单行数 + 本桥本地状态」的指纹，**指纹没变就直接返回，不重算、不发 changed**。

**数据一律 Property、动作才是 Slot**：QML 的绑定不追踪 Slot 内部的属性读取，把
`occupancyByChar` / `assetPlot` 这类数据写成 Slot 调用，面板就不会随 changed 刷新。

---

## 剪贴板导入审阅桥（`ui_qml/bridge/review_bridge.py`）

对照旧 Widgets 版审阅对话框，一次迁三样：

- `ImportReviewDialog` → `ImportReviewBridge` + `ImportReviewQmlDialog`
- `ImportChangeDialog` → `ImportChangeBridge` + `ImportChangeQmlDialog`（复用汇总表骨架）
- `run_clipboard_import` → 同名同签名的编排函数

外加原文件里 `_add_from_hangar` 现搭的「选择要移动的物品」对话框 —— 它是「来自其他机库」右键项的
第二级弹出，不迁就会从 QML 对话框里冒出一个纯 Widgets 窗口。

**业务逻辑只有一份**：增减计算 `compute_row_delta`、导入前后对比 `compute_import_diff`、
剪贴板解析 `parse_clipboard`、落库 `apply_inventory_import`、市价取数 `market_repo` —— 全部调用既有
services，桥只负责「取数 + 整形成 QML 能画的行/状态」。

与原版的**刻意差异**：

- 预览表的**勾选态不重建行模型**（2026-09-27）：勾选只改行字典里的 `checked` 位 + 打一次
  `checkRevisionChanged` 心跳，统计行走 `statusChanged`；`stateChanged` 留给真正改了行结构的路径。
  原实现每次勾选都发 `stateChanged`，而它正是 `rows` 的通知信号 → 行区 `Repeater` 整体重建、
  正在处理信号的 delegate 被同步销毁。
- 表格列宽由「ResizeToContents + 最小宽」改为固定宽 + 名称列吃满 —— QML 表格是自绘的，
  没有 QHeaderView 的自动量宽；列宽单点放在桥的 `columns` 里便于断言。
- 「变化」列在有值时是 `FSpinBox`：输入不出非法值。原版是可编辑单元格，非数字被
  `except ValueError: return` 吞掉（保持原值），这里等价于「根本输入不进去」。
- 「来自其他机库」子菜单与分隔线**恒显示**：`FMenu` 没有「不可见即压高度」的兄弟组件。
- 4 处消息框改走 `FMessageDialog`：「没有勾选」「N 行未匹配」「无物品」「无价格数据」。
  前两条**尤其不能**改成桥的 `error` 通道 —— 原版是弹完继续 `accept()` / `return`，
  走 error 通道会在关窗后无人看见。
- **导入链路的耗时活全部移到后台线程**（2026-10-03，用户报「库存修正导致整个软件卡死」）：
  解析剪贴板 / 整库快照 / 整仓卖价 / 落库 / 导入后快照与差异对比走
  `ui_qml/workers/inventory_import_worker.py` 的两个 QThread（`_wait_worker` 用嵌套
  `QEventLoop` 等结果、忙碌光标做非阻塞反馈）。主线程只弹预览/汇总两个对话框；
  `run_clipboard_import` 的**返回时机**与改动前一致（两个现成调用方都在它返回后刷新列表）。
- **预览默认只显示有变更的行**（2026-10-03，用户报「几百行里看不出哪几行变了」）：`_all_rows`
  是提交真源（勾选/改值/汇总/`get_import_data`/`get_sync_targets` 全按它），`_rows` 只是
  **可见视图**（`setOnlyChanged` + `_row_changed`）；未匹配行与跨机库移动行恒显示。
  行号类操作走可见下标，靠行上的 `itemIndex` 映射回 `_items`。

---

## 演示数据集的数据红线（`scripts/build_demo_data.py`）

构建**完全合成**的演示数据集 —— 公开 README 截图专用，**零账号数据**。
用户要求（原话）：「软件的数据最好由你自己生成。不要用我开发环境里的数据，那是我账号的数据，我怕泄露。」

本脚本**只做**这三件事：

1. 整文件复制**公共 SDE 派生库**：`database/reference.db`、`database/blueprint.db`
   —— 这两份是 CCP 公开 SDE 的导入结果，不含任何用户数据。
2. 从 `sqlite_master` 读**建表 DDL**（`user.db` / `market.db` / `items.db`）——
   只跑 `SELECT ... FROM sqlite_master`，**绝不 SELECT 任何数据行**。
   代码层面有硬闸门：`_schema_only()` 拒绝执行任何不以 `SELECT` 开头、或不含 `sqlite_master`
   的语句；`_SOURCE_USER_ROWS_READ` 计数器全程为 0。
3. 复制公共图标缓存里**被演示数据用到的几十个**（不整目录复制 67 MB）。

绝不复制用户真实 `database/`、`data/` 目录；`scripts/shell_snapshot.py --real` 的
`_isolate_app_root()` 会整目录复制它们（那是给开发者本机看界面的），**公开截图不能用**。

演示根里的人物/机库/军团名全部虚构（`演示角色` / `Demo Trader` / `演示总仓`…）；
价格用固定随机种子 + BOM 推导生成，**不可能**与真实账号数据重合。

**用法**：

```bash
.venv/Scripts/python.exe scripts/build_demo_data.py            # 建 → 自检（67 项）
.venv/Scripts/python.exe scripts/build_demo_data.py --shots    # 再拍 12 张页面图
.venv/Scripts/python.exe scripts/build_demo_data.py --shell    # 交互式起外壳（打印 7/7）
.venv/Scripts/python.exe scripts/build_demo_data.py --check-only
.venv/Scripts/python.exe scripts/build_demo_data.py --root D:\demo --anchor-date 2026-10-11
```

演示根默认 `%TEMP%/eve-demo-root/`。数据字典见 [演示数据集](/dev/demo-data)。

**不要用裸 `Main.py` 起演示根**：`StartupCheckWorker` 的 `icons` 就绪判定要求图标缓存覆盖全集 80%
（18,616 个），而整目录复制 67 MB 图标缓存是本任务明令禁止的 → 启动链会认为「未初始化」并先弹
**联网初始化向导**。`--shell` 直接构造 `ShellWindow`，绕开那条链。
