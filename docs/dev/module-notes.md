# 模块说明附录

从各模块 docstring 中迁出的成体系说明（用法、口径、陷阱、历史对照）。
代码里只留一句话摘要与本节指针。

## core/paths.py

集中式路径管理 —— 兼容开发环境和 PyInstaller 打包环境

开发环境：
    eve/
        Main.py
        database/
            reference.db   ← 静态参考数据（item, industry_*, market_tree, item_dogma）
            blueprint.db   ← 蓝图数据（blueprint_activities, _materials, _products, _skills）
            market.db      ← 市场价格数据（market_prices, market_volume_snapshots）
            user.db        ← 用户自有数据（hangars, inventory_items, production_plans, user_skills）
        data/caches/icons/
        services/importers/getprices.py

PyInstaller 打包后：
    dist/EVE商人助手/
        EVE商人助手.exe
        database/
            reference.db
            market.db
            user.db
        data/caches/icons/
        data/update_progress.json
        data/search_history.json
        data/window_geometry.json

## core/qt_noise.py

退出期的 Qt 内建 QML 告警抑制。

点右上角关闭按钮后，Qt 开始拆除 QML 引擎。此时 `FluentWinUI3` 样式**自己**的
`qrc:` 文件会成片报警：

    qrc:/qt-project.org/imports/QtQuick/Controls/FluentWinUI3/Button.qml:25:
        TypeError: Value is null and could not be converted to an object

机理是绑定重算赶在析构之后：样式单例（`background` / `label` / `padding` 的来源）
已经被销毁，而控件还在求值，于是必然拿到 null。**这不是我们的 QML 写错了** ——
同一条绑定在运行期一直是对的。

这些信息在退出阶段没有任何可操作性（应用已经在关了），却会一次刷出上百行，
看起来像崩了。所以：

- **只在退出已经开始之后**丢（`begin_shutdown()` 由外壳的 `closeEvent` / `aboutToQuit` 调）；
- **只丢 Qt 自带 QML**（`qrc:/qt-project.org/`）的告警。

运行期的同类告警照旧记录 —— 那时候它们可能是真问题；我们自己 `.qml` 的告警
更是一条都不丢。

## domain/market_depth.py

订单簿深度取价 — 纯函数，无 DB/Qt/缓存。

直接取 `min(卖价)` / `max(买价)` 会被「只有一两个单位」的凑数挂单带偏。
实例（大型EMP立体炸弹 I，Jita）：卖单里有一笔 2 个 @543,800，而真实深度是
1,640 个 @995,900 —— 成本核算因此严重偏低。

改为按挂单量累计：卖侧从低价往上累加、买侧从高价往下累加，取「累计量达到阈值」
时的价格，从而跳过明显凑数的薄挂单。

阈值同时受两个上限约束（见 core/constants.py 的 PRICE_DEPTH_* 常量）：

- 该物品该侧总挂单量的 1%
- **该侧挂单量的中位数**

第二个上限是必须的：EVE 里常见「1 ISK × 巨量」的钓鱼挂单（实例物品的买单里
就有一笔 1 ISK × 10,000）。若只按总量比例定阈值，一笔 1 ISK × 1,000,000 的
挂单会把阈值抬到 10,006，超过真实挂单量 → 买价直接跌到 1 ISK。用中位挂单量
封顶后，阈值只与「典型挂单大小」有关，不受单笔巨量离群单影响。

被两处聚合器共用（全量更新 services/importers/getprices.py、
工业页定向刷新 ui_qml/workers/industry_page_workers.py）——
只改一处会被另一处打回最低价。

本模块另外提供 `sell_price_reliable()`：`depth_price()` 解决的是「同一侧内部挑哪一档」，
它解决的是「这一侧的价能不能拿去估值」。仓库/资产估值取的是市场**最低卖单价**，
而极薄的单边品种里一笔离谱卖单就是全市场最低价，估值因此虚高数千倍 ——
判据落在盘口绝对量级上，不看价格倍数（阈值含义与实测证据见 core/constants.py 的
`PRICE_CREDIBLE_*` 注释）。

## domain/rigs.py

蓝图产物 → 结构改装件（rig）适用类别映射（纯函数，无 DB / Qt / 缓存）。

背景（审计 01-13 剩余缺口）：`services.hangar_industry_config` 已有 `RIG_GROUP_MAP`
（组号 → (尺寸, 制造类别 key, 效果)），但「某个制造蓝图该吃哪一类改件」此前没有映射——
只能按活动过滤，装备改件会加到舰船制造上。本模块把 SDE `item.category_id` /
`item.group_id` 映射到 `RIG_GROUP_MAP` 的 `category_key`。

数据依据（2026-10-17 只读核对）：
- `database/reference.db` 的 `item` 表：`category_id` + `group_id`（50,219 行全量；
  `category` 表在本地库的 `en_name/zh_name` 是空串，故用 `data/sde.zip → fsd/categories.yaml`
  取类别名：6=Ship / 7=Module / 8=Charge / 17=Commodity / 18=Drone / 20=Implant /
  22=Deployable / 23=Starbase / 32=Subsystem / 65=Structure / 66=Structure Module /
  87=Fighter）。
- 各 rig 组的适用对象取自 ESI `universe/types/{type_id}/` 的 `description` 原文
  （2026-10-17 21:09 +0800 抓取；例：Group 1824 M-Set Basic Small Ship "frigates,
  destroyers and shuttles"；1830 Advanced Small "Tech 2 frigates, Tech 2 and Tech 3
  destroyers"；1840 Structure "structure components, structure modules, structure rigs,
  Upwell structures, starbase structures and fuel blocks"；1867 XL Equipment and
  Consumable 覆盖 modules/rigs/deployables/implants/cargo containers；1868 XL Ship
  "any ship"；1869 XL Structure and Component 覆盖 components/structures/modules/
  starbase structures/fuel blocks）。
- 舰船/组件按 `group_id` 精确映射（group id 来自 `reference.db` 实测；`meta_group_id`
  列在本地库全为 NULL，无法用于 Tech I/II 划分，故不做猜测，未列出的组一律返回 None）。

**保守原则**：映射不到 → 返回 None（不加成），绝不猜。未覆盖清单见模块末尾注释。

## scripts/check_version.py

版本一致性校验 — CI 阻断脚本。

校验规则（dev 态 / 发版态）：
  1. `core/version.py` 的 `__version__` 必须等于 `CHANGELOG.md` 中最新版本段
     （`<!-- version list -->` 之后的第一个 `## vX.Y.Z` 标题）。
  2. `pyproject.toml` 的 `[project].version` 必须等于 `__version__`。
  3. 发版态（HEAD 恰好指向一个 `vX.Y.Z` tag）额外要求 `__version__`
     与该 git tag 完全一致。

用法：
    python scripts/check_version.py
退出码：
    0 = 通过
    1 = 不一致（CI 会 fail，阻断合并）

⚠️ 第 2 条是 2026-09-26 补的：此前只校验 version.py 与 CHANGELOG，而
`[tool.semantic_release].version_toml` 的点号路径写错（`pyproject.toml:version`
—— dotty 路径查不到 `[project] version`），PSR 会**静默跳过**它，
于是 pyproject / uv.lock 长期停在 0.24.2 而 version.py 已到 0.25.0，没有任何检查发现。

## scripts/gen_api_docs.py

gen_api_docs.py — 函数级 API 文档自动生成。

用 Python `ast` 遍历指定目录下的模块，提取每个 class / def / async def 的
「签名 + docstring + 所在行号」，输出 markdown 到 `docs/api/<模块路径>.md`。
无 docstring 的函数标注 ⚠️ 待补 docstring（倒逼补文档）。

覆盖范围（分级）：
  - 一级（全函数）：`core/`、`services/`
  - 二级（模块级概览 + 全函数）：`ui_qml/models/`、`ui_qml/workers/`
  - `ui_qml/views/` 不逐文件生成，在 dev/api-reference.md 手动列模块概览

注：表格模型与取数线程原先在 Widgets 层（models / workers），
QML 迁移时随「共享层搬出」迁到 `ui_qml/` 下（两套 UI 共用），扫描目录随之更新；
残留的 Widgets 视图控制器也已迁到 `ui_qml/views/`。

用法：
    python scripts/gen_api_docs.py            # 生成/更新
    python scripts/gen_api_docs.py --check    # 只检查文档是否过期（本地/测试用）

CI（docs.yml）在构建文档站前运行本脚本重新生成 API 页，保证与代码同源。

## scripts/make_app_icon.py

从设计稿生成程序图标 —— 多尺寸 `.ico` + 预览 PNG。

用法::

    python scripts/make_app_icon.py            # 用默认设计稿
    python scripts/make_app_icon.py --source <path/to/design.png> --radius 0.18

设计稿约定：**白底 + 纯黑线条 + 可选浅灰水印**（AI 出图常见形态）。

管线与理由：

1. **二值化**：按亮度阈值取黑/白。设计稿的主体是纯黑线条，而水印与抗锯齿都是浅灰
   → 一次阈值就把它们一起清掉，不需要手工修图。
   **红色重点（设计稿的红点）单独摘出来**：它的亮度其实低于阈值、会被判成黑，而它是
   设计里唯一的彩色元素、也是小尺寸下最认得出的锚点 —— 按「红通道显著高于绿蓝」识别，
   从黑白图里挖掉，最后由 `render_icon` 按归一化坐标重画成红色。
2. **裁到落墨包围盒**：这类设计稿常是「宽而扁」的构图，直接塞进方形图标会在上下留大片
   白、把字母缩小一圈。先裁掉四周纯白再缩放。
3. **白底圆角方块**：主体是纯黑线条，抠成透明后放到 Windows **深色任务栏**上会变成
   「黑底黑图」只剩彩色点可见；保留白底 + 切圆角，四种主题下都读得出来。
   四角做透明（不是白色），这样圆角在深色背景上才真的是圆的。
4. **小尺寸简化**：16/24/32px 先做**形态学开运算**（先腐蚀后膨胀）去掉网格线、
   飞船同心椭圆这类细笔画，只留粗笔画与色点，再缩放 —— 直接缩原图在 32px 下
   只剩噪点、16px 下字母横笔画会粘连。
5. **组装 ICO**：Qt 的 ico 写入器**只输出单张图**（实测 `QImageWriter` 写 256 图
   得到的容器 `image count == 1`），所以这里自己拼多尺寸容器（PNG 载荷，
   Windows Vista+ 支持）。

产物：``ui_qml/assets/app.ico``（打包用）+ ``app.png``（256px 预览/运行时用）
      + ``logo_dark.png`` / ``logo_light.png``（外壳侧栏 logo，透明底，深/浅各一张）。

## scripts/new_worktree.py

new_worktree.py — 建 worktree，并把本地运行数据接过来（默认与主工作区活共享）

用法：
    python scripts/new_worktree.py <名字>               # 从 main 建 worktree-<名字>，数据活共享主工作区
    python scripts/new_worktree.py <名字> --base <ref>  # 指定基点（默认 main）
    python scripts/new_worktree.py <名字> --isolated    # 数据全复制不共享（测 schema 迁移/破坏性实验用）
    python scripts/new_worktree.py attach [路径]        # 给已存在的 worktree 补共享（默认当前目录）
    python scripts/new_worktree.py attach --relink      # 把已分叉的 data/ 条目挪开并重新链接回主工作区
    python scripts/new_worktree.py detach [路径]        # 摘掉指向主工作区的链接（删 worktree 前必跑）
    python scripts/new_worktree.py status               # 看各 worktree 的数据共享状态
    python scripts/new_worktree.py hook-create          # Claude Code WorktreeCreate 钩子入口（stdin JSON）
    python scripts/new_worktree.py hook-remove          # Claude Code WorktreeRemove 钩子入口（stdin JSON）

为什么需要它：
    `data/` 约 700MB 的 SDE 导入产物（universe_data.json / typeIDs.* / sde.zip）和
    `database/` 约 65MB 的库文件都被 .gitignore 排除，新 worktree 里一律不存在。
    而 `database/user.db` 装的是挂机、库存、生产计划、技能这类**不可重建的生产数据** ——
    复制一份到 worktree，两边立刻就分叉，编辑过的东西要重新录一遍。

做法（默认：活共享）：
    1. git worktree add .claude/worktrees/<名字> -b worktree-<名字> <基点>
    2. data/ 里未被 git 跟踪的条目 → 硬链接回主工作区（目录用 junction）
       —— 主工作区写的是这几个 JSON（原地写），硬链接两边同步；大缓存只读，复制纯浪费
    3. database/ → **junction 指向主工作区**，两边共用同一份 user.db
       —— 这是与「复制一份」的关键差别：数据永远一致，不用同步、不会分叉。
          SQLite 侧是正常的多进程 WAL 用法（各连接 PRAGMA journal_mode=WAL + busy_timeout=30s），
          同一目录同一套 -wal/-shm，不会出现「两个进程各持一套 WAL 写同一个库」的损坏场景。
    4. 打印后续步骤（uv sync --dev）

