"""从 CHANGELOG.md 抽出某个版本段 → 写进文件（GitHub Release 说明用）。

**为什么需要它**：`release.yml` 有两条发版路径 ——
- PSR 正常发版：Release 由 PSR 创建，说明就是它刚写进 CHANGELOG 的那一段；
- 「手改版本号的小版本」（PSR 判定无需发版，回退用 `core/version.py` 的版本打包）：
  Release 由 `action-gh-release` 创建，而它**没有 body 时会拿提交信息当说明** ——
  2026-10-06 实测把整段提交正文（异动榜那份长文）贴上了 Release 页面。
所以回退那条路径要显式给它一段说明：本脚本从 CHANGELOG 抽出 `## v{version}` 那一段。

用法（CI：`uv run python scripts/release_notes.py "$VER" release_notes.md`）：
    python scripts/release_notes.py 0.26.1 release_notes.md

找不到该版本段 → 退出码 1（宁可让步骤红，也不要静默贴一段错说明）。
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

CHANGELOG = Path(__file__).resolve().parent.parent / "CHANGELOG.md"

INSTALL_GUIDE = """
---

### 下载与开箱安装（Windows 10/11 x64）

- **推荐下载**：`EVE-Industrial-Assistant-{version}-x64.exe`（Inno Setup 安装器，支持自定义安装目录，原位覆盖升级，卸载默认保留用户数据）。
- **便携免安装版**：`EVE-Industrial-Assistant-{version}-x64-portable.zip`（解压后直接运行 `EVE Industrial Assistant.exe`，适合不想走安装向导的玩家）。
- **内置运行环境**：已内嵌 Python Sidecar 与前端界面，无需手动安装 Python / Node.js / uv。
- **未签名提示**：当前构建尚无官方代码签名证书（详见 `CODE_SIGNING_POLICY.md`）。Windows SmartScreen 若弹出提示，确认来源为本仓库 GitHub Releases 后点击「更多信息 → 仍要运行」。
- **完整性校验**：下载后可执行 `Get-FileHash .\\EVE-Industrial-Assistant-{version}-x64.exe -Algorithm SHA256` 与附件 `SHA256SUMS.txt` 核对。
- **首次启动**：按应用内初始化向导拉取 SDE 与市场基础数据后即可使用；所有业务数据仅保存在本机。
"""


def extract_section(version: str, text: str) -> str:
    """取出 `## v{version}` 到下一个 `## v` 之间的内容（含标题行）。"""
    match = re.search(rf"^## v{re.escape(version)}\b.*?(?=^## v|\Z)", text, re.M | re.S)
    return match.group(0).rstrip() + "\n" if match else ""


def main(argv: list[str]) -> int:
    if len(argv) not in (3, 4):
        print(__doc__)
        return 2
    version, out_path = argv[1], Path(argv[2])
    include_guide = "--no-install-guide" not in argv[3:]
    section = extract_section(version, CHANGELOG.read_text(encoding="utf-8"))
    if not section:
        print(f"CHANGELOG.md 里找不到 v{version} 段", file=sys.stderr)
        return 1
    content = section + (INSTALL_GUIDE.format(version=version) if include_guide else "")
    out_path.write_text(content, encoding="utf-8")
    print(f"v{version} 的说明已写入 {out_path}（{len(content)} 字符）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
