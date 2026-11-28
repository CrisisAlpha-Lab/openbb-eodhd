"""EODHD ShareStatistics（equity/ownership/share_statistics）。

来源 /fundamentals/{SYM}.US?filter=SharesStats。口径归一在 eodhd_parse.share_stats_row。
"""
from __future__ import annotations

from typing import Any, Optional

from openbb_core.provider.abstract.fetcher import Fetcher
from openbb_core.provider.standard_models.share_statistics import (
    ShareStatisticsData,
    ShareStatisticsQueryParams,
)
from openbb_core.provider.utils.errors import EmptyDataError
from pydantic import Field

from openbb_eodhd.eodhd_parse import share_stats_row, to_eodhd_code
from openbb_eodhd.models._client import get_json


class EodhdShareStatisticsQueryParams(ShareStatisticsQueryParams):
    """EODHD ShareStatistics 查询参数（只取第一个代码；仅美股）。"""


class EodhdShareStatisticsData(ShareStatisticsData):
    """标准字段之外的 provider 扩展字段。"""

    shares_short: Optional[float] = Field(
        default=None,
        description="空头股数（FINRA 当期；EODHD 不给结算日，须与 FINRA 对齐）。",
    )
    shares_short_prior: Optional[float] = Field(
        default=None,
        description="上一半月结算期的空头股数（不是上个月）。",
    )


class EodhdShareStatisticsFetcher(
    Fetcher[EodhdShareStatisticsQueryParams, list[EodhdShareStatisticsData]]
):
    """EODHD SharesStats → ShareStatistics 标准模型。"""

    require_credentials = True

    @staticmethod
    def transform_query(params: dict[str, Any]) -> EodhdShareStatisticsQueryParams:
        return EodhdShareStatisticsQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: EodhdShareStatisticsQueryParams,
        credentials: Optional[dict[str, str]],
        **kwargs: Any,
    ) -> dict:
        sym = query.symbol.split(",")[0].strip().upper()
        payload = await get_json(
            f"fundamentals/{to_eodhd_code(sym)}",
            (credentials or {}).get("eodhd_api_key"),
            {"filter": "SharesStats"},
        )
        return {"symbol": sym, "payload": payload}

    @staticmethod
    def transform_data(
        query: EodhdShareStatisticsQueryParams, data: dict, **kwargs: Any
    ) -> list[EodhdShareStatisticsData]:
        row = share_stats_row(data["symbol"], data["payload"])
        if row is None:
            raise EmptyDataError()
        return [EodhdShareStatisticsData.model_validate(row)]