**活共享的代价**：worktree 里跑 app / 跑脚本，写的就是主工作区那套生产数据。
要测 schema 迁移或破坏性操作，用 `--isolated` 建独立副本（或 `python dev.py --fresh`）。

⚠️ 删 worktree 之前必须先 `detach`（Claude Code 建的 worktree 走 WorktreeRemove 钩子自动摘）：
   Windows 递归删除可能顺着 junction/data/caches 把主工作区的数据一起删掉。

## scripts/shell_snapshot.py

QML 外壳快照 —— 批次 6.1 的验证手段。**离屏与真窗口两种模式**。

渲染 `ui_qml.shell_window.ShellWindow`（整页 QML 外壳）到 PNG，并打印关键区域信息。

**为什么要单独一个脚本**：`scripts/ui_snapshot.py` 走的是 `MainWindow`
（Widgets 外壳）——批次 6.1 之后主窗口是 QML，那个工具只能拍到回退路径。
两者都要留着：一个验证新外壳，一个验证回退。

两种模式各有不可替代之处：
- **离屏（默认）**：不弹窗、不抢焦点、不受单实例锁影响，可反复执行；但
  `QT_QPA_PLATFORM=offscreen` 下 **`QFontDatabase.families()` 是 0 个字体**，
  文字全渲染成方框 —— 只能验结构/配色/布局。
- **`--real`**：真窗口 + 真字体 + 真 DWM 毛玻璃，是**唯一**能确认字形与合成效果的方式。
  两种模式都默认使用**隔离的应用根目录**（复制 database/ 与 data/ 到临时目录，退出时删除），
  绝不会写用户真实的设置与数据库；确需对真实数据出图时显式加 `--no-isolate`。

用法：
    python scripts/shell_snapshot.py                    # 离屏 → .claude/ui-snapshots/shell.png
    python scripts/shell_snapshot.py --size 1600x1000
    python scripts/shell_snapshot.py --page industry    # 只切到某页再拍
    python scripts/shell_snapshot.py --real             # 真窗口截图（隔离数据目录）

## services/asset_snapshot_service.py

物品查询页空闲态仪表盘 —— 资产快照采集/查询与钱包余额读写。

纯服务层（无 Qt）。资产折线图的数据源，5 条线取数来源如下（勿再猜）：

- ``inventory``（库存材料金额）= 遍历全部机库求和
  ``inventory_manager.get_total_value(hangar_id, price_type="sell")["market_total"]``
  —— **卖单价立不住的行已剔除**（判据 `domain/market_depth.sell_price_reliable`；
  极薄单边品种里一笔离谱卖单就是「最低卖价」，会把库存估成几百亿）。
- ``orders``（挂单金额）= ``SELECT SUM(price * volume_remain) FROM open_orders``
- ``line_value``（运行中产线价值）= **只取制造中产线**（``category=='manufacturing'`` 且
  ``status IN ('in_progress','running')``）的材料占用 × **卖单价**，见 ``_line_value()``。
  与「仓库管理」里的「规划占用」**口径不同**：那个只算命中的库存物料，
  这里算计划的**完整材料需求**（缺料也算进去）。
- ``wallet``（钱包余额）= ``get_wallet_balance()``（settings.json，用户手填 + 订单变动自动增减）
- ``total``（总资产）= ``inventory + orders + line_value + wallet``

每天一行（``asset_snapshots.snap_date`` 唯一），当天重复记录覆盖不累积。
日期一律由 **SQLite 侧** ``date('now','localtime')`` 决定（与
``schema_migrations.price_snapshots.snapshot_time`` 同源），不混用 Python 的
``date.today()`` —— 二者跨时区/跨零点会给出不同日期，而 upsert 冲突键正是这一列。

基线表（``asset_snapshots`` / ``open_orders`` / ``order_events``）既由 schema 迁移创建给
存量库（v16→v17 建前两张表，v17→v18 加 ``line_value`` 列并建 ``order_events``），
也在本模块入口 ``CREATE TABLE IF NOT EXISTS`` 兜底给测试/新库 —— 复用
``inventory_manager.SCHEMA`` 的既有约定，两边都用 ``IF NOT EXISTS``，重复执行幂等。
``ALTER TABLE`` 不在此处，仍只走迁移。

## services/market_advice_service.py

交易建议 —— 单个物品「挂单还是吃单」的只读判定（纯计算 + 只读查询）。

数据源与口径（三张表都在 `market.db`）：

- `market_prices`：每个 `(type_id, region_id)` 一行**挂单价** —— `buy_price` 是最高买单价、
  `sell_price` 是最低卖单价。同一 key 有多行时取 `fetch_time` 最新的一行（与市场浏览器同口径）。
- `price_history`：日级**成交**数据。`dayVolume` = 近 7 个**日历天**（`[今天 - 6, 今天]`）的
  `volume` 之和 ÷ 7，窗口内没有记录的日子按 0 成交计入分母；窗口里**一条记录都没有** → `None`
  （「没记录」不等于「0 成交」，不拿 0 冒充）。
- `market_volume_snapshots`：每日快照，`orderVolume` 取该物品**最新一天**的 `sell_volume`
  （卖单挂单量）。没有快照行 → `None`；快照里的 0 是真的「队列为空」，照实回 0。

费率**不在这里发明**：默认值取自 `core.eve_formulas.BROKER_FEE_BASE` / `SALES_TAX_BASE`，
且只走参数 —— 本模块**不读角色设置**，保持纯函数式。物品名走
`services.name_resolver.resolve_item_name`（terminology 覆盖 → `ref.item.zh_name` → type_id）。

判定顺序：`no_data` → `avoid_thin` → `two_sided` / `take_orders`；修正项见
`TREND_DOWN_PCT` / `TREND_UP_PCT` / `TURN_DAYS_WARN`。

**两处口径收口**（规则原文没写死，这里取更保守的一侧）：

1. 「拿不到买价 / 卖价」按**任一侧**缺价执行：只有卖价没有买价时算不出价差，给半边的吃单
   建议只会误导 → 一律 `no_data`，`reasons` 写明缺的是哪一侧。价格缺行与价格为 0 同义
   （0 不是可成交的价），字段回 `None` 而不是 0。
2. `trend_30d` 修正只加在**可操作**的三个 verdict 上：`no_data` 的两条建议是规则 1 的固定
   文案「先跑一次『更新价格』」，往后面接「尽快出手」是自相矛盾的。

## services/market_chain_service.py

BOM 传导链 —— 从某个产物逐级下钻：用量、成本占比、30/90/180 天涨跌、「未跟涨度」。

展开**复用** `services/bom_expander.expand_bom`（不自己重写 BOM 递归）；本模块只补三样它
不管的东西：**原始用量**、**逐级成本占比**、**材料的价格涨幅**。

价格口径（**两种来源，每行都用 `source` 标出来**）：

- `source="history"`：`market.db.price_history` 的**成交均价**（与指数、异动榜同一口径）。
- `source="snapshot"`：`market.db.market_volume_snapshots` 的**挂单卖价**（该日快照的
  `sell_price`）。**口径差异**：挂单价不是成交价，一个人挂/撤就能推动（计划 §2.2 第 2 条），
  所以它只在「该材料本地没有成交历史」时兜底 —— 材料往往只有挂单价，没有 `price_history`。
  另外挂单价**没有成交量**，窗口均价用算术平均（成交均价按成交量加权），两者数值不可直接比较。
- 两者都没有 → `price=None`、`source=None`（不拿 0 冒充「免费」）。

涨幅窗口与异动榜同一套：近 W 个日历天均价 ÷ **前一个等长窗口**均价 − 1；某个窗口没有
记录 → `None`。

DAG（同一材料出现在多条支路）按 `typeId` **合并成一行**并用 `occurs` 记出现次数；展示行取
`(level, parent_type_id)` 最小的一次出现（最浅、最靠前），这样同一次数据下结果稳定。
`not_caught_up` 是**父项级**的残差 = 父项 30 天涨幅 − Σ(子项 cost_share × 子项 30 天涨幅)，
同一个父项下的所有子项行共享同一个值；正数 = 子项还没跟上父项。

条款 1 例外（2026-10-17 审计 06-1）：本模块自 2026-10-05 引入起只有
`ui_qml/bridge/market_pulse_bridge.py` 一个生产调用方，低于「≥2 个现存调用方」门槛。
经审计确认暂保留为**已登记例外**（274 行内联进调用方不划算）；新增依赖本模块的调用方前先复核。

## ui_qml/bridge/all_items_bridge.py

全物品浏览器 + 制造材料明细的桥（阶段 4b）。

对照旧 Widgets 版两个对话框：
- 全物品浏览器（含左树 + 表格 + 评分模式切换 + 导出）
- 同文件 `MatDlg`（双击物品行弹出的「制造材料」明细）

**取数、筛选、评分、排序、导出格式一行都没搬过来**：
分类树走 `ui_qml.workers.all_items_workers.TreeW`，物品/搜索走同文件的 `ItemsW` /
`SearchItemsW`，评分走 `ui_qml/workers/score_worker.py`（`BaseBatchScoreWorker`
的后台线程，零 UI，继续用原类），类别筛选仍是 `blueprint_repo` 的那几个 product_ids 查询，
表格展示与排序仍是 `ui_qml/models/all_items_models.py` 的 `AModel` / `Proxy`
（经 `ui_qml/models/all_items_qml_model.py` 补命名角色）。桥只做「界面状态 ↔ 属性/槽」。

四处需要留意的接线：

1. **后台线程必须在关窗前收尾**。`QmlDialog._stop_bridge` 会调 `stop()`。
   不收尾的后果是硬崩：线程是桥的子对象，桥随对话框销毁时 `QThread` 若仍在运行，
   Qt 直接 `qFatal` 中止进程（本仓实测：退出码 127、一行日志都没有）。
   注意三个 worker 的 `run()` **不检查中断标志**，`wait()` 可能超时 ——
   所以这里用 `drop_worker()` 统一兜底（超时就把线程摘出对话树保活）。
2. **二级弹窗的 parent 一律走 `DialogBridge.host_widget()`**，不自己存宿主引用
   （环引用会先没掉 C++ 窗口，详见 `ui_qml/dialog_host.py`）。
3. **`_show_m` / `_show_t` 换列**：切模式会换一整套列（基础列 + 制造列 / 贸易列），
   列定义仍是那三个常量，只是买价/卖价两列的标题带上区域名。
4. **表格没有 Qt 的选中模型**：QML `TableView` 用的是 `FTableClickArea` 派发的行号，
   所以「当前行」由桥自己记（`_selected_row`）—— 原版靠 `selectionModel().selectedRows()`
   的地方（批量对比）改读它。

## ui_qml/bridge/blueprint_import_bridge.py

蓝图粘贴导入的两个对话框的桥（阶段 4b）：导入预览 / 导入完成变动汇总。

对照旧 Widgets 版。两个宿主都保持
原 API（构造 → `exec()` → 读 accessor），所以调用点只换类名：

    dlg = BlueprintImportReviewQmlDialog(diff, label, parent, default_mode="full",
                                         filtered_note=..., unresolved_note=...)
    if dlg.exec() == QDialog.DialogCode.Accepted:
        apply_blueprint_diff(dlg.get_applied_rows(), hangar_id, dlg.mode())

**业务判定已随之搬进来**：差异分类（`attr_text` / `runs_differ` / `default_checked`）
与变动汇总文案（`build_summary`）原先是那个 Widgets 类的静态方法/实例方法，
现为本模块顶部的模块级纯函数 —— **逻辑一字未改**，只是从类里挪出来；
不挪的话删不掉 Widgets 版（桥会在 import 期就依赖它）。
本模块只把它们**整形**成 QML 的视图模型（每格一个文本 + 可选的颜色 token），不重写判定。

**没有后台线程**：解析剪贴板是既有 `_BlueprintImportWorker` 的活，由调用方自己起并保活
（见 `blueprint_actions.paste_blueprints` 的 `_import_worker`），对话框只吃算好的 diff。
所以这两个桥不需要 `stop()`（`QmlDialog._stop_bridge` 探不到 `stop` 就什么也不做）。

**逐行勾选不重建行模型**（2026-09-27，照 `ui_qml/bridge/blueprint_picker_bridge.py` 的手法）：
勾选只改勾选态（`_checked_state`）并打一次 `checkRevisionChanged` 心跳，底部统计行走
`statusChanged` —— **两条都不碰 `rows`**。原先 `toggleCheck()` 直接 `_rebuild()` +
`contentChanged`，而 QML 的 `model` 是普通 var 列表（不是 `QAbstractItemModel`）→
`ListView` 整体重建 → **滚动位置回顶**：滑到中段取消/勾选一行，列表直接跳回最顶端。
`rows` 因此仍归 `contentChanged` 管，但 `_rebuild()` 只留给**真正改行结构**的路径：
切导入模式、改「最终」数量（原 `_snapshot_state` / `setFinal` 的语义）。

