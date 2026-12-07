"""导出 v1 Python 领域函数的输入输出黄金向量（JSON），供 v2 C# 侧做数据驱动对拍。

只读调用 v1 `domain/` 里的纯函数：不修改任何 v1 源码，也不做任何断言 ——
本工具的输出只是「当前实现事实」的快照，判定由消费方（C# 对拍测试）完成。
用法、输出位置与消费方式见同目录 README.md。
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from domain import blueprint_sync, formulas, market_depth, research, research_value, rigs  # noqa: E402

_DEFAULT_OUTPUT = Path(__file__).resolve().parent / "golden.json"

#: 被测函数表：键即用例里的 `function` 字段，也是 C# 侧方法名。
FUNCTIONS: dict[str, Callable[..., Any]] = {
    # domain/formulas.py
    "calc_material_per_run": formulas.calc_material_per_run,
    "calc_material_for_runs": formulas.calc_material_for_runs,
    "material_total_for_runs": formulas.material_total_for_runs,
    "calc_eiv": formulas.calc_eiv,
    "calc_job_cost_fees": formulas.calc_job_cost_fees,
    "calc_production_time": formulas.calc_production_time,
    # domain/research.py
    "invention_probability": research.invention_probability,
    "invention_output_runs": research.invention_output_runs,
    "invention_output_me_te": research.invention_output_me_te,
    "invention_attempts": research.invention_attempts,
    "copy_job_runs": research.copy_job_runs,
    "science_job_time": research.science_job_time,
    "research_level_time_seconds": research.research_level_time_seconds,
    # domain/research_value.py
    "me_saving": research_value.me_saving,
    "research_steps": research_value.research_steps,
    "best_target": research_value.best_target,
    # domain/market_depth.py
    "depth_price": market_depth.depth_price,
    "sell_price_reliable": market_depth.sell_price_reliable,
    # domain/rigs.py
    "rig_category_for_product": rigs.rig_category_for_product,
    "rig_category_applies": rigs.rig_category_applies,
    # domain/blueprint_sync.py
    "group_key": blueprint_sync.group_key,
    "normalize_clipboard_attr": blueprint_sync.normalize_clipboard_attr,
    "plan_group_sync": blueprint_sync.plan_group_sync,
    "target_units": blueprint_sync.target_units,
}

#: 返回值是 tuple 的函数（JSON 落成数组，按位置消费）。
_TUPLE_RESULT_FUNCTIONS = frozenset({"group_key", "normalize_clipboard_attr", "invention_output_me_te"})

#: 参数里带 Decryptor 对象的函数（args 里写 type_id，实参时还原成 DATACLASS）。
_DECRYPTOR_ARG_FUNCTIONS = frozenset({"invention_output_runs", "invention_output_me_te"})

_case_counters: dict[str, int] = {}


# ═══════════════════════════════════════════════════════════
#  实参还原：args 是 JSON 形态，必须还原成被测函数真正的入参形态
# ═══════════════════════════════════════════════════════════


def _as_decryptor(value: Any) -> Any:
    """`args["decryptor"]` → Decryptor 实例。

    None / 未知 type_id → None（与 `research.get_decryptor` 口径一致）；
    非 int（如字符串 "34201"）原样透传，用来记录「传错类型」的真实抛错。
    """
    if isinstance(value, int) and not isinstance(value, bool):
        return research.DECRYPTORS.get(value)
    return value


def _as_step(payload: dict[str, Any]) -> research_value.ResearchStep:
    """用例里 `steps` 的 dict → ResearchStep（`worth_it` 是计算属性，不参与构造）。"""
    return research_value.ResearchStep(
        level=int(payload["level"]),
        saved_qty=int(payload["saved_qty"]),
        saved_isk=payload["saved_isk"],
        isk_per_hour=payload["isk_per_hour"],
    )


def _coerce_kwargs(function: str, args: dict[str, Any]) -> dict[str, Any]:
    """JSON 形态的 args → 可直接 `fn(**kwargs)` 的实参。"""
    kwargs = dict(args)
    if function in _DECRYPTOR_ARG_FUNCTIONS:
        kwargs["decryptor"] = _as_decryptor(kwargs.get("decryptor"))
    elif function == "depth_price":
        kwargs["levels"] = [tuple(level) for level in kwargs.get("levels") or ()]
    elif function == "best_target":
        kwargs["steps"] = [_as_step(step) for step in kwargs.get("steps") or ()]
    return kwargs


# ═══════════════════════════════════════════════════════════
#  结果编码：把返回值转成 JSON 可表示形态，并标注返回类型
# ═══════════════════════════════════════════════════════════


def _step_payload(step: Any) -> dict[str, Any]:
    """ResearchStep → dict（含 `worth_it` 这个计算属性，C# 侧要一并复刻）。"""
    return {
        "level": step.level,
        "saved_qty": step.saved_qty,
        "saved_isk": step.saved_isk,
        "isk_per_hour": step.isk_per_hour,
        "worth_it": step.worth_it,
    }


def _kind_of(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int):
        return "int"
    if isinstance(value, float):
        return "float"
    if isinstance(value, str):
        return "str"
    if isinstance(value, dict):
        return "dict"
    if isinstance(value, (list, tuple)):
        return "list"
    return type(value).__name__


def _encode_result(function: str, result: Any) -> tuple[Any, str]:
    """返回值 → (JSON 值, result_kind)。"""
    if function == "research_steps":
        return [_step_payload(step) for step in result], "tuple[ResearchStep]"
    if function in _TUPLE_RESULT_FUNCTIONS:
        return list(result), "tuple"
    return result, _kind_of(result)


# ═══════════════════════════════════════════════════════════
#  单条用例
# ═══════════════════════════════════════════════════════════


#: 已收集的用例（按导出顺序）。
_CASES: list[dict[str, Any]] = []

#: 每个函数已生成多少条，用于生成稳定 id。
_case_counters: dict[str, int] = {}


def _run(function: str, args: dict[str, Any], note: str) -> dict[str, Any]:
    """跑一条用例：抛异常同样落库，绝不向外冒泡（单条失败不能中断整份导出）。"""
    ordinal = _case_counters.get(function, 0) + 1
    _case_counters[function] = ordinal
    case: dict[str, Any] = {
        "id": f"{function}#{ordinal:03d}",
        "function": function,
        "args": args,
    }
    try:
        result = FUNCTIONS[function](**_coerce_kwargs(function, args))
    except Exception as exc:  # 记录「哪些输入会抛」本身就是导出目标，异常不能中断整份导出
        case["expected"] = None
        case["result_kind"] = "error"
        case["error"] = f"{type(exc).__name__}: {exc}"
        case["note"] = note
        _CASES.append(case)
        return case
    expected, kind = _encode_result(function, result)
    case["expected"] = expected
    case["result_kind"] = kind
    case["note"] = note
    _CASES.append(case)
    return case


# ═══════════════════════════════════════════════════════════
#  用例定义
#
#  每个函数都覆盖：0 / 负数 / 极大值 / None / 空集合 / 整数边界 / 典型游戏值。
#  期望值一律不写死 —— 由被测函数现场求值，避免导出器自身成为第二套实现。
# ═══════════════════════════════════════════════════════════


