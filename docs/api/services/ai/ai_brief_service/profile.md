# services.ai.ai_brief_service.profile

> 源文件 `services/ai/ai_brief_service/profile.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

用户 AI 交易画像的枚举归一化、提示词格式化与读写。

## 函数

### `_normalize_profile_capital`

```python
def _normalize_profile_capital(val: str) -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`93`

### `_normalize_profile_focus`

```python
def _normalize_profile_focus(val: str) -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`100`

### `_normalize_profile_risk`

```python
def _normalize_profile_risk(val: str) -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`107`

### `_format_profile_for_prompt`

```python
def _format_profile_for_prompt(profile: dict[str, str]) -> str
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`114`

### `_load_ai_trading_profile`

```python
def _load_ai_trading_profile() -> dict[str, str]
```

从 user.db 读取用户交易画像（失败退回默认值，兼容旧枚举自动映射）。

定义行：`125`

### `_save_ai_trading_profile`

```python
def _save_ai_trading_profile(capital: str, focus: str, risk: str) -> None
```

持久化用户交易画像到 user.db（best-effort）。

定义行：`141`