## ui_qml/bridge/blueprint_picker_bridge.py

绑定库存蓝图对话框的桥（阶段 4）。

对照旧 Widgets 版：
一条产线（parallels 之一）独占一张库存蓝图，勾选 parallels 张可用蓝图，
每张可用流程 ≥ runs。

**勾选阶段不落库，点「完成」才写**（2026-09-27 改）。原实现是「勾选即实时落库」：
每次勾选都全量替换写库 + `_rebuild()` 换掉整个行模型，而 QML 那边 `model` 是普通
var 列表（不是 `QAbstractItemModel`）→ `ListView` 整体重建、**滚动位置回顶**。
用户实测：滑到中段勾第一格，列表直接跳回最顶端，于是「多选」根本没法用。

现在的分工：

- **行数据是常量**（`rows`，`constant=True`）：只有装载时算一次，勾选永远不碰它；
- **勾选态单独承载**：`checkedIndexes` / `isChecked()` + `checkRevisionChanged` 心跳，
  QML 的复选框按心跳回读（超需回滚、右键批量勾选都能同步过去）；
- **写库只发生在 `accept()`**（「完成」）：「取消 / 点 X」不写任何东西。

其余行为与原版逐条对齐：

- 绑定状态以 DB 为权威（`plan_execution.get_plan_binding_state`），不信任传入的 plan dict；
- 被其他活跃计划占用的行禁勾选；自己已绑定的行不算占用，默认勾选；
- 满额（已勾 = 需求）后再勾会**回滚并提示**，不做静默截断；
- 写入失败（竞态：刚被别的计划占用）→ 按 DB 现状还原勾选 + 红字提示，且**不关窗**。

差异：原版用 `QMessageBox` 弹确认/警告，这里改成桥的提示文案（页面已经是 QML）；
「完成」时绑定不足也改成本地两步确认（`pendingClose`），不弹原生框。

## ui_qml/bridge/compare_bridge.py

批量对比对话框的桥（阶段 4b）。

对照旧 Widgets 版。

**计算一行都没搬过来**：对比仍走 `compare_chart.CompareWorker`（后台线程，
按模式调 `scoring_service`），物品搜索仍走 `compare_chart.search_items`，
表格的展示规则仍走 `compare_models.CompareTableModel`（经 `CompareQmlModel`
补命名角色）。支撑模块一个字没动，桥只做「界面状态 ↔ 属性/槽」。

三处需要留意的接线：

1. **后台线程必须在关窗前收尾**。`QmlDialog._stop_bridge` 会调 `stop()`，
   里面 `cancel()` + `wait()`。不收尾的后果是硬崩：线程是桥的子对象，
   桥随对话框销毁时 `QThread` 若仍在运行，Qt 直接 `abort()`
   （本仓实测：退出码 127、一行日志都没有）。
2. **「查看物品」弹的是本次一并迁走的 `MfgQmlDialog` / `TradeQmlDialog`**，
   parent 用 `DialogBridge.host_widget()` —— 不能自己存宿主引用（环引用会先
   没掉 C++ 窗口，详见 `dialog_host` 里的说明）。
3. **导出文件走 `ui_qml.file_dialogs.get_save_filename`**：它内部仍是原生
   `QFileDialog`（操作系统文件选择器，不参与本应用主题，且保持同步语义），
   与 `all_items_bridge` / `manufacturable_items_bridge` 的导出收敛到同一入口；
   parent 取 `host_widget()`。

## ui_qml/bridge/cost_breakdown_bridge.py

查看核算（成本明细）对话框的桥（阶段 4）。

对照旧 Widgets 版：
左边材料清单（6 列），右边三块「标签: 值」明细（制造作业费 / 市场费用 / 汇总）。

计算口径：统一走 `scoring_service().calculate_plan_metrics()`（与主表
批量重算同一条路径）。**对话框整块是个人口径**（同组自制子项按自制价，缺口按市价/库存），
市场口径只以「调整前的 margin」出现在两处标注里 —— 两个数挨着显示，不能看起来像同一个。

拆解母项时自制子项按制造价计入成本而非市场买入价（`_compute_subitem_costs`，含嵌套拆解的
自底向上算法），映射值走 `plan_metrics.SubitemCost` 契约（**单件制造价 + 子项自己的产出量**）：

- 单件制造价 = 子项整线制造价 ÷ 子项产出量（`runs × parallels × 每轮产出`，每轮产出按该计划的
  activity 查配方）。子项产线排的是**净需求**（库存已被扣掉），产出量常小于母项需求，
  于是**缺口按市价补齐** —— 旧口径把整线价当成「覆盖全部需求」，等于把缺口算成 0 成本。
- **制造价为 0 的子项（0 轮产线）不进映射**、该行回退市价 —— 与主表批量重算那条路径对齐。
- 同一汇总框里的 `ISK/h` 必须与调整后的利润同口径（直接用 `profit / hours` 重算），
  不再取市场口径的 `metrics["iskph"]`（实测利润为个人口径、ISK/h 取市场口径时符号相反）。

与原版的两处差异：

- 原版在 `showEvent` 里加载（延迟到显示时算），这里构造即加载——QML 桥没有
  showEvent，而原版的 showEvent 也在首帧之前跑，用户感知一致。
- 原版三个 `QGroupBox` + `QFormLayout` 换成三块 `FSection` + `FFieldList`；
  「按活动类型决定哪些行可见」在 Widgets 版是 `setVisible`，这里直接**不进列表**。

加载失败仍按原版兜底：不抛异常（原版注释：showEvent 里未捕获异常会崩事件循环），
而是把错误文案写进状态栏。

## ui_qml/bridge/init_wizard_bridge.py

数据初始化向导的桥（阶段 4d）。

对照旧 Widgets 版：逐项检查 / 下载 SDE 与 ESI 数据，
每步一个状态图标 + 进度 + 失败重试 / 非关键步骤跳过，底部总进度 + 已用时间，
auto 模式（启动场景）全部就绪即自动关窗、有缺失即自动开跑。

**检查 / 下载逻辑一行都不重写**：直接复用 `services.init_service`（步骤表 `STEPS`、
就绪判定 `get_missing_steps`）与 `ui_qml.workers.init_workers.InitServiceWorker`
（QThread）。迁移期只保留这一份业务实现，桥只做「状态映射 + 控件态 + 线程收尾」。

三处与原版不同（都有原因，逐条见下）：
- 原版的 `_StepRow`（QWidget）不单独建文件，改成 QML 列表里的一行 delegate；每行的
  computed 字段（图标 / 颜色 / 进度条可见性 / 两个按钮的可见性）由桥的纯函数
  `step_row()` 算好，与 Widgets 版逐条对齐 —— 颜色按主题 token 解析成字符串，QML 只画。
- 原版用 emoji 字符串 **且** 另存了一份 `_step_status` 映射做判断；这里只留后者作唯一
  事实来源，emoji 由它派生，避免「图标被别处改过就和状态对不上」。
- 「后台运行 / 最小化」按钮原来是 `self.hide()`。QML 页面拿不到宿主窗口，桥改发
  `hideRequested`，由宿主 `InitWizardQmlDialog` 接到自己的 `hide()` 上。

关窗语义（原 `closeEvent` / `reject` 的「运行中不关窗」）落在宿主类里：QML 侧 Esc
走的是 `QDialog.reject`，不经过桥，所以必须在宿主拦；桥里同样拦一次（QML 的「关闭」
按钮走 `requestClose()` → `reject()`）。

## ui_qml/bridge/manufacturable_items_bridge.py

可制造物品浏览器的桥。

工具栏（刷新计算 + 内联的「中心 / 人物 / 设施税」+ 最右「置顶」）→ 筛选行（搜索 +
类别 + 库存 + 日销量 + 利润率下限 + 状态）→ 3px 进度条 → 左树右表。

**取数与评分一行都不在这里实现**：分类树走 `MfgTreeW`，物品/搜索走
`ui_qml/workers/all_items_workers`，评分走 `ui_qml/workers/score_worker.ScoreW`，
表格展示与排序仍走 `ui_qml/models/all_items_models` 的 `AModel` / `Proxy`。
本桥只做状态搬运与筛选。

与本仓其它窗口对齐的三处「统一逻辑」（用户要求）：

1. **置顶是 `FCheckBox`、靠在最右**（同 `AllItemsDialog.qml` / `ProcurementWindow.qml`），
   并且走全仓共享的 `ui_qml/pin_utils.apply_window_pin`（Win32 `SetWindowPos`，
   不重建窗口、不闪）—— 不再抄第二份 `setWindowFlags` 版本。
2. **设置项内联在窗口里**（中心 / 人物 / 设施税，同贸易页把「从/到中心 + 买卖价类型」
   直接铺在工具栏），没有二级「设置」对话框。内联控件的回写必须用
   `onActivated / onValueModified` 主动调 slot，**不能写成 `currentIndex:
   model.indexOf(...)` 那种属性绑定**（用户的选择会被绑定立刻冲回去，见
   `FPriceSourceRow.qml` 的说明）。
3. **列宽按内容实测**（`QFontMetrics`，先例 `plan_table_bridge.autofitWidths`），
   末列不再吃满剩余宽度 —— 这个窗口是覆盖在游戏上的，越窄越好。

新增的两列「日订单量 / 日成交量」取自 `market.db.price_history` 的近 7 日聚合
（`services.price_history.get_history_summary`）：**本窗口零 ESI 请求**，数据由主界面
右上角的「更新价格」统一拉取（见 `docs/dev/flows.md`）。

三处需要留意的接线：

1. **后台线程必须在关窗前收尾**（`stop()` → `drop_worker`）。
2. **分类树点击有 200ms 防抖**：`selectTreeNode` 只记下标并起表，真正的加载在
   `_on_tree_delayed()`。展开箭头即时生效，不走防抖。
3. **换 ItemsW 前先断开旧 worker 的 `done`**，否则很快地点两棵树时先发出的结果会
   覆盖后一次的数据。

## ui_qml/bridge/market_advice_bridge.py

「挂单建议」对话框的桥与 QML 宿主。

入口在「可制造物品」窗口的右键菜单：`ManufacturableItemsBridge.showMarketAdvice(row)`
→ 构造本模块的 `MarketAdviceQmlDialog(type_id, name, host_widget())` → `show()`。

三处与同仓其它对话框一致的选择：

1. **只读查看器 → `modeless=True` + `show()`**（没有返回值要给调用方，也不该阻塞父窗）——
   与同一座桥里双击行开的「制造材料」（`all_items_bridge.MatQmlDialog`）同一形态。
2. **同步取数、不开 QThread**：`get_trade_advice` 只读本地 `market.db` 的三张表
   （`market_prices` / `price_history` / `market_volume_snapshots`），没有网络请求；
   需要打 ESI 的那种才必须开线程。
3. **颜色只给 token 名**（`ACCENT_GREEN` / `ACCENT_YELLOW` / `PRIMARY` / `TEXT_SECONDARY`），
   QML 侧翻成 `Theme.*`（本仓惯例，见 `ImportReviewDialog.qml` 的 `tokenColor`）——
   桥里出现 hex 就是违反铁律。

**展示字段与大盘页 `advicePanel` 同款**（同一份服务、同一套措辞：verdict 标题 + 关键数字 +
买/卖建议 + 依据 + 口径 +「规则推导，不构成投资建议」），但映射函数是本模块**自己的一份**：
`market_pulse_bridge._advice_view` 是桥内私有函数，不跨模块 import。两处口径一起改时改两处；
真要收口就该提到共享模块（那时两处调用方就都齐了），本轮没做，理由见交付说明。

## ui_qml/bridge/market_pulse_bridge.py

市场大盘 bridge —— QML 与「指数 / 异动 / BOM 传导链」三个服务之间的唯一通道。

页面规格来自 `docs/dev/market-monitor-plan.md` §4.1（大盘 Tab）：
指数卡 ×5 → 主图（五条基期=100 的指数折线 + 7 日均线开关）→ 量价/广度 →
篮子成员表 → 异动榜两区（合格成分 / 全市场）→ 数据状态行。

**点任意物品行**（篮子成员表 / 异动榜两区）都在右侧抽屉看 `get_transmission_chain`
的逐级传导表 + `get_trade_advice` 的挂单建议；行上**右键**出菜单：复制名称 /
加入关注列表 / 加入制造列表（后两项的结果都写进页面状态栏 `statusText`，不静默失败）。
三个入口共用同一个抽屉装配函数 `_open_detail()`，行数据统一由 `_row_of()` 取。

**本页只读本地 `market.db`，不发起任何 ESI 请求** —— 唯一的例外是顶部「刷新指数」，
它走 `IndexRefreshWorker`（QThread）重算 `market_index_daily` 物化表。

## 后端契约怎么接

