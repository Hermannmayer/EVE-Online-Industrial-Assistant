# services.ai.ai_mcp

> 源文件 `services/ai/ai_mcp.py` · 由 `scripts/gen_api_docs.py` 自动生成，请勿手改

> 模块说明：

可选 MCP (Model Context Protocol) 只读工具扩展客户端（零第三方依赖）。

用户可在 `data/mcp_servers.json` 中显式配置外部 MCP Server（STDIO 或 Streamable HTTP），
工具自动以 `mcp.<server>.<tool>` 命名空间注册，不与内置 EVE 工具冲突。
默认配置文件不存在时完全零开销、静默返回空列表。

## 函数

### `_default_config_path`

```python
def _default_config_path() -> Path
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`59`

### `load_mcp_servers`

```python
def load_mcp_servers(path: Path | None=None) -> list[McpServerConfig]
```

读取 `data/mcp_servers.json`（缺失或损坏时静默返回空列表）。

定义行：`65`

### `_rpc_http`

```python
def _rpc_http(server: McpServerConfig, method: str, params: dict[str, Any]) -> dict[str, Any]
```

发送 Streamable HTTP JSON-RPC 请求：校验 URL、固定已校验 IP，并拒绝跨域重定向。

定义行：`111`

### `_terminate_process_tree`

```python
def _terminate_process_tree(proc: subprocess.Popen[bytes]) -> None
```

跨平台终止 MCP 子进程及其子孙进程，避免孙进程持有管道导致挂起。

定义行：`144`

### `_rpc_stdio`

```python
def _rpc_stdio(server: McpServerConfig, method: str, params: dict[str, Any]) -> dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`174`

### `_rpc`

```python
def _rpc(server: McpServerConfig, method: str, params: dict[str, Any]) -> dict[str, Any]
```

::: warning ⚠️ 待补 docstring
此函数暂无 docstring，欢迎补充。
:::

定义行：`279`

### `list_mcp_tools`

```python
def list_mcp_tools(path: Path | None=None) -> list[McpToolDef]
```

发现所有已启用 MCP Server 的工具（单台失败不影响其它服务器）。

定义行：`285`

### `_resolve_mcp_server_and_tool`

```python
def _resolve_mcp_server_and_tool(qualified_name: str, servers: list[McpServerConfig]) -> tuple[McpServerConfig | None, str, str]
```

解析 `mcp.<server>.<tool>`，支持 server.name 本身包含 `.` 的情况（最长前缀优先）。

定义行：`309`

### `call_mcp_tool`

```python
def call_mcp_tool(qualified_name: str, args: dict[str, Any], *, path: Path | None=None) -> dict[str, Any]
```

调用 `mcp.<server>.<tool>`，返回与 `ai_tools.call` 一致的信封结构。

定义行：`327`

## 类

### `class McpServerConfig`

单个 MCP 服务器配置。

定义行：`36`

### `class McpToolDef`

从 MCP Server 发现的工具定义。

定义行：`49`
