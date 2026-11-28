"""EODHD IncomeStatement（equity/fundamental/income），只服务年报。

来源 /fundamentals/{code}?filter=Financials::Income_Statement（每表一次请求，不请求任何其他段）。口径归一在
eodhd_parse.statement_rows：只吐对得上申报的科目，毛利 / EBIT / EBITDA / 稀释 EPS 等 EODHD 自算或缺失的槽不吐。
币种取同一响应的表级 currency_symbol（不查 General：0700.HK 报表币种 CNY、上市币种 HKD）。
"""
from __future__ import annotations

from typing import Any, Literal, Optional

from openbb_core.provider.abstract.fetcher import Fetcher
from openbb_core.provider.standard_models.income_statement import (
    IncomeStatementData,
    IncomeStatementQueryParams,
)
from openbb_core.provider.utils.errors import EmptyDataError
from pydantic import Field

from openbb_eodhd.eodhd_parse import STATEMENT_TABLES, statement_rows, to_eodhd_code
from openbb_eodhd.models._client import get_json


class EodhdIncomeStatementQueryParams(IncomeStatementQueryParams):
    """period 只接受 annual（季度与申报对不上，不提供）；limit 1–5，与 yfinance 一致。"""

    period: Literal["annual"] = Field(default="annual", description="只支持年报。")
    limit: int = Field(default=5, ge=1, le=5, description="最近几个财年（1–5）。")


class EodhdIncomeStatementData(IncomeStatementData):
    """标准字段之外的行字段：名字与网关 yfinance 利润表 mapper 读的一致。"""

    currency: Optional[str] = Field(default=None, description="报表币种（表级 currency_symbol）。")
    filing_date: Optional[str] = Field(default=None, description="申报日（EODHD 原值，可空）。")
    total_revenue: Optional[float] = Field(default=None, description="营业总收入。")
    operating_income: Optional[float] = Field(default=None, description="营业利润。")
    net_income: Optional[float] = Field(default=None, description="净利润。")


class EodhdIncomeStatementFetcher(
    Fetcher[EodhdIncomeStatementQueryParams, list[EodhdIncomeStatementData]]
):
    """EODHD Financials::Income_Statement → IncomeStatement 标准模型。"""

    require_credentials = True

    @staticmethod
    def transform_query(params: dict[str, Any]) -> EodhdIncomeStatementQueryParams:
        return EodhdIncomeStatementQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: EodhdIncomeStatementQueryParams,
        credentials: Optional[dict[str, str]],
        **kwargs: Any,
    ) -> Any:
        sym = query.symbol.split(",")[0].strip()
        return await get_json(
            f"fundamentals/{to_eodhd_code(sym)}",
            (credentials or {}).get("eodhd_api_key"),
            {"filter": f"Financials::{STATEMENT_TABLES['income']}"},
        )

    @staticmethod
    def transform_data(
        query: EodhdIncomeStatementQueryParams, data: Any, **kwargs: Any
    ) -> list[EodhdIncomeStatementData]:
        rows = statement_rows(data, "income", query.limit)
        if not rows:
            raise EmptyDataError()
        return [EodhdIncomeStatementData.model_validate(r) for r in rows]
