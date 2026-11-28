"""openbb_eodhd 扩展纯逻辑（不 import openbb、不发网；经 spec_from_file_location 直接加载）。

口径钉死处：公告日 vs 财期截止日（report_date / fiscal_period_ending）、只留 .US、
SharesShort 为 null → None、不输出 ShortRatio / ShortPercentFloat、错误消息不泄露异常正文。
"""
import json
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_PARSE = _ROOT / "openbb_eodhd/eodhd_parse.py"
_RAW = _ROOT / "tests/fixtures/eodhd_openbb2"


def _load():
    spec = spec_from_file_location("eodhd_parse", _PARSE)
    mod = module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _raw(name: str):
    return json.loads((_RAW / name).read_text(encoding="utf-8"))


# ---------- share_stats_row ----------

def test_share_stats_row_nvda():
    mod = _load()
    row = mod.share_stats_row("NVDA", _raw("raw_sharesstats_NVDA.json"))
    free_float = row.pop("free_float")
    assert row == {
        "symbol": "NVDA",
        "date": None,
        "float_shares": 23133590000,
        "outstanding_shares": 24147000000,
        "shares_short": 279579505,
        "shares_short_prior": 301622687,
    }
    assert free_float == pytest.approx(0.958032, abs=1e-6)


def test_share_stats_row_does_not_emit_unciteable_short_metrics():
    """ShortRatio（EODHD 自家滚动均量重算）/ ShortPercentFloat（分母不透明）口径不可引用，键都不出。"""
    mod = _load()
    row = mod.share_stats_row("NVDA", _raw("raw_sharesstats_NVDA.json"))
    assert "short_ratio" not in row and "short_percent_float" not in row
    assert not any("ratio" in k or "percent" in k for k in row)


def test_share_stats_row_zero_outstanding_gives_none_free_float():
    mod = _load()
    payload = dict(_raw("raw_sharesstats_NVDA.json"), SharesOutstanding=0)
    row = mod.share_stats_row("NVDA", payload)
    assert row is not None and row["free_float"] is None
    missing = {k: v for k, v in _raw("raw_sharesstats_NVDA.json").items() if k != "SharesOutstanding"}
    assert mod.share_stats_row("NVDA", missing)["free_float"] is None


def test_share_stats_row_null_shares_short_is_none():
    """港股（Tencent）SharesShort = null → None（扩展层再转 EmptyDataError）。"""
    mod = _load()
    assert mod.share_stats_row("TENCENT", _raw("raw_sharesstats_TENCENT.json")) is None


def test_share_stats_row_non_dict_payload_is_none():
    mod = _load()
    assert mod.share_stats_row("NVDA", None) is None
    assert mod.share_stats_row("NVDA", []) is None
    assert mod.share_stats_row("NVDA", "Not Found") is None


# ---------- earnings_rows ----------

def _calendar():
    return _raw("raw_earnings_calendar_4.json")


def test_earnings_rows_nvda_announcement_date_vs_fiscal_period_end():
    """report_date = 公告日（不是财期截止日）；fiscal_period_ending = 财期截止日。"""
    mod = _load()
    rows = mod.earnings_rows(_calendar())
    nvda = [r for r in rows if r["symbol"] == "NVDA" and r["report_date"] == "2026-08-26"]
    assert len(nvda) == 1
    r = nvda[0]
    assert r["report_date"] == "2026-08-26"
    assert r["fiscal_period_ending"] == "2026-07-31"
    assert r["reporting_time"] == "AfterMarket"
    assert r["eps_actual"] == 2.22
    assert r["eps_consensus"] == 2.09
    assert r["symbol"] == "NVDA"
    assert r["currency"] == "USD"