`services.market_index_service` / `market_movers_service` / `market_chain_service`
全部**惰性 import**，且集中在本模块的三个取值函数里：

  * 惰性：模块级 import 会把 services 整条业务链拖进外壳启动路径
    （与 `ui_qml/registry.py` 的懒导入同一理由）；
  * 集中成 `_index_service()` / `_movers_service()` / `_chain_service()`：
    测试 monkeypatch 这三个函数就换掉了整个后端，**不必等那几个服务落地**
    （本页与它们在并行开发）。

## 标尺口径（格式化一律在桥里做，QML 只画不判断）

  * `chg*` 一律按**百分点**给（服务返回 1.25 = +1.25%）；
  * `weight` / `cost_share` 一律按 **0–1 份额**给（0.25 = 25%，指数的单成分上限就是 25%）；
  * 缺值一律 `—`，**绝不用 0 冒充**「没数据」；
  * 颜色只给 token 名（`ACCENT_GREEN` / `ACCENT_RED` / `TEXT_SECONDARY`），
    QML 侧翻成 `Theme.*`（本仓惯例，见 `qml/dialogs/ImportReviewDialog.qml` 的 `tokenColor`）。
    这样切主题不必让桥重算，也不会被「hex 字面量」的铁律绊住。

**涨跌配色照本仓既有口径**（`trade_rank_model` / `query_detail_model`）：涨=绿、跌=红。

## ui_qml/bridge/message_dialog.py

消息对话框 —— `QMessageBox` 的 QML 替代（批次 7.1）。

原先桥层里散着 20+ 处 `QMessageBox.information/warning/question`：它们弹的是
**原生 Qt 窗口**，样式完全不跟主题，而且是「从 QML 页面里冒出一个 Widgets 窗口」
里最扎眼的一类。本模块把它收敛成一套自绘的 QML 对话框。

静态方法刻意**照抄 `QMessageBox` 的签名与返回值形状**，所以调用方只需要把
`QMessageBox.information(parent, title, text)` 换成
`FMessageDialog.information(parent, title, text)`，其余一行不改：

    QMessageBox.information(p, "提示", "已加入制造列表")   → FMessageDialog.information(p, ...)
    QMessageBox.warning(p, "提示", "读取失败")             → FMessageDialog.warning(p, ...)
    QMessageBox.about(p, "关于", text)                     → FMessageDialog.about(p, ...)
    reply = QMessageBox.question(p, "确认", text, Yes|No)  → if FMessageDialog.question(p, ...)

`question` 是唯一形状有变的：原版返回 `StandardButton`、调用方普遍写成
`if reply != QMessageBox.StandardButton.Yes: return`，这里直接返回 `bool`，
调用方塌成一行 `if not FMessageDialog.question(...): return`。**语义不变**：
取消（Esc / 关闭按钮 /「否」）一律是 `False`。

⚠️ 两处**故意不换**：
- `Main.py` 的崩溃兜底弹窗 —— 它在 `sys.excepthook` 里，此刻 QML 引擎完全可能
  就是坏掉的那一个，把最后的用户可见兜底面换成 QML 等于让崩溃路径依赖崩溃源；
- `ui_qml/file_dialogs.py` 的原生保存框 —— 那是平台惯例且保持同步语义。

## ui_qml/bridge/score_dialogs_bridge.py

制造 / 贸易评分设置对话框的桥（阶段 4b）。

对照旧 Widgets 版的 `MfgDlg` / `TradeDlg`。
两个对话框都是「一组下拉 + 一两个数值 → 点确定 → 调用方读 `get()`」的形状，
桥只负责把控件状态搬进属性、把 `get()` 的返回结构原样保留。

**一个桥服务两个对话框**（`kind` 决定字段与 `get()` 的形状），与
`input_dialog.py` 一份桥服务四种输入形态同一个套路。这不只是为了省行数 ——
**必须**如此：拆成「共用基类 + 子类」时，子类的 Property 一旦拿父类的信号当
`notify`，QML 引擎会在 `setSource` 时直接段错误（实测 PySide6 6.11.1：
两层结构 + `@Property(int, notify=Base.stateChanged)` → `access violation`，
`python -X faulthandler` 定位到 `PageHost.setSource`）。信号与属性声明在
**同一个类**里则一切正常 —— 全仓其它桥都是这个写法。

**同文件的 `ScoreW` 不过桥**：它是 `BaseBatchScoreWorker` 的后台线程，没有一行 UI，
业务实现也只有那一份。原文件按约定不删，`ScoreW` 继续从
`ui_qml/workers/score_worker.py` 导入。

两处对齐 Widgets 版的细节（都容易被「顺手改对」而改错）：

1. **下拉框找不到值就退回第 0 项**：原版用 `QComboBox.setCurrentText()`，
   非可编辑下拉框遇到不存在的文本**不会**新增条目、也不会改当前项，
   于是停在初始的 index 0。`_combo_index()` 复刻了这个语义。
2. **`get()` 返回的 char 现查现判**：原版在 `get()` 里重新取一次人物列表，
   不在列表里就返回 "main"。这里照做（列表可能已被设置页改动）。

## ui_qml/bridge/watchlist_bridge.py

关注（价格监控）Tab 的 bridge —— QML 与 `services.watchlist_manager` 之间的唯一通道。

对应的 Widgets 版实现已随 QML 迁移删除。

页面结构（见 `docs/dev/market-monitor-plan.md` 4.2）：**左窄列表 + 右详情**。
本桥提供两块数据：

1. 列表侧：`model` / `columns` / `sortOptions` / `sortIndex`（排序 + 既有增删改阈值）；
2. 详情侧：`detail`（价格对比表）+ `priceSeries` / `volumeSeries` / `chartLabels`（主物品折线）
   + `materialRows` / `materialSeries`（勾选「显示制造材料」后的 BOM 展开与归一化折线）。

**折线的时间粒度**（`rangeLabels` / `rangeIndex` / `setRangeIndex`）：近 7/30/90/180 天，
默认 180。切粒度**只切已装配好的点**（`chart_points` 的交易日切尾 + 材料序列切尾），
不重读 DB、不发 ESI —— 用户口径：「如果我想看近 7 日或者近 30 天的，这个时间粒度没有筛选」。
粒度状态由本桥自己持有（与 `market_pulse_bridge` 同构但互不相干，**不 import 它的常量**）。

**阈值设置改在 QML 里做**：原版为它内联了一个 `QDialog`（`_set_threshold`），
迁到 QML 后由页面里的小弹层 + `setThreshold(row, kind, value)` 承担 ——
比让 QML 去调一个 Widgets 对话框干净，也少一个阶段 4 的对话框。
值 ≤ 0 表示清除该阈值（与原版 `value if value > 0 else None` 一致）。

**口径（贯穿本文件，UI 上要标出来）**：

- 「当前 / 加入时」= **挂单价**（`market_prices.sell_price` / `watchlist_items.added_price`）；
- 「30/90/180 天前」= **成交均价**（`price_history.average`）——
  这两列口径不同，涨跌幅只作参照，页面上有说明文字；
- 制造材料只有 **挂单价**（`market_volume_snapshots.sell_price`，每次「更新价格」写一条当日快照），
  材料折线与材料表都用它，本物品在材料图里也用同一口径，好让归一化后的相对走势可比。

**缺数据一律 `—`，不用 0 冒充**（0 在挂单价里的含义是「没有挂单」）。

## ui_qml/dialog_host.py

QML 对话框宿主 —— 把 QML 页面当 `QDialog` 用。

阶段 4 要把 44 个对话框逐步迁到 QML，但**调用方全是既有 Python**，形态是：

    dlg = XxxDialog(self, data)
    if dlg.exec():
        result = dlg.get_xxx()

所以不能只写一个 QML `Dialog`（那只在 QML 树里有效）。这里用
`QDialog` 包一层 `PageHost`：窗口行为（模态、居中、焦点、Esc 关闭）交给 QDialog，
内容交给 QML。调用方的 `exec()` / `result()` 一行都不用改。

QML 侧通过桥发 `accepted` / `rejected` 信号（见 `DialogBridge`），宿主把它们接到
`QDialog.accept/reject` 上 —— 迁移期的统一契约。

**属主窗口（transient parent）**：外壳与工具窗是 `QWindow`（`QQuickWindow`），
`QDialog` 的 parent 参数只收 `QWidget`，于是这里过去一律降级成 `None` —— 对话框就成了
**无主**窗口。后果是「父窗置顶时，无主对话框排在普通层被它盖住，而对话框是应用级
模态、父窗又点不了」——互相锁死。现在统一把属主挂到 `windowHandle().setTransientParent()`：
有 QWidget 父就用它，没有就退到「当前活动窗口」这个 `QWindow`（外壳/工具窗都在其中）。

## ui_qml/industry_page.py

工业页的 QML 组装规格（阶段 5 / 批次 5；批次 7.4 退役了 Widgets 回退宿主）。

工业页是唯一「整页 QML，但业务留在控制器 `IndustryPage` 里」的页面，所以它需要一个
页工厂而不是 `QML_BRIDGES` 的单 bridge 形态：控制器 + **两个** context property
（`bridge` = 页面骨架桥，`planTableBridge` = 计划表桥），业务在控制器里，桥只做转发
（与 `PlanTable` / `ProductionLauncher` 阶段 2/2c 定下的终态一致）。

- `industry_spec(controller)` —— 组装规格：两个 context property + 控制器作为钩子实现者。
- `build_industry_spec(shell)` —— `ui_qml.registry.QML_PAGE_FACTORIES` 的页工厂：
  造控制器，返回规格 —— **不碰宿主**。

批次 7.4 删掉了「把控制器包成 QWidget 的 `SpecPageHost`」那条路
（`IndustryQmlHost` / `make_qml_host` / `build_industry_page`）：控制器基类已改成
`QObject`（见 `ui_qml/views/industry_view.py`），不再有任何自建 QML 宿主的路径 ——
宿主形态完全由外壳决定（`ui_qml.registry.build_qml_page` 把规格实例化成 `Item`）。

外壳按鸭子类型调用的钩子（`save_state` / `restore_state` / `refresh_display` /
`update_status_bar` / `on_shown`）由控制器**自己实现**，外壳按名 `getattr` 探测
（见 `ui_qml/shell_window.py`）。少一个，「切页刷新状态栏」「退出保存滚动位置」
「切回工业页同步价格设置」就会静默失效。

## ui_qml/models/plan_qml_model.py

`PlanTableModel` → QML 可消费形式。

与 `estimate_qml_model` 同一套适配思路（QML 只认命名角色、渲染不了 `QPixmap`），
但生产计划表有 19 列且每列的渲染方式都不同，因此这里**不按列开角色**，而是把
Widgets 版 delegate 的展示职责折成几个「按索引取值」的角色：

| 角色 | 说明 |
|---|---|
| `text` | 该单元格的显示文本（等价 `DisplayRole`，逐列计算） |
| `fg` | 该单元格的前景色，空串 = 用默认色 |
| `bg` | 该单元格的底色（类别染色），空串 = 无 |
| `iconUrl` | 该单元格的图标（`file://` URL），空串 = 无 |
| `iconColor` | SVG 图标的染色值 |
| `checked` | 备料勾选列的勾选态 |
| … | 见 `ROLE_NAMES` |

关键点：角色名是固定的，但 `data()` 拿得到完整 index，**列信息在取值时才算**，
所以一个 `text` 角色就能覆盖 19 列，QML delegate 里不必写 19 路 switch。

颜色以**已解析的 hex 字符串**返回而非 token 名：QML 侧拿 token 名字符串做属性查表
（`Theme[name]`）无法参与依赖追踪，主题切换时不会重绘；改为表在主题变更时调
`refresh_colors()` 统一补发 `dataChanged`（见 `PlanTable._on_theme_changed`）。
hex 本身仍全部来自 `ui_qml.theme.registry`，不违反「配色只在 theme」的铁律。

## ui_qml/splash_window.py

QML 启动画面 —— 顶替 Widgets 版启动画面。

**这是全应用第一个 QML 面**，比别的 QML 面多一条硬要求：**它坏掉等于启动时什么都不显示**，
而此刻 `qInstallMessageHandler` 还没装、日志 handler 也未必已经可用。所以本模块的加载
路径自带兜底（`SplashScreen.__init__` 捕获异常 → `_FallbackSplash`，并往 stderr 打一行），
而不是像别处那样「加载失败就抛给调用方」。

窗口语义逐项对应原 QWidget（`qml/shell/Splash.qml` 里是 QML 侧那一半）：

    setFixedSize(360,470)              → Window 的 minimum*/maximum*
    FramelessWindowHint|StaysOnTopHint → Window 的 flags
    WA_TranslucentBackground + 自绘圆角 → Window 的 `color: "transparent"` + 面板 Rectangle 的 radius
                                           （QML 没有窗口圆角，圆角只能靠矩形自己画）
    windowOpacity 淡出                  → 仍由这里的 `QPropertyAnimation(window, b"opacity")` 驱动
    30ms 旋转定时器                      → QML 的 Timer（30ms / +5°，数值逐项对齐）