def _cases_formulas() -> None:
    """domain/formulas.py：材料、安装费、生产时间。"""
    def per_run(qty: Any, waste: Any, me: Any, saving: Any, note: str) -> None:
        _run(
            "calc_material_per_run",
            {"db_qty": qty, "wastefactor": waste, "me_level": me, "structure_mat_saving": saving},
            note,
        )

    def for_runs(qty: Any, waste: Any, me: Any, runs: Any, saving: Any, note: str) -> None:
        _run(
            "calc_material_for_runs",
            {
                "db_qty": qty,
                "wastefactor": waste,
                "me_level": me,
                "runs": runs,
                "structure_mat_saving": saving,
            },
            note,
        )

    # ── calc_material_per_run ──
    per_run(24000, 10, 0, 1.0, "金标准 · Bantam 三钛合金 ME0 单轮")
    per_run(24000, 10, 10, 1.0, "金标准 · Bantam 三钛合金 ME10 单轮")
    per_run(1875, 10, 10, 1.0, "金标准 · Bantam 类银超金属 ME10（1875×0.9=1687.5→1688）")
    per_run(375, 10, 10, 1.0, "金标准 · Bantam 异构核素 ME10（375×0.9=337.5→338）")
    per_run(100, 10, 5, 1.0, "wastefactor 不参与计算：ME5 → 95")
    per_run(100, 2, 5, 1.0, "wastefactor=2 不得改变结果（兼容参数已死）")
    per_run(1, 10, 0, 1.0, "单件材料 ME0：恒为 1")
    per_run(1, 10, 10, 1.0, "单件材料 ME10：本函数不豁免，ceil(1×0.9)=1")
    per_run(1000, 10, 99, 1.0, "ME 超上限：按 10 钳制 → 900")
    per_run(1000, 10, -5, 1.0, "ME 负数：按 0 钳制 → 1000")
    per_run(0, 10, 0, 1.0, "db_qty=0：0 个材料")
    per_run(-5, 10, 0, 1.0, "db_qty 负数：无防护，返回负数（对拍必须复刻）")
    per_run(100, 10, 0, 0.5, "结构减免 0.5：ceil(100×1.0×0.5)=50")
    per_run(1, 10, 0, 0.5, "结构减免把单件压到 0.5 → ceil=1")
    per_run(10**18, 10, 0, 1.0, "极大值 1e18：整数边界不应溢出")
    per_run(10**18, 10, 10, 1.0, "极大值 1e18 + ME10")
    per_run("100", 10, 0, 1.0, "db_qty 传字符串：预期抛 TypeError")
    per_run(None, 10, 0, 1.0, "db_qty=None：预期抛 TypeError")
    per_run(100, 10, None, 1.0, "me_level=None：预期抛 TypeError")

    # ── calc_material_for_runs ──
    for_runs(1875, 10, 10, 10, 1.0, "判别性锚点：整批取整 16875（逐轮口径会要 16880）")
    for_runs(375, 10, 10, 10, 1.0, "判别性锚点：3375 vs 逐轮 3380")
    for_runs(1, 10, 10, 10, 1.0, "单件豁免：基础量 1 × 10 轮 = 10，不减 ME")
    for_runs(1, 10, 10, 2510, 1.0, "单件豁免 + 大作业数：2510 而不是 2259")
    for_runs(1, 10, 0, 3, 1.0, "单件豁免 ME0：3")
    for_runs(2, 10, 10, 10, 1.0, "非单件料：ceil(2×10×0.9)=18")
    for_runs(100, 10, 10, 10, 1.0, "ME10 十轮：900")
    for_runs(22, 10, 10, 2510, 1.0, "实机回归：基础量 22、2510 次作业 → 49698")
    for_runs(7, 10, 10, 2510, 1.0, "实机回归：基础量 7 → 15813")
    for_runs(2, 10, 10, 2510, 1.0, "实机回归：基础量 2 → 4518")
    for_runs(0, 10, 0, 10, 1.0, "db_qty=0：直接返回 0")
    for_runs(-1, 10, 0, 10, 1.0, "db_qty 负数：直接返回 0（有防护）")
    for_runs(100, 10, 0, 0, 1.0, "runs=0：按 1 轮兜底")
    for_runs(100, 10, 0, -3, 1.0, "runs 负数：按 1 轮兜底")
    for_runs(100, 10, -5, 10, 1.0, "ME 负数：按 0 钳制 → 1000")
    for_runs(100, 10, 99, 10, 1.0, "ME 超上限：按 10 钳制 → 900")
    for_runs(1000, 10, 10, 100000, 1.0, "极大作业数 10 万轮 × 1000 基础量")
    for_runs(100, 10, 0, 10, 0.5, "结构减免作用在整批：500")
    for_runs(100, 10, 10, 10, 0.5, "结构减免 + ME10：450")
    for_runs(None, 10, 0, 10, 1.0, "db_qty=None：预期抛 TypeError")
    for_runs(100, 10, 10.5, 10, 1.0, "me_level 浮点：min/max 后仍为浮点 → 预期抛 TypeError")

    # ── material_total_for_runs ──
    runs_in_game = 502 * 5  # 用户实机那一单：runs × parallels
    _run(
        "material_total_for_runs",
        {"material": {"base_qty": 22, "wastefactor": 10}, "total_runs": runs_in_game, "me_level": 10},
        "实机回归：基础量 22、2510 次作业 → 49698（逐轮口径要 50200）",
    )
    _run(
        "material_total_for_runs",
        {"material": {"base_qty": 7, "wastefactor": 10}, "total_runs": runs_in_game, "me_level": 10},
        "实机回归：基础量 7 → 15813",
    )
    _run(
        "material_total_for_runs",
        {"material": {"base_qty": 2, "wastefactor": 10}, "total_runs": runs_in_game, "me_level": 10},
        "实机回归：基础量 2 → 4518",
    )
    _run(
        "material_total_for_runs",
        {"material": {"base_qty": 1, "wastefactor": 10}, "total_runs": 2510, "me_level": 10},
        "单件豁免经薄封装：2510 而不是 ceil(2510×0.9)=2259",
    )
    for sde_qty in (1, 2, 7, 22, 375, 1875, 24000):
        _run(
            "material_total_for_runs",
            {"material": {"base_qty": sde_qty, "wastefactor": 10}, "total_runs": 1, "me_level": 10},
            f"单轮时两口径必须相等：base_qty={sde_qty}",
        )
    _run(
        "material_total_for_runs",
        {"material": {"base_qty": 100, "wastefactor": 10}, "total_runs": 10, "me_level": 10},
        "结构减免与 ME 同一个 ceil：450",
    )
    _run(
        "material_total_for_runs",
        {"material": {"base_qty": 100, "wastefactor": 10}, "total_runs": 10, "me_level": 10, "structure_mat_saving": 0.5},
        "结构减免 0.5 经薄封装：450",
    )
    _run(
        "material_total_for_runs",
        {"material": {"base_qty": 0, "wastefactor": 10}, "total_runs": 10},
        "base_qty=0：返回 0",
    )
    _run(
        "material_total_for_runs",
        {"material": {"base_qty": -5, "wastefactor": 10}, "total_runs": 10},
        "base_qty 负数：返回 0（有防护）",
    )
    _run(
        "material_total_for_runs",
        {"material": {"wastefactor": 10}, "total_runs": 10},
        "缺 base_qty：返回 0",
    )
    _run("material_total_for_runs", {"material": {}, "total_runs": 10}, "空 dict：返回 0")
    _run(
        "material_total_for_runs",
        {"material": {"base_qty": 0, "wastefactor": 0}, "total_runs": 10},
        "wastefactor=0 走 or 兜底（10）：与 base_qty=0 一起返回 0",
    )
    _run(
        "material_total_for_runs",
        {"material": {"base_qty": 100, "wastefactor": 10}, "total_runs": 0, "me_level": 10},
        "total_runs=0：按 1 轮兜底 → 90",
    )
    _run(
        "material_total_for_runs",
        {"material": {"base_qty": 100, "wastefactor": 10}, "total_runs": -5, "me_level": 10},
        "total_runs 负数：按 1 轮兜底 → 90",
    )
    _run("material_total_for_runs", {"material": None, "total_runs": 10}, "material=None：预期抛 TypeError")

    # ── calc_eiv ──
    _run("calc_eiv", {"materials": []}, "空材料表：EIV=0")
    _run("calc_eiv", {"materials": [[1, 1000.0]]}, "单材料：1×1000")
    _run(
        "calc_eiv",
        {"materials": [[24000, 5.0], [4500, 12.0], [1875, 40.0], [375, 120.0]]},
        "金标准 Bantam 四种矿物（ME0 数量 × adjusted_price）",
    )
    _run("calc_eiv", {"materials": [[0, 5.0], [100, 0.0]]}, "零数量 / 零单价：EIV=0")
    _run("calc_eiv", {"materials": [[-10, 5.0]]}, "负数量：EIV 为负（无防护）")
    _run("calc_eiv", {"materials": [[10, -5.0]]}, "负单价：EIV 为负（无防护）")
    _run("calc_eiv", {"materials": [[10**9, 10**9]]}, "极大值：1e9 × 1e9 = 1e18（float 精度损失）")
    _run("calc_eiv", {"materials": [[10, 0.1], [20, 0.2], [30, 0.3]]}, "浮点累加误差：0.1/0.2/0.3 各乘系数后求和")
    _run("calc_eiv", {"materials": None}, "materials=None：预期抛 TypeError")

    # ── calc_job_cost_fees ──
    _run("calc_job_cost_fees", {"eiv": 100_000_000.0, "sci": 0.05}, "典型：EIV 1 亿、SCI 5%、NPC 站")
    _run("calc_job_cost_fees", {"eiv": 1_000_000_000.0, "sci": 0.1}, "典型：EIV 10 亿、SCI 10%")
    _run("calc_job_cost_fees", {"eiv": 0.0, "sci": 0.05}, "EIV=0：所有费用 0")
    _run("calc_job_cost_fees", {"eiv": -1000.0, "sci": 0.05}, "EIV 负数：各项费用均为负（无防护）")
    _run("calc_job_cost_fees", {"eiv": 1000.0, "sci": 0.05, "alpha_tax": 0.0025}, "Alpha 税：alpha_tax>0 才计入")
    _run("calc_job_cost_fees", {"eiv": 1000.0, "sci": 0.05, "alpha_tax": -0.5}, "alpha_tax 负数：按 0 处理（>0 才计）")
    _run(
        "calc_job_cost_fees",
        {"eiv": 1000.0, "sci": 0.05, "structure_mult": 0.5, "facility_tax": 0.0, "scc": 0.0},
        "结构系数 0.5、税率与 SCC 归零",
    )
    _run(
        "calc_job_cost_fees",
        {"eiv": 1234.5678, "sci": 0.0321},
        "舍入口径：各项 round(x, 2)",
    )
    _run(
        "calc_job_cost_fees",
        {"eiv": 1_000_000_000_000.0, "sci": 0.05},
        "极大 EIV 1e12",
    )
    _run("calc_job_cost_fees", {"eiv": None, "sci": 0.05}, "eiv=None：预期抛 TypeError")

    # ── calc_production_time ──
    _run(
        "calc_production_time",
        {
            "base_time": 36000,
            "industry_skill": 5,
            "adv_industry_skill": 5,
            "te_level": 0,
            "structure_time_mod": 1.0,
            "required_skill_levels": [],
        },
        "金标准 bp40751：只剩 0.8×0.85 → 24480",
    )
    _run(
        "calc_production_time",
        {
            "base_time": 40500,
            "industry_skill": 5,
            "adv_industry_skill": 5,
            "te_level": 20,
            "structure_time_mod": 1.0,
            "required_skill_levels": [],
        },
        "金标准 bp59171：再乘 TE20 的 0.8 → 22032",
    )
    _run(
        "calc_production_time",
        {
            "base_time": 1000,
            "industry_skill": 0,
            "adv_industry_skill": 0,
            "te_level": 0,
            "structure_time_mod": 1.0,
            "required_skill_levels": [5],
        },
        "金标准：带 1982 属性的技能 L5 → 950",
    )
    _run("calc_production_time", {"base_time": 3600}, "缺技能默认 0 级：3600（不得默认满级）")
    _run(
        "calc_production_time",
        {"base_time": 3600, "industry_skill": 0, "adv_industry_skill": 0},
        "显式 0/0：仍为 3600",
    )
    _run(
        "calc_production_time",
        {
            "base_time": 24000,
            "industry_skill": 5,
            "adv_industry_skill": 5,
            "te_level": 10,
            "structure_time_mod": 0.8,
            "required_skill_levels": [5, 5, 5],
        },
        "满配：0.8×0.85×0.95³×0.9×0.8",
    )
    _run("calc_production_time", {"base_time": 0}, "base_time=0：0")
    _run("calc_production_time", {"base_time": -3600}, "base_time 负数：返回负数（无防护）")
    _run(
        "calc_production_time",
        {"base_time": 3600, "industry_skill": -3, "adv_industry_skill": -3, "te_level": -5},
        "技能/TE 负数：一律按 0 处理 → 3600",
    )
    _run(
        "calc_production_time",
        {
            "base_time": 3600,
            "industry_skill": 99,
            "adv_industry_skill": 99,
            "te_level": 99,
            "structure_time_mod": 1.0,
            "required_skill_levels": None,
        },
        "技能与 TE 超上限：不钳制（industry 99 → 0.8-4×99），TE99 可变负",
    )
    _run(
        "calc_production_time",
        {"base_time": 3600, "required_skill_levels": [9]},
        "蓝图技能等级超 5：按 5 钳制 → 3420",
    )
    _run(
        "calc_production_time",
        {"base_time": 3600, "required_skill_levels": [-2]},
        "蓝图技能等级负数：按 0 钳制 → 3600",
    )
    _run("calc_production_time", {"base_time": 10**12}, "极大 base_time 1e12")
    _run("calc_production_time", {"base_time": None}, "base_time=None：预期抛 TypeError")

