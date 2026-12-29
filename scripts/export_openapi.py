"""导出 FastAPI OpenAPI Schema 为临时 JSON，可选同步生成前端 TypeScript 类型。"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from api.app import create_app  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    """将 create_app().openapi() 写入目标路径；传 --sync-web 时同步刷新前端生成类型。"""
    parser = argparse.ArgumentParser(description="导出 FastAPI OpenAPI Schema 并可选同步前端类型")
    parser.add_argument(
        "out_path",
        nargs="?",
        default=str(ROOT / "web" / ".openapi.tmp.json"),
        help="OpenAPI JSON 输出路径（默认 web/.openapi.tmp.json）",
    )
    parser.add_argument(
        "--sync-web",
        action="store_true",
        help="导出后自动生成 web/src/lib/api-types.generated.ts 并清理临时 JSON",
    )
    args = parser.parse_args(argv)

    out_path = Path(args.out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    schema = create_app().openapi()
    out_path.write_text(json.dumps(schema, ensure_ascii=False), encoding="utf-8")

    if args.sync_web:
        npx = shutil.which("npx") or "npx"
        web_dir = ROOT / "web"
        target_ts = web_dir / "src" / "lib" / "api-types.generated.ts"
        try:
            proc = subprocess.run(
                [npx, "openapi-typescript", str(out_path.resolve()), "-o", str(target_ts)],
                cwd=web_dir,
                check=False,
            )
            if proc.returncode != 0:
                return proc.returncode
        finally:
            out_path.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
