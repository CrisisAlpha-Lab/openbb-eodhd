"""EODHD 解析与口径归一（纯逻辑：不 import openbb、不发网）。

研究树单测经 spec_from_file_location 直接加载本文件（同 openbb_ifind/edb_client.py 的做法），
所以这里不能出现任何 openbb 或包内相对 import。Fetcher 薄层在 models/ 下。

口径在扩展里一次归一，下游（研究树 mapper）不再碰 EODHD 原字段名：
- earnings：report_date = 公告日；fiscal_period_ending = 财期截止日（EODHD 原字段 date，二者别混）。
- share statistics：不输出 ShortRatio / ShortPercentFloat（口径不可引用：前者用 EODHD 自家滚动均量逐日重算，
  后者分母不透明）。
- 年报三表（eodhd-openbb-2）：只吐 yfinance 同名字段里对得上申报的科目；现金 / 总债务 / 毛利 / EBIT / EBITDA / 自由现金流
  等 EODHD 自算或口径对不上的槽一律不吐（缺席 = 网关得 None）；capex 统一负值；币种取表级 currency_symbol。
- 港股 / A 股代码方言：.HK 去前导零补足 4 位；.SH / .SS → .SHG，.SZ → .SHE，.BJ 原样（规则抄自研究树直连适配器，
  扩展不得 import 研究树）。
"""
from __future__ import annotations

import math
from datetime import date, timedelta
from typing import Any, Optional

# 有 symbol 而不给日期时的默认窗口（Task 14 smoke 实证：EODHD 无 from/to 时只回近一周将发布的那条）
SYMBOL_LOOKBACK_DAYS = 730
SYMBOL_LOOKAHEAD_DAYS = 365


def earnings_query_params(
    symbol: Optional[str], start: Optional[date], end: Optional[date], today: date
) -> dict:
    """CalendarEarnings 查询 → /calendar/earnings 参数。有 symbol（只取逗号前第一个）且两端日期都没给 →
    补默认窗口 [today − 730 天, today + 365 天]，让「该标的历次财报」成立；只给一端或无 symbol（窗口模式）→ 原样。"""
    params: dict[str, Any] = {}
    if symbol:
        params["symbols"] = to_eodhd_code(symbol.split(",")[0])
        if start is None and end is None:
            start = today - timedelta(days=SYMBOL_LOOKBACK_DAYS)
            end = today + timedelta(days=SYMBOL_LOOKAHEAD_DAYS)
    if start:
        params["from"] = str(start)
    if end:
        params["to"] = str(end)
    return params


def classify_status(status: int) -> Optional[str]:
    """上游 HTTP 状态 → 稳定前缀类别（tier_not_covered / quota / auth / upstream）；2xx 返回 None。"""
    if status == 403:
        return "tier_not_covered"
    if status in (402, 429):
        return "quota"
    if status == 401:
        return "auth"
    if status >= 400:
        return "upstream"
    return None


# 年报三表：键 → EODHD `Financials::<段>` 名
STATEMENT_TABLES: dict[str, str] = {
    "income": "Income_Statement",
    "balance": "Balance_Sheet",
    "cash": "Cash_Flow",
}
STATEMENT_MAX_LIMIT = 5
# 后缀（大写）→ EODHD 交易所码；.HK 另有补零规则，.BJ 原样
_CN_SUFFIX = {"SH": "SHG", "SS": "SHG", "SHG": "SHG", "SZ": "SHE", "SHE": "SHE", "BJ": "BJ"}


def to_eodhd_code(symbol: str) -> str:
    """代码 → EODHD 代码。

    - `.HK`：去前导零再补足 4 位（700.HK / 00700.HK → 0700.HK）；
    - `.SH` / `.SS` → `.SHG`，`.SZ` → `.SHE`，`.BJ` 原样；后缀大小写不敏感；
    - 其余按美股：`.` 改 `-`、加 `.US`（BRK.B → BRK-B.US）。
    不带后缀的裸数字由工具层先规范化，这里只按后缀处理。
    """
    s = symbol.strip().upper()
    if "." in s:
        base, suffix = s.rsplit(".", 1)
        if suffix == "HK":
            digits = base.lstrip("0") or "0"
            return (digits.zfill(4) if digits.isdigit() else base) + ".HK"
        if suffix in _CN_SUFFIX:
            return f"{base}.{_CN_SUFFIX[suffix]}"
    return s.replace(".", "-") + ".US"


