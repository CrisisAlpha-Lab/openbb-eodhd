"""EODHD BalanceSheet（equity/fundamental/balance），只服务年报。

来源 /fundamentals/{code}?filter=Financials::Balance_Sheet（每表一次请求）。不吐现金及现金等价物与总债务：
EODHD 两个现金字段都对不上申报（腾讯 2024 年报 132,519M，cashAndEquivalents 43,336M，cash 135,786M），
shortLongTermDebtTotal 是 EODHD 自家汇总口径。口径归一在 eodhd_parse.statement_rows。
"""
from __future__ import annotations

from typing import Any, Literal, Optional

from openbb_core.provider.abstract.fetcher import Fetcher
from openbb_core.provider.standard_models.balance_sheet import (
    BalanceSheetData,
    BalanceSheetQueryParams,
)
from openbb_core.provider.utils.errors import EmptyDataError
from pydantic import Field

from openbb_eodhd.eodhd_parse import STATEMENT_TABLES, statement_rows, to_eodhd_code
from openbb_eodhd.models._client import get_json


class EodhdBalanceSheetQueryParams(BalanceSheetQueryParams):
    """period 只接受 annual；limit 1–5，与 yfinance 一致。"""

    period: Literal["annual"] = Field(default="annual", description="只支持年报。")
    limit: int = Field(default=5, ge=1, le=5, description="最近几个财年（1–5）。")


class EodhdBalanceSheetData(BalanceSheetData):
    """标准字段之外的行字段：名字与网关 yfinance 资产负债表 mapper 读的一致。"""

    currency: Optional[str] = Field(default=None, description="报表币种（表级 currency_symbol）。")
    filing_date: Optional[str] = Field(default=None, description="申报日（EODHD 原值，可空）。")
    total_assets: Optional[float] = Field(default=None, description="资产总计。")
    total_current_assets: Optional[float] = Field(default=None, description="流动资产合计。")
    plant_property_equipment_net: Optional[float] = Field(default=None, description="固定资产净额。")
    total_liabilities_net_minority_interest: Optional[float] = Field(default=None, description="负债合计。")
    current_liabilities: Optional[float] = Field(default=None, description="流动负债合计。")
    total_common_equity: Optional[float] = Field(default=None, description="股东权益合计。")
    ordinary_shares_number: Optional[float] = Field(default=None, description="普通股股数。")


class EodhdBalanceSheetFetcher(
    Fetcher[EodhdBalanceSheetQueryParams, list[EodhdBalanceSheetData]]
):
    """EODHD Financials::Balance_Sheet → BalanceSheet 标准模型。"""

    require_credentials = True

    @staticmethod
    def transform_query(params: dict[str, Any]) -> EodhdBalanceSheetQueryParams:
        return EodhdBalanceSheetQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: EodhdBalanceSheetQueryParams,
        credentials: Optional[dict[str, str]],
        **kwargs: Any,
    ) -> Any:
        sym = query.symbol.split(",")[0].strip()
        return await get_json(
            f"fundamentals/{to_eodhd_code(sym)}",
            (credentials or {}).get("eodhd_api_key"),
            {"filter": f"Financials::{STATEMENT_TABLES['balance']}"},
        )

    @staticmethod
    def transform_data(
        query: EodhdBalanceSheetQueryParams, data: Any, **kwargs: Any
    ) -> list[EodhdBalanceSheetData]:
        rows = statement_rows(data, "balance", query.limit)
        if not rows:
            raise EmptyDataError()
        return [EodhdBalanceSheetData.model_validate(r) for r in rows]
