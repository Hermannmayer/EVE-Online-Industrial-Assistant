"""可选 MCP (Model Context Protocol) 只读工具扩展客户端（零第三方依赖）。

用户可在 `data/mcp_servers.json` 中显式配置外部 MCP Server（STDIO 或 Streamable HTTP），
工具自动以 `mcp.<server>.<tool>` 命名空间注册，不与内置 EVE 工具冲突。
默认配置文件不存在时完全零开销、静默返回空列表。
"""

from __future__ import annotations

import json
import subprocess
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from core.logger import log
from services.ai.ai_client import _NoCrossOriginRedirectHandler
from services.ai.ai_settings import validate_base_url, verify_resolved_host

__all__ = ["McpServerConfig", "McpToolDef", "call_mcp_tool", "list_mcp_tools", "load_mcp_servers"]

_DEFAULT_TIMEOUT = 10.0
_MAX_RESULT_CHARS = 8000


@dataclass(frozen=True, slots=True)
class McpServerConfig:
    """单个 MCP 服务器配置。"""

    name: str
    transport: str  # "stdio" | "http"
    command: tuple[str, ...] = ()
    url: str = ""
    enabled: bool = True
    allow_lan: bool = False
    timeout: float = _DEFAULT_TIMEOUT


@dataclass(frozen=True, slots=True)
class McpToolDef:
    """从 MCP Server 发现的工具定义。"""

    server: str
    tool_name: str
    qualified_name: str
    description: str
    input_schema: dict[str, Any]


def _default_config_path() -> Path:
    from core.paths import data_dir

    return Path(data_dir()) / "mcp_servers.json"


def load_mcp_servers(path: Path | None = None) -> list[McpServerConfig]:
    """读取 `data/mcp_servers.json`（缺失或损坏时静默返回空列表）。"""
    target = path or _default_config_path()
    if not target.exists():
        return []
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        log.warning("读取 MCP 配置失败：%s", target, exc_info=True)
        return []
    entries = raw.get("servers") if isinstance(raw, dict) else raw
    if not isinstance(entries, list):
        return []
    out: list[McpServerConfig] = []
    for item in entries:
        if not isinstance(item, dict) or not item.get("enabled", True):
            continue
        name = str(item.get("name") or "").strip()
        transport = str(item.get("transport") or "stdio").strip().lower()
        if not name or transport not in ("stdio", "http"):
            continue
        cmd_raw = item.get("command") or []
        cmd = tuple(str(x) for x in cmd_raw) if isinstance(cmd_raw, list) else ()
        url = str(item.get("url") or "").strip()
        if transport == "stdio" and not cmd:
            continue
        if transport == "http" and not url:
            continue
        try:
            timeout = max(1.0, min(60.0, float(item.get("timeout") or _DEFAULT_TIMEOUT)))
        except (TypeError, ValueError):
            timeout = _DEFAULT_TIMEOUT
        out.append(
            McpServerConfig(
                name=name,
                transport=transport,
                command=cmd,
                url=url,
                enabled=True,
                allow_lan=bool(item.get("allow_lan", False)),
                timeout=timeout,
            )
        )
    return out


def _rpc_http(server: McpServerConfig, method: str, params: dict[str, Any]) -> dict[str, Any]:
    """发送 Streamable HTTP JSON-RPC 请求：校验 URL 与解析后的 IP，并拒绝跨域重定向。"""
    validate_base_url(server.url, allow_lan=server.allow_lan)
    verify_resolved_host(server.url, allow_lan=server.allow_lan)
    payload = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, ensure_ascii=False).encode(
        "utf-8"
    )
    req = urllib.request.Request(
        server.url,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "EVE-Industrial-Assistant/mcp",
        },
        method="POST",
    )
    opener = urllib.request.build_opener(_NoCrossOriginRedirectHandler(allow_lan=server.allow_lan))
    with opener.open(req, timeout=server.timeout) as resp:
        raw = resp.read(2 * 1024 * 1024)
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict):
        raise RuntimeError("MCP HTTP 返回非 JSON 对象")
    if data.get("error"):
        raise RuntimeError(str(data["error"]))
    return dict(data.get("result") or {})