def _cases_research() -> None:
    """domain/research.py：发明、拷贝、科学作业时长、研究时长。"""
    random_attrs = {
        "type_id": "随机属性",
        "name": "自定义解码器",
        "prob_mult": 1.0,
        "runs_mod": 0,
        "me_mod": 0,
        "te_mod": 0,
    }

    # ── invention_probability ──
    _run("invention_probability", {"base_probability": 0.34}, "典型基础成功率、技能全 0：0.34")
    _run(
        "invention_probability",
        {"base_probability": 0.34, "science_skill_1": 5, "science_skill_2": 5, "encryption_skill": 5},
        "技能满：0.34×(1+10/30+5/40)",
    )
    _run(
        "invention_probability",
        {
            "base_probability": 0.34,
            "science_skill_1": 4,
            "science_skill_2": 3,
            "encryption_skill": 5,
            "prob_mult": 1.2,
        },
        "典型 + 加速装置解码器 ×1.2",
    )
    _run(
        "invention_probability",
        {"base_probability": 0.34, "science_skill_1": 5, "science_skill_2": 5, "encryption_skill": 5, "prob_mult": 1.9},
        "上限钳制：技能满 ×1.9 超过 1 → 1.0",
    )
    _run("invention_probability", {"base_probability": 0.34, "prob_mult": 0.6}, "放大装置解码器 ×0.6")
    _run("invention_probability", {"base_probability": 0.0}, "基础成功率 0：直接 0.0")
    _run("invention_probability", {"base_probability": -0.5}, "基础成功率负数：0.0（有防护）")
    _run("invention_probability", {"base_probability": 1.0}, "基础成功率 1：1.0")
    _run(
        "invention_probability",
        {"base_probability": 0.34, "science_skill_1": -5, "science_skill_2": -5, "encryption_skill": -5},
        "技能负数：按 0 处理 → 0.34",
    )
    _run("invention_probability", {"base_probability": 0.34, "prob_mult": -1.0}, "解码器倍率负数：按 0 → 0.0")
    _run(
        "invention_probability",
        {"base_probability": 0.34, "science_skill_1": 99, "science_skill_2": 99, "encryption_skill": 99},
        "技能超上限：不钳制，钳制发生在结果上 → 1.0",
    )
    _run("invention_probability", {"base_probability": 1e-12}, "极小基础成功率：保持浮点精度不下溢成 0")
    _run("invention_probability", {"base_probability": None}, "base_probability=None：0.0（or 0 兜底）")

    # ── invention_output_runs ──
    _run("invention_output_runs", {"base_runs": 10}, "无解码器：基础流程原样")
    _run("invention_output_runs", {"base_runs": 10, "decryptor": 34201}, "加速装置解码器 +1 → 11")
    _run("invention_output_runs", {"base_runs": 10, "decryptor": 34203}, "放大装置解码器 +9 → 19")
    _run("invention_output_runs", {"base_runs": 1, "decryptor": 34202}, "获取装置解码器 +4 → 5")
    _run("invention_output_runs", {"base_runs": 0}, "base_runs=0：下限 1")
    _run("invention_output_runs", {"base_runs": -5}, "base_runs 负数：下限 1")
    _run("invention_output_runs", {"base_runs": 0, "decryptor": 34208}, "0 + 7 → 7")
    _run("invention_output_runs", {"base_runs": 10, "decryptor": None}, "显式 null 解码器：等于不用")
    _run("invention_output_runs", {"base_runs": 10, "decryptor": 99999}, "未知解码器 type_id：按不用处理 → 10")
    _run("invention_output_runs", {"base_runs": 10, "decryptor": 0}, "解码器 0：按不用处理 → 10")
    _run("invention_output_runs", {"base_runs": 10, "decryptor": "34201"}, "解码器传字符串：预期抛 AttributeError")
    _run("invention_output_runs", {"base_runs": 10**9, "decryptor": 34203}, "极大 base_runs 1e9 再加 9")
    _run("invention_output_runs", {"base_runs": None}, "base_runs=None：预期抛 TypeError")

    # ── invention_output_me_te ──
    _run("invention_output_me_te", {}, "无解码器：默认 (2, 4)")
    _run("invention_output_me_te", {"decryptor": None}, "显式 null：默认 (2, 4)")
    for decryptor_type_id, label in (
        (34201, "加速装置 +2/+10"),
        (34202, "获取装置 -1/+4"),
        (34203, "放大装置 -2/+2"),
        (34204, "等价装置 +1/-2"),
        (34205, "处理装置 +3/+6"),
        (34206, "对称装置 +1/+8"),
        (34207, "优化的获取装置 +1/-2"),
        (34208, "优化的放大装置 +2/+0"),
    ):
        _run(
            "invention_output_me_te",
            {"decryptor": decryptor_type_id},
            f"解码器 {decryptor_type_id}（{label}）→ 各项下限 0",
        )
    _run("invention_output_me_te", {"decryptor": 99999}, "未知解码器：按不用处理 → (2, 4)")
    _run("invention_output_me_te", {"decryptor": random_attrs}, "自定义解码器属性（下限 0 分支）：(2, 4)")
    _run("invention_output_me_te", {"decryptor": "34201"}, "解码器传字符串：预期抛 AttributeError")

    # ── invention_attempts ──
    _run(
        "invention_attempts",
        {"runs_needed": 100, "success_rate": 0.34, "runs_per_bpc": 10},
        "典型：ceil(100/(0.34×10))=30",
    )
    _run(
        "invention_attempts",
        {"runs_needed": 100, "success_rate": 0.34, "runs_per_bpc": 11},
        "非整除向上取整：ceil(100/3.74)=27",
    )
    _run("invention_attempts", {"runs_needed": 1, "success_rate": 1.0, "runs_per_bpc": 1}, "最小输入：1")
    _run("invention_attempts", {"runs_needed": 10, "success_rate": 0.5, "runs_per_bpc": 10}, "整除边界：ceil(10/5)=2")
    _run("invention_attempts", {"runs_needed": 0, "success_rate": 0.5, "runs_per_bpc": 10}, "runs_needed=0：0")
    _run("invention_attempts", {"runs_needed": -5, "success_rate": 0.5, "runs_per_bpc": 10}, "runs_needed 负数：0")
    _run("invention_attempts", {"runs_needed": 100, "success_rate": 0.0, "runs_per_bpc": 10}, "成功率 0：0（无法估算）")
    _run("invention_attempts", {"runs_needed": 100, "success_rate": -0.5, "runs_per_bpc": 10}, "成功率负数：0")
    _run("invention_attempts", {"runs_needed": 100, "success_rate": 0.34, "runs_per_bpc": 0}, "每 BPC 流程 0：0")
    _run("invention_attempts", {"runs_needed": 100, "success_rate": 0.34, "runs_per_bpc": -3}, "每 BPC 流程负数：0")
    _run(
        "invention_attempts",
        {"runs_needed": 1, "success_rate": 1e-9, "runs_per_bpc": 1},
        "极小成功率：极大尝试次数（1e9）",
    )
    _run(
        "invention_attempts",
        {"runs_needed": 10**9, "success_rate": 0.34, "runs_per_bpc": 100000},
        "极大输入：1e9 / (0.34×1e5)",
    )
    _run(
        "invention_attempts",
        {"runs_needed": 100, "success_rate": None, "runs_per_bpc": 10},
        "success_rate=None：预期抛 TypeError",
    )

    # ── copy_job_runs ──
    _run("copy_job_runs", {"copies": 3, "runs_per_copy": 10, "max_production_limit": 100}, "典型：3 份 × 10 流程")
    _run(
        "copy_job_runs",
        {"copies": 3, "runs_per_copy": 500, "max_production_limit": 100},
        "每份流程超上限：钳到 100 → 300",
    )
    _run("copy_job_runs", {"copies": 3, "runs_per_copy": 0, "max_production_limit": 100}, "每份 0 流程：下限 1 → 3")
    _run("copy_job_runs", {"copies": 3, "runs_per_copy": -5, "max_production_limit": 100}, "每份负数：下限 1 → 3")
    _run("copy_job_runs", {"copies": 0, "runs_per_copy": 10, "max_production_limit": 100}, "份数 0：下限 1 → 10")
    _run("copy_job_runs", {"copies": -2, "runs_per_copy": 10, "max_production_limit": 100}, "份数负数：下限 1 → 10")
    _run(
        "copy_job_runs",
        {"copies": 2, "runs_per_copy": 10, "max_production_limit": 0},
        "上限 0：按 1 处理，每份钳到 1 → 2",
    )
    _run(
        "copy_job_runs",
        {"copies": 2, "runs_per_copy": 10, "max_production_limit": -100},
        "上限负数：按 1 处理 → 2",
    )
    _run(
        "copy_job_runs",
        {"copies": 100000, "runs_per_copy": 100000, "max_production_limit": 100000},
        "极大：1e5 × 1e5 = 1e10",
    )
    _run(
        "copy_job_runs",
        {"copies": 10, "runs_per_copy": 10, "max_production_limit": 1},
        "上限正好 1：每份钳到 1 → 10",
    )
    _run(
        "copy_job_runs",
        {"copies": None, "runs_per_copy": 10, "max_production_limit": 100},
        "copies=None：预期抛 TypeError",
    )

    # ── science_job_time ──
    _run("science_job_time", {"base_time": 3600.0, "activity": "copying"}, "拷贝 · 技能全 0：3600")
    _run(
        "science_job_time",
        {"base_time": 3600.0, "activity": "copying", "science_skill": 5, "adv_industry_skill": 5},
        "拷贝 · 科学原理 5 + 高级工业 5：×0.95×0.85",
    )
    _run(
        "science_job_time",
        {"base_time": 3600.0, "activity": "researching_time_efficiency", "research_skill": 5, "adv_industry_skill": 5},
        "TE 研究 · 研究概论 5 + 高级工业 5",
    )
    _run(
        "science_job_time",
        {
            "base_time": 3600.0,
            "activity": "researching_material_efficiency",
            "metallurgy_skill": 5,
            "adv_industry_skill": 5,
        },
        "ME 研究 · 冶金学 5 + 高级工业 5",
    )
    _run(
        "science_job_time",
        {"base_time": 3600.0, "activity": "invention", "adv_industry_skill": 5, "research_skill": 5},
        "发明 · 只吃高级工业，研究概论不参与 → ×0.85",
    )
    _run(
        "science_job_time",
        {
            "base_time": 3600.0,
            "activity": "copying",
            "science_skill": 5,
            "research_skill": 5,
            "metallurgy_skill": 5,
            "adv_industry_skill": 5,
        },
        "拷贝 · 只有科学原理生效，研究概论/冶金学被忽略",
    )
    _run(
        "science_job_time",
        {"base_time": 3600.0, "activity": "copying", "structure_time_mod": 0.8},
        "结构时间系数 0.8：2880",
    )
    _run(
        "science_job_time",
        {"base_time": 3600.0, "activity": "copying", "structure_time_mod": 0.0},
        "结构时间系数 0：0",
    )
    _run("science_job_time", {"base_time": 0.0, "activity": "copying"}, "base_time=0：0")
    _run("science_job_time", {"base_time": -3600.0, "activity": "copying"}, "base_time 负数：0（有防护）")
    _run(
        "science_job_time",
        {"base_time": 3600.0, "activity": "copying", "structure_time_mod": -1.0},
        "结构系数负数：0（有防护）",
    )
    _run(
        "science_job_time",
        {"base_time": 3600.0, "activity": "copying", "science_skill": -5, "adv_industry_skill": -5},
        "技能负数：按 0 处理 → 3600",
    )
    _run(
        "science_job_time",
        {"base_time": 3600.0, "activity": "copying", "science_skill": 100, "adv_industry_skill": 1000},
        "技能超上限：不钳制，倍率可变 0 或负 → 结果夹到 0",
    )
    _run(
        "science_job_time",
        {"base_time": 3600.0, "activity": "unknown_activity", "science_skill": 5, "research_skill": 5},
        "未知活动：只吃高级工业 → 3600",
    )
    _run("science_job_time", {"base_time": 10**9, "activity": "copying"}, "极大 base_time 1e9")
    _run("science_job_time", {"base_time": None, "activity": "copying"}, "base_time=None：0.0（float 兜底）")
    _run("science_job_time", {"base_time": 3600.0}, "缺必填关键字 activity：预期抛 TypeError")

    # ── research_level_time_seconds ──
    _run(
        "research_level_time_seconds",
        {"base_first_level": 105.0, "target_level": 1, "current_level": 0},
        "rank 1 · 0→1：105 秒",
    )
    _run(
        "research_level_time_seconds",
        {"base_first_level": 105.0, "target_level": 10, "current_level": 0},
        "rank 1 · 0→10：全表求和",
    )
    _run(
        "research_level_time_seconds",
        {"base_first_level": 1050.0, "target_level": 10, "current_level": 0},
        "rank 10 · 0→10",
    )
    _run(
        "research_level_time_seconds",
        {"base_first_level": 105.0, "target_level": 10, "current_level": 5},
        "rank 1 · 5→10（只累加增量级）",
    )
    _run(
        "research_level_time_seconds",
        {"base_first_level": 105.0, "target_level": 5, "current_level": 5},
        "target == current：0",
    )
    _run(
        "research_level_time_seconds",
        {"base_first_level": 105.0, "target_level": 3, "current_level": 7},
        "target < current：0（hi 钳到 lo）",
    )
    _run(
        "research_level_time_seconds",
        {"base_first_level": 105.0, "target_level": 20, "current_level": 0},
        "目标超上限 20：钳到表长 10 → 只算 0→10",
    )
    _run(
        "research_level_time_seconds",
        {"base_first_level": 105.0, "target_level": -3, "current_level": -5},
        "目标与当前均负数：都钳到 0 → 0",
    )
    _run(
        "research_level_time_seconds",
        {"base_first_level": -105.0, "target_level": 5, "current_level": 0},
        "首级时长负数：rank 按 0 → 0.0",
    )
    _run(
        "research_level_time_seconds",
        {"base_first_level": 0.0, "target_level": 5, "current_level": 0},
        "首级时长 0：0.0",
    )
    _run(
        "research_level_time_seconds",
        {"base_first_level": 1e12, "target_level": 10, "current_level": 0},
        "极大首级时长 1e12（rank 巨大）",
    )
    _run(
        "research_level_time_seconds",
        {"base_first_level": 210.0, "target_level": 10, "current_level": 0},
        "rank 2 · 0→10",
    )
    _run(
        "research_level_time_seconds",
        {"base_first_level": None, "target_level": 5},
        "base_first_level=None：预期抛 TypeError",
    )

