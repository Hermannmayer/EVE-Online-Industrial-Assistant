"""SDE universe/ 星系与星门宇宙缓存解析、路径区域反查及名称映射。"""

import asyncio
import json
import os
import tempfile
import time
import zipfile
from collections.abc import Callable, Mapping

import yaml

from core.logger import log
from core.paths import is_frozen


def _universe_cache_has_names(systems: list) -> bool:
    """universe JSON 缓存有效性：至少一个星系带非空名。

    旧版缓存（名称全空，写入后污染 solar_system 表）应视为损坏，触发重新解析。
    """
    for s in systems:
        if (s.get("solar_system_name") or "").strip():
            return True
    return False


def _localized_name(data: Mapping) -> str:
    """取本地化名称里的 `en`（再退 `zh`/纯字符串）；没有 → 空串。"""
    name = data.get("name") if isinstance(data, Mapping) else None
    if isinstance(name, str):
        return name
    if isinstance(name, Mapping):
        for key in ("en", "zh"):
            value = name.get(key)
            if value:
                return str(value)
    return ""


def _flat_zip_systems(zf: zipfile.ZipFile) -> list[dict]:
    """新源（扁平布局）`mapSolarSystems.yaml` → 与旧 universe 解析同形的 systems 列表。

    新源把星系/区域/星座信息内联（`mapSolarSystems.yaml` 每项含 name/regionID/
    constellationID/securityStatus/starID），不再有 `universe/` 目录树。
    """
    from . import sde_cache as _mod

    loader = getattr(_mod.yaml, "CSafeLoader", _mod.yaml.SafeLoader)
    systems: list[dict] = []
    try:
        raw = zf.read("mapSolarSystems.yaml").decode("utf-8")
        data = _mod.yaml.load(raw, Loader=loader) or {}
    except (KeyError, yaml.YAMLError, UnicodeDecodeError) as e:
        log.warning("新源 mapSolarSystems.yaml 解析失败，universe 数据为空: %s", e)
        return systems
    if not isinstance(data, dict):
        return systems
    for sid, item in data.items():
        if not isinstance(item, dict):
            continue
        try:
            system_id = int(sid)
        except (TypeError, ValueError):
            continue
        rid = item.get("regionID")
        cid = item.get("constellationID")
        security = item.get("securityStatus", item.get("security", 0.0))
        name = _localized_name(item)
        systems.append(
            {
                "solar_system_id": system_id,
                "solar_system_name": name,
                "security": security if security is not None else 0.0,
                "solarSystemID": system_id,
                "solarSystemName": name,
                "region_id": int(rid) if rid is not None else None,
                "constellation_id": int(cid) if cid is not None else None,
                "regionID": int(rid) if rid is not None else None,
                "constellationID": int(cid) if cid is not None else None,
            }
        )
    return systems


def _flat_zip_regions(zf: zipfile.ZipFile) -> list[dict]:
    """新源（扁平布局）`mapRegions.yaml` → regions 列表。"""
    from . import sde_cache as _mod

    loader = getattr(_mod.yaml, "CSafeLoader", _mod.yaml.SafeLoader)
    regions: list[dict] = []
    try:
        data = _mod.yaml.load(zf.read("mapRegions.yaml").decode("utf-8"), Loader=loader) or {}
    except (KeyError, yaml.YAMLError, UnicodeDecodeError):
        return regions
    if not isinstance(data, dict):
        return regions
    for raw_id, item in data.items():
        if not isinstance(item, dict):
            continue
        try:
            region_id = int(raw_id)
        except (TypeError, ValueError):
            continue
        regions.append({"region_id": region_id, "region_name": _localized_name(item)})
    return regions


