# services.importers.getcontracts

> 源文件 `services/importers/getcontracts.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

公开合同拉取 — 4 大贸易中心公开合同 + 合同内物品

ESI 端点：
  GET /contracts/public/&#123;region_id&#125;/  — 分页，每页 500 条
  GET /contracts/public/items/&#123;contract_id&#125;/  — 合同内物品详情

两阶段：
  1. 并发拉取各区域的合同列表（分页）
  2. 对每个合同并发拉取其物品列表
  3. 批量写入数据库

## 函数

### `_db_path`

```python
def _db_path() -> str
```

动态解析市场库路径，同时兼容测试对 DATABASE_PATH 的 monkeypatch。

定义行：`43`

### `init_db`

```python
async def init_db()
```

初始化合同相关数据库表。

定义行：`60`

### `_contract_tables_are_stale`

```python
async def _contract_tables_are_stale(db: aiosqlite.Connection) -> bool
```

已有 public_contracts 表但缺现结构标记列 → 是旧结构，需要重建。

定义行：`140`

### `save_contract_list`

```python
async def save_contract_list(region_id: int, contracts: list[dict], complete: bool, fetch_time: str) -> int
```

写入一个星域的合同列表 —— 先插后删，仅在 complete=True 时清理本轮未再出现的合同。

定义行：`150`

### `save_items_batch`

```python
async def save_items_batch(items: dict[int, list[dict]], fetched_at: str) -> int
```

写入一批合同的物品，并回填 `items_fetched_at`。

定义行：`239`

### `_save_issuer_names`

```python
async def _save_issuer_names(items: list[dict]) -> int
```

`[&#123;id, name, category&#125;]` → `contract_issuers`，返回写入条数。

定义行：`281`

### `list_contracts_needing_items`

```python
def list_contracts_needing_items(region_id: int, contract_type: str, limit: int=500, contract_ids: list[int] | None=None) -> list[int]
```

待取物品的合同，按合同价降序（贵的先补，先看到有价值的行）。

定义行：`304`

### `list_contracts_needing_items_prioritized`

```python
def list_contracts_needing_items_prioritized(region_id: int, contract_type: str, limit: int=500) -> list[int]
```

按套利价值优先级返回待补齐物品的合同 ID 列表。

定义行：`342`

### `main`

```python
async def main(regions: list[tuple[str, int]] | None=None)
```

CLI 主流程：拉列表 → 落库（不含物品；物品用 `run_items_fill` 单独补）。

定义行：`382`

### `_fetch_issuer_names_async`

```python
async def _fetch_issuer_names_async(ids: list[int], should_stop=None) -> int
```

委托 getcontracts_fetch 并显式注入 init_db 与 _save_issuer_names。

定义行：`437`

### `run_issuer_name_fill`

```python
def run_issuer_name_fill(ids: list[int], should_stop=None) -> int
```

同步入口：批量补齐合同发布者名称。

定义行：`447`

### `_fetch_single_contract_items_async`

```python
async def _fetch_single_contract_items_async(contract_id: int) -> list[dict]
```

实时拉取单份公开合同物品详情并落库。

定义行：`457`

### `fetch_single_contract_items`

```python
def fetch_single_contract_items(contract_id: int) -> list[dict]
```

同步入口：实时拉取单份公开合同物品详情并落库。

定义行：`462`

### `_fill_items_async`

```python
async def _fill_items_async(contract_ids: list[int], progress_cb=None, should_stop=None) -> int
```

分批拉取合同物品并落库。

定义行：`467`

### `run_items_fill`

```python
def run_items_fill(contract_ids: list[int], progress_cb=None, should_stop=None) -> int
```

同步入口：分批补齐合同物品明细。

定义行：`478`

### `_fetch_and_save_list`

```python
async def _fetch_and_save_list(region_ids: list[int], progress_cb=None) -> dict[int, int]
```

阶段 A：只拉取合同列表并按星域落库。

定义行：`489`

### `run_contract_update`

```python
def run_contract_update(region_ids: list[int] | None=None, progress_cb=None) -> dict[int, int]
```

拉取公开合同列表（不含物品）。

定义行：`499`
