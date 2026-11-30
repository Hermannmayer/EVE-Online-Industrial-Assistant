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