def _rpc_stdio(server: McpServerConfig, method: str, params: dict[str, Any]) -> dict[str, Any]:
    init_req = json.dumps(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "EVE-Industrial-Assistant", "version": "1.0"},
            },
        },
        ensure_ascii=False,
    )
    call_req = json.dumps({"jsonrpc": "2.0", "id": 2, "method": method, "params": params}, ensure_ascii=False)
    proc = subprocess.Popen(
        list(server.command),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
    )
    try:
        stdout, _ = proc.communicate(f"{init_req}\n{call_req}\n", timeout=server.timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()
        raise TimeoutError(f"MCP 服务 {server.name} 响应超时") from None

    for line in reversed(stdout.splitlines()):
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(msg, dict) and msg.get("id") == 2:
            if msg.get("error"):
                raise RuntimeError(str(msg["error"]))
            return dict(msg.get("result") or {})
    raise RuntimeError(f"MCP 服务 {server.name} 未返回有效结果")


def _rpc(server: McpServerConfig, method: str, params: dict[str, Any]) -> dict[str, Any]:
    if server.transport == "http":
        return _rpc_http(server, method, params)
    return _rpc_stdio(server, method, params)


def list_mcp_tools(path: Path | None = None) -> list[McpToolDef]:
    """发现所有已启用 MCP Server 的工具（单台失败不影响其它服务器）。"""
    tools: list[McpToolDef] = []
    for server in load_mcp_servers(path):
        try:
            res = _rpc(server, "tools/list", {})
            for item in res.get("tools") or []:
                if not isinstance(item, dict) or not item.get("name"):
                    continue
                tname = str(item["name"]).strip()
                tools.append(
                    McpToolDef(
                        server=server.name,
                        tool_name=tname,
                        qualified_name=f"mcp.{server.name}.{tname}",
                        description=f"[MCP:{server.name}] {item.get('description') or tname}",
                        input_schema=dict(item.get("inputSchema") or {"type": "object", "properties": {}}),
                    )
                )
        except Exception:
            log.warning("拉取 MCP Server %s 工具列表失败", server.name, exc_info=True)
    return tools


def call_mcp_tool(qualified_name: str, args: dict[str, Any], *, path: Path | None = None) -> dict[str, Any]:
    """调用 `mcp.<server>.<tool>`，返回与 `ai_tools.call` 一致的信封结构。"""
    parts = qualified_name.split(".", 2)
    if len(parts) != 3 or parts[0] != "mcp":
        return {
            "ok": False,
            "data": None,
            "error": f"非法 MCP 工具名：{qualified_name}",
            "meta": {"tool": qualified_name},
        }
    _, server_name, tool_name = parts
    servers = {s.name: s for s in load_mcp_servers(path)}
    server = servers.get(server_name)
    if server is None:
        return {"ok": False, "data": None, "error": f"未找到 MCP 服务：{server_name}", "meta": {"tool": qualified_name}}
    try:
        res = _rpc(server, "tools/call", {"name": tool_name, "arguments": dict(args or {})})
        content = res.get("content") or res
        serialized = json.dumps(content, ensure_ascii=False)
        truncated = len(serialized) > _MAX_RESULT_CHARS
        if truncated:
            content = serialized[:_MAX_RESULT_CHARS]
        return {
            "ok": True,
            "data": content,
            "meta": {
                "tool": qualified_name,
                "rows": None,
                "truncated": truncated,
                "source": f"mcp:{server_name}",
                "as_of": None,
            },
        }
    except Exception as exc:
        log.warning("MCP 工具调用失败：%s", qualified_name, exc_info=True)
        return {
            "ok": False,
            "data": None,
            "error": f"MCP 工具调用失败：{exc}",
            "meta": {"tool": qualified_name},
        }
