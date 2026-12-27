"""生成 SurveyKing 风格 ``update.json`` 发版清单脚本。

示例：
    python scripts/release/update_manifest.py \\
        --channel stable \\
        --base-url https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/releases/download/v0.29.0 \\
        --asset dist/EVE-Industrial-Assistant-Setup-0.29.0.exe \\
        --notes "版本更新说明" \\
        --output dist/update.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import tomllib
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_BASE_URL = "https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/releases/download/v{version}"


def read_project_version(pyproject_path: Path | None = None) -> str:
    """从 ``pyproject.toml`` 读取当前项目版本号。"""
    target = pyproject_path or (REPO_ROOT / "pyproject.toml")
    data = tomllib.loads(target.read_text(encoding="utf-8"))
    version = str((data.get("project") or {}).get("version") or "").strip()
    if not version:
        raise ValueError(f"无法从 {target} 读取 project.version")
    return version


def compute_sha256(file_path: Path, chunk_size: int = 1024 * 1024) -> str:
    """计算本地文件的 SHA256 十六进制摘要。"""
    hasher = hashlib.sha256()
    with file_path.open("rb") as fh:
        while True:
            chunk = fh.read(chunk_size)
            if not chunk:
                break
            hasher.update(chunk)
    return hasher.hexdigest()


def build_manifest(
    *,
    version: str,
    channel: str,
    notes: str,
    asset_paths: list[Path],
    base_url: str,
    published_at: str | None = None,
) -> dict[str, Any]:
    """构建 ``update.json`` 清单对象（含 version/channel/publishedAt/notes/assets）。"""
    clean_base = base_url.format(version=version).rstrip("/")
    assets: list[dict[str, Any]] = []
    for path in asset_paths:
        if not path.is_file():
            raise FileNotFoundError(f"资产文件不存在: {path}")
        assets.append(
            {
                "name": path.name,
                "url": f"{clean_base}/{path.name}",
                "size": path.stat().st_size,
                "sha256": compute_sha256(path),
            }
        )
    return {
        "version": version.lstrip("vV"),
        "channel": channel,
        "publishedAt": published_at or datetime.now(UTC).isoformat().replace("+00:00", "Z"),
        "notes": notes,
        "assets": assets,
    }


def main(argv: list[str] | None = None) -> int:
    """命令行入口：解析参数并写出 ``update.json``。"""
    parser = argparse.ArgumentParser(description="生成 SurveyKing 风格 update.json 更新清单")
    parser.add_argument("--version", default="", help="版本号（默认读取 pyproject.toml）")
    parser.add_argument("--channel", default="stable", help="发布通道，默认 stable")
    parser.add_argument("--notes", default="", help="更新说明文本")
    parser.add_argument("--notes-file", type=Path, default=None, help="从文件读取更新说明")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help="资产下载基础 URL（支持 {version} 占位符）")
    parser.add_argument(
        "--asset", type=Path, action="append", default=[], help="待计算 size/sha256 的安装包路径（可重复）"
    )
    parser.add_argument("--output", type=Path, default=Path("dist/update.json"), help="输出文件路径")
    args = parser.parse_args(argv)

    version = str(args.version).strip() or read_project_version()
    notes = args.notes
    if args.notes_file is not None:
        notes = args.notes_file.read_text(encoding="utf-8").strip()

    manifest = build_manifest(
        version=version,
        channel=args.channel,
        notes=notes,
        asset_paths=list(args.asset),
        base_url=args.base_url,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"已生成更新清单: {args.output} (version={manifest['version']}, assets={len(manifest['assets'])})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
