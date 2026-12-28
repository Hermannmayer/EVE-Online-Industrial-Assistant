"""导出 FastAPI OpenAPI Schema 为临时 JSON，供前端生成 TypeScript 类型。"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from api.app import create_app  # noqa: E402


def main() -> int:
    """将 create_app().openapi() 写入命令行参数指定的路径（默认 web/.openapi.tmp.json）。"""
    out_path = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "web" / ".openapi.tmp.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    schema = create_app().openapi()
    out_path.write_text(json.dumps(schema, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
