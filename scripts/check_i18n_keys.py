"""校验前端双语资源 key 完整性，并检查源码中静态 t() key 在英文资源中是否存在。"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
WEB_SRC = ROOT / "web" / "src"
LOCALES = WEB_SRC / "i18n" / "locales"
T_CALL = re.compile(r"""(?<![\w.])t\(\s*["']([^"']+)["']""")


def flatten(data: dict[str, Any], prefix: str = "") -> dict[str, str]:
    """将嵌套 JSON 展平为点分 key 映射。"""
    out: dict[str, str] = {}
    for key, value in data.items():
        full = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict):
            out.update(flatten(value, full))
        else:
            out[full] = str(value)
    return out


def main() -> int:
    """执行资源 key 对齐与源码引用检查，存在问题返回 1。"""
    zh: dict[str, str] = {}
    en: dict[str, str] = {}
    for path in sorted(LOCALES.glob("*-zh-CN.json")):
        zh.update(flatten(json.loads(path.read_text(encoding="utf-8"))))
    for path in sorted(LOCALES.glob("*-en-US.json")):
        en.update(flatten(json.loads(path.read_text(encoding="utf-8"))))
    zh.update(flatten(json.loads((LOCALES / "zh-CN.json").read_text(encoding="utf-8"))))
    en.update(flatten(json.loads((LOCALES / "en-US.json").read_text(encoding="utf-8"))))
    errors: list[str] = []
    for key in sorted(set(zh) - set(en)):
        errors.append(f"en-US 缺少 key: {key}")
    for key in sorted(set(en) - set(zh)):
        errors.append(f"zh-CN 缺少 key: {key}")
    for key, value in en.items():
        if not value.strip():
            errors.append(f"en-US 空值: {key}")
    used: dict[str, set[str]] = {}
    for path in sorted(WEB_SRC.rglob("*")):
        if path.suffix not in {".ts", ".tsx"}:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for key in T_CALL.findall(text):
            used.setdefault(key, set()).add(path.relative_to(ROOT).as_posix())
    for key in sorted(set(used) - set(en)):
        errors.append(f"源码引用但 en-US 缺失: {key} ({', '.join(sorted(used[key]))})")
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    print(f"i18n OK: zh-CN {len(zh)} keys, en-US {len(en)} keys, source static usages {len(used)} keys")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
