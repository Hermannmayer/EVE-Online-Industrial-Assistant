# services.importers.getcontracts_fetch

> 源文件 `services/importers/getcontracts_fetch.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

公开合同 ESI 分页拉取、物品明细、竞拍出价与发单人名称解析实现。

## 函数

### `_parse_x_pages`

```python
def _parse_x_pages(headers: object) -> int
```

安全解析 HTTP 响应头中的 X-Pages，兼容大小写与异常值。

定义行：`20`

### `_fetch_contract_pages_detailed`

```python
async def _fetch_contract_pages_detailed(session, region_id: int) -> tuple[list[dict], bool]
```

拉取一个区域的全部公开合同（分页）。

定义行：`33`

### `fetch_contract_pages`

```python
async def fetch_contract_pages(session: aiohttp.ClientSession, region_id: int) -> list[dict]
```

拉取一个区域的全部公开合同（兼容旧签名，只返回列表）。

定义行：`108`

### `_fetch_contract_items_detailed`

```python
async def _fetch_contract_items_detailed(session, contract_ids: list[int]) -> tuple[dict[int, list[dict]], set[int]]
```

并发拉取多个合同的物品列表。

定义行：`114`

### `fetch_contract_items`

```python
async def fetch_contract_items(session: aiohttp.ClientSession, contract_ids: list[int]) -> dict[int, list[dict]]
```

并发拉取多个合同的物品列表（兼容旧签名，只返回 dict）。

定义行：`158`

### `_fetch_issuer_names_async`

```python
async def _fetch_issuer_names_async(ids: list[int], should_stop: Callable[[], bool] | None=None, *, init_db_fn: Callable | None=None, save_names_fn: Callable | None=None) -> int
```

批量取名并落库。

定义行：`171`

### `run_issuer_name_fill`

```python
def run_issuer_name_fill(ids: list[int], should_stop: Callable[[], bool] | None=None, *, init_db_fn: Callable | None=None, save_names_fn: Callable | None=None) -> int
```

同步入口（供 QThread worker 调用）。返回写入的名字条数。

定义行：`217`

### `_fetch_auction_bids_async`

```python
async def _fetch_auction_bids_async(contract_id: int) -> dict[str, object]
```

调用 ESI `/contracts/public/bids/&#123;contract_id&#125;/` 读取拍卖最新出价列表。

定义行：`234`

### `fetch_auction_bids`

```python
def fetch_auction_bids(contract_id: int) -> dict[str, object]
```

同步入口：读取单份拍卖合同的 ESI 最新实盘出价。

定义行：`286`

### `_fetch_single_contract_items_async`

```python
async def _fetch_single_contract_items_async(contract_id: int, *, save_items_batch_fn: Callable | None=None) -> list[dict]
```

实时拉取单份公开合同的物品列表，成功时立即落库并返回列表，失败返回空列表且不写 fetched 标记。

定义行：`291`

### `fetch_single_contract_items`

```python
def fetch_single_contract_items(contract_id: int, *, save_items_batch_fn: Callable | None=None) -> list[dict]
```

同步入口：实时拉取单份公开合同的物品详情并落库。

定义行：`312`

### `_fill_items_async`

```python
async def _fill_items_async(contract_ids: list[int], progress_cb: Callable[[int, int], None] | None, should_stop: Callable[[], bool] | None, *, init_db_fn: Callable | None=None, save_items_batch_fn: Callable | None=None) -> int
```

分批拉物品 + 分批回写。返回写入的物品行数。

定义行：`321`

### `run_items_fill`

```python
def run_items_fill(contract_ids: list[int], progress_cb: Callable[[int, int], None] | None=None, should_stop: Callable[[], bool] | None=None, *, init_db_fn: Callable | None=None, save_items_batch_fn: Callable | None=None) -> int
```

同步入口（供 QThread worker 调用）。

定义行：`357`

### `_fetch_and_save_list`

```python
async def _fetch_and_save_list(region_ids: list[int], progress_cb: Callable[[int, str], None] | None=None, *, init_db_fn: Callable | None=None, save_contract_list_fn: Callable | None=None) -> dict[int, int]
```

阶段 A：只拉合同列表，每个星域拉完立刻落库，不等物品。

定义行：`381`

### `run_contract_update`

```python
def run_contract_update(region_ids: list[int] | None=None, progress_cb: Callable[[int, str], None] | None=None, *, init_db_fn: Callable | None=None, save_contract_list_fn: Callable | None=None) -> dict[int, int]
```

拉取合同列表（不含物品）—— UI 的「拉取合同」按钮走这条。

定义行：`409`