def from_eodhd_code(code: str, exchange: str) -> str:
    """EODHD（Code, Exchange）→ 规范代码：US → AAPL / BRK.B；HK → 0700.HK；SHG → .SH；SHE → .SZ；其余 CODE.EXCH。"""
    c = str(code).strip().upper()
    ex = str(exchange).strip().upper()
    if ex == "US":
        return c.replace("-", ".")
    if ex == "HK":
        digits = c.lstrip("0") or "0"
        return (digits.zfill(4) if digits.isdigit() else c) + ".HK"
    if ex == "SHG":
        return f"{c}.SH"
    if ex == "SHE":
        return f"{c}.SZ"
    return f"{c}.{ex}"


def sanitize(exc: BaseException) -> str:
    """异常 → 只含类名的字符串。

    网络层异常（如 aiohttp ContentTypeError）的字符串带完整 URL，而 URL 里有 api_token；
    侧车异常处理器会把消息写日志、放进 500 正文，所以任何异常正文都不得进入我们抛出的消息。
    """
    return type(exc).__name__


def share_stats_row(symbol: str, payload: Any) -> Optional[dict]:
    """/fundamentals?filter=SharesStats → ShareStatistics 行。SharesShort 缺失 / null → None。"""
    if not isinstance(payload, dict):
        return None
    short = payload.get("SharesShort")
    if short is None:
        return None
    flt, out = payload.get("SharesFloat"), payload.get("SharesOutstanding")
    return {
        "symbol": symbol.strip().upper(),
        "date": None,  # EODHD 不给结算日；与 FINRA 对齐由下游做
        "free_float": (flt / out) if (flt and out) else None,
        "float_shares": flt,
        "outstanding_shares": out,
        "shares_short": short,
        "shares_short_prior": payload.get("SharesShortPriorMonth"),  # 上一半月结算期，不是上个月
    }


def earnings_rows(payload: Any) -> list[dict]:
    """/calendar/earnings → CalendarEarnings 行。

    只留 code 以 `.US` 结尾的行（窗口模式实测混入 TNE2.F 等法兰克福代码）；report_date 为空的行跳过
    （标准模型必填）；symbol 去掉 `.US` 后缀。
    """
    rows = payload.get("earnings") if isinstance(payload, dict) else None
    out: list[dict] = []
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        code = str(r.get("code") or "")
        if not code.endswith(".US") or not r.get("report_date"):
            continue
        out.append(
            {
                "report_date": r["report_date"],  # 公告日
                "symbol": code[: -len(".US")],
                "eps_consensus": r.get("estimate"),
                "eps_actual": r.get("actual"),
                "fiscal_period_ending": r.get("date"),  # 财期截止日
                "reporting_time": r.get("before_after_market"),
                "currency": r.get("currency"),
            }
        )
    return out


# ---------- eodhd-openbb-2：三表 / 搜索 / 分红 / 经济事件 ----------

def _num(v: Any) -> Optional[float]:
    """EODHD 数值多为两位小数字符串：float(str)；null、转不了、非有限值一律 None。"""
    if v is None or isinstance(v, bool):
        return None
    try:
        out = float(str(v))
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _neg_abs(v: Any) -> Optional[float]:
    """capex 统一吐负值（与 yfinance 一致）：-abs(x)；零不写成 -0.0。"""
    x = _num(v)
    if x is None:
        return None
    return -abs(x) or 0.0


def _first_num(row: dict, *keys: str) -> Optional[float]:
    for k in keys:
        x = _num(row.get(k))
        if x is not None:
            return x
    return None


