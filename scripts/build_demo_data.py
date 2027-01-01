"""构建完全合成的演示数据集薄入口（实现已拆至 scripts/demo_data/）。"""

from __future__ import annotations

import argparse
import random
import shutil
import sqlite3
import sys
from datetime import date
from pathlib import Path

from demo_data.common import (
    _MARKER_FILE,
    _SOURCE_USER_ROWS_READ,
    DEMO_ROOT,
    MINERAL_TYPES,
    OUTLIER_BUY_VOLUME,
    OUTLIER_SELL_VOLUME,
    SEED,
    SOURCE_DATA_DIR,
    SOURCE_DB_DIR,
    SOURCE_ROOT,
    THICK_SELL_VOLUME,
    DemoPrices,
    _connect_demo_ref,
    _set_user_version,
    pick_demo_items,
)
from demo_data.market import _expected_version, build_market_db
from demo_data.self_check import (
    run_self_check,
)
from demo_data.user import build_data_dir, build_items_db, build_user_db, copy_icons

#  12. main
# ════════════════════════════════════════════════════════════════


def _guard_demo_root() -> None:
    """拒绝把演示数据写进真实仓库 / 真实 database / 真实 data 目录。"""
    root_str = str(DEMO_ROOT)
    if DEMO_ROOT == SOURCE_ROOT or SOURCE_ROOT in DEMO_ROOT.parents:
        raise SystemExit(f"[中止] 演示根不能落在项目仓库内：{root_str}")
    if DEMO_ROOT == SOURCE_DB_DIR or SOURCE_DB_DIR in DEMO_ROOT.parents:
        raise SystemExit(f"[中止] 演示根不能落在真实 database/ 内：{root_str}")
    if DEMO_ROOT == SOURCE_DATA_DIR or SOURCE_DATA_DIR in DEMO_ROOT.parents:
        raise SystemExit(f"[中止] 演示根不能落在真实 data/ 内：{root_str}")
    for name in ("reference.db", "blueprint.db", "user.db", "market.db"):
        if not (SOURCE_DB_DIR / name).exists():
            raise SystemExit(f"[中止] 缺少公共 schema 来源库：{SOURCE_DB_DIR / name}")

    # 应用侧派生路径也必须落在演示根里 —— 外壳/服务会写 settings.json、
    # mfg_browser_settings.json 这类运行时文件；一旦 `EVE_ASSISTANT_APP_ROOT`
    # 没生效（或晚于 `import core.paths` 设置），它们会写进**真实仓库**的 data/，
    # 把那台机器的角色名/筛选条件带进工作区（公开仓库里就是泄露）。
    # 这里做一次硬断言，宁可当场中止也不要写出真实账号数据。
    from core.paths import app_root, data_dir, icon_cache_dir

    for label, got, want in (
        ("app_root", Path(app_root()), DEMO_ROOT),
        ("data_dir", Path(data_dir()), DEMO_ROOT / "data"),
        ("icon_cache_dir", Path(icon_cache_dir()), DEMO_ROOT / "data" / "caches" / "icons"),
    ):
        if got.resolve() != want.resolve():
            raise SystemExit(f"[中止] 应用侧 {label} 指向 {got}，不是演示根 {want}；拒绝继续写盘")


