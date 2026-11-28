"""EODHD HistoricalDividends（equity/fundamental/dividends）。

来源 /div/{code}；start_date / end_date 走 from / to（转成 str 再传：aiohttp 的 params 不收 date 对象，
缺省时不传）。行按除息日新到旧；除息日或金额缺失的行在 eodhd_parse.dividend_rows 里丢掉（标准模型两项必填）。
"""
from __future__ import annotations

from typing import Any, Optional

from openbb_core.provider.abstract.fetcher import Fetcher
from openbb_core.provider.standard_models.historical_dividends import (
    HistoricalDividendsData,
    HistoricalDividendsQueryParams,
)
from openbb_core.provider.utils.errors import EmptyDataError
from pydantic import Field

from openbb_eodhd.eodhd_parse import dividend_rows, to_eodhd_code
from openbb_eodhd.models._client import get_json


class EodhdHistoricalDividendsQueryParams(HistoricalDividendsQueryParams):
    """标准查询参数：symbol / start_date / end_date（只取第一个代码）。"""


class EodhdHistoricalDividendsData(HistoricalDividendsData):
    """标准字段 symbol / ex_dividend_date / amount 之外的扩展字段。"""

    currency: Optional[str] = Field(default=None, description="分红币种。")
    declaration_date: Optional[str] = Field(default=None, description="宣布日（可空）。")
    record_date: Optional[str] = Field(default=None, description="登记日（可空）。")
    payment_date: Optional[str] = Field(default=None, description="派息日（可空）。")
    period: Optional[str] = Field(default=None, description="周期（Final / Quarterly 等，可空）。")
    unadjusted_amount: Optional[float] = Field(default=None, description="未复权每股金额。")


class EodhdHistoricalDividendsFetcher(
    Fetcher[EodhdHistoricalDividendsQueryParams, list[EodhdHistoricalDividendsData]]
):
    """EODHD /div → HistoricalDividends 标准模型。"""

    require_credentials = True

    @staticmethod
    def transform_query(params: dict[str, Any]) -> EodhdHistoricalDividendsQueryParams:
        return EodhdHistoricalDividendsQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: EodhdHistoricalDividendsQueryParams,
        credentials: Optional[dict[str, str]],
        **kwargs: Any,
    ) -> Any:
        params: dict[str, Any] = {}
        if query.start_date:
            params["from"] = str(query.start_date)
        if query.end_date:
            params["to"] = str(query.end_date)
        sym = query.symbol.split(",")[0].strip()
        return await get_json(
            f"div/{to_eodhd_code(sym)}", (credentials or {}).get("eodhd_api_key"), params
        )

    @staticmethod
    def transform_data(
        query: EodhdHistoricalDividendsQueryParams, data: Any, **kwargs: Any
    ) -> list[EodhdHistoricalDividendsData]:
        sym = query.symbol.split(",")[0].strip()
        rows = dividend_rows(data, sym)
        if not rows:
            raise EmptyDataError()
        return [EodhdHistoricalDividendsData.model_validate(r) for r in rows]