**为什么是 `QQmlEngine` + `QQmlComponent` 而不是 `QQuickView`**：根元素是 `Window`
（窗口语义在 QML 里声明），而 `QQuickView` 的根必须是 `Item`；`QQmlComponent`
还能直接给出 `errors()` 文本，兜底分支要靠它写日志 —— `QQmlApplicationEngine.load()`
失败时只有一句 stderr，拿不到结构化错误。

## ui_qml/views/industry/production_launcher.py

产线启动小助手 v3 — 可置顶悬浮的紧凑工具窗。

竖分四区（编号 L1–L4，详见 `docs/dev/ui-blueprint.md`）：

- **L1 工具条** `#launcher_toolbar` —— 线型/人物筛选 + 筛选激活指示 + 置顶（固定单行）
- **L2 占用面板** `#launcher_occupancy` —— 每角色一行产线占用，可折叠，≤4 行不滚动
- **L3 产线列表** `#launcher_list` —— 主工作区，行卡片，动作槽位固定宽（不跳动）
- **L4 详情/执行面板** `#launcher_bottom` —— 未选中为紧凑单行；选中后给参数摘要 + 执行人物 + 启动

实时刷新：1s 内存 tick（运行中行剩余时长）+ 5s DB 轮询（计划增删改自动同步）。

设计依据（间距/字号/图标/配色/披露层级）见 `docs/dev/ui-blueprint.md`；
配色可访问性契约在 `domain/theme_contrast.py::CONTRAST_CONTRACT`，
由 `tests/test_theme_registry.py` 对全部主题断言。

渲染已整体迁到 QML（`ui_qml/qml/pages/LauncherWindow.qml`，阶段 2c）：本类现在只作
**headless 控制器**——算数据、给 `launcher_bridge` 供值，自己不再画任何东西。
零星的 `QColor` 用法是给 QML 传色值（QML 要 `#rrggbb` 字符串），不是自绘。

批次 7.4 起**连窗口外壳也交出去了**：QML 根从 `Item` 换成 `Window`，本类从 `QWidget`
退成 `QObject` —— 不再有 `QVBoxLayout(self)` + `root.addWidget(host)`，窗口语义
（标题 / 尺寸 / 驻留 / 关闭 / 显示事件）由 QML 的 `Window` 自持，Python 侧只在
`show()` / `raise_()` / `activateWindow()` 上做转发（调用方 `industry_view.py` 一行未改）。

## ui_qml/views/procurement_tab.py

采购小助手 —— **控制器**（渲染已整体交给 QML）。

对照改造前：本类原本是「QDialog + 满屏 Widgets 控件」。阶段 4b 把渲染交给
`ui_qml/qml/pages/ProcurementWindow.qml`（经 `ProcurementBridge` 转发），
本类退化为**控制器 + QQuickWidget 宿主**；批次 7.4 再把宿主也交出去 —— QML 根
从 `Item` 换成 `Window`，本类从 `QDialog` 退成 **`QObject`**，与
`production_launcher` 同款（那是阶段 2c 就定下的非模态工具窗终态）。

因此**业务一行未改**，改的只是「谁来画」：聚合采购需求、删除/手改的回放、
轮询同步、置顶、完成所有，全部留在本类。

非模态独立工具窗：可置顶悬浮于游戏之上，不影响主界面操作。
计划/库存变化由 10s 轮询同步（见 `window_visibility_changed`）；本窗入库/下线后发
`plans_changed` 通知主界面刷新。

批次 7.4：QML 根从 `Item` 换成 `Window`，本类从 `QDialog` 退成 **`QObject`** ——
窗口语义（标题 / 尺寸 / 顶层 / 关闭 / Esc / 显示隐藏事件）由 QML 的 `Window` 自持，
Python 侧只在 `show()` / `raise_()` / `activateWindow()` 上转发（调用方一行未改）。

纯函数（名称解析 / 分区 / 复制文本 / 行装配）在 `ui_qml.bridge.procurement_bridge` 里，
桥与本类共用同一份；本模块把它们再导出，方便既有调用方与测试。

## ui_qml/workers/esi_wallet_worker.py

ESI 钱包余额 + 未结挂单：一次拉**全部已绑定角色**。

继承 `esi_skill_worker.EsiSkillImportWorker`，**只重写 `_import()`** —— 令牌获取 /
静默刷新 / 过期与撤销处理全部复用基类。为什么不把那段抽成模块级函数：基类的
`_browser_authorize` / `_refresh` 被 `tests/test_qml_char_settings.py` 按**类属性**
打桩，抽出去会让那些桩失效（测试会真去开浏览器）。

**为什么这条路径不做「订单变动」推断**：ESI 给的钱包余额是**绝对值**、挂单是
「该角色当前未结」的**完整集**（官方 OpenAPI spec 里该接口没有 `page` 参数，
一次调用即全量）。所以落库是**快照替换**：钱包绝对覆盖、订单按
`(char_id, is_corp)` 组整体替换。接 `adjust_wallet_balance` 那种差额逻辑会把钱算两遍。

载荷（`result_signal`）：

- `orders`：字段与 `query_dashboard_bridge._normalize_order` 同口径，桥直接收。
- `wallet_total`：**全部角色（含军团钱包，若开启）都成功才有值**，否则 `None` ——
  合计少算了某一块会把余额写小，比不写更糟，所以由桥据此决定要不要覆盖。
- `corp_total` / `include_corp`：军团钱包合计与开关状态（未开启或失败时为 `None`）。
  桥据此把「角色钱包 + 军团钱包」的构成写进状态栏 —— 看不出钱在哪正是要解决的问题。
- `groups`：本次成功同步到的归属组 `[[char_id, is_corp], ...]`，**含当前无挂单的空组**
  （桥按组整体替换，少了空组就删不掉已成交的幽灵行）。
- `errors`：单角色 / 军团钱包失败的说明。有它也不影响其余角色落库。
- `chars`：成功同步的角色数。

**军团钱包是可选口径**（开关在 `settings.json` 的 `esi_include_corp_wallet`）：
它是共享账户、不是个人净资产，读它还要角色有军团会计类角色，所以默认不拉。

## ui_qml/workers/inventory_import_worker.py

库存剪贴板导入的后台线程 —— 解析/取数与落库/差异汇总都不再压主线程。

用户报障：「库存修正会导致整个软件**卡死**并进行计算。这个计算应该放在后台，不应该阻塞主界面。」

主线程原先同步做完这些活（整仓粘贴时都是秒级）：
1. ``parse_clipboard(raw)`` → ``search_item_type_ids_batch``（几百行名字批量匹配）+ 蓝图行过滤；
2. ``get_items(hangar, include_derived=False)`` 的导入前快照（名称 JOIN + 排序）；
3. 预览对话框里的整库现存量与整仓卖价取数；
4. 确认后的 ``apply_inventory_import``（几百行一个事务）+ 导入后快照 + ``compute_import_diff``。

现在 1–3 走 `InventoryImportFetchWorker`、4 走 `InventoryImportApplyWorker`：
主线程只负责弹预览/汇总对话框与忙碌光标，DB 与解析全在 worker 线程里跑。

**为什么用「起线程 + 等结果」而不是像蓝图那样 fire-and-forget**：两个现成调用方
（``ui_qml/bridge/inventory_bridge.py::runClipboardImport``、``ui_qml/views/procurement_tab.py``）
都在 ``run_clipboard_import(...)`` 返回后紧接着刷新自己的列表，即**依赖它是同步返回**的。
改成完全异步就得让调用方在回调里刷新，而那两个文件不在本任务的写范围里；
``review_bridge._wait_worker`` 用嵌套 ``QEventLoop`` 等 worker 结束（不是
``processEvents()`` 硬撑）—— UI 仍能重绘/响应定时器，只是本函数要到整个导入流程结束才返回，
调用方语义与改动前一字不差。

---

# 函数级说明

从函数 / 类 docstring 中迁出的成体系说明。代码里只留一句话摘要与本节指针。

## core/eve_formulas.py :: calc_refining_yield

计算精炼产出率 (0.0~1.0)

    各项**乘性**叠加（互相独立相乘），依据是客户端技能描述：
        产率 = 基础 × (1 + 3%×提炼学概论) × (1 + 2%×提炼效率理论)
                   × (1 + 2%×矿石专精) × (1 + 插件加成) × (1+安全系数) × (1+rig 加成)

    - NPC 空间站基础 = **50%**，与 EVEWiki 产率表逐格吻合：
      概论V = 57.50%、概论V+效率理论V = 63.25%、再加矿石专精V = 69.57%，上限 70%。
    - 玩家 Upwell 结构基础按 `REPROCESSING_STRUCTURE_BASE`（Citadel/工程复合体 50%、
      Athanor 51%、Tatara 52%），上限 90.6%（完美精炼）。
    - ``security_mult`` / ``rig_mult`` 由调用方按结构所在安全区与装配的 rig 提供
      （官方公式里的 security 与 rig 项；具体格值来源存疑，见审计 01-15）。

    Args:
        skills: 角色技能字典，含 "提炼学概论"、"提炼效率理论"
        is_player_facility: 是否在玩家设施（NPC站 vs Upwell结构）
        station_base: 自定义设施基础率（覆盖默认）
        structure_type: Upwell 结构类型 key（citadel/engineering_complex/athanor/tatara），
            仅 is_player_facility=True 时生效；None → Tatara 52%（向后兼容）
        security_mult: 安全区加成（0.0 = 不计，高安 rig 场景通常给小数比例）
        rig_mult: 结构 rig 精炼加成（0.0 = 不计）
        implant_bonus: 植入体精炼插件加成（0.0~1.0 的比例）
        ore_skill_level: 对应矿石专精技能的等级（0-5）

    Returns:
        精炼产出率（例：0.6325 = 63.25%）

## domain/formulas.py :: calc_job_cost_fees

计算制造安装费（加法结构）。

    公式: job_cost = EIV × (SCI × SB + FT + SCC + AT)

    参数:
        eiv: Estimated Item Value（所有材料 adjusted_price × 基础数量）
        sci: 系统成本指数（System Cost Index）
        structure_mult: 设施加成系数（NPC ≈1.1, Upwell <1=折扣）
        facility_tax: 设施税率（NPC 0.25% = 0.0025）
        scc: SCC surcharge（固定 4% = 0.04，Viridian 引入）
        alpha_tax: Alpha 账号额外税（0.25% = 0.0025, Omega=0）

    返回:
        {
            "system_cost": float,    # SCI × SB 部分
            "facility_tax": float,   # FT 部分
            "scc": float,            # SCC 部分（固定 4%）
            "alpha_tax": float,      # Alpha 税（如有）
            "total_fee": float,      # 安装费总和
        }

## domain/formulas.py :: calc_production_time

计算实际制造时间（秒）。

    公式:
        bp_mod = Π(1 - 0.01 × 蓝图所需技能等级)      ← 客户端文案：机械工程学等每级 -1%
        skill_mod = (1 - 0.04 × industry) × (1 - 0.03 × adv_industry)
        actual_time = base_time × skill_mod × bp_mod × (1 - 0.01 × TE) × structure_time_mod

    参数:
        base_time: 蓝图基础制造时间（秒）
        industry_skill: 工业理论等级（0-5）
        adv_industry_skill: 高级工业理论等级（0-5）
        te_level: TE 研究等级（0-20）
        structure_time_mod: 工程站时间减免（NPC=1.0, Raitaru=0.85 等）
        required_skill_levels: 该蓝图**制造活动所需且带 `1982 manufactureTimePerLevel`**
            的技能角色等级列表（如机械工程学 L5；过滤后由调用方传入，白名单见
            `BP_TIME_SKILL_TYPE_IDS`）。SDE 技能描述原文：「每升一级，所有需要机械工程学
            技能的物品的生产时间减少 1%」。None/空 → 不计该项（保持旧调用方行为）。

    返回:
        实际时间（秒）

## domain/research.py :: science_job_time

科学作业实际时长（秒）。

    公式（与 calc_production_time 同形，技能按活动归属）:
        time = base_time × (1 − 0.03×高级工业理论) × 活动技能系数 × 结构系数

    技能系数按活动取（依据客户端 SDE 技能描述，见文件头常量注释）：
        所有活动    → × (1 − 0.03×高级工业理论)（3388「所有制造和研究时间」）
        拷贝        → × (1 − 0.05×科学原理)
        TE 研究     → × (1 − 0.05×研究概论)
        ME 研究     → × (1 − 0.05×冶金学)
        发明        → 除 3388 外无专属技能（无技能文案单独提发明时长）

    `adv_industry_skill` 默认 0（不传即不计，与本函数其余技能参数同口径）；
    调用方按项目既有口径从角色配置取，缺失时与制造侧同样兜底 5
    （见 `services/scoring_service._calculate_research_metrics` 与 `domain/scoring.py`）。

    ⚠️ 不吃蓝图 TE：Wiki「Copy time is also NOT affected by the level of TE on the BPO」，
    发明时长同理（输入 BPC 的 ME/TE/Runs 都不改发明作业时长）。

    注意: base_time 对 research_material/research_time 是**首级**时长；等级越高越长
    （收益递减）。本函数不做逐级累加，调用方需知这是首级近似。

