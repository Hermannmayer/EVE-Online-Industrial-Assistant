# services.industry.plan_execution.complete

> 源文件 `services/industry/plan_execution/complete.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

生产计划完成：产出入库、绑定流程消耗、子项清理与审计回填。

## 函数

### `complete_plan`

```python
def complete_plan(plan: dict, *, conn=None, actual_output_runs: int | None=None, actual_bpc_count: int | None=None, allow_bp_short: bool=False) -> dict
```

ready/in_progress/running → completed：入库产出 + 消耗绑定 BPC。

定义行：`30`
