"""EODHD CashFlowStatement（equity/fundamental/cash），只服务年报。

来源 /fundamentals/{code}?filter=Financials::Cash_Flow（每表一次请求）。capital_expenditure 统一吐负值（与 yfinance
一致）；不吐 free_cash_flow（EODHD 自算）。口径归一在 eodhd_parse.statement_rows。
"""
from __future__ import annotations

from typing import Any, Literal, Optional

from openbb_core.provider.abstract.fetcher import Fetcher
from openbb_core.provider.standard_models.cash_flow import (
    CashFlowStatementData,
    CashFlowStatementQueryParams,
)
from openbb_core.provider.utils.errors import EmptyDataError
from pydantic import Field

from openbb_eodhd.eodhd_parse import STATEMENT_TABLES, statement_rows, to_eodhd_code
from openbb_eodhd.models._client import get_json


class EodhdCashFlowStatementQueryParams(CashFlowStatementQueryParams):
    """period 只接受 annual；limit 1–5，与 yfinance 一致。"""

    period: Literal["annual"] = Field(default="annual", description="只支持年报。")
    limit: int = Field(default=5, ge=1, le=5, description="最近几个财年（1–5）。")


class EodhdCashFlowStatementData(CashFlowStatementData):
    """标准字段之外的行字段：名字与网关 yfinance 现金流量表 mapper 读的一致。"""

    currency: Optional[str] = Field(default=None, description="报表币种（表级 currency_symbol）。")
    filing_date: Optional[str] = Field(default=None, description="申报日（EODHD 原值，可空）。")
    operating_cash_flow: Optional[float] = Field(default=None, description="经营活动现金流净额。")
    investing_cash_flow: Optional[float] = Field(default=None, description="投资活动现金流净额。")
    financing_cash_flow: Optional[float] = Field(default=None, description="筹资活动现金流净额。")
    capital_expenditure: Optional[float] = Field(default=None, description="资本开支（负值）。")


class EodhdCashFlowStatementFetcher(
    Fetcher[EodhdCashFlowStatementQueryParams, list[EodhdCashFlowStatementData]]
):
    """EODHD Financials::Cash_Flow → CashFlowStatement 标准模型。"""

    require_credentials = True

    @staticmethod
    def transform_query(params: dict[str, Any]) -> EodhdCashFlowStatementQueryParams:
        return EodhdCashFlowStatementQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: EodhdCashFlowStatementQueryParams,
        credentials: Optional[dict[str, str]],
        **kwargs: Any,
    ) -> Any:
        sym = query.symbol.split(",")[0].strip()
        return await get_json(
            f"fundamentals/{to_eodhd_code(sym)}",
            (credentials or {}).get("eodhd_api_key"),
            {"filter": f"Financials::{STATEMENT_TABLES['cash']}"},
        )

    @staticmethod
    def transform_data(
        query: EodhdCashFlowStatementQueryParams, data: Any, **kwargs: Any
    ) -> list[EodhdCashFlowStatementData]:
        rows = statement_rows(data, "cash", query.limit)
        if not rows:
            raise EmptyDataError()
        return [EodhdCashFlowStatementData.model_validate(r) for r in rows]
