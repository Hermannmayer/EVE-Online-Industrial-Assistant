# core.formatting

> 源文件 `core/formatting.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

跨层共用的数值格式化：精确 ISK 金额（千分位 + 两位小数）与日利润标记。

## 函数

### `fmt_isk_exact`

```python
def fmt_isk_exact(value: float) -> str
```

精确金额：整数不带小数点，否则保留两位；非有限数值安全降级为 "0"。

定义行：`10`

### `fmt_tag`

```python
def fmt_tag(daily_profit: float, veto: str | bool='') -> str
```

把日均利润格式化为等级标签（S/A/B/C/D），`veto` 非空则为 ✗。

定义行：`19`