def _cases_research_value() -> None:
    """domain/research_value.py：ME 研究的边际收益。"""
    # ── me_saving ──
    _run("me_saving", {"base_qty": 1875, "from_me": 0, "to_me": 10}, "典型：1875 件从 ME0 到 ME10 省下的整数量")
    _run("me_saving", {"base_qty": 1875, "from_me": 5, "to_me": 10}, "ME5→10 的增量")
    _run("me_saving", {"base_qty": 24000, "from_me": 0, "to_me": 1}, "单级：24000 → 23760，省 240")
    _run("me_saving", {"base_qty": 1875, "from_me": 5, "to_me": 5}, "to == from：0")
    _run("me_saving", {"base_qty": 1875, "from_me": 10, "to_me": 5}, "to < from：0（不返回负数）")
    _run("me_saving", {"base_qty": 0, "from_me": 0, "to_me": 10}, "base_qty=0：0")
    _run("me_saving", {"base_qty": -100, "from_me": 0, "to_me": 10}, "base_qty 负数：0")
    _run("me_saving", {"base_qty": 1, "from_me": 0, "to_me": 10}, "单件：apply_me 下限 1 → 省 0")
    _run("me_saving", {"base_qty": 10**9, "from_me": 0, "to_me": 10}, "极大 base_qty 1e9")
    _run("me_saving", {"base_qty": 100, "from_me": -5, "to_me": 99}, "越界 ME：apply_me 内部钳制到 [0, 10]")
    _run("me_saving", {"base_qty": None, "from_me": 0, "to_me": 10}, "base_qty=None：预期抛 TypeError")

    # ── research_steps ──
    _run(
        "research_steps",
        {"base_qty": 1875, "unit_price": 40.0, "hours_per_level": 5.0, "from_level": 0, "to_level": 10},
        "典型：1875 件、单价 40、每级 5 小时、ME0→10",
    )
    _run(
        "research_steps",
        {"base_qty": 1875, "unit_price": 40.0, "hours_per_level": 5.0, "from_level": 5, "to_level": 10},
        "ME5→10：只算边际级",
    )
    _run(
        "research_steps",
        {"base_qty": 1875, "unit_price": None, "hours_per_level": 5.0, "from_level": 0, "to_level": 3},
        "无单价：saved_isk / isk_per_hour 全 None",
    )
    _run(
        "research_steps",
        {"base_qty": 1875, "unit_price": 40.0, "hours_per_level": None, "from_level": 0, "to_level": 3},
        "无时长：isk_per_hour 全 None",
    )
    _run(
        "research_steps",
        {"base_qty": 1875, "unit_price": 40.0, "hours_per_level": 0.0, "from_level": 0, "to_level": 3},
        "时长 0：按无时长处理 → isk_per_hour None",
    )
    _run(
        "research_steps",
        {"base_qty": 1875, "unit_price": 40.0, "hours_per_level": -1.0, "from_level": 0, "to_level": 3},
        "时长负数：按无时长处理 → isk_per_hour None",
    )
    _run("research_steps", {"base_qty": 0, "unit_price": 40.0, "hours_per_level": 5.0}, "base_qty=0：空元组")
    _run("research_steps", {"base_qty": -100, "unit_price": 40.0, "hours_per_level": 5.0}, "base_qty 负数：空元组")
    _run(
        "research_steps",
        {"base_qty": 1875, "unit_price": 40.0, "hours_per_level": 5.0, "from_level": 10, "to_level": 10},
        "to == from：空元组",
    )
    _run(
        "research_steps",
        {"base_qty": 1875, "unit_price": 40.0, "hours_per_level": 5.0, "from_level": 10, "to_level": 3},
        "to < from：空元组",
    )
    _run(
        "research_steps",
        {"base_qty": 1875, "unit_price": 40.0, "hours_per_level": 5.0, "from_level": 15, "to_level": 20},
        "越界上限：都钳到 10 → 空元组",
    )
    _run(
        "research_steps",
        {"base_qty": 1875, "unit_price": 40.0, "hours_per_level": 5.0, "from_level": -5, "to_level": 2},
        "from 负数：钳到 0 → 算 1、2 两级",
    )
    _run(
        "research_steps",
        {"base_qty": 100, "unit_price": 0.0, "hours_per_level": 5.0, "from_level": 0, "to_level": 3},
        "单价 0：saved_isk 为 0.0、isk_per_hour 为 0.0（不是 None）",
    )
    _run(
        "research_steps",
        {"base_qty": 100, "unit_price": 2.5, "hours_per_level": 0.5, "from_level": 0, "to_level": 1},
        "单级 + 半小时：isk_per_hour = saved / 0.5",
    )
    _run(
        "research_steps",
        {"base_qty": 1, "unit_price": 1000.0, "hours_per_level": 1.0, "from_level": 0, "to_level": 10},
        "单件：saved_qty 恒 0 → saved_isk 0.0、isk_per_hour 0.0",
    )
    _run(
        "research_steps",
        {"base_qty": 1875, "unit_price": "40", "hours_per_level": "5", "from_level": 0, "to_level": 2},
        "字符串数字：float() 可转换 → 正常计算",
    )
    _run(
        "research_steps",
        {"base_qty": 1875, "unit_price": "abc", "hours_per_level": 5.0, "from_level": 0, "to_level": 2},
        "单价非数字：预期抛 ValueError",
    )

    # ── best_target ──
    _run("best_target", {"steps": [], "threshold": 1_000_000.0}, "空步骤：None")
    _run(
        "best_target",
        {
            "steps": [
                {"level": 1, "saved_qty": 10, "saved_isk": 1e9, "isk_per_hour": 2e6},
                {"level": 2, "saved_qty": 5, "saved_isk": 5e8, "isk_per_hour": 1.5e6},
                {"level": 3, "saved_qty": 1, "saved_isk": 1e8, "isk_per_hour": 5e5},
            ],
            "threshold": 1_000_000.0,
        },
        "最后一级达标的等级：2（第 3 级不达标）",
    )
    _run(
        "best_target",
        {
            "steps": [
                {"level": 1, "saved_qty": 10, "saved_isk": 1e9, "isk_per_hour": 900_000.0},
                {"level": 2, "saved_qty": 5, "saved_isk": 5e8, "isk_per_hour": 800_000.0},
            ],
            "threshold": 1_000_000.0,
        },
        "一级都不达标：None（不是 0）",
    )
    _run(
        "best_target",
        {
            "steps": [
                {"level": 1, "saved_qty": 10, "saved_isk": None, "isk_per_hour": None},
                {"level": 2, "saved_qty": 5, "saved_isk": 2e9, "isk_per_hour": 3e6},
            ],
            "threshold": 1_000_000.0,
        },
        "中间级 isk_per_hour 为 None 被跳过：取 2",
    )
    _run(
        "best_target",
        {
            "steps": [
                {"level": 1, "saved_qty": 10, "saved_isk": 1e9, "isk_per_hour": 1_000_000.0},
                {"level": 2, "saved_qty": 5, "saved_isk": 5e8, "isk_per_hour": 2_000_000.0},
            ],
            "threshold": 1_000_000.0,
        },
        "等于门槛算达标（>=）：取 2",
    )
    _run(
        "best_target",
        {
            "steps": [
                {"level": 1, "saved_qty": 10, "saved_isk": 1e9, "isk_per_hour": 1e6},
                {"level": 2, "saved_qty": 5, "saved_isk": 5e8, "isk_per_hour": 2e6},
            ]
        },
        "缺省 threshold（1e6）：取 2",
    )
    _run(
        "best_target",
        {
            "steps": [{"level": 1, "saved_qty": 10, "saved_isk": 0.0, "isk_per_hour": 0.0}],
            "threshold": 0.0,
        },
        "门槛 0：0 也算达标 → 1",
    )
    _run(
        "best_target",
        {
            "steps": [{"level": 1, "saved_qty": 10, "saved_isk": 1e9, "isk_per_hour": -5.0}],
            "threshold": -10.0,
        },
        "门槛负数：负收益也算达标 → 1",
    )
    _run("best_target", {"steps": None}, "steps=None：预期抛 TypeError")

