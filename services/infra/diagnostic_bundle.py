"""排障诊断包导出服务 — 白名单打包脱敏日志、崩溃记录、四库元数据与脱敏配置，严禁包含用户库或令牌。"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sqlite3
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse

from core import diagnostics, paths

BUNDLE_VERSION = 2
REDACTION_RULES_VERSION = 2
_MAX_LOG_BYTES_PER_FILE = 512 * 1024
_MAX_LOG_FILES = 5
_MAX_CRASH_FILES = 5
_MAX_TOTAL_RAW_BYTES = 6 * 1024 * 1024
_MAX_ZIP_BYTES = 2 * 1024 * 1024

_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    # Windows 用户路径（含双反斜杠 JSON 转义与中文用户名）
    (re.compile(r"([A-Za-z]:\\\\Users\\\\)[^\\\"\s']+"), r"\1<USER>"),
    (re.compile(r"([A-Za-z]:\\Users\\)[^\\/\r\n\"']+"), r"\1<USER>"),
    # POSIX 用户路径
    (re.compile(r"(/home/)[^/\r\n\"']+"), r"\1<USER>"),
    (re.compile(r"(/Users/)[^/\r\n\"']+"), r"\1<USER>"),
    # URL/代理凭据
    (re.compile(r"(?i)\b((?:https?|socks5h?)://)[^/@\s\"']+@"), r"\1[REDACTED]@"),
    # 查询参数密钥
    (re.compile(r"(?i)([?&](?:api_key|key|token|access_token|refresh_token)=)[^&\s\"']+"), r"\1[REDACTED]"),
    # API Key、JWT、Bearer/Basic、加密/明文回退槽位
    (re.compile(r"sk-[A-Za-z0-9_-]+"), "[REDACTED_API_KEY]"),
    (re.compile(r"AIza[0-9A-Za-z_-]{20,}"), "[REDACTED_API_KEY]"),
    (re.compile(r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"), "[REDACTED_JWT]"),
    (re.compile(r"(Bearer|Basic)\s+\S+", re.IGNORECASE), r"\1 [REDACTED]"),
    (re.compile(r"\b(?:dpapi|b64|keyring):[A-Za-z0-9+/=._:-]+", re.IGNORECASE), "[REDACTED_SECRET]"),
    # 常见敏感键值对
    (
        re.compile(
            r"(?i)\b(access_token|refresh_token|api_key|client_secret|client_id|password|x-app-token|token)"
            r'\s*([=:])\s*("?)[^\s&",}]+\3'
        ),
        r"\1\2\3[REDACTED]\3",
    ),
    # EVE ESI 角色与军团 ID
    (re.compile(r"(/characters/)\d+"), r"\1<ID>"),
    (re.compile(r"(/corporations/)\d+"), r"\1<ID>"),
    (re.compile(r"(?i)(char_id=)\d+"), r"\1<ID>"),
)

_FORBIDDEN_FILENAMES = frozenset(
    {
        "user.db",
        "esi_tokens",
        "char_config.json",
        "mcp_servers.json",
        "hangar_config.json",
        "trade_cart.json",
    }
)
_FORBIDDEN_SUFFIXES = frozenset({".db", ".db-wal", ".db-shm", ".sqlite"})

_SETTINGS_WHITELIST = frozenset(
    {
        "theme",
        "rhine",
        "font_size",
        "language",
        "auto_update_enabled",
        "update_interval",
        "update_regions",
        "backup_enabled",
        "backup_keep",
        "update_check_enabled",
        "appraisal_hotkey",
        "close_action",
        "splash_enabled",
        "default_mat_hub",
        "default_sell_hub",
        "mat_hub",
        "sell_hub",
        "price_settings",
        "mfg_score_params",
    }
)

_AI_WHITELIST = frozenset({"provider", "model", "temperature", "max_tokens", "top_p", "protocol"})


def _sanitize_text(text: str) -> str:
    """对文本执行路径、凭据、令牌、JWT 与 EVE ID 脱敏。"""
    result = text
    for pattern, replacement in _SECRET_PATTERNS:
        result = pattern.sub(replacement, result)
    return result


def _redact_base_url(raw_url: Any) -> str:
    """仅保留 scheme + hostname（及端口），剥离用户信息、路径与查询参数。"""
    text = str(raw_url or "").strip()
    if not text:
        return ""
    try:
        parsed = urlparse(text)
        if parsed.scheme in ("http", "https") and parsed.hostname:
            port = f":{parsed.port}" if parsed.port else ""
            return f"{parsed.scheme}://{parsed.hostname}{port}"
    except ValueError:
        pass
    return "[REDACTED_URL]"


def _detect_secret_storage_mode(raw_secret: Any) -> str:
    """识别凭据槽位的存储模式（不返回凭据本体）。"""
    if not isinstance(raw_secret, str) or not raw_secret.strip():
        return "none"
    lowered = raw_secret.strip().lower()
    for prefix in ("dpapi", "keyring", "b64"):
        if lowered.startswith(f"{prefix}:"):
            return prefix
    return "present"


def _sanitize_settings_whitelist(obj: Any) -> dict[str, Any]:
    """按严格白名单提取可共享的配置项，杜绝泄露钱包余额、角色名、Client ID 或内网密钥。"""
    if not isinstance(obj, dict):
        return {}
    cleaned: dict[str, Any] = {}
    for key in sorted(_SETTINGS_WHITELIST):
        if key in obj:
            val = obj[key]
            cleaned[key] = _sanitize_text(val) if isinstance(val, str) else val
    ai_raw = obj.get("ai")
    if isinstance(ai_raw, dict):
        ai_safe: dict[str, Any] = {}
        for key in sorted(_AI_WHITELIST):
            if key in ai_raw:
                val = ai_raw[key]
                ai_safe[key] = _sanitize_text(val) if isinstance(val, str) else val
        if "base_url" in ai_raw:
            ai_safe["base_url"] = _redact_base_url(ai_raw.get("base_url"))
        raw_enc = ai_raw.get("api_key_enc")
        raw_plain = ai_raw.get("api_key")
        ai_safe["has_api_key"] = bool(raw_enc or raw_plain)
        ai_safe["secret_storage_mode"] = _detect_secret_storage_mode(raw_enc or raw_plain)
        cleaned["ai"] = ai_safe
    return cleaned


def _is_forbidden_file(entry: Path) -> bool:
    """判断文件是否属于严禁进入诊断包的敏感文件。"""
    name_low = entry.name.lower()
    if name_low in _FORBIDDEN_FILENAMES:
        return True
    if name_low.endswith(("-wal", "-shm")) or entry.suffix.lower() in _FORBIDDEN_SUFFIXES:
        return True
    if name_low.startswith(("settings.json.corrupt", "ai_chat")):
        return True
    return False


def _collect_recent_files(target_dir: Path, limit: int, *, suffix: str | None = ".log") -> list[Path]:
    """按修改时间倒序收集最近白名单文件，跳过数据库、令牌与敏感 JSON。"""
    if not target_dir.is_dir():
        return []
    candidates: list[Path] = []
    for entry in target_dir.iterdir():
        if not entry.is_file() or _is_forbidden_file(entry):
            continue
        if suffix and entry.suffix.lower() != suffix:
            continue
        candidates.append(entry)
    candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return candidates[:limit]


def _read_tail_text(path: Path, max_bytes: int) -> tuple[str, bool]:
    """读取文件尾部最多 max_bytes 字节并返回 (text, truncated)。"""
    truncated = False
    with path.open("rb") as fh:
        fh.seek(0, os.SEEK_END)
        size = fh.tell()
        if size > max_bytes:
            fh.seek(size - max_bytes)
            truncated = True
        else:
            fh.seek(0)
        raw_text = fh.read().decode("utf-8", errors="replace")
    return raw_text, truncated


def _collect_db_metadata() -> dict[str, dict[str, Any]]:
    """以只读 URI 采集四库结构摘要与 user_version；遇锁库记 locked 而不中断导出。"""
    from services.infra.schema_migrations import DB_SCHEMA_VERSIONS

    db_map = {
        "ref": Path(paths.reference_db_path()),
        "mkt": Path(paths.market_db_path()),
        "bp": Path(paths.blueprint_db_path()),
        "user": Path(paths.user_db_path()),
    }
    out: dict[str, dict[str, Any]] = {}
    for alias, db_file in db_map.items():
        wal_file = db_file.with_name(f"{db_file.name}-wal")
        entry: dict[str, Any] = {
            "exists": db_file.is_file(),
            "size_bytes": db_file.stat().st_size if db_file.is_file() else 0,
            "wal_size_bytes": wal_file.stat().st_size if wal_file.is_file() else 0,
            "expected_version": DB_SCHEMA_VERSIONS.get(alias),
        }
        if db_file.is_file():
            try:
                uri = f"file:{quote(db_file.as_posix(), safe='/:')}?mode=ro"
                conn = sqlite3.connect(uri, uri=True, timeout=5.0)
                try:
                    conn.execute("PRAGMA busy_timeout = 5000")
                    uv = conn.execute("PRAGMA user_version").fetchone()
                    entry["user_version"] = int(uv[0]) if uv else 0
                    tables = [
                        str(r[0])
                        for r in conn.execute(
                            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
                        ).fetchall()
                    ]
                    schema_digest = hashlib.sha256()
                    for tbl in tables:
                        cols = conn.execute(f'PRAGMA table_info("{tbl}")').fetchall()
                        schema_digest.update(f"{tbl}:{','.join(str(c[1]) for c in cols)};".encode())
                    entry["table_count"] = len(tables)
                    entry["table_info_sha256"] = schema_digest.hexdigest()
                finally:
                    conn.close()
            except sqlite3.OperationalError as exc:
                entry["error"] = "locked" if "locked" in str(exc).lower() else "unreadable"
            except sqlite3.Error:
                entry["error"] = "unreadable"
        out[alias] = entry
    return out


def export_diagnostic_bundle(
    dest_zip_path: str | os.PathLike[str],
    *,
    log_dir: str | os.PathLike[str] | None = None,
    crashes_dir: str | os.PathLike[str] | None = None,
    settings_path: str | os.PathLike[str] | None = None,
    mode: str = "backend_healthy",
) -> Path:
    """导出白名单脱敏排障诊断压缩包（ZIP，目标体积 ≤ 2 MB）。

    包含 ``manifest.json``、``env.json``、``settings.redacted.json``（白名单）、
    最近 5 份应用日志（尾部 512 KB）、最近 5 份崩溃日志与 ``sidecar_last_error.log``。
    严禁包含任何数据库、WAL/SHM、令牌或敏感 JSON。
    """
    dest = Path(dest_zip_path)
    dest.parent.mkdir(parents=True, exist_ok=True)

    resolved_log_dir = Path(log_dir) if log_dir is not None else paths.log_dir()
    resolved_crashes_dir = Path(crashes_dir) if crashes_dir is not None else paths.crashes_dir()
    resolved_settings = Path(settings_path) if settings_path is not None else Path(paths.data_dir()) / "settings.json"

    env_info = {k: (_sanitize_text(v) if isinstance(v, str) else v) for k, v in diagnostics.collect_env_info().items()}
    env_payload = json.dumps(env_info, ensure_ascii=False, indent=2)

    if resolved_settings.is_file():
        try:
            raw_settings = json.loads(resolved_settings.read_text(encoding="utf-8"))
            sanitized_settings = _sanitize_settings_whitelist(raw_settings)
            settings_payload = json.dumps(sanitized_settings, ensure_ascii=False, indent=2)
        except (OSError, ValueError):
            settings_payload = json.dumps({"_error": "unreadable settings.json"}, ensure_ascii=False, indent=2)
    else:
        settings_payload = "{}"

    truncated_any = False
    raw_bytes_budget = _MAX_TOTAL_RAW_BYTES
    included_logs: list[str] = []
    included_crashes: list[str] = []
    log_payloads: list[tuple[str, str]] = []

    for log_file in _collect_recent_files(resolved_log_dir, _MAX_LOG_FILES, suffix=".log"):
        if raw_bytes_budget <= 0:
            truncated_any = True
            break
        allow = min(_MAX_LOG_BYTES_PER_FILE, raw_bytes_budget)
        raw_text, was_cut = _read_tail_text(log_file, allow)
        truncated_any = truncated_any or was_cut
        sanitized = _sanitize_text(raw_text)
        raw_bytes_budget -= len(sanitized.encode("utf-8"))
        arc_name = f"logs/{log_file.name}"
        log_payloads.append((arc_name, sanitized))
        included_logs.append(arc_name)

    sidecar_err = resolved_log_dir / "sidecar_last_error.log"
    if sidecar_err.is_file() and f"logs/{sidecar_err.name}" not in included_logs and raw_bytes_budget > 0:
        raw_text, was_cut = _read_tail_text(sidecar_err, min(_MAX_LOG_BYTES_PER_FILE, raw_bytes_budget))
        truncated_any = truncated_any or was_cut
        sanitized = _sanitize_text(raw_text)
        arc_name = f"logs/{sidecar_err.name}"
        log_payloads.append((arc_name, sanitized))
        included_logs.append(arc_name)

    for crash_file in _collect_recent_files(resolved_crashes_dir, _MAX_CRASH_FILES, suffix=".log"):
        if raw_bytes_budget <= 0:
            truncated_any = True
            break
        allow = min(_MAX_LOG_BYTES_PER_FILE, raw_bytes_budget)
        raw_text, was_cut = _read_tail_text(crash_file, allow)
        truncated_any = truncated_any or was_cut
        sanitized = _sanitize_text(raw_text)
        raw_bytes_budget -= len(sanitized.encode("utf-8"))
        arc_name = f"crashes/{crash_file.name}"
        log_payloads.append((arc_name, sanitized))
        included_crashes.append(arc_name)

    manifest = {
        "bundle_version": BUNDLE_VERSION,
        "redaction_rules_version": REDACTION_RULES_VERSION,
        "created_at_utc": datetime.now(UTC).isoformat(),
        "mode": mode,
        "env": env_info,
        "databases": _collect_db_metadata(),
        "included_logs": included_logs,
        "included_crashes": included_crashes,
        "truncated": truncated_any,
        "max_zip_bytes": _MAX_ZIP_BYTES,
    }
    manifest_payload = json.dumps(manifest, ensure_ascii=False, indent=2)

    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        zf.writestr("manifest.json", manifest_payload)
        zf.writestr("env.json", env_payload)
        zf.writestr("settings.redacted.json", settings_payload)
        for arc_name, content in log_payloads:
            zf.writestr(arc_name, content)

    return dest


def main(argv: list[str] | None = None) -> int:
    """CLI 入口：供 Electron Sidecar 启动失败时独立调用导出脱敏诊断包。"""
    parser = argparse.ArgumentParser(description="导出 EVE 商人助手脱敏诊断包")
    parser.add_argument("--out", required=True, help="输出 ZIP 路径")
    parser.add_argument("--mode", default="electron_fallback", help="导出模式标记")
    args = parser.parse_args(argv)
    export_diagnostic_bundle(args.out, mode=args.mode)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