def _flat_zip_stargates(zf: zipfile.ZipFile) -> list[dict]:
    """新源（扁平布局）`mapStargates.yaml` → stargates 列表。"""
    from . import sde_cache as _mod

    loader = getattr(_mod.yaml, "CSafeLoader", _mod.yaml.SafeLoader)
    stargates: list[dict] = []
    try:
        data = _mod.yaml.load(zf.read("mapStargates.yaml").decode("utf-8"), Loader=loader) or {}
    except (KeyError, yaml.YAMLError, UnicodeDecodeError):
        return stargates
    if not isinstance(data, dict):
        return stargates
    for raw_id, item in data.items():
        if not isinstance(item, dict):
            continue
        try:
            sg_id = int(raw_id)
            sys_id = int(item.get("solarSystemID") or 0)
            dest_raw = item.get("destination")
            if isinstance(dest_raw, dict):
                dest_id = int(dest_raw.get("stargateID") or dest_raw.get("solarSystemID") or 0)
            else:
                dest_id = int(dest_raw or 0)
        except (TypeError, ValueError):
            continue
        if sg_id and sys_id and dest_id:
            stargates.append(
                {
                    "stargate_id": sg_id,
                    "solar_system_id": sys_id,
                    "destination_system_id": dest_id,
                }
            )
    return stargates


def _flat_name_map(zf: zipfile.ZipFile) -> dict[int, str]:
    """新源：从 mapRegions/mapConstellations/mapSolarSystems 的名称内联字段建 `{id: en名}`。"""
    from . import sde_cache as _mod

    loader = getattr(_mod.yaml, "CSafeLoader", _mod.yaml.SafeLoader)
    result: dict[int, str] = {}
    for member in ("mapRegions.yaml", "mapConstellations.yaml", "mapSolarSystems.yaml"):
        try:
            data = _mod.yaml.load(zf.read(member).decode("utf-8"), Loader=loader) or {}
        except (KeyError, yaml.YAMLError, UnicodeDecodeError):
            continue
        if not isinstance(data, dict):
            continue
        for raw_id, item in data.items():
            try:
                item_id = int(raw_id)
            except (TypeError, ValueError):
                continue
            name = _localized_name(item) if isinstance(item, Mapping) else ""
            if name:
                result[item_id] = name
    return result