def _cases_market_depth() -> None:
    """domain/market_depth.py：盘口深度取价与卖价可信度。"""
    # ── depth_price ──
    _run("depth_price", {"levels": [], "side": "sell"}, "空盘口：None")
    _run(
        "depth_price",
        {"levels": [[100.0, 30], [99.0, 30], [98.0, 30]], "side": "sell"},
        "总量 90 ≥ 50：走累计取价",
    )
    _run(
        "depth_price",
        {"levels": [[100.0, 10], [99.0, 10]], "side": "sell"},
        "薄盘总量 20 < PRICE_DEPTH_MIN_BOOK(50)：直接取最低卖价 99",
    )
    _run(
        "depth_price",
        {"levels": [[100.0, 10], [99.0, 10]], "side": "buy"},
        "买侧薄盘：直接取最高买价 100",
    )
    _run(
        "depth_price",
        {"levels": [[100.0, 100], [99.0, 10000], [98.0, 10000]], "side": "sell"},
        "中等深度：累计到 threshold = max(5, min(1%, 中位量))",
    )
    _run(
        "depth_price",
        {"levels": [[100.0, 10000], [99.0, 100], [98.0, 100]], "side": "buy"},
        "买侧从高价往下累计",
    )
    _run(
        "depth_price",
        {"levels": [[100.0, 0], [99.0, 0]], "side": "sell"},
        "总量 0 < 50：返回排序后第一档价格 99",
    )
    _run(
        "depth_price",
        {"levels": [[100.0, -5]], "side": "sell"},
        "负挂单量：总量为负 < 50 → 取首档 100",
    )
    _run(
        "depth_price",
        {"levels": [[5.0, 10], [5.0, 10], [5.0, 10]], "side": "sell"},
        "同价多档：阈值内返回同一价",
    )
    _run(
        "depth_price",
        {"levels": [[100.0, 10**9]], "side": "sell"},
        "极大单档量：threshold = max(5, min(1e7, 1e9))",
    )
    _run("depth_price", {"levels": [[100.0, 10]], "side": "sideways"}, "未知 side：按卖侧方向排序")
    _run("depth_price", {"levels": [[100.0]], "side": "sell"}, "档位缺 volume：预期抛 ValueError")
    _run(
        "depth_price",
        {"levels": [[100.0, 10], [99.0, 10]], "side": None},
        "side=None：预期抛 TypeError",
    )

    # ── sell_price_reliable ──
    _run(
        "sell_price_reliable",
        {"row": {"sell_price": 100.0, "buy_price": 90.0, "buy_volume": 5000, "sell_volume": 1000}},
        "正常双侧盘口：True",
    )
    _run(
        "sell_price_reliable",
        {"row": {"sell_price": 100.0, "buy_price": 90.0, "sell_volume": 486, "buy_volume": 859000}},
        "实机那种「薄但真实」：卖侧 486 ≥ 100 → True",
    )
    _run(
        "sell_price_reliable",
        {"row": {"sell_price": 100.0, "buy_price": 90.0, "sell_volume": 10, "buy_volume": 100000}},
        "薄且相对不足：False（10 < 1%×1e5=1000）",
    )
    _run(
        "sell_price_reliable",
        {"row": {"sell_price": 100.0, "buy_price": 90.0, "sell_volume": 50, "buy_volume": 1000}},
        "卖侧 50 < 100，但 ≥ 1%×1000=10 → True",
    )
    _run(
        "sell_price_reliable",
        {"row": {"sell_price": 0.0, "buy_price": 90.0, "sell_volume": 1000, "buy_volume": 1000}},
        "无卖单价（0）：None",
    )
    _run(
        "sell_price_reliable",
        {"row": {"sell_price": None, "buy_price": 90.0}},
        "卖单价 None：None",
    )
    _run("sell_price_reliable", {"row": {}}, "空 dict：None")
    _run(
        "sell_price_reliable",
        {"row": {"sell_price": 100.0, "buy_price": 0.0, "sell_volume": 1000, "buy_volume": 1000}},
        "无买单价：False（没有对手盘作证）",
    )
    _run(
        "sell_price_reliable",
        {"row": {"sell_price": 100.0, "sell_volume": 1000, "buy_volume": 1000}},
        "缺 buy_price 键：False",
    )
    _run(
        "sell_price_reliable",
        {"row": {"sell_price": "100", "buy_price": "90", "sell_volume": "1000", "buy_volume": "5000"}},
        "字符串数值：可转换 → True",
    )
    _run(
        "sell_price_reliable",
        {"row": {"sell_price": "abc", "buy_price": 90.0, "sell_volume": 1000, "buy_volume": 1000}},
        "卖单价非数字：按 0 → None",
    )
    _run(
        "sell_price_reliable",
        {"row": {"sell_price": 100.0, "buy_price": 90.0, "sell_volume": [1], "buy_volume": {"a": 1}}},
        "量是 list/dict：按 0 → False",
    )
    _run(
        "sell_price_reliable",
        {"row": {"sell_price": -5.0, "buy_price": 90.0, "sell_volume": 1000, "buy_volume": 1000}},
        "卖单价负数：≤ 0 → None",
    )
    _run(
        "sell_price_reliable",
        {"row": {"sell_price": 100.0, "buy_price": 90.0, "sell_volume": -1000, "buy_volume": 1000}},
        "卖侧挂单量为负：夹到 0 → False",
    )
    _run(
        "sell_price_reliable",
        {"row": {"sell_price": 100.0, "buy_price": 90.0, "sell_volume": 100, "buy_volume": 0}},
        "买量为 0：卖侧正好等于阈值 100 → True",
    )
    _run("sell_price_reliable", {"row": None}, "row=None：预期抛 AttributeError")


