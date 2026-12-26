# services.ai.ai_client.__init__

> 源文件 `services/ai/ai_client/__init__.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

多协议 AI 客户端包：重导出原 ai_client 模块的全部符号并保持 patch 目标等价。

## 类

### `class _PatchedModule`（继承 `types.ModuleType`）

把包属性赋值同步到持有同名绑定的子模块，保持原单模块的 patch 读取语义。

定义行：`145`

#### 方法

##### `__setattr__`

```python
def __setattr__(self, name: str, value: Any) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`148`
