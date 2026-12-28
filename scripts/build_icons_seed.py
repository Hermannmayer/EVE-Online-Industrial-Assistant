"""构建按 iconID 去重的 EVE 物品图标种子包（icons-seed.zip）。

产物结构：
- ``icons/{icon_id}.png``（约 3,371 张 64×64 PNG，总包体约 12–16 MB）
- ``type_to_icon.json``（``{"34": 399, ...}`` 物品 type_id -> icon_id 映射）
- ``icons_manifest.json``（构建时间、唯一图标数、覆盖物品数）
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import tempfile
import zipfile
from datetime import UTC, datetime
from pathlib import Path

import aiohttp

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

ESI_IMAGE_BASE = "https://images.evetech.net/types"
ICON_SIZE = 64
CONCURRENCY = 80
DEFAULT_OUTPUT = ROOT / "icons-seed.zip"


def _load_icon_groups() -> tuple[dict[str, int], dict[int, int]]:
    """从 SDE typeIDs.yaml 读取 (type_to_icon, {icon_id: representative_type_id})。"""
    from services.importers.sde_cache import ensure_sde_cache, load_yaml

    data = load_yaml("typeIDs.yaml")
    if not data:
        asyncio.run(ensure_sde_cache())
        data = load_yaml("typeIDs.yaml")
    if not data:
        raise RuntimeError("未找到 SDE 缓存 typeIDs.yaml，请先准备 SDE 数据")

    type_to_icon: dict[str, int] = {}
    icon_rep: dict[int, int] = {}
    for tid_raw, tdata in data.items():
        if not isinstance(tdata, dict):
            continue
        tid = int(tid_raw) if isinstance(tid_raw, str) else int(tid_raw)
        if tid < 178:
            continue
        icon_id = tdata.get("iconID") or (
            tdata.get("icon", {}).get("iconID") if isinstance(tdata.get("icon"), dict) else 0
        )
        if not icon_id or int(icon_id) <= 0:
            continue
        iid = int(icon_id)
        type_to_icon[str(tid)] = iid
        icon_rep.setdefault(iid, tid)
    return type_to_icon, icon_rep


async def _fetch_unique_icons(icon_rep: dict[int, int], out_dir: Path) -> set[int]:
    """按 iconID 并发下载每组唯一代表图标，返回成功下载的 icon_id 集合。"""
    sem = asyncio.Semaphore(CONCURRENCY)
    succeeded: set[int] = set()

    async def _one(session: aiohttp.ClientSession, iid: int, rep_tid: int) -> None:
        url = f"{ESI_IMAGE_BASE}/{rep_tid}/icon?size={ICON_SIZE}"
        async with sem:
            for _ in range(2):
                try:
                    async with session.get(url) as resp:
                        if resp.status == 200:
                            body = await resp.read()
                            if body[:8] == b"\x89PNG\r\n\x1a\n":
                                (out_dir / f"{iid}.png").write_bytes(body)
                                succeeded.add(iid)
                                return
                        if resp.status == 404:
                            return
                except (aiohttp.ClientError, TimeoutError, OSError):
                    await asyncio.sleep(0.3)

    timeout = aiohttp.ClientTimeout(total=20)
    connector = aiohttp.TCPConnector(limit=CONCURRENCY, limit_per_host=CONCURRENCY)
    headers = {"Accept": "image/png", "User-Agent": "EVE-Online-Industrial-Assistant-IconsBuilder/1.0"}
    async with aiohttp.ClientSession(trust_env=True, timeout=timeout, connector=connector, headers=headers) as session:
        await asyncio.gather(*(_one(session, iid, tid) for iid, tid in icon_rep.items()))
    return succeeded


def build_icons_seed(output: Path) -> dict[str, int]:
    """执行去重图标下载并打包为 icons-seed.zip。"""
    type_to_icon, icon_rep = _load_icon_groups()
    if len(icon_rep) < 100:
        raise RuntimeError(f"iconID 数量异常偏少: {len(icon_rep)}")

    with tempfile.TemporaryDirectory(prefix="eve-icons-build-") as temp_name:
        icons_dir = Path(temp_name) / "icons"
        icons_dir.mkdir(parents=True, exist_ok=True)
        succeeded = asyncio.run(_fetch_unique_icons(icon_rep, icons_dir))
        min_expected = max(100, int(len(icon_rep) * 0.85))
        if len(succeeded) < min_expected:
            raise RuntimeError(f"成功下载的唯一图标过少（低于阈值 {min_expected}）: {len(succeeded)}/{len(icon_rep)}")

        filtered_map = {tid: iid for tid, iid in type_to_icon.items() if iid in succeeded}
        manifest = {
            "built_at": datetime.now(UTC).isoformat(),
            "icon_size": ICON_SIZE,
            "unique_icons": len(succeeded),
            "covered_types": len(filtered_map),
        }

        output.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            zf.writestr("type_to_icon.json", json.dumps(filtered_map, separators=(",", ":")))
            zf.writestr("icons_manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False))
            for iid in sorted(succeeded):
                zf.write(icons_dir / f"{iid}.png", arcname=f"icons/{iid}.png")

    return {"unique_icons": len(succeeded), "covered_types": len(filtered_map)}


def main() -> None:
    parser = argparse.ArgumentParser(description="构建按 iconID 去重的 EVE 图标种子包")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="输出 icons-seed.zip 路径")
    args = parser.parse_args()
    stats = build_icons_seed(args.output.resolve())
    size_mb = args.output.stat().st_size / (1024 * 1024)
    print(
        f"[icons-seed] 构建完成: {args.output} ({size_mb:.2f} MB, "
        f"unique_icons={stats['unique_icons']}, covered_types={stats['covered_types']})"
    )


if __name__ == "__main__":
    main()