def test_earnings_rows_keep_only_us_codes():
    """窗口模式混入 0700.HK / TNE2.F 等非 .US 代码，一律剔除；symbol 去掉 .US 后缀。"""
    mod = _load()
    payload = _calendar()
    payload["earnings"].append({
        "code": "TNE2.F", "report_date": "2026-11-13", "date": "2026-09-30",
        "before_after_market": None, "currency": "EUR", "actual": None, "estimate": 0.1,
    })
    rows = mod.earnings_rows(payload)
    assert rows, "NVDA/BNTX 的 .US 行必须保留"
    assert {r["symbol"] for r in rows} <= {"NVDA", "BNTX"}
    assert all(not r["symbol"].endswith(".US") for r in rows)
    assert not any(r["symbol"] in ("TNE2.F", "TNE2", "0700.HK", "0700") for r in rows)


def test_earnings_rows_skip_empty_report_date():
    """report_date 为空的行跳过（标准模型必填）。"""
    mod = _load()
    base = {"code": "NVDA.US", "date": "2026-10-31", "before_after_market": "AfterMarket",
            "currency": "USD", "actual": None, "estimate": 1.0}
    for blank in (None, ""):
        payload = {"earnings": [dict(base, report_date=blank), dict(base, report_date="2026-11-17")]}
        rows = mod.earnings_rows(payload)
        assert [r["report_date"] for r in rows] == ["2026-11-17"]


def test_earnings_query_params_symbol_mode_defaults_to_history_window():
    """Task 14 smoke 实证：有 symbol 而不给 from/to 时，EODHD 只回近一周将发布的那条（BNTX → 204）；
    「有 symbol 取该标的历次财报」须由扩展补默认窗口：往前 730 天、往后 365 天。"""
    from datetime import date
    mod = _load()
    today = date(2026, 11, 13)
    p = mod.earnings_query_params("bntx", None, None, today)
    assert p == {"symbols": "BNTX.US", "from": "2024-11-13", "to": "2027-11-13"}


def test_earnings_query_params_explicit_dates_and_window_mode_untouched():
    from datetime import date
    mod = _load()
    today = date(2026, 11, 13)
    assert mod.earnings_query_params("NVDA", date(2026, 1, 1), date(2026, 12, 31), today) == {
        "symbols": "NVDA.US", "from": "2026-01-01", "to": "2026-12-31"}
    # 只给一端：另一端照旧交给 EODHD 默认，不替调用方猜
    assert mod.earnings_query_params("NVDA", date(2026, 1, 1), None, today) == {
        "symbols": "NVDA.US", "from": "2026-01-01"}
    # 窗口模式（无 symbol）不补默认：全市场一年窗口会拉回上万行
    assert mod.earnings_query_params(None, None, None, today) == {}
    assert mod.earnings_query_params(None, date(2026, 11, 12), date(2026, 11, 19), today) == {
        "from": "2026-11-12", "to": "2026-11-19"}
    # 多代码只取第一个（与 Fetcher 既有行为一致）
    assert mod.earnings_query_params("BRK.B,NVDA", None, None, today)["symbols"] == "BRK-B.US"


def test_earnings_rows_garbage_payload_is_empty():
    mod = _load()
    assert mod.earnings_rows(None) == []
    assert mod.earnings_rows({"earnings": None}) == []
    assert mod.earnings_rows([]) == []
    assert mod.earnings_rows({"earnings": [{"code": None, "report_date": "2026-01-01"}]}) == []


# ---------- classify_status / to_eodhd_code / sanitize ----------

@pytest.mark.parametrize("status,expected", [
    (403, "tier_not_covered"),
    (402, "quota"),
    (429, "quota"),
    (401, "auth"),
    (400, "upstream"),
    (404, "upstream"),
    (500, "upstream"),
    (200, None),
    (204, None),
    (399, None),
])
def test_classify_status(status, expected):
    assert _load().classify_status(status) == expected