# 表键 → (主科目 EODHD 名, [(输出名, 取值函数)])。输出名 = 网关 _statement_mapper 读的 yfinance 字段名。
_STATEMENT_SPEC: dict[str, tuple[str, list[tuple[str, Any]]]] = {
    "income": (
        "totalRevenue",
        [
            ("total_revenue", lambda r: _num(r.get("totalRevenue"))),
            ("operating_income", lambda r: _num(r.get("operatingIncome"))),
            ("net_income", lambda r: _num(r.get("netIncome"))),
        ],
    ),
    "balance": (
        "totalAssets",
        [
            ("total_assets", lambda r: _num(r.get("totalAssets"))),
            ("total_current_assets", lambda r: _num(r.get("totalCurrentAssets"))),
            (
                "plant_property_equipment_net",
                lambda r: _first_num(r, "propertyPlantAndEquipmentNet", "propertyPlantEquipment"),
            ),
            ("total_liabilities_net_minority_interest", lambda r: _num(r.get("totalLiab"))),
            ("current_liabilities", lambda r: _num(r.get("totalCurrentLiabilities"))),
            ("total_common_equity", lambda r: _num(r.get("totalStockholderEquity"))),
            ("ordinary_shares_number", lambda r: _num(r.get("commonStockSharesOutstanding"))),
        ],
    ),
    "cash": (
        "totalCashFromOperatingActivities",
        [
            ("operating_cash_flow", lambda r: _num(r.get("totalCashFromOperatingActivities"))),
            ("investing_cash_flow", lambda r: _num(r.get("totalCashflowsFromInvestingActivities"))),
            ("financing_cash_flow", lambda r: _num(r.get("totalCashFromFinancingActivities"))),
            ("capital_expenditure", lambda r: _neg_abs(r.get("capitalExpenditures"))),
        ],
    ),
}


def statement_rows(payload: Any, table: str, limit: int) -> list[dict]:
    """`filter=Financials::<表>` 响应 → 年报行（新到旧，至多 limit ≤ 5 行）。

    table 取 STATEMENT_TABLES 的键（income / balance / cash），也认 EODHD 段名。响应可外包一层 `{"<段>": {...}}`，
    也可直接是 `{currency_symbol, yearly, quarterly}`。只读 `yearly`（quarterly 与申报对不上，不读）。
    先丢主科目为 null 的行，再按期末日显式降序，最后截到 limit。币种取表级 currency_symbol（缺则取行级）。
    """
    by_name = {v: k for k, v in STATEMENT_TABLES.items()}
    key = table if table in STATEMENT_TABLES else by_name.get(table)
    if key is None or not isinstance(payload, dict):
        return []
    wrapped = payload.get(STATEMENT_TABLES[key])
    inner = wrapped if isinstance(wrapped, dict) else payload
    yearly = inner.get("yearly")
    if not isinstance(yearly, dict):
        return []
    headline, fields = _STATEMENT_SPEC[key]
    table_ccy = inner.get("currency_symbol")
    cap = max(1, min(int(limit), STATEMENT_MAX_LIMIT))
    rows: list[dict] = []
    for period_key, raw in yearly.items():
        if not isinstance(raw, dict) or _num(raw.get(headline)) is None:
            continue
        try:
            end = date.fromisoformat(str(period_key))
        except ValueError:
            continue
        row: dict[str, Any] = {
            "period_ending": end.isoformat(),
            "fiscal_year": end.year,
            "filing_date": raw.get("filing_date"),
            "currency": table_ccy or raw.get("currency_symbol"),
        }
        for name, getter in fields:
            row[name] = getter(raw)
        rows.append(row)
    rows.sort(key=lambda r: r["period_ending"], reverse=True)
    return rows[:cap]


def search_rows(payload: Any) -> list[dict]:
    """/search → 搜索行。symbol 规范化；不带 previousClose / previousCloseDate（价格字段不进缓存）。"""
    out: list[dict] = []
    for r in payload if isinstance(payload, list) else []:
        if not isinstance(r, dict) or not r.get("Code") or not r.get("Exchange"):
            continue
        out.append(
            {
                "symbol": from_eodhd_code(r["Code"], r["Exchange"]),
                "name": r.get("Name"),
                "exchange": r.get("Exchange"),
                "type": r.get("Type"),
                "country": r.get("Country"),
                "currency": r.get("Currency"),
                "isin": r.get("ISIN"),
                "is_primary": bool(r.get("isPrimary")),
            }
        )
    return out