def _cases_rigs() -> None:
    """domain/rigs.py：产物 → 改装件类别。"""
    # ── rig_category_for_product ──
    _run("rig_category_for_product", {"category_id": 6, "group_id": 25}, "护卫舰 → basic_small_ship")
    _run("rig_category_for_product", {"category_id": 6, "group_id": 27}, "战列舰 → basic_large_ship")
    _run("rig_category_for_product", {"category_id": 6, "group_id": 963}, "战略巡洋舰 → advanced_medium_ship")
    _run("rig_category_for_product", {"category_id": 6, "group_id": 30}, "泰坦 → capital_ship")
    _run("rig_category_for_product", {"category_id": 6, "group_id": 45}, "未映射舰船 group → None")
    _run("rig_category_for_product", {"category_id": 17, "group_id": 873}, "旗舰建造组件 → basic_capital_component")
    _run("rig_category_for_product", {"category_id": 17, "group_id": 536}, "结构组件 → structure")
    _run("rig_category_for_product", {"category_id": 17, "group_id": 964}, "杂交科技组件 → advanced_component")
    _run("rig_category_for_product", {"category_id": 17, "group_id": 4}, "未映射组件 group → None")
    _run("rig_category_for_product", {"category_id": 7, "group_id": 0}, "模块（category 7）→ equipment")
    _run("rig_category_for_product", {"category_id": 8, "group_id": 0}, "弹药（category 8）→ ammunition")
    _run("rig_category_for_product", {"category_id": 18, "group_id": 0}, "无人机（category 18）→ drone_fighter")
    _run("rig_category_for_product", {"category_id": 65, "group_id": 0}, "建筑（category 65）→ structure")
    _run("rig_category_for_product", {"category_id": 32, "group_id": 0}, "子系统（category 32）→ advanced_medium")
    _run("rig_category_for_product", {"category_id": 4, "group_id": 0}, "矿物（category 4）→ None")
    _run("rig_category_for_product", {"category_id": 4, "group_id": 1136}, "燃料块（特殊 group）→ structure")
    _run("rig_category_for_product", {"category_id": 2, "group_id": 12}, "集装箱（特殊 group）→ equipment")
    _run("rig_category_for_product", {"category_id": 6, "group_id": 12}, "舰船类别优先，group 12 不生效 → None")
    _run("rig_category_for_product", {"category_id": None, "group_id": None}, "全 None：→ None")
    _run("rig_category_for_product", {"category_id": None, "group_id": 1136}, "category 为 None 但特殊 group 命中 → structure")
    _run("rig_category_for_product", {"category_id": "7", "group_id": "0"}, "字符串数字：可 int 转换 → equipment")
    _run("rig_category_for_product", {"category_id": "abc", "group_id": "def"}, "非数字字符串：按 0 → None")
    _run("rig_category_for_product", {"category_id": 6.9, "group_id": 25.9}, "浮点：int() 截断 → basic_small_ship")
    _run("rig_category_for_product", {"category_id": True, "group_id": 25}, "bool 转 int：True=1 → None")

    # ── rig_category_applies ──
    _run(
        "rig_category_applies",
        {"rig_category": "basic_small_ship", "product_category": "basic_small_ship"},
        "同类：True",
    )
    _run(
        "rig_category_applies",
        {"rig_category": "basic_small_ship", "product_category": "capital_ship"},
        "不同类：False",
    )
    _run("rig_category_applies", {"rig_category": "ship", "product_category": "capital_ship"}, "XL 舰船宽口径：覆盖 → True")
    _run(
        "rig_category_applies",
        {"rig_category": "equipment_consumable", "product_category": "ammunition"},
        "XL 装备弹药口径：True",
    )
    _run(
        "rig_category_applies",
        {"rig_category": "structure_component", "product_category": "advanced_component"},
        "XL 结构组件口径：True",
    )
    _run(
        "rig_category_applies",
        {"rig_category": "structure_component", "product_category": "drone_fighter"},
        "XL 结构组件口径不含无人机：False",
    )
    _run("rig_category_applies", {"rig_category": None, "product_category": "equipment"}, "rig 为 None：False")
    _run("rig_category_applies", {"rig_category": "equipment", "product_category": None}, "产物类别 None：False")
    _run("rig_category_applies", {"rig_category": "", "product_category": "equipment"}, "rig 空串：False")
    _run("rig_category_applies", {"rig_category": "", "product_category": ""}, "两侧空串：False")
    _run("rig_category_applies", {"rig_category": "equipment", "product_category": "equipment"}, "同类非空：True")
    _run("rig_category_applies", {"rig_category": 123, "product_category": 123}, "非字符串同类：True")
    _run(
        "rig_category_applies",
        {"rig_category": 123, "product_category": "equipment"},
        "非字符串不在宽口径表里：False",
    )
    _run(
        "rig_category_applies",
        {"rig_category": "unknown_category", "product_category": "unknown_category"},
        "未知类别但相同：True",
    )

