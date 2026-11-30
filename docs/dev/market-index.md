# 大盘指数计算口径

服务实现：`services/market_index_service.py`。本页是它的完整规格，代码里只留摘要与指针。

## 篮子来源（官方）

五个指数对应 CCP 官方 Monthly Economic Report（MER）的四条价格指数 + PLEX 锚。
MER 数据包里的 `data/index_baskets.csv` 是**官方逐 type 级成员清单**（列：
`type_id, type_name, category_id, category_name, group_id, group_name, primary_index, sub_index`；
四指数合计 18,869 个 type），另有 `data/economy_indices_details.csv`（官方 2003-11 起的指数序列）。

本次采用的快照：**MER 2026-09 数据包**
（`EVEOnline_MER_202609.zip`，包 Last-Modified 2026-10-12，2026-10-17 下载核对）。
官方从 2026-06 起的数据包包含这份成员清单（2026-06 / 2026-09 有；2025-12 没有）；
更早的口径只散见于 2011~2012 年的「Price Indices」dev blog 与已下线的 Evelopedia 页。

官方清单是 **type 级**的，本地 SDE 只有 `reference.db.item.market_group_id`。两者高度对齐：
1,529 个市场分组一对一映射到某个指数（压缩成连续区间表，导入时展开）；
剩余差异全部显式列成 type 例外（补官方成员 / 去掉规则误收的本地 type）。
在真实 SDE 上复算：官方 18,411 个「本地也有」的成员 **0 个判错、0 个漏判**，
规则会多收的 174 个本地 type 已全部显式排除。

## 五条线

| key | 含义 |
|---|---|
| `mpi` | 官方 Mineral Price Index：固定 8 种矿物，与 MER 清单逐 type 核对一致 |
| `pppi` | 官方 Primary Producer Price Index 篮子（矿石 / 月矿 / 行星产物 / 发明用品等 19 个 sub_index） |
| `sppi` | 官方 Secondary Producer Price Index 篮子（T2 组件 / 打捞物 / 蓝图 / 增效体等 18 个 sub_index） |
| `cpi` | 官方 Consumer Price Index 篮子（14,483 个 type、38 个 sub_index，不再用成交额 top-N 代理） |
| `plex` | 固定 44992（ISK 锚），序列取自官方 Global PLEX Market（region 19000001） |

## 算法（不随篮子口径改动）

1. **准入**：近 `REBALANCE_DAYS` 个日历天成交额 > `MIN_TURNOVER_ISK`，且覆盖天数 ≥ `MIN_COVERED_DAYS`。
   不满足的成员当日不参与（权重 0）。
2. **单成分日收益**：`当日成交均价 ÷ 该成员此前最近一次成交均价 − 1`；参考价间隔超过
   `RETURN_GAP_DAYS` 天视为「已不是日收益」→ 当日不参与。再按 `RETURN_CLAMP` 截断 ±20%。
3. **成分内聚合**：参与成员的**加权中位数**（不是均值，抗单笔异常）。
4. **权重**：该成员当日往前 `REBALANCE_DAYS` 天的成交额（`volume × average`），
   经 `WEIGHT_CAP`（25%）单成分上限后归一化 —— 30 天滚动再平衡。
5. **逐日累乘**：基期 = 首个可算日 = `BASE_VALUE`（100），之后
   `I_t = I_{t-1} × (1 + 当日加权中位数收益)`。成分换入换出只改变当日参与集合与权重，
   **不重设基期**，所以成分变更日天然不跳变。

## 口径备注

- **成员集合 = 官方 MER 篮子**：MPI 固定 8 矿；PPPI / SPPI / CPI 由官方 type 清单经
  `market_group_id` 映射得到；PLEX 固定。异动榜（`services.market_movers_service`）
  复用同一份集合，两页不会口径分叉。
- **固定指数不因准入阈值掉成员**：MPI / PLEX 成员表恒为固定集合（不满足准入的权重记 0）；
  PPPI / SPPI / CPI 只列当日有正权重的成员。
- **价格口径只用成交均价**（`price_history.average`），不用挂单价 —— 一个人挂/撤单就能推动挂单价。
- `days` = 该指数已算出的点数，`base_date` = 首个点日期。
- **数据不足一律 `None`**：少于 2 个点 → `value` / 涨跌全 `None`；
  涨跌窗口没覆盖到对应日历天 → 该窗口 `None`。

## 物化缓存

`refresh_index_daily` 把五个指数的逐日点位写进 `market.db.market_index_daily`
（market.db 是可重建缓存，故直接建表、不走 `schema_migrations`）。
表的 `type_id` 列存指数的**保留负数 id**（真实 EVE type_id 恒为正），
`price` = 指数点位，`volume` = 当日成员成交额。
`get_index_cards` / `get_index_series` 优先读这张表，表里没有该指数时退化为实时计算（不写库）。

大盘页要「卡片 + 序列」两样时用 `get_dashboard` 一次算完 —— 分别调那两个函数会把同一套计算整跑两遍。

## 进程内缓存

物化表只负责点位，成员表 / 权重 / 成员价格每次仍要从 `price_history` 装载约 74 万行重算
（真实库一次约 1.9 s）。故三个公开读接口还有一层短 TTL 缓存（键 = 函数名 + 区域 + keys + 锚定日）：
命中时返回 `copy.deepcopy`，调用方原地改返回值不会污染缓存；`_db` 显式注入（测试）不走缓存，
避免同进程不同库串数据。`refresh_index_daily` 成功与 `clear_index_memory_cache` 都会清空它。