def _build_name_map(zip_path: str) -> dict[int, str]:
    """从 bsd/invNames.yaml 构建 {itemID: itemName} 映射（名称按 itemID 索引）。"""
    from . import sde_cache as _mod

    json_path = os.path.splitext(zip_path)[0] + "_invnames.json"
    try:
        if os.path.exists(json_path) and os.path.getmtime(json_path) >= os.path.getmtime(zip_path):
            with open(json_path, encoding="utf-8") as f:
                cached = json.load(f)
            if isinstance(cached, dict):
                return {int(k): str(v) for k, v in cached.items()}
    except Exception:
        log.debug("invNames 磁盘缓存读取失败，回退重新解析", exc_info=True)

    result: dict[int, str] = {}
    _Loader = getattr(_mod.yaml, "CSafeLoader", _mod.yaml.SafeLoader)
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            if _mod._zip_layout_source(zf) == _mod.SDE_SOURCE_STATIC_DATA:
                result = _mod._flat_name_map(zf)
            else:
                info = zf.getinfo("bsd/invNames.yaml")
                _mod.validate_zip_member(info)
                with zf.open(info, "r") as f:
                    rows = _mod.yaml.load(f, Loader=_Loader) or []
                for row in rows:
                    if isinstance(row, dict) and row.get("itemName"):
                        try:
                            result[int(row["itemID"])] = row["itemName"]
                        except (TypeError, ValueError):
                            continue
    except Exception as e:
        log.warning("SDE 名称解析失败，星系名将为空: %s", e)
        return result

    try:
        d = os.path.dirname(json_path)
        if d:
            os.makedirs(d, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=d, prefix=".invnames_", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(result, f, ensure_ascii=False)
            os.replace(tmp, json_path)
        except Exception:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
    except Exception:
        log.debug("invNames JSON 写入失败（只影响下次解析速度）", exc_info=True)
    return result


def _normalize_system_dir(name: str) -> str:
    """星系目录名 ↔ 库内星系名的宽松匹配键（去空格/大小写/标点）。

    实测 `Old Man Star`（库内名）↔ `OldManStar`（SDE 目录名）这类差异；
    归一后 8,437 个星系只剩 2 个对不上（plexMarketSystem / J140208）。
    """
    return "".join(ch for ch in str(name or "").lower() if ch.isalnum())


def _universe_geo_maps(zf: zipfile.ZipFile) -> tuple[dict[tuple[str, str], int], dict[tuple[str, str, str], int]]:
    """只读 region.yaml + constellation.yaml，返回「路径目录 → ID」两张映射。"""
    from . import sde_cache as _mod

    region_file = _mod._UNIVERSE_REGION_FILE
    constellation_file = _mod._UNIVERSE_CONSTELLATION_FILE
    region_by_dir: dict[tuple[str, str], int] = {}
    const_by_dir: dict[tuple[str, str, str], int] = {}
    for name in zf.namelist():
        parts = name.split("/")
        if len(parts) == 4 and parts[0] == "universe" and parts[3] == region_file:
            try:
                data = _mod.yaml.safe_load(zf.read(name)) or {}
                region_id = data.get("regionID") if isinstance(data, dict) else None
                if region_id is not None:
                    region_by_dir[(parts[1], parts[2])] = int(region_id)
            except (yaml.YAMLError, UnicodeDecodeError, ValueError, TypeError):
                continue
        elif len(parts) == 5 and parts[0] == "universe" and parts[4] == constellation_file:
            try:
                data = _mod.yaml.safe_load(zf.read(name)) or {}
                constellation_id = data.get("constellationID") if isinstance(data, dict) else None
                if constellation_id is not None:
                    const_by_dir[(parts[1], parts[2], parts[3])] = int(constellation_id)
            except (yaml.YAMLError, UnicodeDecodeError, ValueError, TypeError):
                continue
    return region_by_dir, const_by_dir


def load_universe_geo_maps(zip_path: str) -> tuple[dict[tuple[str, str], int], dict[tuple[str, str, str], int]]:
    """`_universe_geo_maps` 的路径版（供 `asyncio.to_thread` 在后台线程调用）。"""
    from . import sde_cache as _mod

    with zipfile.ZipFile(zip_path) as zf:
        return _mod._universe_geo_maps(zf)


def _universe_path_geo(
    path: str,
    geo_maps: tuple[dict[tuple[str, str], int], dict[tuple[str, str, str], int]] | None,
) -> tuple[int | None, int | None]:
    """一条 universe 路径 → `(region_id, constellation_id)`（推不出 → None）。"""
    if geo_maps is None:
        return None, None
    parts = path.split("/")
    if len(parts) < 6:
        return None, None
    region_by_dir, const_by_dir = geo_maps
    return region_by_dir.get((parts[1], parts[2])), const_by_dir.get((parts[1], parts[2], parts[3]))


def load_universe_geo(
    zip_path: str,
    name_to_id: Mapping[str, int] | None = None,
) -> dict[int, tuple[int | None, int | None]]:
    """从 SDE zip 的 universe 路径层级解析 `{solar_system_id: (region_id, constellation_id)}`。

    **只读 1,288 个 region/constellation YAML**（不解析星系 YAML，原因见本节注释）。
    星系 ID 的确定顺序：
      1. 星系目录名是数字（abyssal/void 域）→ 直接当 ID；
      2. 否则用 `name_to_id`（调用方给的 星系名→ID 反查，匹配前做 `_normalize_system_dir` 归一）；
      3. 仍匹配不上（归一后实测仅 2 个目录，如 plexMarketSystem/J140208）→ 读该星系
         YAML 的 `solarSystemID` 兜底（只多读个位数文件）。
    推不出 ID 或父级 ID 的项不进结果（调用方保留 NULL，不误写）。
    """
    from . import sde_cache as _mod

    normalized: dict[str, int] = {}
    for name, system_id in (name_to_id or {}).items():
        key = _normalize_system_dir(name)
        if key:
            normalized.setdefault(key, int(system_id))
    geo: dict[int, tuple[int | None, int | None]] = {}
    with zipfile.ZipFile(zip_path) as zf:
        if _mod._zip_layout_source(zf) == _mod.SDE_SOURCE_STATIC_DATA:
            # 新扁平包：mapSolarSystems.yaml 每项直接带 regionID/constellationID
            for system in _mod._flat_zip_systems(zf):
                sid = system.get("solar_system_id")
                if sid is not None:
                    geo[int(sid)] = (system.get("region_id"), system.get("constellation_id"))
            return geo
        geo_maps = _mod._universe_geo_maps(zf)
        for path in zf.namelist():
            if not path.startswith("universe/") or not path.endswith(_mod._UNIVERSE_SYSTEM_SUFFIXES):
                continue
            parts = path.split("/")
            if len(parts) < 6:
                continue
            dir_name = parts[4]
            dir_system_id: int | None = (
                int(dir_name) if dir_name.isdigit() else normalized.get(_normalize_system_dir(dir_name))
            )
            if not dir_system_id:
                # 目录名既不是数字、库内名称也匹配不上：只对这极少数目录读一次该星系
                # YAML 拿权威 solarSystemID，避免留下永久 NULL（也避免每次启动重复回填）。
                try:
                    data = _mod.yaml.safe_load(zf.read(path)) or {}
                    raw_id = data.get("solarSystemID")
                except (KeyError, TypeError, ValueError, yaml.YAMLError, UnicodeDecodeError):
                    continue
                if raw_id is None:
                    continue
                try:
                    dir_system_id = int(raw_id)
                except (TypeError, ValueError):
                    continue
            geo[int(dir_system_id)] = _universe_path_geo(path, geo_maps)
    return geo


def _attach_universe_geo(systems: list[dict], geo: Mapping[int, tuple[int | None, int | None]]) -> int:
    """给 systems 附上 `region_id`/`constellation_id`（只填 None，不覆盖已有值）。"""
    filled = 0
    for system in systems:
        raw_system_id = system.get("solar_system_id") or system.get("solarSystemID")
        if raw_system_id is None:
            continue
        try:
            system_id = int(raw_system_id)
        except (TypeError, ValueError):
            continue
        region_id, constellation_id = geo.get(system_id, (None, None))
        if region_id is None and constellation_id is None:
            continue
        if system.get("region_id") is None and region_id is not None:
            system["region_id"] = region_id
            system["regionID"] = region_id
            filled += 1
        if system.get("constellation_id") is None and constellation_id is not None:
            system["constellation_id"] = constellation_id
            system["constellationID"] = constellation_id
    return filled


def _fast_parse_solarsystem_yaml(raw: str, loader: object) -> dict[str, object]:
    """极简逐行提取 solarsystem.yaml 所需的 4 个字段，跳过 planets/moons/position 大块数据。"""
    from . import sde_cache as _mod

    result: dict[str, object] = {}
    stargates: dict[int, dict[str, int]] = {}
    in_stargates = False
    cur_sg_id: int | None = None

    for line in raw.splitlines():
        if not line or line.lstrip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        stripped = line.strip()
        if indent == 0:
            in_stargates = False
            cur_sg_id = None
            if stripped.startswith("solarSystemID:"):
                val = stripped.split(":", 1)[1].strip()
                if val.lstrip("-").isdigit():
                    result["solarSystemID"] = int(val)
            elif stripped.startswith("security:"):
                val = stripped.split(":", 1)[1].strip()
                try:
                    result["security"] = float(val)
                except ValueError:
                    pass
            elif stripped.startswith("securityStatus:"):
                val = stripped.split(":", 1)[1].strip()
                try:
                    result["securityStatus"] = float(val)
                except ValueError:
                    pass
            elif stripped.startswith("solarSystemName:"):
                val = stripped.split(":", 1)[1].strip().strip("'\"")
                result["solarSystemName"] = val
            elif stripped == "stargates:":
                in_stargates = True
        elif in_stargates:
            if stripped.endswith(":") and stripped[:-1].isdigit():
                cur_sg_id = int(stripped[:-1])
            elif cur_sg_id is not None and stripped.startswith("destination:"):
                val = stripped.split(":", 1)[1].strip()
                if val.isdigit():
                    stargates[cur_sg_id] = {"destination": int(val)}

    if "solarSystemID" not in result:
        return _mod.yaml.load(raw, Loader=loader) or {}
    if stargates:
        result["stargates"] = stargates
    return result


def _parse_universe_chunk(
    paths: list[str],
    zip_path: str,
    name_map: dict[int, str] | None = None,
    geo_maps: tuple[dict[tuple[str, str], int], dict[tuple[str, str, str], int]] | None = None,
) -> tuple[list, list, list, list]:
    """在线程池/进程池 worker 中解析一批 universe YAML 文件（CSafeLoader）

    兼容新旧两种 SDE 格式：
      - 新格式：region/constellation/solarsystem.yaml 仅含 ID，名称走 name_map
        （bsd/invNames.yaml 按 itemID 索引）；stargates 内嵌在 solarsystem.yaml（键 destination）
      - 旧格式：system.yaml 内联 solarSystemName；stargates 独立目录（destinationID）

    Args:
        paths: 该 worker 负责的 universe YAML 路径列表
        zip_path: SDE zip 路径
        name_map: {itemID: itemName} 名称映射（可选，缺失时名称兜底空串）
        geo_maps: `(区域目录→regionID, 星座目录→constellationID)`；星系 YAML 本身没有
            区域归属，必须从**路径层级**推（见本节注释）。None → 不填（region_id=None）

    Returns:
        (regions, constellations, systems, stargates)
    """
    from . import sde_cache as _mod

    _Loader = getattr(_mod.yaml, "CSafeLoader", _mod.yaml.SafeLoader)
    name_map = name_map or {}
    regions: list[dict] = []
    constellations: list[dict] = []
    systems: list[dict] = []
    stargates: list[dict] = []

    with zipfile.ZipFile(zip_path, "r") as zf:
        for path in paths:
            try:
                raw = zf.read(path).decode("utf-8")
            except Exception:
                # 吞的是 zip 成员读取/解码异常：单个坏文件不应中断整批解析
                log.debug("universe YAML 成员读取失败，跳过该文件: %s", path, exc_info=True)
                continue

            try:
                if path.endswith("solarsystem.yaml") or path.endswith("system.yaml"):
                    data: dict = _fast_parse_solarsystem_yaml(raw, _Loader)
                else:
                    data = _mod.yaml.load(raw, Loader=_Loader) or {}
            except Exception:
                # 吞的是 YAML 语法/结构异常：跳过坏文件继续解析其余（缺星系会在日志可见）
                log.warning("universe YAML 解析失败，跳过该文件: %s", path, exc_info=True)
                continue

            parts = path.split("/")

            if "region.yaml" in path:
                region_id = data.get("regionID")
                if region_id is not None:
                    rid = int(region_id)
                    data["region_id"] = rid
                    data["region_name"] = name_map.get(rid, data.get("regionName", ""))
                    regions.append(data)

            elif "constellation.yaml" in path:
                cid = data.get("constellationID")
                if cid is not None:
                    cid = int(cid)
                    data["constellation_id"] = cid
                    data["constellation_name"] = name_map.get(cid, data.get("constellationName", ""))
                    constellations.append(data)

            elif path.endswith("solarsystem.yaml") or path.endswith("system.yaml"):
                sid = data.get("solarSystemID")
                if sid is not None:
                    sid = int(sid)
                    # 区域/星座归属只能从路径层级推（星系 YAML 里没有 regionID）
                    region_id, constellation_id = _universe_path_geo(path, geo_maps)
                    # 只保留业务字段（写入 solar_system 表用），避免把整个 YAML
                    # （stargates/planets/position 等）塞进 JSON 缓存导致体积膨胀
                    systems.append(
                        {
                            "solar_system_id": sid,
                            "solar_system_name": name_map.get(sid, data.get("solarSystemName", "")),
                            "security": data.get("security", data.get("securityStatus", 0.0)),
                            # 兼容键：write_universe 走 solar_system_id/solarSystemID 等 or 读取
                            "solarSystemID": sid,
                            "solarSystemName": data.get("solarSystemName", ""),
                            "region_id": region_id,
                            "constellation_id": constellation_id,
                            "regionID": region_id,
                            "constellationID": constellation_id,
                        }
                    )
                    # 新格式：stargates 内嵌（键为 stargate_id，值为 {"destination": system_id}）
                    for sg_id, sg in (data.get("stargates") or {}).items():
                        dest = sg.get("destination") if isinstance(sg, dict) else None
                        if dest is not None:
                            stargates.append(
                                {
                                    "stargate_id": int(sg_id),
                                    "solar_system_id": sid,
                                    "destination_system_id": int(dest),
                                }
                            )

            elif "stargates/" in path:
                # 旧格式：独立目录，destinationID
                try:
                    sg_id = int(parts[-1].replace(".yaml", ""))
                    sys_id = int(parts[-3])
                except (ValueError, IndexError):
                    continue
                dest_id = data.get("destinationID")
                if sg_id and dest_id is not None:
                    stargates.append(
                        {
                            "stargate_id": sg_id,
                            "solar_system_id": sys_id,
                            "destination_system_id": int(dest_id),
                        }
                    )

    return regions, constellations, systems, stargates


def _parse_universe_chunk_with_names(
    paths: list[str],
    zip_path: str,
    geo_maps: tuple[dict[tuple[str, str], int], dict[tuple[str, str, str], int]] | None = None,
) -> tuple[list, list, list, list]:
    """进程池 worker：先加载名称映射（pkl 缓存秒级），再解析一批星系 YAML。

    name_map 有 50 万条 itemID→name，若作为参数 pickle 传给每个子进程开销大；
    改为各子进程独立从磁盘 pkl（_build_name_map 缓存）加载，参数只剩 paths/zip_path/geo_maps。
    """
    name_map = _build_name_map(zip_path)
    return _parse_universe_chunk(paths, zip_path, name_map, geo_maps)


async def ensure_universe_cache(progress_cb: Callable[[int, str], None] | None = None):
    """确保 SDE zip 已缓存，解析 universe/ 下全部星系并返回星系数据

    region/constellation 不再作为独立表导入，但**必须用于给星系附区域归属**
    （`solar_system.region_id`，订单「是否在首位」按挂单地点反查区域要用）；
    stargate 无业务读取，仍不解析。

    返回: (regions, constellations, systems, stargates)，其中 regions/constellations/
          stargates 恒为空，systems 为星系 dict 列表（含 region_id / constellation_id，
          由路径层级 geo_maps 附带），供 sde_loader.write_universe 写入。
    """
    from . import sde_cache as _mod

    await _mod.ensure_sde_cache(progress_cb)

    sde_zip_path = _mod.SDE_ZIP_PATH
    universe_cache_path = _mod.UNIVERSE_CACHE_PATH

    if not os.path.exists(sde_zip_path):
        log.warning("SDE 压缩包未缓存，无法处理 universe 数据")
        return [], [], [], []

    # JSON 缓存快速路径：避免每次从 ZIP 解析 6000+ 星系 YAML
    if os.path.exists(universe_cache_path):
        try:
            with open(universe_cache_path, encoding="utf-8") as f:
                data = json.load(f)
            cached_systems = data.get("systems", [])
            cached_regions = data.get("regions", [])
            cached_stargates = data.get("stargates", [])
            cached_source = data.get("source")
            if cached_source not in (None, _mod.sde_source()) and cached_source != _mod.SDE_SOURCE_LEGACY:
                # 换源（legacy ↔ static-data）→ 旧缓存不可复用（名称/归属口径可能不同）
                log.info("universe 缓存来自其它发布源（%s），丢弃并重新解析", cached_source)
                cached_systems = []
            if not _universe_cache_has_names(cached_systems):
                # 旧缓存星系名全空（写入会污染 solar_system 表）→ 丢弃缓存重新解析
                log.warning("universe 缓存星系名为空，丢弃并重新解析")
            elif cached_systems and (not cached_stargates or not cached_regions) and os.path.exists(sde_zip_path):
                log.info("universe 缓存缺少 regions/stargates，重新解析以补齐星门图")
            else:
                # 旧缓存（task-15 之前生成的）systems 里没有 region_id/constellation_id：
                # 用路径层级便宜地补上（只读 1,288 个小 YAML，不重解 8,437 个星系文件）。
                # zip 缺失/损坏时保留原缓存继续用（区域归属缺失只影响订单「位次」判定，
                # 绝不能因此让 universe 缓存整体不可用）。
                if any(s.get("region_id") is None for s in cached_systems):
                    name_to_id = {
                        str(s.get("solar_system_name") or ""): int(s.get("solar_system_id") or 0)
                        for s in cached_systems
                        if s.get("solar_system_name")
                    }
                    try:
                        geo = await asyncio.to_thread(_mod.load_universe_geo, sde_zip_path, name_to_id)
                        filled = _attach_universe_geo(cached_systems, geo)
                        if filled:
                            log.info("universe 缓存已补区域归属: %s 个星系", filled)
                            try:
                                tmp_path = f"{universe_cache_path}.{os.getpid()}.tmp"
                                with open(tmp_path, "w", encoding="utf-8") as wf:
                                    json.dump(data, wf, ensure_ascii=False)
                                os.replace(tmp_path, universe_cache_path)
                            except OSError:
                                log.debug("写回补齐后的 universe 缓存失败（不影响本次使用）", exc_info=True)
                    except (OSError, zipfile.BadZipFile) as e:
                        log.warning("universe 缓存区域归属补齐失败（zip 不可用，保留原缓存）: %s", e)
                log.info(
                    "Universe JSON 缓存已加载: %s systems / %s regions / %s stargates",
                    len(cached_systems),
                    len(cached_regions),
                    len(cached_stargates),
                )
                return cached_regions, [], cached_systems, cached_stargates
        except Exception as e:
            log.warning(f"Universe JSON 缓存读取失败，重新解析: {e}")

    # 新源（扁平 102 文件包）专用快速路径：直接读 mapSolarSystems.yaml（无需 universe/ 目录树）
    try:
        with zipfile.ZipFile(sde_zip_path, "r") as zf:
            if _mod._zip_layout_source(zf) == _mod.SDE_SOURCE_STATIC_DATA:
                flat_systems = _mod._flat_zip_systems(zf)
                flat_regions = _flat_zip_regions(zf)
                flat_stargates = _flat_zip_stargates(zf)
                log.info(
                    "新源扁平布局：解析 %s 个星系 / %s 个星域 / %s 条星门",
                    len(flat_systems),
                    len(flat_regions),
                    len(flat_stargates),
                )
                try:
                    tmp_path = universe_cache_path + ".tmp"
                    with open(tmp_path, "w", encoding="utf-8") as f:
                        json.dump(
                            {
                                "regions": flat_regions,
                                "systems": flat_systems,
                                "stargates": flat_stargates,
                                "source": _mod.SDE_SOURCE_STATIC_DATA,
                            },
                            f,
                            ensure_ascii=False,
                        )
                    os.replace(tmp_path, universe_cache_path)
                    log.info("Universe 数据已缓存至: %s（source=static-data）", universe_cache_path)
                except Exception as e:
                    log.warning("Universe JSON 缓存写入失败（不影响使用）: %s", e)
                return flat_regions, [], flat_systems, flat_stargates
    except (zipfile.BadZipFile, OSError):
        pass

    log.info("正在并行解析 universe/ 星系 YAML 文件...")
    if progress_cb:
        progress_cb(10, "解析星系目录...")
    loop = asyncio.get_running_loop()
    # 星系归属只能从路径层级推：先读 113 个 region.yaml + 1,175 个 constellation.yaml（~1.3s）
    geo_maps = await loop.run_in_executor(None, _mod.load_universe_geo_maps, sde_zip_path)
    # 名称在 bsd/invNames.yaml（按 itemID 索引），解析前先确保主进程构建好
    # invnames.pkl（首次 ~28s，之后秒级；子进程 worker 各自从 pkl 加载）。
    # 同步解析会阻塞事件循环（进度停在 10% 的观感），移入默认线程池执行。
    # 返回值丢弃：主进程只需预热 invnames.pkl 缓存（子进程/线程从磁盘各加载各的）。
    name_map = await loop.run_in_executor(None, _mod._build_name_map, sde_zip_path)
    with zipfile.ZipFile(sde_zip_path, "r") as zf:
        # 只解析星系文件（stargates 无业务使用，跳过；region/constellation 已由
        # geo_maps 从路径层级读好，不单独解析为表）
        all_paths = [
            p
            for p in zf.namelist()
            if p.startswith("universe/") and (p.endswith("solarsystem.yaml") or p.endswith("system.yaml"))
        ]
    total = len(all_paths)
    log.info(f"共 {total} 个星系 YAML 文件需要解析")
    if progress_cb:
        progress_cb(15, f"解析 {total} 个星系 YAML...")

    # 按 CPU 核心数并行切块（yaml 解析为 CPU 密集型）
    workers = min(os.cpu_count() or 2, 8)
    chunks = [all_paths[i::workers] for i in range(workers) if all_paths[i::workers]]

    t0 = time.time()
    systems: list[dict] = []
    stargates: list[dict] = []
    regions_seen: dict[int, str] = {}
    for (_cluster, region_dir), rid in (geo_maps[0] or {}).items():
        if rid not in regions_seen:
            regions_seen[int(rid)] = name_map.get(int(rid)) or region_dir
    regions: list[dict] = [{"region_id": rid, "region_name": rname} for rid, rname in sorted(regions_seen.items())]

    # PyYAML C loader 的构造阶段持有 GIL，线程并行无效（8 线程 ≈ 单线程 ~168s），
    # 多进程真并行是唯一出路。文件量小（<200）时进程池启动开销不划算，直接线程池。
    # 冻结环境下 ProcessPoolExecutor 的 spawn 会重入主模块：
    # 无 freeze_support 时子进程挂起且不抛异常，回退兜底救不了 → 一律走线程池。
    if len(all_paths) < 200 or is_frozen():
        results = await asyncio.gather(
            *[asyncio.to_thread(_parse_universe_chunk_with_names, chunk, sde_zip_path, geo_maps) for chunk in chunks]
        )
    else:
        try:
            from concurrent.futures import ProcessPoolExecutor

            with ProcessPoolExecutor(max_workers=workers) as pool:
                results = await asyncio.gather(
                    *[
                        loop.run_in_executor(pool, _parse_universe_chunk_with_names, chunk, sde_zip_path, geo_maps)
                        for chunk in chunks
                    ]
                )
        except Exception:
            log.warning("多进程解析不可用，回退线程池（较慢）", exc_info=True)
            results = await asyncio.gather(
                *[
                    asyncio.to_thread(_parse_universe_chunk_with_names, chunk, sde_zip_path, geo_maps)
                    for chunk in chunks
                ]
            )
    for _r_regions, _r_const, r_sys, r_sg in results:
        systems.extend(r_sys)
        stargates.extend(r_sg)

    elapsed = time.time() - t0
    log.info(
        f"Universe 解析完成: {len(systems)} systems / {len(regions)} regions / {len(stargates)} stargates（耗时 {elapsed:.0f}s, {workers} workers）"
    )
    if progress_cb:
        progress_cb(70, "星系数据解析完成")

    # 缓存为 JSON（下次启动秒级加载）
    try:
        tmp_path = universe_cache_path + ".tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump({"regions": regions, "systems": systems, "stargates": stargates}, f, ensure_ascii=False)
        os.replace(tmp_path, universe_cache_path)
        log.info(f"Universe 数据已缓存至: {universe_cache_path}")
    except Exception as e:
        log.warning(f"Universe JSON 缓存写入失败（不影响使用）: {e}")

    return regions, [], systems, stargates
