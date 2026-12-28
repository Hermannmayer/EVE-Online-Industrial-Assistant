"""校验前端双语资源 key 完整性、静态 t() key 覆盖与前端 TSX 裸中文基线。"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
WEB_SRC = ROOT / "web" / "src"
LOCALES = WEB_SRC / "i18n" / "locales"
BASELINE_PATH = ROOT / "scripts" / "i18n_zh_baseline.json"
T_CALL = re.compile(r"""(?<![\w.])t\(\s*["']([^"']+)["']""")
ZH_CHAR = re.compile(r"[\u4e00-\u9fff]")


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


def strip_comments_preserve_strings(src: str) -> str:
    """用逐字符状态机剥离 /* ... */、{/* ... */} 与字符串字面量外的 // ...（不误截 https://）。"""
    out: list[str] = []
    i = 0
    n = len(src)
    state = "code"  # code | sq | dq | tpl | line | block
    while i < n:
        ch = src[i]
        nxt = src[i + 1] if i + 1 < n else ""
        if state == "code":
            if ch == "/" and nxt == "/":
                state = "line"
                i += 2
                continue
            if ch == "/" and nxt == "*":
                state = "block"
                i += 2
                continue
            if ch == "'":
                state = "sq"
                out.append(ch)
                i += 1
                continue
            if ch == '"':
                state = "dq"
                out.append(ch)
                i += 1
                continue
            if ch == "`":
                state = "tpl"
                out.append(ch)
                i += 1
                continue
            out.append(ch)
            i += 1
        elif state == "line":
            if ch == "\n":
                state = "code"
                out.append("\n")
            i += 1
        elif state == "block":
            if ch == "*" and nxt == "/":
                state = "code"
                i += 2
                continue
            if ch == "\n":
                out.append("\n")
            i += 1
        elif state == "sq":
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(nxt)
                i += 2
                continue
            if ch == "'":
                state = "code"
            i += 1
        elif state == "dq":
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(nxt)
                i += 2
                continue
            if ch == '"':
                state = "code"
            i += 1
        elif state == "tpl":
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(nxt)
                i += 2
                continue
            if ch == "`":
                state = "code"
            i += 1
    return "".join(out)


def scan_hardcoded_zh() -> dict[str, int]:
    """统计 web/src 下非测试/非 i18n/非 generated 的 .tsx 与 .ts 文件中去掉注释后的含中文行数。"""
    counts: dict[str, int] = {}
    for ext in ("*.tsx", "*.ts"):
        for path in sorted(WEB_SRC.rglob(ext)):
            rel = path.relative_to(ROOT).as_posix()
            if (
                "/i18n/" in rel
                or "/__tests__/" in rel
                or ".test." in rel
                or ".spec." in rel
                or rel.endswith(".generated.ts")
            ):
                continue
            cleaned = strip_comments_preserve_strings(path.read_text(encoding="utf-8", errors="ignore"))
            zh_lines = sum(1 for ln in cleaned.splitlines() if ZH_CHAR.search(ln))
            if zh_lines > 0:
                counts[rel] = zh_lines
    return dict(sorted(counts.items()))


def check_hardcoded_zh(update_baseline: bool) -> list[str]:
    """校验前端 TS/TSX 裸中文数量只减不增；update_baseline=True 时写入新基线。"""
    current = scan_hardcoded_zh()
    if update_baseline:
        BASELINE_PATH.write_text(json.dumps(current, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"Updated i18n zh baseline: {len(current)} files, {sum(current.values())} lines")
        return []
    if not BASELINE_PATH.exists():
        return [f"缺少基线文件: {BASELINE_PATH.relative_to(ROOT).as_posix()}"]
    baseline: dict[str, int] = json.loads(BASELINE_PATH.read_text(encoding="utf-8"))
    errors: list[str] = []
    for rel, count in sorted(current.items()):
        allowed = baseline.get(rel, 0)
        if count > allowed:
            if allowed == 0:
                errors.append(f"新增 TS/TSX 禁止硬编码中文: {rel} ({count} 行)")
            else:
                errors.append(f"TS/TSX 硬编码中文行数超出基线: {rel} ({count} > {allowed})")
    return errors


def main() -> int:
    """执行资源 key 对齐、源码引用检查与裸中文基线校验，存在问题返回 1。"""
    update_baseline = "--update-baseline" in sys.argv[1:]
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
    errors.extend(check_hardcoded_zh(update_baseline=update_baseline))
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    print(f"i18n OK: zh-CN {len(zh)} keys, en-US {len(en)} keys, source static usages {len(used)} keys")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
