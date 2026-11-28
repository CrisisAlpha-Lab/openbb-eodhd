"""EODHD provider（内部自写扩展；继承 openbb-core 的 AGPL 标准模型，同 AGPL-3.0-only 许可，见包根 LICENSE / NOTICE）。

不 import 研究树（侧车隔离）。凭据：credentials=["api_key"] -> 字段 eodhd_api_key -> env EODHD_API_KEY
（OpenBB bare-name 约定）。只实现 OpenBB 现有标准模型，不自造路由。
"""
from openbb_core.provider.abstract.provider import Provider

from openbb_eodhd.models.balance_sheet import EodhdBalanceSheetFetcher
from openbb_eodhd.models.calendar_earnings import EodhdCalendarEarningsFetcher
from openbb_eodhd.models.cash_flow import EodhdCashFlowStatementFetcher
from openbb_eodhd.models.economic_calendar import EodhdEconomicCalendarFetcher
from openbb_eodhd.models.equity_search import EodhdEquitySearchFetcher
from openbb_eodhd.models.historical_dividends import EodhdHistoricalDividendsFetcher
from openbb_eodhd.models.income_statement import EodhdIncomeStatementFetcher
from openbb_eodhd.models.share_statistics import EodhdShareStatisticsFetcher

eodhd_provider = Provider(
    name="eodhd",
    website="https://eodhd.com",
    description=(
        "EODHD (subscribed key) — share statistics (short interest shares), earnings calendar, "
        "annual income statement / balance sheet / cash flow (HK and A-share fallback), equity search, "
        "historical dividends and economic calendar."
    ),
    credentials=["api_key"],
    fetcher_dict={
        "ShareStatistics": EodhdShareStatisticsFetcher,
        "CalendarEarnings": EodhdCalendarEarningsFetcher,
        "IncomeStatement": EodhdIncomeStatementFetcher,
        "BalanceSheet": EodhdBalanceSheetFetcher,
        "CashFlowStatement": EodhdCashFlowStatementFetcher,
        "EquitySearch": EodhdEquitySearchFetcher,
        "HistoricalDividends": EodhdHistoricalDividendsFetcher,
        "EconomicCalendar": EodhdEconomicCalendarFetcher,
    },
)