@pytest.mark.parametrize("raw,code", [
    ("brk.b", "BRK-B.US"),
    ("BRK.B", "BRK-B.US"),
    ("nvda", "NVDA.US"),
    (" NVDA ", "NVDA.US"),
])
def test_to_eodhd_code(raw, code):
    assert _load().to_eodhd_code(raw) == code


def test_sanitize_returns_class_name_only():
    mod = _load()
    exc = Exception("GET https://eodhd.com/api/x?api_token=SECRET&fmt=json failed")
    out = mod.sanitize(exc)
    assert out == "Exception"
    assert "SECRET" not in out and "api_token" not in out

    class FakeContentTypeError(RuntimeError):
        pass

    assert mod.sanitize(FakeContentTypeError("https://eodhd.com/?api_token=SECRET")) == "FakeContentTypeError"


# ---------- eodhd-openbb-2：港股 / A 股代码方言、三表 / 搜索 / 分红 / 经济事件归一 ----------

_FX = _ROOT / "tests/fixtures/eodhd_openbb2"
_TBL = {"income": "Income_Statement", "balance": "Balance_Sheet", "cash": "Cash_Flow"}


def _fx(name: str):
    return json.loads((_FX / name).read_text(encoding="utf-8"))


@pytest.mark.parametrize("raw,code", [
    ("700.HK", "0700.HK"),
    ("00700.HK", "0700.HK"),
    ("0700.HK", "0700.HK"),
    ("9988.hk", "9988.HK"),
    ("5.HK", "0005.HK"),
])
def test_to_eodhd_code_hk_variants(raw, code):
    assert _load().to_eodhd_code(raw) == code


@pytest.mark.parametrize("raw,code", [
    ("600519.SH", "600519.SHG"),
    ("600519.SS", "600519.SHG"),
    ("600519.ss", "600519.SHG"),
    ("600519.sh", "600519.SHG"),
    ("000001.SZ", "000001.SHE"),
    ("000001.sz", "000001.SHE"),
    ("830799.BJ", "830799.BJ"),
])
def test_to_eodhd_code_cn_variants(raw, code):
    assert _load().to_eodhd_code(raw) == code


def test_to_eodhd_code_us_unchanged():
    mod = _load()
    assert mod.to_eodhd_code("BRK.B") == "BRK-B.US"
    assert mod.to_eodhd_code("aapl") == "AAPL.US"


def test_from_eodhd_code_roundtrip():
    f = _load().from_eodhd_code
    assert f("AAPL", "US") == "AAPL"
    assert f("BRK-B", "US") == "BRK.B"
    assert f("0700", "HK") == "0700.HK"
    assert f("600519", "SHG") == "600519.SH"
    assert f("000001", "SHE") == "000001.SZ"
    assert f("PTT", "BK") == "PTT.BK"


def test_statement_tables_mapping():
    assert _load().STATEMENT_TABLES == _TBL


def _rows(mod, fixture: str, table: str, limit: int = 5):
    return mod.statement_rows(_fx(fixture), table, limit)


def test_statement_rows_0700_income_annual():
    rows = _rows(_load(), "fund_0700HK_fin.json", "income")
    assert rows[0]["period_ending"] == "2025-12-31"
    assert rows[0]["currency"] == "CNY"
    assert rows[0]["fiscal_year"] == 2025
    r24 = next(r for r in rows if r["period_ending"] == "2024-12-31")
    assert r24["total_revenue"] == 660257000000.0
    assert r24["net_income"] == 194073000000.0
    assert r24["operating_income"] == 208099000000.0
    assert r24["filing_date"] == "2024-12-31"


@pytest.mark.parametrize("table,absent", [
    ("income", ["gross_profit", "ebit", "ebitda", "operating_revenue",
                "diluted_earnings_per_share", "weighted_average_diluted_shares_outstanding"]),
    ("balance", ["cash_and_cash_equivalents", "total_debt"]),
    ("cash", ["free_cash_flow", "income_tax_paid_supplemental_data"]),
])
def test_statement_rows_unemitted_slots_absent_per_table(table, absent):
    rows = _rows(_load(), "fund_0700HK_fin.json", table)
    assert rows
    for r in rows:
        for k in absent:
            assert k not in r, (table, k)


