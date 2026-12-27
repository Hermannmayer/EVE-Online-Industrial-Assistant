"""角色配置文件校验和迁移"""

from typing import Any

from core.logger import log
from core.skill_keys import (
    ACCOUNTING,
    ADVANCED_BROKER_RELATIONS,
    ADVANCED_INDUSTRIAL_SHIP_CONSTRUCTION,
    ADVANCED_INDUSTRY,
    ADVANCED_LARGE_SHIP_CONSTRUCTION,
    ADVANCED_MASS_PRODUCTION,
    ADVANCED_MEDIUM_SHIP_CONSTRUCTION,
    ADVANCED_SMALL_SHIP_CONSTRUCTION,
    BROKER_RELATIONS,
    ELECTROMAGNETIC_PHYSICS,
    ELECTRONIC_ENGINEERING,
    GRAVITON_PHYSICS,
    HIGH_ENERGY_PHYSICS,
    INDUSTRY,
    MASS_PRODUCTION,
    MECHANICAL_ENGINEERING,
    METALLURGY,
    NUCLEAR_PHYSICS,
    PLASMA_PHYSICS,
    QUANTUM_PHYSICS,
    RESEARCH,
    SCIENCE,
)

# ═══════════════════════════════════════════
#  默认配置
# ═══════════════════════════════════════════

DEFAULT_CHAR_CONFIG: dict[str, Any] = {
    "current": "main",
    "characters": {
        "main": {
            # 新角色初始技能一律 0 级：真实等级靠「导入 ESI」或人物设置里手填。
            # 以前默认 5 级会让未导入 ESI 的用户所有时间/ISK/h 全部偏乐观（审计 01-11）；
            # 名字必须与 `reference.db item.zh_name` 一致（英文键已改成中文键）。
            "skills": {
                INDUSTRY: 0,
                ADVANCED_INDUSTRY: 0,
                MASS_PRODUCTION: 0,
                ADVANCED_MASS_PRODUCTION: 0,
                BROKER_RELATIONS: 0,
                ADVANCED_BROKER_RELATIONS: 0,
                ACCOUNTING: 0,
                SCIENCE: 0,
                RESEARCH: 0,
                METALLURGY: 0,
            },
            "market": {
                "jita": {"faction_standing": 6.7, "corp_standing": 5.0},
                "amarr": {"faction_standing": 3.0, "corp_standing": 3.0},
                "dodixie": {"faction_standing": 3.0, "corp_standing": 3.0},
                "rens": {"faction_standing": 3.0, "corp_standing": 3.0},
            },
            "implants": [None, None, None],
        }
    },
}

# 期望的顶层字段和类型
TOP_LEVEL_SCHEMA = {
    "current": str,
    "characters": dict,
}

# 角色数据的期望字段和类型
CHARACTER_SCHEMA = {
    "skills": dict,
    "implants": list,
    "market": dict,
}

# 市场数据的期望字段
MARKET_HUBS = ["jita", "amarr", "dodixie", "rens"]

# 声望值范围
STANDING_MIN = -10.0
STANDING_MAX = 10.0

# 技能等级范围
SKILL_LEVEL_MIN = 0
SKILL_LEVEL_MAX = 5


