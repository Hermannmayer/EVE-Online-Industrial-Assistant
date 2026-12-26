# services.infra.ui_text

> 源文件 `services/infra/ui_text.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

界面文案的中英双语选择辅助。

显示语言取 `services.infra.user_settings.get_language()`：en-US 取英文，其余（含默认 zh-CN）取中文。
本模块只负责「选哪一侧」，不翻译用户数据与 SDE 名称。

## 函数

### `language`

```python
def language() -> str
```

当前界面语言代码（zh-CN / en-US）。

定义行：`16`

### `is_english`

```python
def is_english() -> bool
```

当前界面语言是否为英文（en-US）。

定义行：`21`

### `text`

```python
def text(zh: str, en: str) -> str
```

按当前界面语言选择文案：en-US 返回 en，其余返回 zh。

定义行：`26`

### `pick`

```python
def pick(pairs: Mapping[str, tuple[str, str]], key: str, fallback: str='') -> str
```

按稳定业务 key 从双语表取文案；缺 key 时返回 fallback（为空则回退 key 本身）。

定义行：`31`