def test_statement_rows_balance_and_cash_fields():
    mod = _load()
    bal = _rows(mod, "fund_0700HK_fin.json", "balance")
    r24 = next(r for r in bal if r["period_ending"] == "2024-12-31")
    assert r24["total_assets"] == 1786747456000.0
    assert r24["total_current_assets"] == 507727066000.0
    # 两键都有值时取 Net（propertyPlantAndEquipmentNet 110111796000，propertyPlantEquipment 110166000000）
    assert r24["plant_property_equipment_net"] == 110111796000.0
    assert r24["total_liabilities_net_minority_interest"] == 733369991000.0
    assert r24["total_common_equity"] == 1053377465000.0
    assert r24["current_liabilities"] == 397946107000.0
    assert r24["ordinary_shares_number"] == 9408000000.0
    cash = _rows(mod, "fund_0700HK_fin.json", "cash")
    assert cash[0]["operating_cash_flow"] == 303052000000.0
    assert cash[0]["investing_cash_flow"] == -205732000000.0
    assert cash[0]["financing_cash_flow"] == -87155000000.0


def test_statement_rows_ppe_fallback():
    mod = _load()
    bal = _rows(mod, "fund_600519SHG_fin.json", "balance")
    r24 = next(r for r in bal if r["period_ending"] == "2024-12-31")
    assert r24["plant_property_equipment_net"] == 24431661000.0  # propertyPlantAndEquipmentNet
    payload = _fx("fund_600519SHG_fin.json")
    row = payload["Balance_Sheet"]["yearly"]["2024-12-31"]
    row["propertyPlantAndEquipmentNet"] = None
    row["propertyPlantEquipment"] = "777.00"
    out = mod.statement_rows(payload, "balance", 5)
    assert next(r for r in out if r["period_ending"] == "2024-12-31")["plant_property_equipment_net"] == 777.0


def test_statement_rows_limit_capped_at_5():
    mod = _load()
    for table in _TBL:
        assert len(_rows(mod, "fund_AAPLUS_fin.json", table, 9)) == 5


def test_statement_rows_capex_negative():
    mod = _load()
    rows = _rows(mod, "fund_0700HK_fin.json", "cash")
    assert rows[0]["period_ending"] == "2025-12-31"
    assert rows[0]["capital_expenditure"] == -112881000000.0
    # 已是负值的输入也不翻成正值
    payload = _fx("fund_0700HK_fin.json")
    payload["Cash_Flow"]["yearly"]["2025-12-31"]["capitalExpenditures"] = "-5.00"
    assert mod.statement_rows(payload, "cash", 5)[0]["capital_expenditure"] == -5.0


def test_statement_rows_newest_first_even_if_reversed():
    mod = _load()
    payload = _fx("fund_AAPLUS_fin.json")
    tbl = payload["Income_Statement"]
    tbl["yearly"] = dict(reversed(list(tbl["yearly"].items())))
    rows = mod.statement_rows(payload, "income", 5)
    dates = [r["period_ending"] for r in rows]
    assert dates == sorted(dates, reverse=True) and len(dates) == 5


def test_statement_rows_limit_keeps_newest_when_input_oldest_first():
    """先排序再截断：输入旧到新、limit 小于期数时，留下的是最新的几期（Task 7 变异 6c）。"""
    mod = _load()
    payload = _fx("fund_AAPLUS_fin.json")
    tbl = payload["Income_Statement"]
    tbl["yearly"] = dict(sorted(tbl["yearly"].items()))
    real = [k for k, v in tbl["yearly"].items() if v.get("totalRevenue") is not None]
    rows = mod.statement_rows(payload, "income", 2)
    assert [r["period_ending"] for r in rows] == sorted(real, reverse=True)[:2]


