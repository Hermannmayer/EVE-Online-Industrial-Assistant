# services.importers.sde_universe_parser

> 源文件 `services/importers/sde_universe_parser.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

SDE universe YAML 极简解析与分块 worker 工具（自 sde_universe.py 拆分）。

## 函数

### `_fast_parse_solarsystem_yaml`

```python
def _fast_parse_solarsystem_yaml(raw: str, loader: object) -> dict[str, object]
```

极简逐行提取 solarsystem.yaml 所需的 4 个字段，跳过 planets/moons/position 大块数据。

定义行：`12`

### `_parse_universe_chunk`

```python
def _parse_universe_chunk(paths: list[str], zip_path: str, name_map: dict[int, str] | None=None, geo_maps: tuple[dict[tuple[str, str], int], dict[tuple[str, str, str], int]] | None=None, *, path_geo_fn: Any=None) -> tuple[list, list, list, list]
```

在线程池/进程池 worker 中解析一批 universe YAML 文件（CSafeLoader）。

定义行：`63`