## services/bom_expander.py :: expand_bom

递归展开 BOM 树，返回完整的材料层级结构。

    Args:
        type_id: 目标成品 type_id
        quantity: 需要多少个成品
        bp_me: 顶层蓝图 ME 等级 (0-10)
        price_hub: 价格查询的贸易中心 (Jita, Amarr, ...)
        price_type: 价格类型 'buy' / 'sell'
        max_depth: 最大递归深度（防呆，默认 5 层足够覆盖 T3）
        char_config: 角色配置（预留，暂未使用）

    Returns:
        {
            "tree": BomNode,                  # 根节点（成品）
            "full_cost": float,               # 总材料成本（含所有中间产品）
            "leaf_only_cost": float,          # 只买原料的成本（不造中间产品）
            "depth": int,                     # 实际最大展开深度
            "raw_materials": [...],           # 所有叶子节点
            "intermediates": [...],           # 所有中间产品
        }

## services/bom_expander.py :: reverse_lookup

库存 → 可开工蓝图反查。

    与 ~~expand_bom~~ 的分工：那个是「从成品往下拆」，这个是「从库存往上找」——
    方向相反，**不复用**（递归展开会把上千张图全展开，没必要）。

    只反查**用户拥有**的蓝图（~~user_blueprints~~）：没有图就开不了工，
    把全部 1,368 张列出来只是噪声。

    材料用量按蓝图 ME 折算（~~domain.ai_metrics.apply_me~~），
    可跑次数取「库存 ÷ 单次用量」的最小值（~~domain.ai_metrics.runs_possible~~）——
    这两个口径都在 domain 里，**不要在这里重算**。

    Args:
        stock: ~~{type_id: 数量}~~，来自 ~~inventory_manager.get_hangar_stock~~。
        activity: 蓝图活动；默认 ~~manufacturing~~（反应是 ~~reaction~~）。
        limit: 返回条数上限（按可跑次数降序取前 N）。

    Returns:
        每项 ~~{product_type_id, product_name, blueprint_type_id, me_level, runs,
        missing: [(type_id, short)], material_count}~~，按 ~~runs~~ 降序、
        ~~product_name~~ 升序（同分时稳定，便于复现）。

## services/importers/getprices.py :: _pending_history_tasks

算出本轮要拉的 `(region_id, type_id)`：没有记录、或记录早于 TTL 的才算；
    再按「该区域**有挂单** ∪ **已有历史**」丢掉注定返回空的组合（BL-013）。

    每个区域一条 `GROUP BY` 读最新 `fetched_at`（不是 5554 条单查）。
    表不存在时先按 `PRICE_HISTORY_DDL` 建表（与 `services/price_history.py` 同一份 DDL）
    —— 没建表就等于全部待拉。

    过滤判据（`market_prices` 与 `price_history` 同库，且每轮订单更新都会重写，所以「有挂单」是即时的）：

    - **有挂单**：`market_prices` 同一 `(type_id, region_id)` 的
      `buy_volume + sell_volume > 0`。ESI 的 `/markets/{region}/history/` **只返回有成交的日子**，
      该区域连挂单都没有的 type 必然返回空 —— 实测（2026-10-11 真实库，脚本复算）：
      贸易中心候选 5553 个 type × 5 个中心 = **27765** 条请求里 **7283 条（26%）** 是这种
      注定空响应的组合，过滤后 **20482** 条（Jita 4865 / Amarr 4559 / Dodixie 4194 /
      Rens 3774 / Hek 2231）。若按旧口径把 PLEX 也算进候选集，就是 27770 → 7288 条。
    - **已有历史**：`price_history` 里已有该 `(type_id, region_id)` 的任意一行（**不看 TTL**）。
      这一支必须保留：`market_prices` 每个区域都被整表重写，一次订单拉取失败、或某个 type
      临时无人挂单，就会把已有序列误判成「无挂单」丢掉。代价实测只有 14~285 个/区域
      （Jita 14 / Amarr 112 / Dodixie 216 / Hek 232 / Rens 285），换来的是「一条序列都不丢」。
    - 该区域**一条有量的挂单记录都没有**时退回「不过滤」：那是**订单簿证据缺失**
      （全新库只跑过 `fetch_baseline_only`，`/markets/prices/` 写进来的 volume 恒 0；
      或整轮订单拉取失败），不是「这个区域真没市场」。拿它当判据会把整轮历史拉取静默清空。

## services/importers/getprices.py :: fetch_and_save_histories

按 TTL 增量拉取「产物 ∪ 材料」+「PLEX 全域」的市场历史，写入 market.db.price_history。

    「日订单量 / 日成交量」两列的数据从这条通道来 —— 与实时订单同属**唯一**的
    「更新价格」入口（`main`），页面不自己拉 ESI：

    - 候选 type_id（两路求并，去重）：
      1. blueprint.db 的 manufacturing | reaction 全部产物（实测 4797 + 111）
      2. 被 `blueprint_materials`（activity IN manufacturing/reaction）当材料的 type
         （实测 1646 —— 材料走势与大盘指数靠它们，单看产物会全漏）
      —— 实测并集 **5553** 个 type。
    - **PLEX（`PLEX_TYPE_ID`）单独一个任务**，走官方 Global PLEX Market region
      （`PLEX_REGION_ID`，官方名 `GPMR-01`）—— 它自 2025-07-07 起全服统一交易，
      4 个贸易中心的历史对它**恒返回空**（实测 2026-10-11 都是 `[]`），
      混进上面的候选集只会每个中心多发一次注定空的请求。
    - 区域：**本次更新勾了哪些中心就拉哪些**（用户口径：「同步哪些市场的数据，就自动把
      成交量一块拉过来」）。读端各自显式传 `region_id`：可制造物品窗口按 Jita
      （`HISTORY_REGION_ID`）、贸易页按它当前选的起点/终点。
    - 增量过滤：`(type_id, region_id)` 的最新 `fetched_at` 在 `HISTORY_TTL_SECONDS` 内就跳过
      （PLEX 任务同样走这条 TTL，不另立机制），TTL 全命中时本轮 0 请求
    - 前置过滤：只发「该区域**有挂单** ∪ **已有历史**」的 `(region_id, type_id)`，
      丢掉注定空响应的组合（见 `_pending_history_tasks`）
    - 失败隔离：单条 404/超时/异常只 `log.warning` 跳过，不写缓存，既不中断本批也不影响整次价格更新
    - 每 `(type_id, region_id)` 只保留 `HISTORY_KEEP_DAYS` 内的行（写前裁剪）

    ⚠️ 请求量 = type 数 × 勾选的中心数（5553 × N）+ PLEX 1 条：**Jita 单中心 ≈ 4.6 分钟**
    （全局限流 20 req/s）；5 个中心齐勾 **≈ 23 分钟**，且升级后的第一轮 TTL 全未命中、
    必然跑满这个量（前置过滤能砍掉其中约 26%，见 `_pending_history_tasks`）。
    12h TTL 只摊平后续轮次，首次代价用户该知道。

    Returns:
        实际写入的历史行数。

## services/inventory_manager.py :: get_production_state_flags

批量取「这个产物现在处于什么状态」：`{product_type_id: {标记…}}`。

    供可制造物品窗口的「库存 / 状态」下拉使用（用户要求并进一个下拉，不新开筛选），
    一次算清这几件事（键见 `STATE_*`）：

    - `no_blueprint`：**我们没有任何**该产物的制造/反应蓝图（该产物在 SDE 里可制造，指的是自持情况）；
    - `bpo`：持有该产物的**原图**（`user_blueprints.is_bpo = 1`）且该蓝图有拷贝活动 → 待拷贝；
    - `bpc_inventable`：持有该产物的**拷贝**（`is_bpo = 0`、可用流程 `quantity × runs > 0`），
      且该蓝图在 SDE 里**可作发明输入**（`blueprint_products.activity='invention'`）→ 待发明；
    - `stocked`：仓库里有该产物（与仓库页状态列同一口径，复用 `_stocked_type_ids`）；
    - `in_plan`：该产物在一条**在跑**的生产计划里（`_RUNNING_PLAN_STATUSES`，待排不算）。

    ⚠️ 关联口径四处讲究：
    1. 蓝图 → 产物走 `bp.blueprint_products`（`activity IN ('manufacturing','reaction')`），**不是**按
       `user_blueprints.product_type_id`（那张表没有这一列，桥是另外补的）。反应产物只有 `reaction`
       行 —— 只认 `manufacturing` 会把它们全判成「无蓝图」（与 `blueprint_repository` 的口径一致）。
    2. 在跑计划按 `production_plans.product_type_id` 关联（该列由 `insert_plan` 写入）；
       **不能**用 `blueprint_type_id`（从不写、全 NULL，见 `get_blueprint_status_map` 的告诫）。
       科研作业（`is_science`：拷贝/发明/ME-TE 研究）的 `product_type_id` 是**蓝图**，必须排掉，
       否则「正在拷贝某蓝图」会被算成「正在制造该物品」。
    3. 「能不能拷」= `blueprint_activities` 有 `activity='copying'` 行。库里**没有**「剩余可拷贝次数」
       字段（原图 `runs` 恒 0；`max_production_limit` 是单次拷贝的流程上限，不是消耗计数），
       所以「待拷贝」只能到这一步。
    4. 「能不能发明」= 该蓝图有 `activity='invention'` 的产物行（发明作业的输入是这张 T1/T2 蓝图，
       产物是上一级蓝图）。两张判定集合都按**全表一次**取，避免逐行单点查的 N+1。

## services/inventory_manager.py :: get_blueprint_status_map

批量取蓝图「状态」列显示串，返回 `{user_blueprints.id: 显示串}`。

    入参是 `get_blueprints()` 的行（读 `id` / `blueprint_type_id` / `product_type_id`
    三个键；后两个由桥补全）。按**蓝图行**打标 —— 正在被作业占用的往往是具体那一份
    BPC，同型号的其它份不该跟着显示「正在制造」（与「（占用中）」同粒度）。

    蓝图表 1300+ 行，**必须批量**：一次 `connect("user", "bp")` 内 3 条
    `SELECT ... WHERE ... IN (...)`：

    1. `inventory_items`（全部机库合计，不限当前机库）→ 库中有成品
    2. `open_orders`（买单卖单都算）→ 有挂单
    3. `production_plans LEFT JOIN plan_blueprint_bindings`
       （`COALESCE(b.blueprint_id, pp.assigned_blueprint_id)`，与 `plan_service`
       的绑定口径同一套）→ 正在发明 / 拷贝 / 制造

    ⚠️ 第 3 条**不能**按 `production_plans.blueprint_type_id` 关联：那一列
    `insert_plan`/`insert_plans_batch` 从不写，真实库里全为 NULL（2026-10 实测），
    照它关联「正在*」恒空。

    `activity` 为空的历史行再走一次 `plan_category.load_category_map` 蓝图反查
    （`plan_service._enrich_rows` 的既有口径，不写第二套）—— 实测当前库 0 行走这里。

## services/plan_aggregator.py :: expand_blueprint_requirements

收集每个生产计划**真正要消耗的那张蓝图**（不递归展开 BOM 子项）。

    用户的生产模式是每项计划只制造自己的成品，
    子项材料直接购买成品，不会自己造子项的蓝图。

    各活动要的是哪张蓝图（语义真源 `services.plan_job_kinds`）：
    - 制造 → 该产物的制造蓝图（口径未变）
    - 反应 → 该产物的反应蓝图（反应产物的蓝图挂在 `activity='reaction'` 行上）
    - 拷贝     → 被拷贝的那张 BPO
    - 发明     → T1 输入蓝图（由发明产物那张蓝图反查）
    - ME/TE 研究 → 被研究的那张 BPO

    ⚠️ 科研行的 `product_type_id` 是**蓝图**不是物品，按「产物反查制造蓝图」查不到；
    以前又因为调用方没把 `activity` 传进来（`is_science(None)` 归一到制造）导致整行静默
    丢弃 —— 这就是「发明/拷贝的前置蓝图整表不显示」（2026-10-02 修）。

    Args:
        conn: 已 ATTACH user/ref/bp/mkt 的数据库连接
        plans: 计划列表，每项需含 product_type_id, runs, parallels；
               科研行还需 activity（拷贝行另需 id 以解析绑定的 BPO）
        me_level: 默认材料等级（各计划不同时从 plan 中取）

    Returns:
        {blueprint_type_id: {"name": str, "needed_runs": int, "source": str}}
        `source` 是「用途/来源」列文案（制造蓝图 / 被拷贝蓝图 / 发明输入 / 被研究蓝图）；
        发明输入不是蓝图时带「（遗物）」括注（T3 发明的输入是古遗物，见
        `_invention_input_suffix`）

## services/plan_aggregator.py :: aggregate_procurement

