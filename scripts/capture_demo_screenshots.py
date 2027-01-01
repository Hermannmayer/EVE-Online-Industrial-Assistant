"""基于演示数据与 Playwright 的中英文高清界面自动截图脚本。"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _run_capture(theme: str, lang: str, out_dir: Path) -> int:
    """运行单组主题与语言的高清截图任务。"""
    env = os.environ.copy()
    env["CAPTURE_SHOTS"] = "1"
    env["SHOT_THEME"] = theme
    env["SHOT_LANG"] = lang
    env["EVE_DEMO_LANG"] = lang
    env["E2E_PORT"] = "18766" if lang == "en-US" else "18765"
    env["SHOT_OUT"] = str(out_dir.resolve())

    npx = shutil.which("npx") or "npx"
    proc = subprocess.run(
        [npx, "playwright", "test", "e2e/capture-screenshots.spec.ts"],
        cwd=ROOT / "web",
        env=env,
        check=False,
    )
    return proc.returncode


def main(argv: list[str] | None = None) -> int:
    """命令行入口：支持指定 --theme、--lang、--out（或 --both 一次截取中英双语）。"""
    parser = argparse.ArgumentParser(description="自动截取演示数据界面高清截图")
    parser.add_argument("--theme", choices=("dark", "light"), default="dark", help="界面主题")
    parser.add_argument("--lang", choices=("zh-CN", "en-US"), default="zh-CN", help="界面语言")
    parser.add_argument("--out", default=None, help="自定义输出目录")
    parser.add_argument("--both", action="store_true", help="一次截取中文与英文两套截图")
    args = parser.parse_args(argv)

    if args.both:
        rc_zh = _run_capture(args.theme, "zh-CN", ROOT / "docs" / "public" / "screenshots")
        if rc_zh != 0:
            return rc_zh
        return _run_capture(args.theme, "en-US", ROOT / "docs" / "public" / "screenshots" / "en")

    default_out = (
        ROOT / "docs" / "public" / "screenshots" / "en"
        if args.lang == "en-US"
        else ROOT / "docs" / "public" / "screenshots"
    )
    out_dir = Path(args.out) if args.out else default_out
    return _run_capture(args.theme, args.lang, out_dir)


if __name__ == "__main__":
    raise SystemExit(main())
