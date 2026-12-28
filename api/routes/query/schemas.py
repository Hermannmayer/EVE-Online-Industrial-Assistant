"""物品查询域路由共享的 Pydantic 请求模型。"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class MarketLogsDiffRequest(BaseModel):
    """Marketlogs 导出差异预览与可选落库请求。"""

    csv_text: str | None = Field(default=None, description="直接粘贴或上传的挂单导出 CSV/TSV 文本")
    use_latest_export: bool = Field(default=False, description="是否从游戏默认 Marketlogs 目录自动读取最新文件")
    apply: bool = Field(default=False, description="true 时写入挂单并按 outcomes 落账")
    outcomes: list[dict[str, Any]] | None = Field(default=None, description="每条变动的处置结果，缺省按 filled 成交")


class WalletPasteRequest(BaseModel):
    """钱包交易流水粘贴或手填余额请求。"""

    raw_text: str = Field(default="", description="游戏「钱包 → 交易记录」Tab 分隔文本")
    amount_text: str | None = Field(default=None, description="直接手填的钱包金额（优先于 raw_text）")
    apply: bool = Field(default=True, description="是否写入 settings.json 并记当日资产快照")


class EsiOrdersSyncRequest(BaseModel):
    """ESI 挂单与钱包同步请求。"""

    include_corp: bool = True


class ScoreParams(BaseModel):
    """可制造清单评分参数。"""

    hub: str = "Jita"
    char_name: str = ""
    tax: float = Field(default=0.0, ge=0.0, le=100.0)
    bp_me: int = Field(default=0, ge=0, le=10)
    bp_te: int = Field(default=0, ge=0, le=20)
    price_type_mat: str = "sell"
    price_type_prod: str = "sell"
    system_id: int | None = None


class ManufacturableRequest(BaseModel):
    """可制造清单 12 列筛选与评分请求体。"""

    q: str = ""
    group_id: int | None = None
    category: str = "all"
    stock_filter: str = "all"
    sales_filter: str | float | int | None = "all"
    min_margin: float | None = None
    limit: int = Field(default=500, ge=1, le=2000)
    fetch_all: bool = False
    force_refresh: bool = False
    score_params: ScoreParams = Field(default_factory=ScoreParams)


class CompareItemInput(BaseModel):
    """对比物品条目。"""

    type_id: int = Field(ge=1)
    name: str | None = None


class CompareRequest(BaseModel):
    """多物品 3 模式对比请求。"""

    items: list[CompareItemInput | int]
    mode: str = Field(default="manufacturing", description="manufacturing / mfg / trade / reaction")
    hub: str = "Jita"
    buy_hub: str | None = None
    sell_hub: str | None = None
    buy_side: str = "sell"
    sell_side: str = "sell"
    char_name: str = ""
    me: int = Field(default=0, ge=0, le=10)
    te: int = Field(default=0, ge=0, le=20)
    tax: float = Field(default=0.0, ge=0.0, le=100.0)