def validate_char_config(data: dict) -> dict:
    """
    校验角色配置的结构和类型是否正确。

    返回:
        {"valid": bool, "errors": [str], "warnings": [str]}
    """
    errors = []
    warnings = []

    if not isinstance(data, dict):
        return {"valid": False, "errors": ["配置文件格式错误：应为 JSON 对象"], "warnings": []}

    for field, expected_type in TOP_LEVEL_SCHEMA.items():
        if field not in data:
            errors.append(f"缺少顶层字段: {field}")
        elif not isinstance(data[field], expected_type):
            errors.append(f"字段 '{field}' 类型错误：期望 {expected_type.__name__}，实际 {type(data[field]).__name__}")

    if "current" in data and isinstance(data["current"], str):
        if "characters" in data and isinstance(data["characters"], dict):
            if data["current"] not in data["characters"]:
                warnings.append(f"当前角色 '{data['current']}' 不存在于 characters 中")
    elif "current" in data and not isinstance(data["current"], str):
        pass  # 已在上面的类型检查中报告

    if "characters" in data and isinstance(data["characters"], dict):
        for char_name, char_data in data["characters"].items():
            if not isinstance(char_data, dict):
                errors.append(f"角色 '{char_name}' 数据格式错误：应为 JSON 对象")
                continue

            for field, expected_type in CHARACTER_SCHEMA.items():
                if field not in char_data:
                    warnings.append(f"角色 '{char_name}' 缺少字段: {field}，将使用默认值")
                elif not isinstance(char_data[field], expected_type):
                    errors.append(f"角色 '{char_name}' 的 '{field}' 类型错误：期望 {expected_type.__name__}")

            if "skills" in char_data and isinstance(char_data["skills"], dict):
                for skill_name, level in char_data["skills"].items():
                    if not isinstance(level, int) or not (SKILL_LEVEL_MIN <= level <= SKILL_LEVEL_MAX):
                        warnings.append(
                            f"角色 '{char_name}' 技能 '{skill_name}' 等级无效：{level}，"
                            f"有效范围 {SKILL_LEVEL_MIN}-{SKILL_LEVEL_MAX}"
                        )

            if "market" in char_data and isinstance(char_data["market"], dict):
                for hub in MARKET_HUBS:
                    if hub in char_data["market"]:
                        hub_data = char_data["market"][hub]
                        if not isinstance(hub_data, dict):
                            errors.append(f"角色 '{char_name}' 交易中心 '{hub}' 数据格式错误")
                            continue

                        for standing_key in ["faction_standing", "corp_standing"]:
                            if standing_key in hub_data:
                                val = hub_data[standing_key]
                                if not isinstance(val, int | float):
                                    errors.append(f"角色 '{char_name}' {hub}.{standing_key} 类型错误：期望数字")
                                elif not (STANDING_MIN <= val <= STANDING_MAX):
                                    warnings.append(
                                        f"角色 '{char_name}' {hub}.{standing_key} 值超出范围：{val}，"
                                        f"有效范围 {STANDING_MIN}-{STANDING_MAX}"
                                    )

            if "implants" in char_data and isinstance(char_data["implants"], list):
                if len(char_data["implants"]) > 3:
                    warnings.append(f"角色 '{char_name}' 增效体数量超过 3 个，将截断")

    return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}


def migrate_char_config(data: dict) -> dict:
    """
    迁移旧配置到新格式。添加缺失的默认字段。

    此操作是幂等的：多次运行同一结果。
    不会删除用户已有的配置项。
    """
    if not isinstance(data, dict):
        log.warning("配置数据格式错误，返回默认配置")
        return dict(DEFAULT_CHAR_CONFIG)

    result = dict(data)

    # 确保顶层字段存在
    if "current" not in result:
        result["current"] = DEFAULT_CHAR_CONFIG["current"]

    if "characters" not in result:
        result["characters"] = DEFAULT_CHAR_CONFIG["characters"].copy()
    elif not isinstance(result["characters"], dict):
        result["characters"] = DEFAULT_CHAR_CONFIG["characters"].copy()

    # 迁移每个角色的数据
    for _char_name, char_data in result["characters"].items():
        if not isinstance(char_data, dict):
            continue

        # 确保 skills 字段存在
        if "skills" not in char_data:
            char_data["skills"] = {}
        elif not isinstance(char_data["skills"], dict):
            char_data["skills"] = {}
        else:
            _migrate_legacy_skill_keys(char_data["skills"])

        # 确保 implants 字段存在
        if "implants" not in char_data:
            char_data["implants"] = [None, None, None]
        elif not isinstance(char_data["implants"], list):
            char_data["implants"] = [None, None, None]
        elif len(char_data["implants"]) > 3:
            # 截断到最多 3 个
            char_data["implants"] = char_data["implants"][:3]

        # 确保 market 字段存在
        if "market" not in char_data:
            char_data["market"] = {}
        elif not isinstance(char_data["market"], dict):
            char_data["market"] = {}

        # 确保所有交易中心存在并有正确的子字段
        default_market = DEFAULT_CHAR_CONFIG["characters"]["main"]["market"]  # type: ignore[index]
        for hub in MARKET_HUBS:
            if hub not in char_data["market"]:
                char_data["market"][hub] = dict(default_market[hub])
            elif not isinstance(char_data["market"][hub], dict):
                char_data["market"][hub] = dict(default_market[hub])
            else:
                # 确保子字段存在
                hub_data = char_data["market"][hub]
                for key in ["faction_standing", "corp_standing"]:
                    if key not in hub_data:
                        hub_data[key] = default_market[hub][key]
                    elif not isinstance(hub_data[key], int | float):
                        hub_data[key] = default_market[hub][key]

    return result


