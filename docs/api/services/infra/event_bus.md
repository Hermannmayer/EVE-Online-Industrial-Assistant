# services.infra.event_bus

> 源文件 `services/infra/event_bus.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

全局领域事件总线（线程安全轻量 pub/sub）。

## 函数

### `get_event_bus`

```python
def get_event_bus() -> AppEventBus
```

获取进程级全局 `AppEventBus` 单例。

定义行：`78`

## 类

### `class AppEventBus`

线程安全的轻量级领域事件发布/订阅总线。

定义行：`32`

#### 方法

##### `__init__`

```python
def __init__(self) -> None
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`35`
##### `subscribe`

```python
def subscribe(self, event_name: str, callback: EventCallback) -> Callable[[], None]
```

订阅指定事件，返回用于取消订阅的无参回调。

定义行：`39`
##### `unsubscribe`

```python
def unsubscribe(self, event_name: str, callback: EventCallback) -> None
```

取消指定事件的监听回调；未订阅时静默忽略。

定义行：`47`
##### `publish`

```python
def publish(self, event_name: str, payload: dict[str, Any] | None=None) -> None
```

发布领域事件；单个监听者抛异常时记日志并隔离，不影响其余监听者。

定义行：`57`
##### `clear`

```python
def clear(self) -> None
```

清空所有事件订阅（供测试清理使用）。

定义行：`68`
