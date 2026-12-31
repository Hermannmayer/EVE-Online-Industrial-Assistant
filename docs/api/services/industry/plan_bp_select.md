# services.industry.plan_bp_select

> 源文件 `services/industry/plan_bp_select.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

从 user_blueprints 挑选最优库存蓝图叶模块（零服务层循环依赖）。

## 函数

### `best_inventory_blueprint`

```python
def best_inventory_blueprint(conn: Connection, blueprint_type_id: int) -> dict | None
```

从 user_blueprints 挑 ME 最优的库存蓝图 → &#123;me_level, te_level&#125;；无则 None。

定义行：`8`
