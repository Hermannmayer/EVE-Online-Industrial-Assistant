# services.ai.ai_providers

> 源文件 `services/ai/ai_providers.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

AI 供应商预设与模型能力画像。

运行期仍以用户填的 base_url 为准；预设负责预填地址、协议驱动、是否需要 Key、
是否支持 GET /models 以及参考的密钥申请页。

## 函数

### `find_provider`

```python
def find_provider(provider_id: str) -> AiProvider | None
```

按 id 找预设；未知 id 返回 None（QML 侧回落到「自定义」）。

定义行：`207`

### `infer_model_capabilities`

```python
def infer_model_capabilities(provider_id: str, model_id: str, *, protocol: str='') -> ModelProfile
```

根据供应商与模型名启发式推断能力画像（UI 仍允许用户手动覆盖）。

定义行：`215`

### `infer_context_window`

```python
def infer_context_window(model_id: str, *, provider_id: str='') -> int
```

按 LiteLLM 模型规格表启发式推断模型上下文窗口（tokens）。

定义行：`254`

### `resolve_context_window`

```python
def resolve_context_window(provider_id: str, model_id: str, *, configured: int=0, detected_map: dict[str, int] | None=None) -> int
```

统一解析当前模型真实上下文窗口（对齐 Cline / OpenCode 自动探测优先原则）：

定义行：`301`

## 类

### `class AiProvider`

一个供应商预设（声明式配置，消除运行期硬编码 if/else）。

定义行：`45`

### `class ModelProfile`

单个模型的能力画像（自动探测 + 用户手选覆盖的统一契约）。

定义行：`63`