# 技能名就是 char_config.json 的键。游戏 2014 年前后改过一批技能名，
# 老配置里存的是旧名 → 改名后读出来全是 0 级（成功率/时长/产线容量全错）。
# 读取时把旧键的值搬到新键；**旧键保留不删**（本函数契约：不删除用户已有配置项）。
_LEGACY_SKILL_KEYS: dict[str, str] = {
    "电子技术": ELECTRONIC_ENGINEERING,
    "机械工程": MECHANICAL_ENGINEERING,
    "量子物理": QUANTUM_PHYSICS,
    "核物理": NUCLEAR_PHYSICS,
    "电磁物理": ELECTROMAGNETIC_PHYSICS,
    "引力子物理": GRAVITON_PHYSICS,
    "等离子物理": PLASMA_PHYSICS,
    "高频激发物理学": HIGH_ENERGY_PHYSICS,
    "小型舰船制造研究": ADVANCED_SMALL_SHIP_CONSTRUCTION,
    "中型舰船制造研究": ADVANCED_MEDIUM_SHIP_CONSTRUCTION,
    "大型舰船制造研究": ADVANCED_LARGE_SHIP_CONSTRUCTION,
    "工业舰船制造研究": ADVANCED_INDUSTRIAL_SHIP_CONSTRUCTION,
    # 「量产技术」与「批量生产学」在 SDE 里是同一个技能（Mass Production），
    # 前者是不存在的旧名；「高级量产技术」是 Advanced Mass Production 的正确名，勿动。
    "量产技术": MASS_PRODUCTION,
}


def _migrate_legacy_skill_keys(skills: dict) -> None:
    """把旧技能名的等级搬到现行名下（就地修改，幂等）。"""
    for old_name, new_name in _LEGACY_SKILL_KEYS.items():
        if old_name not in skills:
            continue
        if new_name not in skills or not skills.get(new_name):
            skills[new_name] = skills[old_name]


# 已输出的校验警告去重集合，避免热路径反复读取配置时刷屏
_LOGGED_CONFIG_WARNINGS: set[str] = set()


def load_char_config(path: str) -> dict:
    """
    读取、校验、迁移一站式函数。

    如果 JSON 损坏，返回默认配置并在日志中记录。
    如果格式有问题，尝试迁移修复。
    """
    from services.infra.json_store import read_json_strict

    data, failed = read_json_strict(path)
    if failed:
        log.error("读取或解析配置文件失败: %s，使用默认配置", path)
        return dict(DEFAULT_CHAR_CONFIG)
    if data is None:
        log.debug("配置文件不存在: %s，使用默认配置", path)
        return dict(DEFAULT_CHAR_CONFIG)

    # 校验配置
    validation = validate_char_config(data)
    if validation["errors"]:
        for error in validation["errors"]:
            log.warning("配置校验错误: %s", error)
    if validation["warnings"]:
        for warning in validation["warnings"]:
            warn_key = f"{path}|{warning}"
            if warn_key in _LOGGED_CONFIG_WARNINGS:
                log.debug("配置校验警告: %s", warning)
            else:
                _LOGGED_CONFIG_WARNINGS.add(warn_key)
                log.info("配置校验警告: %s", warning)

    # 迁移配置
    migrated = migrate_char_config(data)

    return migrated