聚合「备料中」计划的待采购材料并扣库存 → (rows, total_cost, total_volume)。

    Args:
        conn: 已 ATTACH user/ref/bp/mkt 的数据库连接
        plans: 计划列表（需含 product_type_id / runs / parallels / me_level）。
               `runs=0` 的产线按 0 轮算 —— 一个都不产出，也就不贡献任何需求（见 `_plan_total_runs`）
        hangar_id: 非 None 时全部需求统一扣该机库库存（采购弹窗模式）；
                   None 时按各计划 mat_hangar_id 分组各自扣减（统计条模式），
                   计划无 mat_hangar_id 用 default_hangar_id 兜底
        default_hangar_id: 统计条模式下无 mat_hangar_id 计划的后备机库
        region_id: 市场价 region_id
        price_type: "sell" / "buy"
        price_mult: 价格调整系数（工具栏「材料/成品倍率」，模拟跨区运费/溢价）。
                    乘在单价上，`total == to_buy * price` 自洽；非正数回落到 1.0
        self_made: 由子项产线自制、**不该买**的产物 id 集合，见 `self_made_type_ids`。
                   传 None 时退化成「从 `plans` 现算」—— 那只在调用方传了**全量计划**
                   时才正确（两个真实调用方都传的是筛过的「备料中」计划，必须显式传这个参数）

    Returns:
        (rows, total_cost, total_volume)
        rows: [{type_id, name, zh_name, en_name, need, owned, to_buy, price, total, volume, spread}]
              spread = (卖价 − 买价) × to_buy（按需采购量换算的金额差），单边无挂单时为 None（详见 `_spread`）

## services/plan_execution.py :: complete_plan

ready/in_progress/running → completed：入库产出 + 消耗绑定 BPC。

    **pending 不能完成**：材料只在启动时扣减，允许 pending→completed 会凭空入库
    （实测：pending 直接完成 → 库存 +4、T1 BPC 各扣 2 流程、状态 completed，见 03-2）。
    完成前置白名单 = `PLAN_LOCKED_STATUSES`（在产 + 待下线），其余返回 code=not_started。

    按 activity 分派产出口径（见 services.plan_job_kinds.output_kind）：
      - manufacturing / reaction → 物品入 inventory_items；
      - copying                  → 产出的 BPC 入 user_blueprints（不消耗原图流程）；
      - invention                → **必须先回填 actual_output_runs**（成功流程数 / 0=失败），
                                   成功的 T2 BPC 入 user_blueprints，并消耗 T1 BPC 流程；
                                   声明尝试数 = runs×parallels 必须与实际可用流程守恒（03-3）。
      - researching_*_efficiency → 只提升蓝图等级（等级仍由用户手动维护，本轮不回写）。

    conn: 可选注入的用户库连接（UI 已持有事务时传入）；None 时自开。
    产出入库 / BPC 消耗 / 状态更新在同一连接同一事务内完成；
    **统一用 SAVEPOINT**：注入连接时失败只回滚本次完成，不会把调用方的半成品事务留在
    「status=completed 但没入库/没扣流程」的脏状态（03-9）。
    已 completed 的计划幂等返回（不重复入库）。
    allow_bp_short: 蓝图流程不足时是否放行（与 `start_plan` 成对使用 ——
    只放开启动的话，强制启动的计划将永远无法下线）。发明强制完成时把缺口写进
    `bp_attempt_short` 审计列（声明尝试数 − 实际可用流程），不做静默少扣。
    **母项结束时顺带清理其名下已无归属的已完成子项行**（同事务，见
    `remove_completed_children`）—— 子项自身完成不删自己，因为母项的「市场」口径成本
    依赖同组子项行存在（见 `services.plan_metrics.mother_subitem_cost_map`）。
    Returns: {"ok": bool, "message": str, "deposited": int, "removed": int, "code"?: str}
    removed = 本次清理掉的子项行数（非母项恒为 0）
    code 取值: not_started（未启动）/ need_outcome（发明未回填产出）/
              need_blueprint（科研未绑输入蓝图）/ blueprint_short（发明声明尝试数不守恒）

## services/plan_metrics.py :: calculate_personal_margin

计算考虑库存成本的个人利润率（%）。

    与市场利润率同口径：仅把材料成本替换为库存成本
    （库存不足部分按材料市场 unit_price 补齐），安装费/经纪人费/销售税与市场列完全一致。
    无库存时返回值与 result 的市场 margin 在 2 位小数内严格相等。

    Args:
        result: calculate_plan_metrics() 的返回 dict
                （需含 revenue_per_run / fees_per_run / materials / margin）
        inv_map: get_inventory_cost_map() 的返回 {type_id: (总数量, 加权平均成本)}
        runs / parallels: 流程数 / 并行数
        cost_overrides: 可选 {type_id: `SubitemCost`}——拆解母项的同组自制件
                        **单件制造价 + 覆盖数量**（见 `SubitemCost`）；覆盖不到的部分
                        仍走库存/市价，不能按 0 成本计。

    Returns:
        个人利润率（%），round 到 2 位小数。异常或无效输入回退 result 的市场 margin。

    精度契约：必须读未取整的 revenue_per_run / fees_per_run，
    禁用已 round 的 revenue / fees，否则"无库存=市场列"的严格相等会被破坏。

## services/plan_metrics.py :: mother_subitem_cost_map

母项同组更深子项的自制成本映射 {子项 product_type_id: `SubitemCost`}。

    子项制造价 = child_manufacturing_cost（材料 + 作业费×runs×parallels），
    是**个人（自制/库存）口径**成本；市场口径不在这里，仍由调用方留存的 `market_margin` 表示。
    供批量重算 / 单条编辑复用：母项材料表中命中子项的行由市场价换成制造价。
    制造价为 0 的子项（0 轮产线，见 child_manufacturing_cost）**不进映射** ——
    否则「自制件成本 0 ISK」会被当成真实成本写进母项；剔除后
    `adjust_mother_metrics` 走 else 分支，该行回退市价。

    **子项行被删除后的回退（审计 03-11）**：子项行存在时优先用现算；某类型现算缺失时，
    从母项的 `subitem_cost_snapshot`（删除前固化的单件成本 + 覆盖数量）回退 ——
    否则母项成本会回退买入市价、偏高，利润凭空消失。现算优先于 snapshot
    （重新排产了子线 → 用新成本）。
    非母项（无 group）返回空 dict。

    映射值给的是**单件**制造价（整线制造价 ÷ 子项产出量）与子项产线**实际产出的数量**：
    子项产线排的是净需求（扣掉库存），产出量常小于母项需求，缺口得由消费方按
    库存/市价补齐（见 `SubitemCost` 的说明）。`output_qty_by_plan` 是
    `{子项 plan_id: 产出量}`，不去查库（本模块是纯函数）—— 取不到时
    `covered_qty=None`，消费方退回「整线覆盖全部需求」的旧口径。

## services/plan_metrics.py :: adjust_mother_metrics

把拆解母项的自制子项按其制造价计入成本，其余材料仍按市场价。

    **口径**：本函数产出的是**个人（自制/库存）口径**的 material_cost / profit / margin
    （自制子项按自己的制造价，不按买入市价）。**市场口径不在返回值里** ——
    调用方必须在调用前留存调整前的 `margin`，写进 `market_margin` 列；
    调整后的 margin 与个人利润率（`calculate_personal_margin`）才是同一口径。

    子项只覆盖了 `min(需求, 子项产出量)` 件，**缺口按市价**补齐
    （子项产线排的是净需求，差的那些在库存里/要买 —— 当成 0 成本会让母项成本偏低）。

    Args:
        metrics: calculate_plan_metrics() 对母项返回的 dict
                 （须含 materials/revenue/fees，materials 为每轮量）。
        sub_cost_map: `{子项 product_type_id: SubitemCost}`（见 mother_subitem_cost_map）。
                制造价为 0 的子项已被剔除，这里的行会回退市价。
        total_mult: runs × parallels。

    Returns:
        (调整后 material_cost, 调整后 profit, 调整后 margin, cost_overrides)。
        cost_overrides 供 calculate_personal_margin 的个人利润率计算使用。
        不修改入参 metrics。

## services/plan_metrics.py :: invention_plan_cost

发明作业成本（期望值口径）。

    每次「尝试」消耗: 数据核心材料 + 解码器(可选) + 输入 T1 BPC 的 1 个授权流程。
    成功时产出 T2 BPC: 流程数 = base_runs + 解码器修正。

    参数:
        base_probability: SDE 基础成功率
        materials: 数据核心材料 [(type_id, 基础量)]（一次尝试的量）
        prices: {type_id: 单价}（adjusted_price 优先，缺失用 sell_price）
        sci: 设施星系该活动的成本指数
        decryptor: 解码器（None = 不使用）
        base_runs: 产出 BPC 的基础流程数（SDE = invention 行的 blueprint_products.quantity）
        output_runs_needed: 需要的 T2 BPC 总流程数（由 base_runs 反推尝试次数时用）
        attempts_override: 直接给定的尝试次数（计划行的「每线尝试次数 × 并行作业数」）。
            为 None 时才按 `output_runs_needed` 反推 —— 「每流程研究成本」这类
            估算场景没有并行概念，保持反推；计划评分走 override。
        input_bpc_cost_per_run: 输入 T1 BPC 的每流程成本（0 = 未配置，不计入）
        success_rate_override: 用户手填的预期成功率（None = 按技能算）
        actual_output_runs: 完成后手填的**实际**产出流程（None = 未回填，用期望值）
        job_value: 官方安装费基数（2%×EIV(T2 制造投入)×尝试次数）；None → 旧口径兜底

    返回:
        {success_rate, runs_per_bpc, attempts, material_cost, fee, input_bpc_cost,
         total_cost, output_runs, expected_runs, max_output_runs, bpc_unit_cost,
         is_actual, materials}

## services/plan_rebuild.py :: plan_net_runs

净需求 → `(并行数, 每条线轮数, 净需求线·轮数)`。**排产口径的唯一真源**。

    从 `_finalize_runs` 原样抽出，`_finalize_runs` 与两个并行对话框（「子项调整（并行配置）」
    /「子项大规模产线并行」）共用它 —— 那两处原先按**毛需求**算，会把已经排好的
    `4×3=12` 改回 `5×4=20`（多造 8 个）。

    `available` 是**这个成品自己**在母项材料机库里的库存（调用方按各自口径取；见
    `_finalize_runs` 第 1 条）。口径六条（细节与实测错法见 `_finalize_runs` docstring）：

    1. 毛需求换算成「线·轮」：`total_runs = ceil(demand / output_per_run)`；
    2. 库存**按 `output_per_run` 整批取整**、并夹取到 `total_runs`：
       `covered = min(available // output_per_run, total_runs)`；
    3. 净需求 `remaining = total_runs - covered`；
    4. `remaining <= 0`（库存全顶住）→ 并行数原样，轮数 1（有需求就开一轮）；
    5. `parallels == 1` → 不寻优，轮数 = `remaining`；
    6. 否则在 `p = 1..parallels` 里寻优：容忍度 = 一轮整批产量 `parallels × output_per_run`（件），
       容忍度内先取**轮数最少**（工期短），同轮数比超出件数，最后取并行数大的（绝不超过用户既有并行数）。
    7. `demand <= 0` → 轮数 0、并行数原样返回（不对无需求的行做任何寻优）。

    第三项 `remaining` 供「子项大规模产线并行」当需求权重（它只分配并行数，要的是净线·轮数）。

## services/plan_rebuild.py :: compute_child_forest

全局需求传播 → {type_id: node}。

    共享组件跨母项/跨层级需求自动累加为一行；`existing_parallels` 是用户既有并行产线数，
    作为 `_finalize_runs` 里并行数寻优的**上界**（用户不设就按 1 条线排）。
    `stocks` 是按母项 id 索引的「该母项制造机库」库存快照，用于把成品库存折进 runs
    （净口径、并行数寻优与「为什么不重复计」见 `_finalize_runs`）。

    迭代形态：**每轮先把需求累齐，再定稿 runs，最后才拿 runs 去展开下级；每个节点每轮只展开一次。**
    这是这套传播的命门，两个坑都出在违反它的时候：

    - **别在累需求的过程中折算 runs**。曾经的写法是每个母项各展开一遍，节点一收到需求就
      立刻算 runs 并用它展开下级 —— 共享中间件于是被展开两次：第一次按第一个母项的**部分**
      需求算出的 runs，第二次按收齐后的 runs。下级的 demand 直接翻倍（实测 60 被算成 80）。
    - **别用短路写递归**。曾经的 `changed = changed or _propagate(...)` 在本节点 runs 有变化时
      根本不往下走 —— 而「正在变」恰恰是最该往下走的时候。多母项共享中间件时每轮都在变，
      于是 level≥2 永远进不了 `nodes`；更糟的是 `prune` 按「type 不在 nodes 里」判孤儿，
      会把**已经存在**的孙项行当孤儿删掉（先单母项拆解出孙项、再加第二个母项、再拆解一次 → 孙项消失）。

    每轮从母项出发重置 demand；迭代到所有节点的 runs 都不再变（或达 `_MAX_ROUNDS`）为止，
    跨层共享需要 2-3 轮。BOM 是严格 DAG（材料总是更低层级），故按 `sub_level` 由浅到深展开
    每轮每个节点恰好一次就够，不需要额外的环检测。

