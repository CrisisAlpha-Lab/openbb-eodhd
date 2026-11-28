"""EODHD EquitySearch（equity/search）。

来源 /search/{query}（query 做 URL 编码）。可选 exchange（单个 EODHD 交易所码）与 limit（1–50）。
例外：exchange=HK 时不调 /search（它不收录港股，恒空），改取交易所代码表 /exchange-symbol-list/HK，
按日缓存整表（模块级内存，TTL 一天），再在本地按代码 / 名称过滤（eodhd_parse.hk_table_rows）。
行里不带 previousClose / previousCloseDate（价格字段不进缓存）；symbol 经 eodhd_parse.from_eodhd_code 规范化。
"""
from __future__ import annotations

import time
import urllib.parse
from typing import Any, Optional

from openbb_core.provider.abstract.fetcher import Fetcher
from openbb_core.provider.standard_models.equity_search import (
    EquitySearchData,
    EquitySearchQueryParams,
)
from openbb_core.provider.utils.errors import EmptyDataError
from pydantic import Field

from openbb_eodhd.eodhd_parse import hk_table_rows, search_rows
from openbb_eodhd.models._client import get_json

# 代码表按交易所缓存：{交易所码: (取表时刻, 行表)}。整表约 3800 行，交易所代码表一天内基本不变。
_TABLE_EXCHANGES = frozenset({"HK"})
_TABLE_TTL_SECONDS = 86400
_TABLE_CACHE: dict[str, tuple[float, Any]] = {}


def _now() -> float:
    """缓存时间源（单调时钟）；测试里整体替换它来越过 TTL。"""
    return time.monotonic()


def _is_table_exchange(exchange: Optional[str]) -> bool:
    return bool(exchange) and str(exchange).strip().upper() in _TABLE_EXCHANGES


async def _symbol_table(exchange: str, key: Optional[str]) -> Any:
    """取交易所代码表；TTL 内直接用缓存。空表 / 非列表不缓存（下次重试）。"""
    hit = _TABLE_CACHE.get(exchange)
    if hit is not None and _now() - hit[0] < _TABLE_TTL_SECONDS:
        return hit[1]
    table = await get_json(f"exchange-symbol-list/{exchange}", key, {})
    if isinstance(table, list) and table:
        _TABLE_CACHE[exchange] = (_now(), table)
    return table


class EodhdEquitySearchQueryParams(EquitySearchQueryParams):
    """标准参数只有 query / is_symbol；exchange 与 limit 是 provider 扩展参数。"""

    exchange: Optional[str] = Field(default=None, description="EODHD 交易所码（如 US / HK / SHG / SHE），可空。")
    limit: int = Field(default=10, ge=1, le=50, description="最多返回几行（1–50）。")


class EodhdEquitySearchData(EquitySearchData):
    """标准字段 symbol / name 之外的扩展字段。"""

    exchange: Optional[str] = Field(default=None, description="EODHD 交易所码。")
    type: Optional[str] = Field(default=None, description="证券类型（Common Stock / ETF 等）。")
    country: Optional[str] = Field(default=None, description="国家。")
    currency: Optional[str] = Field(default=None, description="上市币种。")
    isin: Optional[str] = Field(default=None, description="ISIN。")
    is_primary: Optional[bool] = Field(default=None, description="是否主上市。")


class EodhdEquitySearchFetcher(
    Fetcher[EodhdEquitySearchQueryParams, list[EodhdEquitySearchData]]
):
    """EODHD /search → EquitySearch 标准模型。"""

    require_credentials = True

    @staticmethod
    def transform_query(params: dict[str, Any]) -> EodhdEquitySearchQueryParams:
        return EodhdEquitySearchQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: EodhdEquitySearchQueryParams,
        credentials: Optional[dict[str, str]],
        **kwargs: Any,
    ) -> Any:
        key = (credentials or {}).get("eodhd_api_key")
        if _is_table_exchange(query.exchange):
            return await _symbol_table(str(query.exchange).strip().upper(), key)
        params: dict[str, Any] = {"limit": query.limit}
        if query.exchange:
            params["exchange"] = query.exchange
        return await get_json(
            f"search/{urllib.parse.quote(query.query, safe='')}",
            (credentials or {}).get("eodhd_api_key"),
            params,
        )

    @staticmethod
    def transform_data(
        query: EodhdEquitySearchQueryParams, data: Any, **kwargs: Any
    ) -> list[EodhdEquitySearchData]:
        rows = (
            hk_table_rows(data, query.query, query.limit)
            if _is_table_exchange(query.exchange)
            else search_rows(data)
        )
        if not rows:
            raise EmptyDataError()
        return [EodhdEquitySearchData.model_validate(r) for r in rows]