_HEADLINE = {"income": "totalRevenue", "balance": "totalAssets", "cash": "totalCashFromOperatingActivities"}


def test_statement_rows_drops_null_headline_and_limits():
    mod = _load()
    payload = _fx("fund_0700HK_fin.json")
    for table, name in _TBL.items():
        fake = payload[name]["yearly"]["2026-12-31"]
        # 伪造行除主科目外，抽取器读的字段都有值：主科目是丢行的唯一判据
        assert fake[_HEADLINE[table]] is None
        probe = {"currency_symbol": "CNY", "yearly": {"2026-12-31": {**fake, _HEADLINE[table]: "1.00"}}}
        (kept,) = mod.statement_rows(probe, table, 5)
        assert all(v is not None for k, v in kept.items() if k != "filing_date"), (table, kept)
        rows = _rows(mod, "fund_0700HK_fin.json", table)
        assert [r["period_ending"] for r in rows] == ["2025-12-31", "2024-12-31", "2023-12-31"]  # 2026-12-31 伪造行被丢
        assert len(_rows(mod, "fund_0700HK_fin.json", table, 2)) == 2


@pytest.mark.parametrize("table", ["income", "balance", "cash"])
def test_statement_rows_only_headline_null_row_dropped(table):
    """每张表：最新真实行只把主科目置 null、其余字段照旧有值，作为新的一期加入 → 该期被丢（含现金流量表只缺经营现金流）。"""
    mod = _load()
    payload = _fx("fund_0700HK_fin.json")
    yearly = payload[_TBL[table]]["yearly"]
    yearly["2027-12-31"] = {**yearly["2025-12-31"], "date": "2027-12-31", _HEADLINE[table]: None}
    assert sum(v is not None for v in yearly["2027-12-31"].values()) > 10
    got = [r["period_ending"] for r in mod.statement_rows(payload, table, 5)]
    assert "2027-12-31" not in got and got[0] == "2025-12-31"


def test_statement_rows_table_currency_wins_over_row_currency():
    mod = _load()
    payload = {"Income_Statement": {"currency_symbol": "CNY", "yearly": {
        "2024-12-31": {"date": "2024-12-31", "currency_symbol": "HKD", "totalRevenue": "1.00"}}}}
    (row,) = mod.statement_rows(payload, "income", 5)
    assert row["currency"] == "CNY"
    # 表级缺失时才退到行级
    payload["Income_Statement"]["currency_symbol"] = None
    assert mod.statement_rows(payload, "income", 5)[0]["currency"] == "HKD"


def test_statement_rows_sparse_row_kept():
    mod = _load()
    payload = {"Income_Statement": {"currency_symbol": "CNY", "yearly": {
        "2024-12-31": {"date": "2024-12-31", "filing_date": None, "totalRevenue": "100.50"}}}}
    (row,) = mod.statement_rows(payload, "income", 5)
    assert row["total_revenue"] == 100.5
    assert row["net_income"] is None and row["operating_income"] is None
    assert row["filing_date"] is None and row["currency"] == "CNY"


def test_statement_rows_accepts_wrapped_and_bare():
    mod = _load()
    wrapped = _fx("fund_0700HK_fin.json")
    bare = wrapped["Income_Statement"]
    got = mod.statement_rows(wrapped, "income", 5)
    assert got and got == mod.statement_rows(bare, "income", 5)


def test_statement_rows_ignores_quarterly():
    mod = _load()
    payload = _fx("fund_0700HK_fin.json")
    for table, name in _TBL.items():
        qdates = set(payload[name]["quarterly"])
        assert qdates and qdates.isdisjoint(set(payload[name]["yearly"]))
        got = {r["period_ending"] for r in mod.statement_rows(payload, table, 5)}
        assert got and got.isdisjoint(qdates)