## services/plan_rebuild.py :: rebuild_children

按母项当前需求同步子项（增量，默认不创建/不删除——避免误删子项被自动加回）。

    create: True 时按需生成缺失的子项产线（右键「母项拆解」用；普通编辑联动不创建，
           以免用户手动删掉的子产线被自动重建）。
    prune:  True 时删除需求归零/不再被引用的旧子项（删母项收缩用；普通编辑联动不动手删，
            避免意外砍掉用户在用的子产线）。
    mother_ids: 限定**写入**范围的母项 id（右键「母项拆解」那条对话框传它：只许动它选中
           的母项）。传了以后只有**这些母项引用得到**的子项行会被创建/更新/清理，别的组
           没被引用的行一行都不动。
           ⚠️ 但**共享件例外**：作用域判定看的是 `source_mother_ids` 与作用域的交集
           （`_in_scope`），所以被作用域外母项也引用的共享行**会被一并改写**
           （runs/demand/source_mother_ids 都要含所有引用者，只按本组算会把别的组的需求削掉）。
           「别的组一行都不动」只对**不共享**的行成立。
           这正是用户报的「拆解一条母项，全库计划都被自动拆解」的修复点：以前不带作用域时，
           全库缺失的中间件都会被补建。
           需求传播仍按**全库**活跃母项算：共享件的 demand 必须是所有引用者之和，只按本组
           算会把共享行算小、把别的组的产线需求削掉。默认 None = 全库重放（编辑母项后的
           自动联动、删行收缩等）。

    返回 {"created": n, "updated": n, "deleted": n}。
    create/prune 均为 False 时仅更新已存在子项的现有需求（幂等）。

## services/plan_service.py :: _attach_make_costs

给每行补「自己造一件」的成本 → 派生字段 `make_cost`（算不出 → `None`，界面显示 `—`）。

    口径就是 `ScoringService.manufacturing_unit_costs`（料钱 + 作业费 + 研究费 ÷ 单轮产出，
    **剔除**经纪费/改单费/销售税，取用户手上最好的那张蓝图的 ME/TE）。**制造产物与反应产物都会给数**；
    `—` 只表示「既没有制造配方、也没有反应配方」（矿物、数据核心、解码器、
    科研行产物是蓝图本身）。helper 不返回的 type 保持 `None`，**绝不填 0**
    （0 与「算不出」在界面上必须能区分）。

    两遍：第一遍按 (材料 Hub, 材料机库) 分组批量算全部行；第二遍把**拆解母项**按同组
    自制件的自制单件成本折算（见 `_attach_group_make_costs`）。

    挂点：**只挂计划大表的 `load_plans`**，不放 `_fetch_rows` —— 后者还被产线小助手的
    **5s 轮询**（`load_plans_for_wizard`）调用，而 helper 里反应那条链路**没有 TTL 缓存**
    （制造那条有 30 分钟缓存，实测二次 0.002s）。计划大表这边由 30s 心跳只在
    「库存/价格指纹变了」时触发一次 `load_plans`，不会每轮重算。

    参数按「本行自己的口径」取：材料 Hub 用计划行的 `mat_hub`，作业费/设施用它的
    `mat_hangar_id`（设施成本倍率 / 改件 / 星系 SCI / 设施税由 helper 自己解析），
    价格类型与材料倍率用工具栏那份全局设置（`get_price_settings`）—— 与同行的
    「成本」列同一套价格口径。`char_config` 不传：技能只影响作业**时间**，
    对单件成本的影响远小于价格波动，避免为它把角色配置解析拉进加载路径。

## services/price_history.py :: get_history_summary

读本地缓存，算「最近 `days` 个**日历天**的平均订单量 / 成交量」→ `{type_id: {...}}`。

    载荷：`{"oc": 平均 order_count | None, "vol": 平均 volume | None,
    "days": 窗口内有记录的天数, "last": 最新记录日期, "stale": 本地历史是否整段早于窗口}`。

    ⚠️ **必须按日历天，不能按「最近 `days` 条记录」**：ESI 的
    `/markets/{region_id}/history/` **只返回有成交的日子**（日期是跳的），冷门物品那 7 条
    能横跨好几个月 —— 「近 7 日平均」于是变成「上次活跃那几天平均」。实测 `屹立白蚁 II`
    （type 47128）最新记录 2026-07-17、最近 7 条横跨 2026-05-14 ~ 07-17，算出 21.6/天，
    而它已经两个多月没成交（用户报的正是这条）。

    窗口内**没有记录的日子按 0 计入**（ESI 不返回那天 = 那天成交 0），所以分母恒为 `days`
    —— 算出来就是「最近这些天真能卖多少」。

    查不到的 type **不出现在返回值里**（调用方 `.get(id)` → `None` → 表格显示 `—`）：
    这里**不用 0 冒充「查不到」**。

    「本地没拉过」与「物品真没成交」必须分开（靠 `fetched_at`）：

    - 最近 `days` 天内**拉过**这份历史（`fetched_at` 在窗口内）→ 没记录就是**真的 0 成交**，
      照实给 `0`；
    - 最后一次拉取也早于窗口 → 本地这份数据过期，给 `stale=True` + `oc`/`vol` = `None`
      （显示 `—`，状态行提示去「更新价格」），**不拿 0 冒充「没人买」**。

    `today` 只为测试注入；缺省取本机当天。

## ui_qml/bridge/hangar_settings_bridge.py :: setRigChecked

勾选 / 取消一个改件；同制造类别互斥（原 `_on_rig_toggled` 的等价物）。

        用 `type_id` 而不是「组号 + 行号」：QML 那边嵌套 `Repeater` 的组号容易在模型
        重建后错位，而 type_id 是稳定标识。

        **只打心跳，不改 `rigGroups` 的形状、不发 `editorChanged`**（2026-09-27，照
        `ui_qml/bridge/blueprint_picker_bridge.py` 的「勾选态与数据分离 + 心跳」手法）：

        `editorChanged` 是 `rigGroups` 的通知信号。发它的那一刻，内层 `Repeater`
        （`model: rigGroup.modelData.items`）会被重建 —— 而这次调用**正是从那个复选框自己的
        `onToggled` 里进来的**，于是 delegate 在自己的 QML 信号处理器里被同步销毁，落进
        `pickSystem()` 上面记的那个 qFatal 家族（`Object … destroyed while one of its QML
        signal handlers is in progress`）；现在没炸只是因为这条路径上没有嵌套事件循环
        （`exec()`）兜着，属于侥幸，不是安全。

        也没选「推迟到本轮派发之后再换模型」（`self._defer(self.editorChanged.emit)`）：
        那样只把销毁挪出处理器，模型照样每次勾选重建 —— 用户点的那一格仍会被销毁重建
        （探针实测：改前一次点击把三个改件复选框全换了对象），纯属把问题推后一次派发。
        分离之后勾选只改 `cfg["rig_ids"]`：装载 / 换设施 / 换机库仍走 `editorChanged`
        （那时该重建），勾选走心跳 + `isRigChecked()` 回读。

## ui_qml/bridge/parent_decompose_bridge.py :: _remove_planning_discarded

删除被用户在预览中移除的组件对应的子项产线（含同组子孙）。返回删除行数。

        作用域**只限本次对话框的那条母项（那一组）**，三条硬约束：

        1. 只删本次对话框母项引用的行（`source_mother_ids` 与作用域有交集；老行没有来源
           记录时按本次分配的组号兜底）；
        2. **别的活跃母项还引用着的共享行不删** —— 引用式合并下跨组共享件就是同一行，
           删了就是让在产计划凭空缺件；
        3. 只删 `pending` 行 —— 在产（in_progress/running）、待下线（ready）、已完成
           （completed/done）的产线任何情况下都不许被动。

        ⚠️ **回归背景（2026-09-28，用户报告 P0）**：「对未开始的母项做递归拆解，在弹窗里
        移除不需要新建的子项 → 全库所有生产计划（含在产）都被自动拆解母项」。原先这里只拿到
        一组 `type_id`，`collect_removed_child_ids` 按 `product_type_id` **全库**命中，于是把
        别的组引用的同一组件行（引用式合并后本就是同一行）一起删了；同时 `accept()` 里那次
        **全库** `rebuild_children(create=True, prune=True)` 又把别组缺失的子项行补建了回来。
        两处现在都收敛到本次对话框的母项作用域。

        （更早的 2026-09-28 回归：这里不看 `status`，把 `in_progress/running` 的子项与其它
        一律 `delete_many` —— 下一次 `rebuild_children(create=True)` 又按需求补建一条
        `pending` 行，而那条新行对**已经扣减过的库存**必然显示「材料不足」。）

        ⚠️ **已知残留（不在本次修复范围）**：被移除的组件若同时被作用域外的活跃母项引用，
        这一行会保留下来，但它的 `demand` 仍是全库之和（含本次母项那份）。「A 改外购、
        B 继续自制」在同一行里表达不出来，属引用式合并的既有口径 —— 保数据优先。

## ui_qml/models/query_detail_model.py :: refine_rows

`RefineWorker.result_signal` 的载荷 → **每个产出材料一行**的扁平列表。

    入参 `{"items": [{"input_name", "input_qty", "yield_rate", "output",
    "input_value", "output_value", "profit", "margin_pct"}], ...}`。

    ⚠️ **`output` 的实际形状是 list，不是 dict**（与原设计稿的 `{材料名: 数量}`
    假设不同，以 `services/refining_service.py:72-89` 的实现为准）：
    `[{"type_id", "name", "qty", "price", "total"}]` —— 每个精炼产出材料一个 dict。
    本函数按这个真实形状遍历。

    每行返回：
      `{"name", "qtyText", "sourceName", "yieldText", "valueText",
        "profitText", "profitPos"}`

    - `name` / `qtyText` / `valueText`：该产出材料的名、量、价值（`output[].total`）。
    - `sourceName` / `yieldText`：来源投入材料的名字与产率（百分比，一位小数）。
    - `profitText` / `profitPos`：**投入项级**的精炼利润（`refining_service` 只在
      item 级算 profit，不按产出拆分），千分位两位小数带正负号；
      `profitPos` 为利润是否非负（供 QML 选红/绿）。同一投入项的多个产出行
      会共享同一个利润值 —— 这是平坦 schema 的已知取舍，汇总读 `refine_total_rows`。

## ui_qml/views/industry/complete_plans_dialog.py :: complete_plans

把一批 ready 计划下线到指定机库。

    hangar_id > 0 → 入库该机库；否则置 NULL（不自动入库，跳过入库仍完成）。
    每条计划先更新 deposit_hangar_id 再调用 complete_plan（幂等）。
    update_hangar=False → **不动**计划的产出机库，沿用库里已存的：采购页「一键完成」
    走这条（它不选机库，入库目标仍是计划自己配的那个）。
    allow_bp_short: 蓝图流程不足时是否放行（与 `start_plan` 成对使用）。
    hangar_ids: **逐条**产出机库 id（与 `plans` 同序）。批量入口传它 —— 每行在对话框里
    各自选一个机库。不给（None）时沿用 `hangar_id` 覆盖全批，**既有调用方语义不变**。

    发明行先弹 InventionOutcomeDialog 回填**成功产线数**（用户取消 → 该行不完成）。
    ⚠️ validate 档测试在**没有 QApplication** 的情况下直调本函数时必须传
    `ask_outcome=False`，否则弹窗会崩或挂死。

    批量返回的发明行**只弹一次对话框**（`_ask_invention_outcomes`）：N 条各弹一次
    的话 10 条发明要点 20 次「确认 + 关闭」。N ≥ 2 走列表对话框；N == 1 仍走单条
    对话框（计划表单行下线 / 小助手的形态不变）。用户取消 → 只跳过这批发明行
    （`skipped`），**非发明行照常完成**（整批中止是行为倒退）。
    Returns: {"completed": int, "deposited": int, "removed": int, "failed": [...],
              "skipped": [...], "failed_reasons": [...], "shortfalls": [...], "notices": [...]}
    ``removed``：母项下线时被顺带清理掉的已完成子项行数（见
    `plan_execution.remove_completed_children`）；非母项恒为 0。
    ``failed`` 只有产品名（调用方原样展示），``failed_reasons`` 带 `complete_plan`
    的拒绝原因——只报名字等于没说，用户无从判断是流程不足还是未回填发明产出。
    ``shortfalls``：**成功**下线但落库了尝试流程缺口的行（`bp_attempt_short>0`），
    形如 `[{name, gap}]`；`notices`：成功行里 `complete_plan` 的提示消息（此前被丢弃）。
    批量入口必须把这两项展示给用户，否则「扣料按声明、流程按实际」的缺口无人知晓。
