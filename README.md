# openbb-eodhd

![License: AGPL-3.0-only](https://img.shields.io/badge/license-AGPL--3.0--only-blue.svg)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)
![OpenBB Platform](https://img.shields.io/badge/OpenBB-Platform-green.svg)

An EODHD provider extension for [OpenBB Platform](https://github.com/OpenBB-finance/OpenBB): eight **standardized models** that plug into the regular OpenBB router, so you can switch providers without changing your calls. Requires your own EODHD subscription key; no data or credentials are bundled.

## Installation

The PyPI release of `openbb-eodhd` is pending. For now, install straight from this repository:

```bash
pip install git+https://github.com/CrisisAlpha-Lab/openbb-eodhd.git
```

Once published, installation will be simply:

```bash
pip install openbb-eodhd
```

To publish a release locally (maintainers):

```bash
python -m build
python -m twine upload dist/*
```

## Credentials

Set the API key in either of these ways:

```bash
export EODHD_API_KEY="your_eodhd_api_key"      # Windows PowerShell: $env:EODHD_API_KEY="..."
```

or add it to your OpenBB `user_settings.json` under `credentials`:

```json
{
  "credentials": {
    "eodhd_api_key": "your_eodhd_api_key"
  }
}
```

The provider declares `credentials=["api_key"]`, so OpenBB's bare-name convention maps the field to `eodhd_api_key` / `EODHD_API_KEY`. Requests fail with a clear authorization error if the key is absent or invalid.

## Supported standard models

| Standard model | OpenBB command | Description |
| --- | --- | --- |
| `ShareStatistics` | `obb.equity.fundamental.share_statistics` | Float, outstanding shares, reported short shares (share classes supported by EODHD). |
| `CalendarEarnings` | `obb.equity.calendar.earnings` | Announcement dates, EPS actual/consensus, reporting time, fiscal period end. |
| `IncomeStatement` | `obb.equity.fundamental.income_statement` | Annual income statement (latest 1–5 fiscal years). |
| `BalanceSheet` | `obb.equity.fundamental.balance_sheet` | Annual balance sheet (latest 1–5 fiscal years). |
| `CashFlowStatement` | `obb.equity.fundamental.cash_flow` | Annual cash flow statement (latest 1–5 fiscal years). |
| `EquitySearch` | `obb.equity.search` | Symbol/name search across US, Hong Kong and A-share listings. |
| `HistoricalDividends` | `obb.equity.fundamental.historical_dividends` | Dividend history with declaration, record and payment dates. |
| `EconomicCalendar` | `obb.economy.calendar` | Macro events with consensus/previous, unit, scale and release status. |

## Data conventions

These rules are applied once in `eodhd_parse.py`, so downstream callers never touch raw EODHD field names:

- **Announcement date vs. fiscal period end.** For earnings, `report_date` is the announcement date and `fiscal_period_ending` is the period end (EODHD's raw `date` field). The two are never conflated.
- **No unciteable short-interest ratios.** `ShortRatio` and `ShortPercentFloat` are not emitted: the former is recomputed from EODHD's own rolling volume, the latter has an opaque denominator. Only the reported short-share counts are exposed; missing values stay `None` instead of becoming zero.
- **Annual statements only emit filed line items.** Cash, total debt, gross profit, EBIT, EBITDA and free cash flow slots that EODHD computes with an undocumented or mismatched definition are omitted entirely (absent, not zero); capital expenditure is normalized to a negative number; currency comes from the table-level `currency_symbol`.
- **Symbol dialects.** `.HK` codes are normalized to four digits (`700.HK` → `0700.HK`); `.SH`/`.SS` → `.SHG`, `.SZ` → `.SHE`, `.BJ` stays as-is; US codes use `BRK.B` → `BRK-B.US`. Search results are mapped back to the conventional ticker form.
- **Error hygiene.** Upstream HTTP errors are classified (`auth`, `quota`, `tier_not_covered`, `upstream`) and exception messages are reduced to the class name so API tokens embedded in URLs never reach logs or responses.

## How this differs from the OpenBB codegen output

OpenBB ships a code generator that can scaffold a much larger set of raw EODHD endpoints (87 commands). This package takes the opposite route: it implements the eight existing **OpenBB standard models** by hand, normalizing the data semantics above and reusing the shared data contracts. That means model names, fields and router paths are stable across providers — code written against `obb.equity.fundamental.income_statement` works whether you choose EODHD or another provider. It is not a drop-in replacement for the generated command set.

## Testing

```bash
pip install -e '.[dev]'
pytest tests/ -q
```

The tests are pure-logic: they load `eodhd_parse.py` directly and use the JSON fixtures under `tests/fixtures/eodhd_openbb2/`. They make no network calls and do not require an API key.

## License

AGPL-3.0-only. This extension is originally written by CrisisAlpha-Lab, but it subclasses standard models from `openbb-core`, Copyright (c) 2021–2025 OpenBB Inc., licensed under the GNU Affero General Public License v3.0. It is therefore distributed under the same license. See [LICENSE](LICENSE) and [NOTICE](NOTICE).

## Author

CrisisAlpha-Lab — <https://github.com/CrisisAlpha-Lab>