def _cases_blueprint_sync() -> None:
    """domain/blueprint_sync.py：蓝图分组、剪贴板归一化、计划同步。"""
    _run("group_key", {"blueprint_type_id": 683, "is_bpo": True, "me_level": 0, "te_level": 0}, "原图 ME0 TE0")
    _run("group_key", {"blueprint_type_id": 683, "is_bpo": True, "me_level": 10, "te_level": 20}, "原图不同 ME/TE：与原图键不同")
    _run("group_key", {"blueprint_type_id": 683, "is_bpo": False, "me_level": 10, "te_level": 20}, "拷贝 ME10 TE20")
    _run("group_key", {"blueprint_type_id": 0, "is_bpo": True, "me_level": 0, "te_level": 0}, "type_id=0 边界")
    _run("group_key", {"blueprint_type_id": 683, "is_bpo": True, "me_level": -1, "te_level": -1}, "负 ME/TE")

    _run("normalize_clipboard_attr", {"is_bpo_text": "BPO", "runs": 0}, "BPO 文本 + runs 0")
    _run("normalize_clipboard_attr", {"is_bpo_text": "BPO", "runs": 5}, "BPO 文本但 runs>0：归一为 0")
    _run("normalize_clipboard_attr", {"is_bpo_text": "BPC", "runs": 10}, "BPC + runs 10")
    _run("normalize_clipboard_attr", {"is_bpo_text": "", "runs": 10}, "空文本按 BPC 处理")
    _run("normalize_clipboard_attr", {"is_bpo_text": "bpo", "runs": 3}, "小写 bpo")

    _run("target_units", {"clip_units": [10, 20, 30], "target_qty": 100}, "三堆合计 60，目标 100")
    _run("target_units", {"clip_units": [10, 20], "target_qty": 0}, "目标 0")
    _run("target_units", {"clip_units": [], "target_qty": 50}, "空集合")
    _run("target_units", {"clip_units": [5], "target_qty": -10}, "目标负数")

    _run("plan_group_sync", {"existing_rows": [], "clip_units": []}, "两侧都空")
    _run("plan_group_sync", {"existing_rows": [], "clip_units": [10]}, "仅有剪贴板")

