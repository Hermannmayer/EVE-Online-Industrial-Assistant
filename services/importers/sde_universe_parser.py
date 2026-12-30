"""SDE universe YAML 极简解析与分块 worker 工具（自 sde_universe.py 拆分）。"""

from __future__ import annotations

import zipfile
from typing import Any

from core.logger import log
from services.importers import sde_constants as _mod


def _fast_parse_solarsystem_yaml(raw: str, loader: object) -> dict[str, object]:
    """极简逐行提取 solarsystem.yaml 所需的 4 个字段，跳过 planets/moons/position 大块数据。"""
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
    *,
    path_geo_fn: Any = None,
) -> tuple[list, list, list, list]:
    """在线程池/进程池 worker 中解析一批 universe YAML 文件（CSafeLoader）。"""
    loader = getattr(_mod.yaml, "CSafeLoader", _mod.yaml.SafeLoader)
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
                log.debug("universe YAML 成员读取失败，跳过该文件: %s", path, exc_info=True)
                continue

            try:
                if path.endswith("solarsystem.yaml") or path.endswith("system.yaml"):
                    data: dict = _fast_parse_solarsystem_yaml(raw, loader)
                else:
                    data = _mod.yaml.load(raw, Loader=loader) or {}
            except Exception:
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
                    region_id, constellation_id = (
                        path_geo_fn(path, geo_maps) if path_geo_fn is not None else (None, None)
                    )
                    systems.append(
                        {
                            "solar_system_id": sid,
                            "solar_system_name": name_map.get(sid, data.get("solarSystemName", "")),
                            "security": data.get("security", data.get("securityStatus", 0.0)),
                            "solarSystemID": sid,
                            "solarSystemName": data.get("solarSystemName", ""),
                            "region_id": region_id,
                            "constellation_id": constellation_id,
                            "regionID": region_id,
                            "constellationID": constellation_id,
                        }
                    )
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


__all__ = ["_fast_parse_solarsystem_yaml", "_parse_universe_chunk"]
