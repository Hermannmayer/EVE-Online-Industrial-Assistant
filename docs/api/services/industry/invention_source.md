# services.industry.invention_source

> 源文件 `services/industry/invention_source.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

T2/T3 蓝图发明来源反查叶模块（零业务层循环依赖）。

## 函数

### `max_production_limit_column`

```python
def max_production_limit_column(conn) -> str
```

blueprint_activities 的 max_production_limit 取值表达式；旧蓝图缓存库缺该列时回退为 0。

定义行：`8`

### `resolve_invention_source`

```python
def resolve_invention_source(conn, blueprint_type_id: int) -> dict[str, Any] | None
```

给定 T2/T3 蓝图，反查它的发明来源与全部可能的产物。

定义行：`14`