def _collect() -> list[dict[str, Any]]:
    """跑完全部用例分组，返回按导出顺序排列的用例列表。"""
    _CASES.clear()
    _case_counters.clear()
    _cases_formulas()
    _cases_research()
    _cases_research_value()
    _cases_market_depth()
    _cases_rigs()
    _cases_blueprint_sync()
    return list(_CASES)


def main(argv: list[str] | None = None) -> int:
    """导出黄金向量到 JSON。

    :param argv: 命令行参数；None 表示用 sys.argv[1:]。
    :return: 进程退出码，0 表示成功。
    """
    parser = argparse.ArgumentParser(description="导出 v1 领域函数的黄金向量")
    parser.add_argument("-o", "--output", type=Path, default=_DEFAULT_OUTPUT, help="输出 JSON 路径")
    parser.add_argument("--indent", type=int, default=2, help="JSON 缩进，0 表示紧凑")
    options = parser.parse_args(argv)

    cases = _collect()
    payload = {
        "generated_at": datetime.now(UTC).isoformat(),
        "source": "v1 domain/ pure functions",
        "case_count": len(cases),
        "cases": cases,
    }

    options.output.parent.mkdir(parents=True, exist_ok=True)
    indent = options.indent if options.indent > 0 else None
    options.output.write_text(
        json.dumps(payload, ensure_ascii=False, indent=indent),
        encoding="utf-8",
    )

    by_function: dict[str, int] = {}
    error_count = 0
    for case in cases:
        by_function[case["function"]] = by_function.get(case["function"], 0) + 1
        if case.get("result_kind") == "error":
            error_count += 1

    print("exported cases:", len(cases), "->", options.output)
    print("functions:", len(by_function), "expected-errors:", error_count)
    for name in sorted(by_function):
        print("  ", name, by_function[name])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