def test_statement_rows_garbage_payload_is_empty():
    mod = _load()
    for bad in (None, [], "x", {}, {"Income_Statement": None}, {"yearly": None}):
        assert mod.statement_rows(bad, "income", 5) == []


def test_search_rows_no_price_and_primary():
    mod = _load()
    rows = mod.search_rows(_fx("search_600519.json"))
    assert len(rows) == 1
    r = rows[0]
    assert r["symbol"] == "600519.SH" and r["is_primary"] is True
    assert r["name"] == "Kweichow Moutai Co Ltd" and r["exchange"] == "SHG"
    assert r["isin"] == "CNE0000018R8" and r["currency"] == "CNY" and r["country"] == "China"
    aapl = mod.search_rows(_fx("search_AAPL.json"))
    for row in aapl + rows:
        assert "previousClose" not in row and "previousCloseDate" not in row
        assert not any("previous" in k.lower() for k in row)
    assert aapl[0]["symbol"] == "AAPL" and aapl[1]["is_primary"] is False


def _hk(mod, query: str, limit: int = 10) -> list[dict]:
    return mod.hk_table_rows(_fx("hk_symbol_list.json"), query, limit)


@pytest.mark.parametrize("q", ["0700", "700", "0700.HK", "0700.hk", " 700.Hk ", "00700"])
def test_hk_table_rows_code_query_first_row_is_0700(q):
    rows = _hk(_load(), q)
    assert [r["symbol"] for r in rows] == ["0700.HK"]  # 700 / 0700 两条重复行去重后只剩一条
    r = rows[0]
    assert r["name"] == "Tencent Holdings Ltd" and r["exchange"] == "HK" and r["type"] == "Common Stock"
    assert r["currency"] == "HKD" and r["country"] == "Hong Kong" and r["isin"]


def test_hk_table_rows_name_query_prefix_before_contains_no_dups():
    mod = _load()
    symbols = [r["symbol"] for r in _hk(mod, "Tencent")]
    assert len(symbols) == len(set(symbols))
    assert "0700.HK" in symbols and "1698.HK" in symbols and "0419.HK" in symbols
    assert max(symbols.index("0700.HK"), symbols.index("1698.HK")) < symbols.index("0419.HK")
    assert [r["symbol"] for r in _hk(mod, "tencent holdings")][:1] == ["0700.HK"]  # 大小写不敏感


def test_hk_table_rows_dedupe_keeps_first_row():
    mod = _load()
    rows = _hk(mod, "5")
    assert [r["symbol"] for r in rows] == ["0005.HK"]
    assert rows[0]["name"] == "HSBC Holdings PLC"  # 表里 0005 在前，5（HK Reg）是后到的重复行
    assert _hk(mod, "419")[0]["name"] == "Huayi Tencent Entertainment Co Ltd"


def test_hk_table_rows_9988_and_unknown():
    mod = _load()
    assert [r["symbol"] for r in _hk(mod, "9988")] == ["9988.HK"]
    assert _hk(mod, "9988.HK")[0]["name"] == "Alibaba Group Holding Ltd"
    assert _hk(mod, "7777") == [] and _hk(mod, "no such company xyz") == []
    for empty in ("", "   ", ".HK"):
        assert _hk(mod, empty) == []


def test_hk_table_rows_code_hit_first_for_non_numeric_code():
    rows = _hk(_load(), "hstech")
    assert rows and rows[0]["symbol"] == "HSTECH.HK" and rows[0]["type"] == "INDEX"


def test_hk_table_rows_code_exact_beats_earlier_name_matches():
    """名称含查询的行在表里排得更前，代码逐字相等的行仍须排最前（再是名称开头、名称包含）。"""
    table = [
        {"Code": "0001", "Name": "Zeta ABC Holdings"},
        {"Code": "0002", "Name": "ABC Industrial"},
        {"Code": "ABC", "Name": "Unrelated Name"},
    ]
    rows = _load().hk_table_rows(table, "abc", 10)
    assert [r["symbol"] for r in rows] == ["ABC.HK", "0002.HK", "0001.HK"]


