"""EODHD EconomicCalendar（economy/calendar）。

来源 /economic-events：单次请求、limit=1000，不翻页；本页满 1000 行即每行 truncated=True。date 是 UTC
（美国 8:30 ET 的数据，date 写 13:30）；保留 unit 与 scale。行按 date 升序。口径归一在 eodhd_parse.econ_rows。
"""
from __future__ import annotations

from typing import Any, Optional

from openbb_core.provider.abstract.fetcher import Fetcher
from openbb_core.provider.standard_models.economic_calendar import (
    EconomicCalendarData,
    EconomicCalendarQueryParams,
)
from openbb_core.provider.utils.errors import EmptyDataError
from pydantic import Field

from openbb_eodhd.eodhd_parse import econ_rows
from openbb_eodhd.models._client import get_json

PAGE_LIMIT = 1000


class EodhdEconomicCalendarQueryParams(EconomicCalendarQueryParams):
    """标准查询参数只有日期；country（ISO-2）是 provider 扩展参数。"""

    country: Optional[str] = Field(default=None, description="ISO-2 国家码（如 US），可空。")


class EodhdEconomicCalendarData(EconomicCalendarData):
    """标准字段之外的扩展字段。date 是 UTC。"""

    scale: Optional[str] = Field(default=None, description="数量级（K / M / B 等，可空）。")
    status: Optional[str] = Field(default=None, description="事件状态（scheduled / released 等）。")
    truncated: bool = Field(default=False, description="本页返回满 1000 行（窗口内事件可能更多）。")


class EodhdEconomicCalendarFetcher(
    Fetcher[EodhdEconomicCalendarQueryParams, list[EodhdEconomicCalendarData]]
):
    """EODHD /economic-events → EconomicCalendar 标准模型。"""

    require_credentials = True

    @staticmethod
    def transform_query(params: dict[str, Any]) -> EodhdEconomicCalendarQueryParams:
        return EodhdEconomicCalendarQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: EodhdEconomicCalendarQueryParams,
        credentials: Optional[dict[str, str]],
        **kwargs: Any,
    ) -> Any:
        params: dict[str, Any] = {"limit": PAGE_LIMIT}
        if query.start_date:
            params["from"] = str(query.start_date)
        if query.end_date:
            params["to"] = str(query.end_date)
        if query.country:
            params["country"] = query.country
        return await get_json(
            "economic-events", (credentials or {}).get("eodhd_api_key"), params
        )

    @staticmethod
    def transform_data(
        query: EodhdEconomicCalendarQueryParams, data: Any, **kwargs: Any
    ) -> list[EodhdEconomicCalendarData]:
        rows = econ_rows(data, PAGE_LIMIT)
        if not rows:
            raise EmptyDataError()
        return [EodhdEconomicCalendarData.model_validate(r) for r in rows]
