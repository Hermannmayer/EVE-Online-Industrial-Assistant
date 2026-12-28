"""排障诊断包导出服务 — 打包脱敏日志、运行环境与脱敏配置，严禁包含用户库或令牌。"""

from __future__ import annotations

import json
import os
import re
import zipfile
from pathlib import Path
from typing import Any

from core import diagnostics, paths

_MAX_LOG_BYTES_PER_FILE = 4 * 1024 * 1024

_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"sk-[A-Za-z0-9_-]+"), "[REDACTED_API_KEY]"),
    (re.compile(r"AIza[0-9A-Za-z_-]{20,}"), "[REDACTED_API_KEY]"),
    (re.compile(r"(Bearer|Basic)\s+\S+", re.IGNORECASE), r"\1 [REDACTED]"),
    (
        re.compile(r'(?i)(access_token|refresh_token|api_key|client_secret|password)\s*([=:])\s*("?)[^\s&",}]+\3'),
        r"\1\2\3[REDACTED]\3",
    ),
)

_SENSITIVE_KEY_EXACT = frozenset(
    {
        "api_key",
        "api_key_enc",
        "access_token",
        "refresh_token",
        "esi_tokens",
        "client_secret",
        "secret",
        "password",
        "token",
    }
)

_SENSITIVE_KEY_SUBSTRINGS = (
    "api_key",
    "token",
    "secret",
    "password",
    "_enc",
)

_FORBIDDEN_FILENAMES = frozenset({"user.db", "esi_tokens"})
_MAX_LOG_FILES = 10


def _sanitize_text(text: str) -> str:
    """对文本中的 API Key 与 Bearer 令牌执行正则脱敏。"""
    result = text
    for pattern, replacement in _SECRET_PATTERNS:
        result = pattern.sub(replacement, result)
    return result


def _is_sensitive_key(key: str) -> bool:
    """判断配置键名是否属于必须抹除的敏感字段。"""
    lowered = key.lower()
    if lowered in _SENSITIVE_KEY_EXACT:
        return True
    return any(sub in lowered for sub in _SENSITIVE_KEY_SUBSTRINGS)


def _sanitize_settings(obj: Any) -> Any:
    """递归抹除配置字典中的敏感字段，并对保留字符串做令牌脱敏。"""
    if isinstance(obj, dict):
        cleaned: dict[str, Any] = {}
        for k, v in obj.items():
            key_str = str(k)
            if _is_sensitive_key(key_str):
                continue
            cleaned[key_str] = _sanitize_settings(v)
        return cleaned
    if isinstance(obj, list):
        return [_sanitize_settings(item) for item in obj]
    if isinstance(obj, str):
        return _sanitize_text(obj)
    return obj


def _collect_recent_logs(target_log_dir: Path) -> list[Path]:
    """按修改时间倒序收集最近日志文件，自动跳过数据库与令牌文件。"""
    if not target_log_dir.is_dir():
        return []
    candidates: list[Path] = []
    for entry in target_log_dir.iterdir():
        if not entry.is_file():
            continue
        if entry.name.lower() in _FORBIDDEN_FILENAMES or entry.suffix.lower() == ".db":
            continue
        candidates.append(entry)
    candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return candidates[:_MAX_LOG_FILES]


def export_diagnostic_bundle(
    dest_zip_path: str | os.PathLike[str],
    *,
    log_dir: str | os.PathLike[str] | None = None,
    settings_path: str | os.PathLike[str] | None = None,
) -> Path:
    """导出脱敏排障诊断压缩包（ZIP）。

    打包内容包括最近日志文件（脱敏 ``sk-...`` 与 ``Bearer ...``）、环境信息 ``env.json``
    以及抹除 ``ai.api_key_enc`` 等敏感字段后的 ``settings.json``；
    绝不包含 ``user.db`` 或 ``esi_tokens``。

    参数:
        dest_zip_path: 输出 ZIP 文件路径。
        log_dir: 日志目录，默认使用 ``core.paths.log_dir()``。
        settings_path: ``settings.json`` 路径，默认使用 ``data/settings.json``。
    返回:
        生成的 ZIP 文件 ``Path`` 对象。
    """
    dest = Path(dest_zip_path)
    dest.parent.mkdir(parents=True, exist_ok=True)

    resolved_log_dir = Path(log_dir) if log_dir is not None else paths.log_dir()
    resolved_settings = Path(settings_path) if settings_path is not None else Path(paths.data_dir()) / "settings.json"

    env_payload = json.dumps(diagnostics.collect_env_info(), ensure_ascii=False, indent=2)

    if resolved_settings.is_file():
        try:
            raw_settings = json.loads(resolved_settings.read_text(encoding="utf-8"))
            sanitized_settings = _sanitize_settings(raw_settings)
            settings_payload = json.dumps(sanitized_settings, ensure_ascii=False, indent=2)
        except (OSError, ValueError):
            settings_payload = json.dumps({"_error": "unreadable settings.json"}, ensure_ascii=False, indent=2)
    else:
        settings_payload = "{}"

    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("env.json", env_payload)
        zf.writestr("settings.json", settings_payload)
        for log_file in _collect_recent_logs(resolved_log_dir):
            with log_file.open("rb") as fh:
                fh.seek(0, os.SEEK_END)
                size = fh.tell()
                if size > _MAX_LOG_BYTES_PER_FILE:
                    fh.seek(size - _MAX_LOG_BYTES_PER_FILE)
                else:
                    fh.seek(0)
                raw_text = fh.read().decode("utf-8", errors="replace")
            zf.writestr(f"logs/{log_file.name}", _sanitize_text(raw_text))

    return dest
