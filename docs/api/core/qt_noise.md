# core.qt_noise

> 源文件 `core/qt_noise.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

退出期的 Qt 内建 QML 告警抑制。

完整说明见 docs/dev/module-notes.md 的 core/qt_noise.py 一节。

## 函数

### `begin_shutdown`

```python
def begin_shutdown() -> None
```

标记「退出已经开始」。可重入（`closeEvent` 与 `aboutToQuit` 都会调）。

定义行：`16`

### `shutting_down`

```python
def shutting_down() -> bool
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`22`

### `is_qt_internal_qml`

```python
def is_qt_internal_qml(message: str) -> bool
```

该消息是否出自 Qt 自带的 QML 文件。

定义行：`26`
