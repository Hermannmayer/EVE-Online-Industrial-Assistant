# services.ai.ai_image

> 源文件 `services/ai/ai_image.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

把本地图片校验并编码成模型可用的 data URL（编码器由界面层注册，服务层零 Qt 依赖）。

## 函数

### `register_image_encoder`

```python
def register_image_encoder(encoder: ImageEncoder) -> None
```

注册 JPEG 缩略编码回调：参数 `(raw, max_edge, quality)`，返回 JPEG 字节或 None。

定义行：`33`

### `_probe_image_dimensions`

```python
def _probe_image_dimensions(raw: bytes) -> tuple[int, int] | None
```

解析 PNG/GIF/JPEG/WEBP 文件头尺寸 `(width, height)`；未知或损坏格式返回 None。

定义行：`39`

### `from_bytes`

```python
def from_bytes(raw: bytes) -> str | None
```

原始图片字节 → `data:image/jpeg;base64,...`。

定义行：`90`

### `from_file`

```python
def from_file(path: str) -> str | None
```

读文件并转成 data URL；扩展名不合法、体积超限或解码失败时返回 None。

定义行：`111`