def main() -> int:
    parser = argparse.ArgumentParser(description="构建完全合成的演示数据集（公开 README 截图用，零账号数据）")
    parser.add_argument("--root", default=str(DEMO_ROOT), help="演示根目录（默认 %%TEMP%%/eve-demo-root）")
    parser.add_argument("--source-root", default=str(SOURCE_ROOT), help="公共 schema/SDE 来源（默认本仓库）")
    parser.add_argument("--lang", choices=("zh-CN", "en-US"), default="zh-CN", help="演示数据语言")
    parser.add_argument("--anchor-date", default="", help="数据锚定日期 YYYY-MM-DD（默认今天）；用于复现同一份数据")
    parser.add_argument("--check-only", action="store_true", help="只跑自检，不重建数据")
    args = parser.parse_args()

    if Path(args.root).resolve() != DEMO_ROOT:
        raise SystemExit("[中止] --root 必须与预解析结果一致（脚本在 import 前就要定根目录）")

    _guard_demo_root()
    anchor = date.fromisoformat(args.anchor_date) if args.anchor_date else date.today()
    rng = random.Random(SEED + anchor.toordinal())

    market: dict = {}
    stats_meta: dict = {}

    if not args.check_only:
        print(f"[演示] 演示根 {DEMO_ROOT}")
        print(f"[演示] 来源   {SOURCE_ROOT}（只用它的公共 SDE 派生库与 sqlite_master DDL）")
        (DEMO_ROOT / "database").mkdir(parents=True, exist_ok=True)
        (DEMO_ROOT / "data" / "caches" / "icons").mkdir(parents=True, exist_ok=True)
        (DEMO_ROOT / _MARKER_FILE).write_text(
            "本目录由 scripts/build_demo_data.py 生成：全部为合成演示数据，"
            "人物/机库/军团名均为虚构，与任何真实 EVE 账号无关。\n",
            encoding="utf-8",
        )

        # ① 公共 SDE 派生库：整文件复制（不含用户数据）
        for name in ("reference.db", "blueprint.db"):
            shutil.copy2(SOURCE_DB_DIR / name, DEMO_ROOT / "database" / name)
        _set_user_version(DEMO_ROOT / "database" / "reference.db", _expected_version("ref"))
        _set_user_version(DEMO_ROOT / "database" / "blueprint.db", _expected_version("bp"))
        print("[演示] 已复制公共 SDE 派生库 reference.db / blueprint.db")

        # ② 旧 items.db：只建表，不写数据
        tables = build_items_db()
        print(f"[演示] items.db 已建 {tables} 张表（无数据行）")

        conn_ref = _connect_demo_ref()
        try:
            items = pick_demo_items(conn_ref)
            print(
                f"[演示] 选取：可制造品 {len(items['products'])} / 反应产物 {len(items['reactions'])} / "
                f"材料 {len(items['materials'])} / 指数篮子样本 {len(items['index_sample'])} / 矿石 {len(items['ores'])}"
            )
            prices = DemoPrices(conn_ref, items, rng)
            market = build_market_db(conn_ref, items, prices, rng, anchor)
            print(
                f"[演示] market.db 完成（离群价 type={market['outlier_type']}，厚盘对照 type={market['thick_type']}）"
            )
            user_stats = build_user_db(conn_ref, items, prices, market, rng, anchor)
            print(f"[演示] user.db 完成：{user_stats}")
        finally:
            conn_ref.close()

        stats_meta = build_data_dir(anchor, market)
        icon_ids = sorted(
            {int(market["outlier_type"]), int(market["thick_type"])}
            | set(MINERAL_TYPES)
            | {int(t) for t in market["history_types"]}
        )
        copied = copy_icons(icon_ids)
        print(f"[演示] 图标复制 {copied} 个（只复制用到的，不整目录拷）")

    if args.check_only:
        market = _recover_market_meta()
    rc = int(run_self_check(market, stats_meta))
    print(f"[红线] 对真实 user.db 执行的数据行查询：{_SOURCE_USER_ROWS_READ} 次（只查过 sqlite_master 拿 DDL）")

    return rc


def _recover_market_meta() -> dict:
    """`--check-only` 时从演示库里把「离群/厚盘 type」找回来（不重跑生成）。

    判据用生成时那三个盘口量常量（`OUTLIER_SELL_VOLUME` / `OUTLIER_BUY_VOLUME` /
    `THICK_SELL_VOLUME`）—— 不能用「卖量最大/最小」这类相对判据：随机生成的正常
    挂单量最大可以到 9 万，会把对照行认错。
    """
    conn = sqlite3.connect(f"file:{(DEMO_ROOT / 'database' / 'market.db').as_posix()}?mode=ro", uri=True)
    try:
        outlier = conn.execute(
            "SELECT type_id FROM market_prices WHERE region_id = 10000002 "
            "AND sell_volume = ? AND buy_volume = ? ORDER BY type_id LIMIT 1",
            (OUTLIER_SELL_VOLUME, OUTLIER_BUY_VOLUME),
        ).fetchone()
        thick = conn.execute(
            "SELECT type_id FROM market_prices WHERE region_id = 10000002 AND sell_volume = ? ORDER BY type_id LIMIT 1",
            (THICK_SELL_VOLUME,),
        ).fetchone()
    finally:
        conn.close()
    return {"outlier_type": int(outlier[0]) if outlier else 0, "thick_type": int(thick[0]) if thick else 0}


if __name__ == "__main__":
    sys.exit(main())
