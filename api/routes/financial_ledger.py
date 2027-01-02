"""长期财务账本路由：总览、单品盈亏、批次明细、人工纠偏、同步、设置与 CSV 导出。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel

from services.market import financial_ledger_service as svc

router = APIRouter()


class FinancialEntryPatchRequest(BaseModel):
    """人工纠偏请求体。"""

    is_ignored: bool | None = None
    manual_unit_cost: float | None = None
    adopt_estimated: bool = False
    type_id: int | None = None
    owner_type: str | None = None
    owner_id: int | None = None


class FinancialSettingsPatchRequest(BaseModel):
    """财务账本口径设置请求体。"""

    fuel_blocks_as_expense: bool | None = None


class ManualLedgerEntryRequest(BaseModel):
    """离线手动记账请求体。"""

    type_id: int
    side: str = "sell"
    quantity: int
    unit_price: float
    date_iso: str = ""


@router.post("/sync")
def sync_financial_ledger(include_corp: bool | None = Query(default=None)) -> dict[str, Any]:
    """从 ESI 增量归档个人角色与小军团（部门 1..7）钱包交易与流水。"""
    return svc.sync_financial_ledger(include_corp=include_corp)


@router.get("/overview")
def get_financial_overview(
    owner: str = Query(default="all"),
    range_key: str = Query(default="30d"),
    exclude_internal: bool = Query(default=True),
) -> dict[str, Any]:
    """返回财务总览 KPI、经营净现金流与已实现损益双曲线、4 项费用拆解与 Top 10。"""
    return svc.get_financial_overview(
        owner=owner,
        range_key=range_key,
        exclude_internal=exclude_internal,
    )


@router.get("/items")
def get_financial_items(
    owner: str = Query(default="all"),
    range_key: str = Query(default="30d"),
    exclude_internal: bool = Query(default=True),
    mode: str = Query(default="all"),
    q: str = Query(default=""),
    only_sold: bool = Query(default=True),
    hide_materials: bool = Query(default=False),
) -> dict[str, Any]:
    """返回全量单品与产线盈亏榜（默认仅展示已售出物品，支持隐藏基础原料）。"""
    return svc.get_financial_items(
        owner=owner,
        range_key=range_key,
        exclude_internal=exclude_internal,
        mode=mode,
        q=q,
        only_sold=only_sold,
        hide_materials=hide_materials,
    )


@router.post("/manual-entry")
def post_manual_ledger_entry(body: ManualLedgerEntryRequest) -> dict[str, Any]:
    """新增一条离线手动买卖记账记录，供未配置 ESI 用户直接驱动损益分析。"""
    res = svc.add_manual_ledger_entry(
        type_id=body.type_id,
        side=body.side,
        quantity=body.quantity,
        unit_price=body.unit_price,
        date_iso=body.date_iso,
    )
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=str(res.get("error") or "记账失败"))
    return res


@router.get("/items/{type_id}/lots")
def get_financial_item_lots(
    type_id: int,
    owner: str = Query(default="all"),
) -> dict[str, Any]:
    """下钻查询指定物品的入库成本批次与卖出交易明细。"""
    return svc.get_item_lots(type_id, owner=owner)


@router.patch("/entries/{kind}/{entry_id}")
def patch_financial_entry(
    kind: str,
    entry_id: int,
    body: FinancialEntryPatchRequest,
) -> dict[str, Any]:
    """忽略/恢复交易或批次、手动覆写单位成本或一键采纳市场估算成本。"""
    res = svc.patch_ledger_entry(
        kind,
        entry_id,
        is_ignored=body.is_ignored,
        manual_unit_cost=body.manual_unit_cost,
        adopt_estimated=body.adopt_estimated,
        type_id=body.type_id,
        owner_type=body.owner_type,
        owner_id=body.owner_id,
    )
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=str(res.get("error") or "更新失败"))
    return res


@router.patch("/settings")
def patch_financial_settings(body: FinancialSettingsPatchRequest) -> dict[str, Any]:
    """更新财务账本口径设置（含燃料块是否计入设施运营支出）。"""
    return {"ok": True, "settings": svc.update_ledger_settings(fuel_blocks_as_expense=body.fuel_blocks_as_expense)}


@router.get("/export.csv")
def export_financial_csv(
    owner: str = Query(default="all"),
    range_key: str = Query(default="30d"),
    exclude_internal: bool = Query(default=True),
) -> Response:
    """导出 UTF-8 BOM CSV 单品与产线盈亏对账表。"""
    content = svc.export_ledger_csv(
        owner=owner,
        range_key=range_key,
        exclude_internal=exclude_internal,
    )
    return Response(
        content=content.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="eve_financial_ledger.csv"'},
    )
