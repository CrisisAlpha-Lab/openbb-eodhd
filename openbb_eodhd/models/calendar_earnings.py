"""EODHD CalendarEarnings（equity/calendar/earnings）。

来源 /calendar/earnings。有 symbol 用 symbols={SYM}.US（两端日期都没给时补默认历史窗口，见
eodhd_parse.earnings_query_params）；无 symbol 用 start_date/end_date → from/to 窗口，只留 .US 代码。口径归一（公告日 / 财期截止日分开）在 eodhd_parse.earnings_rows。
"""
from __future__ import annotations

from datetime import date as dateType
from typing import Any, Optional

from openbb_core.provider.abstract.fetcher import Fetcher
from openbb_core.provider.standard_models.calendar_earnings import (
    CalendarEarningsData,
    CalendarEarningsQueryParams,
)
from openbb_core.provider.utils.errors import EmptyDataError
from pydantic import Field

from openbb_eodhd.eodhd_parse import earnings_query_params, earnings_rows
from openbb_eodhd.models._client import get_json


class EodhdCalendarEarningsQueryParams(CalendarEarningsQueryParams):
    """标准查询参数只有日期；symbol 是 provider 扩展的查询参数。"""

    symbol: Optional[str] = Field(
        default=None,
        description="单个美股代码；不给则按日期窗口取全市场（只留 .US 代码）。",
    )


class EodhdCalendarEarningsData(CalendarEarningsData):
    """标准字段 report_date = 公告日；下列为 provider 扩展字段。"""

    eps_actual: Optional[float] = Field(default=None, description="实际 EPS。")
    fiscal_period_ending: Optional[dateType] = Field(
        default=None, description="财期截止日（EODHD 原字段 date；不是公告日）。"
    )
    reporting_time: Optional[str] = Field(
        default=None, description="BeforeMarket / AfterMarket。"
    )
    currency: Optional[str] = Field(default=None, description="报告币种。")


class EodhdCalendarEarningsFetcher(
    Fetcher[EodhdCalendarEarningsQueryParams, list[EodhdCalendarEarningsData]]
):
    """EODHD /calendar/earnings → CalendarEarnings 标准模型。"""

    require_credentials = True

    @staticmethod
    def transform_query(params: dict[str, Any]) -> EodhdCalendarEarningsQueryParams:
        return EodhdCalendarEarningsQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: EodhdCalendarEarningsQueryParams,
        credentials: Optional[dict[str, str]],
        **kwargs: Any,
    ) -> Any:
        params = earnings_query_params(
            query.symbol, query.start_date, query.end_date, dateType.today()
        )
        return await get_json(
            "calendar/earnings", (credentials or {}).get("eodhd_api_key"), params
        )

    @staticmethod
    def transform_data(
        query: EodhdCalendarEarningsQueryParams, data: Any, **kwargs: Any
    ) -> list[EodhdCalendarEarningsData]:
        rows = earnings_rows(data)
        if not rows:
            raise EmptyDataError()
        return [EodhdCalendarEarningsData.model_validate(r) for r in rows]