def test_hk_table_rows_limit_truncates_after_ranking():
    mod = _load()
    full = [r["symbol"] for r in _hk(mod, "Tencent")]
    assert len(full) >= 3
    assert [r["symbol"] for r in _hk(mod, "Tencent", 2)] == full[:2]
    assert len(_hk(mod, "Tencent", 1)) == 1


def test_hk_table_rows_garbage_payload():
    mod = _load()
    for bad in (None, {}, "x", [None, 3, {}, {"Code": ""}, {"Name": "Tencent"}]):
        assert mod.hk_table_rows(bad, "tencent", 5) == []


def test_hk_table_rows_same_shape_as_search_rows_no_price_no_primary():
    mod = _load()
    sample = mod.search_rows(_fx("search_600519.json"))[0]
    for q in ("Tencent", "700", "alibaba", "ETF", "hang seng"):
        for row in _hk(mod, q, 50):
            assert set(row) == set(sample)
            assert row["is_primary"] is None and row["exchange"] == "HK"
            assert not any("previous" in k.lower() or "price" in k.lower() or k.lower() == "close" for k in row)


def test_dividend_rows_newest_first():
    mod = _load()
    raw = _fx("div_AAPLUS.json")
    rows = mod.dividend_rows(raw, "AAPL")
    assert rows[0]["ex_dividend_date"] == max(r["date"] for r in raw)
    assert [r["ex_dividend_date"] for r in rows] == sorted((r["date"] for r in raw), reverse=True)
    assert all(isinstance(r["amount"], float) for r in rows)
    hk = mod.dividend_rows(_fx("div_0700HK.json"), "0700.HK")
    assert hk[0]["ex_dividend_date"] == "2026-05-15" and hk[0]["amount"] == 5.3
    assert hk[0]["currency"] == "HKD" and hk[0]["symbol"] == "0700.HK"
    assert hk[-1]["declaration_date"] == "2023-03-22" and hk[-1]["payment_date"] == "2023-06-05"
    assert hk[-1]["period"] == "Final" and hk[-1]["unadjusted_amount"] == 2.4


def test_dividend_rows_drop_missing_required():
    mod = _load()
    raw = [
        {"date": "2025-01-01", "value": 1.0, "currency": "USD"},
        {"date": None, "value": 1.0},
        {"date": "2025-02-01", "value": None},
        {"date": "2025-03-01"},
        {"value": 2.0},
        {"date": "2025-04-01", "value": "abc"},
        "junk",
    ]
    rows = mod.dividend_rows(raw, "X")
    assert [r["ex_dividend_date"] for r in rows] == ["2025-01-01"]
    assert mod.dividend_rows(None, "X") == [] and mod.dividend_rows({}, "X") == []


def test_econ_rows_sorted_and_truncated_flag():
    mod = _load()
    raw = _fx("econ_US.json")
    assert [r["date"] for r in raw] != sorted(r["date"] for r in raw)  # 夹具确是乱序
    rows = mod.econ_rows(raw)
    dates = [r["date"] for r in rows]
    assert dates == sorted(dates) and len(rows) == 10
    assert all(r["truncated"] is False for r in rows)
    assert all(r["truncated"] is True for r in mod.econ_rows(raw, page_limit=10))
    by_event = {r["event"]: r for r in rows}
    src = next(r for r in raw if r["type"] == "ADP Employment Change")
    got = by_event["ADP Employment Change"]
    assert got["consensus"] == src["estimate"] and got["previous"] == src["previous"]
    assert got["unit"] == src["unit"] and got["scale"] == src["scale"] == "K"
    assert got["status"] == "scheduled" and got["category"] == "indicator" and got["country"] == "US"
    assert "id" not in got and "type" not in got and "estimate" not in got