def hk_table_rows(payload: Any, query: str, limit: int) -> list[dict]:
    """`/exchange-symbol-list/HK` 行表 → 搜索行（与 search_rows 同形），按查询本地过滤。

    EODHD `/search` 不收录港股，所以港股搜索改在代码表上本地匹配。查询去空白、去结尾 `.HK`（大小写不敏感）：
    全是数字 → 按代码匹配（双方去前导零后相等）；否则按名称（大小写不敏感包含），代码与查询逐字相等的行（如 HSTECH）也算命中。
    代码表同时有 `700` 与 `0700` 这类重复行，按规范化后的 symbol 去重、保留第一条。
    排序：代码精确命中 → 名称以查询开头 → 名称含查询，同组保持代码表原序；最后截到 limit。
    代码表不带主上市信息：is_primary 一律 None（不猜）；价格字段本来就没有。
    """
    q = str(query or "").strip()
    if q.upper().endswith(".HK"):
        q = q[:-3].strip()
    if not q or not isinstance(payload, list):
        return []
    numeric = q.isdigit()
    want_code = (q.lstrip("0") or "0") if numeric else q.upper()
    want_name = q.lower()
    ranked: list[tuple[int, dict]] = []
    seen: set[str] = set()
    for r in payload:
        if not isinstance(r, dict) or not r.get("Code"):
            continue
        code = str(r["Code"]).strip().upper()
        name = str(r.get("Name") or "")
        if numeric:
            group = 0 if code.lstrip("0") == want_code else None
        elif code == want_code:
            group = 0
        elif name.lower().startswith(want_name):
            group = 1
        elif want_name in name.lower():
            group = 2
        else:
            group = None
        if group is None:
            continue
        symbol = from_eodhd_code(code, "HK")
        if symbol in seen:
            continue
        seen.add(symbol)
        ranked.append(
            (
                group,
                {
                    "symbol": symbol,
                    "name": r.get("Name"),
                    "exchange": "HK",
                    "type": r.get("Type"),
                    "country": r.get("Country"),
                    "currency": r.get("Currency"),
                    "isin": r.get("Isin"),
                    "is_primary": None,
                },
            )
        )
    ranked.sort(key=lambda t: t[0])  # 稳定排序：同组保持代码表原序
    return [row for _, row in ranked][: max(1, int(limit))]


def dividend_rows(payload: Any, symbol: str) -> list[dict]:
    """/div → 分红行（除息日新到旧）。除息日或金额缺失 / 转不了数的行丢掉（标准模型两项必填）。"""
    out: list[dict] = []
    sym = symbol.strip().upper()
    for r in payload if isinstance(payload, list) else []:
        if not isinstance(r, dict) or not r.get("date"):
            continue
        amount = _num(r.get("value"))
        if amount is None:
            continue
        out.append(
            {
                "symbol": sym,
                "ex_dividend_date": r["date"],
                "amount": amount,
                "currency": r.get("currency"),
                "declaration_date": r.get("declarationDate"),
                "record_date": r.get("recordDate"),
                "payment_date": r.get("paymentDate"),
                "period": r.get("period"),
                "unadjusted_amount": _num(r.get("unadjustedValue")),
            }
        )
    out.sort(key=lambda r: r["ex_dividend_date"], reverse=True)
    return out


def econ_rows(payload: Any, page_limit: int = 1000) -> list[dict]:
    """/economic-events → 事件行（按 date 升序；date 是 UTC 原串）。

    truncated = 本页原始行数 >= page_limit（页满即可能还有更多，不翻页）。字段改名：type → event，estimate → consensus。
    actual / consensus / previous 保持原样（数字、字符串或 null）；展示格式交工具层。
    """
    raw = payload if isinstance(payload, list) else []
    truncated = len(raw) >= page_limit
    out: list[dict] = []
    for r in raw:
        if not isinstance(r, dict) or not r.get("date"):
            continue
        out.append(
            {
                "date": r["date"],
                "country": r.get("country"),
                "event": r.get("type"),
                "category": r.get("category"),
                "importance": r.get("importance"),
                "actual": r.get("actual"),
                "consensus": r.get("estimate"),
                "previous": r.get("previous"),
                "unit": r.get("unit"),
                "scale": r.get("scale"),
                "status": r.get("status"),
                "truncated": truncated,
            }
        )
    out.sort(key=lambda r: str(r["date"]))
    return out
