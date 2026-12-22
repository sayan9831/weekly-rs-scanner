import io
import json
import math
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

import pandas as pd
import requests
import streamlit as st

st.set_page_config(page_title="Nifty RS Scanner", page_icon="📈", layout="centered")
st.markdown(
    """
    <style>
    .block-container { max-width: 980px; padding: 1rem 1rem 2rem; }
    [data-testid="stMetric"] {
        border: 1px solid var(--secondary-background-color);
        border-radius: 12px;
        padding: .7rem .8rem;
    }
    div[data-testid="stButton"] > button {
        width: 100%;
        min-height: 2.8rem;
        border-radius: 10px;
        font-weight: 600;
    }
    @media (max-width: 640px) {
        .block-container { padding: .7rem .65rem 1.5rem; }
        h1 { font-size: 1.65rem; }
    }
    </style>
    """,
    unsafe_allow_html=True,
)

UA = {"User-Agent": "Mozilla/5.0"}
ALL_NIFTY_STOCKS = "All supported Nifty stocks"
INDEX_SETTINGS = {
    ALL_NIFTY_STOCKS: {
        "yahoo_symbol": "^CRSLDX",
        "constituents_file": None,
        "benchmark_label": "Nifty 500",
    },
    "Nifty 50": {
        "yahoo_symbol": "^NSEI",
        "constituents_file": "ind_nifty50list.csv",
    },
    "Nifty Next 50": {
        "yahoo_symbol": "^NSMIDCP",
        "constituents_file": "ind_niftynext50list.csv",
    },
    "Nifty Midcap 100": {
        "yahoo_symbol": "^CNXMIDCAP",
        "constituents_file": "ind_niftymidcap100list.csv",
    },
    "Nifty Smallcap 100": {
        "yahoo_symbol": "^CNXSC",
        "constituents_file": "ind_niftysmallcap100list.csv",
    },
    "Nifty Microcap 250": {
        "yahoo_symbol": "NIFTY_MICROCAP250.NS",
        "constituents_file": "ind_niftymicrocap250_list.csv",
        "constituents_base_url": "https://nsearchives.nseindia.com/content/indices/",
    },
    "Nifty 100": {
        "yahoo_symbol": "^CNX100",
        "constituents_file": "ind_nifty100list.csv",
    },
    "Nifty 200": {
        "yahoo_symbol": "^CNX200",
        "constituents_file": "ind_nifty200list.csv",
    },
    "Nifty 500": {
        "yahoo_symbol": "^CRSLDX",
        "constituents_file": "ind_nifty500list.csv",
    },
}
SECTOR_INDEX_SETTINGS = {
    "Nifty Bank": {"yahoo_symbol": "^NSEBANK"},
    "Nifty IT": {"yahoo_symbol": "^CNXIT"},
    "Nifty Pharma": {"yahoo_symbol": "^CNXPHARMA"},
    "Nifty Auto": {"yahoo_symbol": "^CNXAUTO"},
    "Nifty FMCG": {"yahoo_symbol": "^CNXFMCG"},
    "Nifty Metal": {"yahoo_symbol": "^CNXMETAL"},
    "Nifty Realty": {"yahoo_symbol": "^CNXREALTY"},
    "Nifty Energy": {"yahoo_symbol": "^CNXENERGY"},
    "Nifty PSU Bank": {"yahoo_symbol": "^CNXPSUBANK"},
}
SECTOR_INDEX_NAMES = tuple(SECTOR_INDEX_SETTINGS)
COMPARISON_INDEX_NAMES = tuple(
    index_name
    for index_name in INDEX_SETTINGS
    if index_name != ALL_NIFTY_STOCKS
)
TIMEFRAME_SETTINGS = {
    "15": {"interval": "15m", "range": "60d", "p1": 16, "p2": 52},
    "30": {"interval": "30m", "range": "60d", "p1": 16, "p2": 52},
    "60": {"interval": "60m", "range": "2y", "p1": 16, "p2": 52},
    "240": {"interval": "60m", "range": "2y", "p1": 16, "p2": 52},
    "Daily": {"interval": "1d", "range": "5y", "p1": 80, "p2": 260},
    "Weekly": {"interval": "1wk", "range": "5y", "p1": 16, "p2": 52},
    "Monthly": {"interval": "1mo", "range": "5y", "p1": 4, "p2": 12},
}
BUY_CONDITION_LABELS = {
    "rs1": "Relative strength N1",
    "rs2": "Relative strength N2",
    "supertrend": "Price above Supertrend",
    "ema": "Fast EMA above slow EMA",
    "rsi": "RSI crosses above threshold",
    "previous_bullish": "Previous candle is bullish",
    "current_bullish": "Current candle is bullish",
    "higher_close": "Current close above previous close",
}
BUY_CONDITION_DEFAULTS = {key: True for key in BUY_CONDITION_LABELS}


def yahoo_chart_payload(symbol, timeframe):
    settings = TIMEFRAME_SETTINGS[timeframe]
    url = (
        "https://query1.finance.yahoo.com/v8/finance/chart/"
        + urllib.parse.quote(symbol)
        + f"?range={settings['range']}&interval={settings['interval']}"
    )
    request = urllib.request.Request(url, headers=UA)
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.load(response)["chart"]
        except urllib.error.HTTPError as exc:
            if exc.code not in {429, 500, 502, 503, 504} or attempt == 2:
                raise
            time.sleep(2**attempt)
        except (urllib.error.URLError, TimeoutError):
            if attempt == 2:
                raise
            time.sleep(2**attempt)


@st.cache_data(ttl=3600, show_spinner=False)
def yahoo_period_closes(symbol, timeframe):
    payload = yahoo_chart_payload(symbol, timeframe)
    if payload.get("error") or not payload.get("result"):
        raise RuntimeError(
            f"Yahoo Finance returned no {timeframe.lower()} data for {symbol}."
        )
    result = payload["result"][0]
    closes = result["indicators"]["quote"][0]["close"]
    rows = [
        (datetime.fromtimestamp(timestamp), close)
        for timestamp, close in zip(result["timestamp"], closes)
        if close is not None
    ]
    if timeframe == "240":
        grouped = {}
        for date, close in rows:
            grouped[period_key(date, timeframe)] = (date, close)
        rows = list(grouped.values())
    return rows


@st.cache_data(ttl=3600, show_spinner=False)
def yahoo_period_bars(symbol, timeframe):
    payload = yahoo_chart_payload(symbol, timeframe)
    if payload.get("error") or not payload.get("result"):
        raise RuntimeError(
            f"Yahoo Finance returned no {timeframe.lower()} data for {symbol}."
        )
    result = payload["result"][0]
    quote = result["indicators"]["quote"][0]
    bars = []
    for timestamp, open_, high, low, close in zip(
        result["timestamp"],
        quote["open"],
        quote["high"],
        quote["low"],
        quote["close"],
    ):
        if all(
            value is not None and math.isfinite(value)
            for value in (open_, high, low, close)
        ):
            bars.append(
                {
                    "date": datetime.fromtimestamp(timestamp),
                    "open": float(open_),
                    "high": float(high),
                    "low": float(low),
                    "close": float(close),
                }
            )
    if timeframe == "240":
        grouped = {}
        for bar in bars:
            key = period_key(bar["date"], timeframe)
            if key not in grouped:
                grouped[key] = dict(bar)
            else:
                grouped[key]["high"] = max(grouped[key]["high"], bar["high"])
                grouped[key]["low"] = min(grouped[key]["low"], bar["low"])
                grouped[key]["close"] = bar["close"]
        bars = list(grouped.values())
    name = result.get("meta", {}).get("longName") or result.get("meta", {}).get(
        "shortName", symbol
    )
    return bars, name


FUNDAMENTAL_COLUMNS = [
    "EPS (₹/share)",
    "Revenue (₹ Cr)",
    "Net Income (₹ Cr)",
    "Operating Income (₹ Cr)",
    "Market Cap (₹ Cr)",
    "Trailing P/E",
    "ROE (%)",
    "Debt/Equity (%)",
    "Revenue Growth (%)",
    "Earnings Growth (%)",
]
FUNDAMENTAL_DEFAULTS = {
    "EPS (₹/share)": (">", 20.0),
    "Revenue (₹ Cr)": (">", 100.0),
    "Net Income (₹ Cr)": (">", 0.0),
    "Operating Income (₹ Cr)": (">", 0.0),
    "Market Cap (₹ Cr)": (">", 1_000.0),
    "Trailing P/E": ("<", 40.0),
    "ROE (%)": (">", 10.0),
    "Debt/Equity (%)": ("<", 100.0),
    "Revenue Growth (%)": (">", 0.0),
    "Earnings Growth (%)": (">", 0.0),
}


@st.cache_data(ttl=86400, show_spinner=False)
def yahoo_fundamentals(symbol, statement_period):
    session = requests.Session()
    session.headers.update(UA)
    session.get("https://fc.yahoo.com", timeout=15)
    crumb_response = session.get(
        "https://query1.finance.yahoo.com/v1/test/getcrumb",
        timeout=15,
    )
    crumb_response.raise_for_status()
    crumb = crumb_response.text.strip()
    if not crumb:
        raise RuntimeError("Yahoo Finance did not provide an API session crumb.")

    url = (
        "https://query1.finance.yahoo.com/v10/finance/quoteSummary/"
        + urllib.parse.quote(symbol)
    )
    response = session.get(
        url,
        params={
            "modules": (
                "price,summaryDetail,financialData,defaultKeyStatistics,"
                "incomeStatementHistory,incomeStatementHistoryQuarterly"
            ),
            "crumb": crumb,
        },
        timeout=20,
    )
    response.raise_for_status()
    summary = response.json().get("quoteSummary", {})
    if summary.get("error") or not summary.get("result"):
        raise RuntimeError(
            f"Yahoo Finance returned no fundamentals for {symbol}: "
            f"{summary.get('error') or 'empty result'}"
        )
    return parse_yahoo_fundamentals(summary["result"][0], statement_period)


def parse_yahoo_fundamentals(result, statement_period):
    def raw_value(source, key):
        if not isinstance(source, dict):
            return None
        value = source.get(key)
        if not isinstance(value, dict):
            return None
        value = value.get("raw")
        try:
            return float(value) if value is not None else None
        except (TypeError, ValueError):
            return None

    def raw(module, key):
        return raw_value(result.get(module, {}), key)

    statement_module = (
        "incomeStatementHistoryQuarterly"
        if statement_period == "Quarterly"
        else "incomeStatementHistory"
    )
    statement = result.get(statement_module, {})
    if not isinstance(statement, dict):
        statement = {}
    reports = statement.get("incomeStatementHistory", [])
    if not isinstance(reports, list):
        reports = []
    reports = [item for item in reports if isinstance(item, dict)]
    report = max(
        reports,
        key=lambda item: raw_value(item, "endDate") or 0,
        default={},
    )

    def report_value(*keys):
        for key in keys:
            value = raw_value(report, key)
            if value is not None:
                return value
        return None

    revenue = report_value("totalRevenue", "operatingRevenue")
    net_income = report_value(
        "netIncome",
        "netIncomeApplicableToCommonShares",
        "netIncomeFromContinuingOps",
        "netIncomeCommonStockholders",
    )
    operating_income = report_value("operatingIncome", "ebit")
    eps = report_value(
        "basicEPS", "basicEps", "BasicEPS", "dilutedEPS", "dilutedEps", "DilutedEPS"
    )
    shares_outstanding = (
        raw("defaultKeyStatistics", "sharesOutstanding")
        or raw("price", "sharesOutstanding")
    )
    if eps is None and net_income is not None and shares_outstanding:
        eps = net_income / shares_outstanding

    market_cap = raw("price", "marketCap")
    roe = raw("financialData", "returnOnEquity")
    revenue_growth = raw("financialData", "revenueGrowth")
    earnings_growth = raw("financialData", "earningsGrowth")
    return {
        "EPS (₹/share)": eps,
        "Revenue (₹ Cr)": revenue / 10_000_000 if revenue is not None else None,
        "Net Income (₹ Cr)": (
            net_income / 10_000_000 if net_income is not None else None
        ),
        "Operating Income (₹ Cr)": (
            operating_income / 10_000_000 if operating_income is not None else None
        ),
        "Market Cap (₹ Cr)": market_cap / 10_000_000 if market_cap is not None else None,
        "Trailing P/E": raw("summaryDetail", "trailingPE"),
        "ROE (%)": roe * 100 if roe is not None else None,
        "Debt/Equity (%)": raw("financialData", "debtToEquity"),
        "Revenue Growth (%)": revenue_growth * 100 if revenue_growth is not None else None,
        "Earnings Growth (%)": earnings_growth * 100 if earnings_growth is not None else None,
    }


def apply_fundamental_filters(df, filters, statement_period):
    if df.empty or not filters:
        return df, 0, 0

    matches = []
    failures = []
    missing_count = 0
    progress = st.progress(0, text="Loading Yahoo Finance fundamentals...")
    completed = 0

    def fetch(row):
        return yahoo_fundamentals(f"{row['Symbol']}.NS", statement_period)

    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = {executor.submit(fetch, row): row for _, row in df.iterrows()}
        for future in as_completed(futures):
            row = futures[future]
            completed += 1
            try:
                values = future.result()
                missing = False
                passes = True
                for column, operator, threshold in filters:
                    value = values[column]
                    if value is None or not math.isfinite(value):
                        missing = True
                        passes = False
                    elif column == "Trailing P/E" and value <= 0:
                        passes = False
                    elif operator == ">" and value <= threshold:
                        passes = False
                    elif operator == "<" and value >= threshold:
                        passes = False
                if missing:
                    missing_count += 1
                if passes:
                    matches.append({**row.to_dict(), **values})
            except Exception as exc:
                failures.append(f"{row['Symbol']}: {exc}")
            progress.progress(
                completed / len(df),
                text=f"Checking Yahoo Finance fundamentals: {completed}/{len(df)}",
            )
    progress.empty()
    if failures and not matches and len(failures) == len(df):
        raise RuntimeError(
            "Yahoo Finance fundamentals could not be loaded. " + failures[0]
        )
    columns = list(df.columns) + FUNDAMENTAL_COLUMNS
    return pd.DataFrame(matches, columns=columns), len(failures), missing_count


@st.cache_data(ttl=3600, show_spinner=False)
def period_closes(index_name, timeframe):
    settings = INDEX_SETTINGS.get(index_name, SECTOR_INDEX_SETTINGS.get(index_name))
    if settings is None:
        raise ValueError(f"Unknown index: {index_name}")
    yahoo_symbol = settings["yahoo_symbol"]
    rows = yahoo_period_closes(yahoo_symbol, timeframe)
    return rows, "Yahoo Finance"


def ema(values, period):
    if len(values) < period:
        return []
    output = [None] * (period - 1)
    average = sum(values[:period]) / period
    output.append(average)
    multiplier = 2 / (period + 1)
    for value in values[period:]:
        average = value * multiplier + average * (1 - multiplier)
        output.append(average)
    return output


def rsi(values, period):
    if len(values) <= period:
        return []
    output = [None] * period
    changes = [current - previous for previous, current in zip(values, values[1:])]
    average_gain = sum(max(change, 0) for change in changes[:period]) / period
    average_loss = sum(max(-change, 0) for change in changes[:period]) / period

    def value(gain, loss):
        if loss == 0:
            return 100.0 if gain > 0 else 50.0
        return 100 - 100 / (1 + gain / loss)

    output.append(value(average_gain, average_loss))
    for change in changes[period:]:
        average_gain = (average_gain * (period - 1) + max(change, 0)) / period
        average_loss = (average_loss * (period - 1) + max(-change, 0)) / period
        output.append(value(average_gain, average_loss))
    return output


def relative_strength_pct(stock_return, benchmark_return):
    return (stock_return / benchmark_return - 1) * 100


def supertrend(bars, period=10, multiplier=3):
    if len(bars) < period:
        return []
    true_ranges = []
    for index, bar in enumerate(bars):
        if index == 0:
            true_ranges.append(bar["high"] - bar["low"])
        else:
            previous_close = bars[index - 1]["close"]
            true_ranges.append(
                max(
                    bar["high"] - bar["low"],
                    abs(bar["high"] - previous_close),
                    abs(bar["low"] - previous_close),
                )
            )

    output = [None] * (period - 1)
    atr = sum(true_ranges[:period]) / period
    upper = (bars[period - 1]["high"] + bars[period - 1]["low"]) / 2 + multiplier * atr
    lower = (bars[period - 1]["high"] + bars[period - 1]["low"]) / 2 - multiplier * atr
    trend = lower if bars[period - 1]["close"] > upper else upper
    output.append(trend)

    for index in range(period, len(bars)):
        atr = (atr * (period - 1) + true_ranges[index]) / period
        midpoint = (bars[index]["high"] + bars[index]["low"]) / 2
        basic_upper = midpoint + multiplier * atr
        basic_lower = midpoint - multiplier * atr
        previous_close = bars[index - 1]["close"]
        previous_upper = upper
        previous_lower = lower

        upper = (
            basic_upper
            if basic_upper < previous_upper or previous_close > previous_upper
            else previous_upper
        )
        lower = (
            basic_lower
            if basic_lower > previous_lower or previous_close < previous_lower
            else previous_lower
        )

        if trend == previous_upper:
            trend = upper if bars[index]["close"] <= upper else lower
        else:
            trend = lower if bars[index]["close"] >= lower else upper
        output.append(trend)
    return output


def period_key(date, timeframe):
    if timeframe in {"15", "30", "60", "240"}:
        minutes = int(timeframe)
        return int(date.timestamp() // (minutes * 60))
    if timeframe == "Daily":
        return date.date()
    if timeframe == "Weekly":
        return date.isocalendar()[:2]
    return date.year, date.month


def confirmed_rows(rows, include_partial, timeframe):
    today = datetime.now()
    if not include_partial and rows and timeframe in {"15", "30", "60", "240"}:
        bar_seconds = int(timeframe) * 60
        if today.timestamp() < rows[-1][0].timestamp() + bar_seconds:
            return rows[:-1]
    if (
        not include_partial
        and rows
        and timeframe not in {"15", "30", "60", "240"}
        and today.weekday() < 5
        and period_key(rows[-1][0], timeframe) == period_key(today, timeframe)
    ):
        return rows[:-1]
    return rows


def confirmed_bars(bars, include_partial, timeframe):
    today = datetime.now()
    if not include_partial and bars and timeframe in {"15", "30", "60", "240"}:
        bar_seconds = int(timeframe) * 60
        if today.timestamp() < bars[-1]["date"].timestamp() + bar_seconds:
            return bars[:-1]
    if (
        not include_partial
        and bars
        and timeframe not in {"15", "30", "60", "240"}
        and today.weekday() < 5
        and period_key(bars[-1]["date"], timeframe) == period_key(today, timeframe)
    ):
        return bars[:-1]
    return bars


def scan_stock(
    bars,
    company,
    benchmark_rows,
    timeframe,
    p1,
    p2,
    supertrend_period,
    supertrend_multiplier,
    ema_fast_period,
    ema_slow_period,
    rsi_period,
    rsi_threshold,
    manual_n=None,
    include_no_signal=False,
    buy_conditions=None,
):
    condition_flags = {
        **BUY_CONDITION_DEFAULTS,
        **(buy_conditions or {}),
    }
    if not any(condition_flags.values()):
        raise ValueError("Enable at least one BUY condition.")

    minimum_history = max(
        p1,
        p2,
        supertrend_period,
        ema_slow_period,
        rsi_period + 2,
    )
    if len(bars) <= minimum_history:
        return None
    benchmark_by_period = {
        period_key(row[0], timeframe): index
        for index, row in enumerate(benchmark_rows)
    }
    closes = [bar["close"] for bar in bars]
    ema_fast = ema(closes, ema_fast_period)
    ema_slow = ema(closes, ema_slow_period)
    rsi_values = rsi(closes, rsi_period)
    trend = supertrend(bars, supertrend_period, supertrend_multiplier)

    active = False
    latest = None
    previous_buy_condition = False

    for index, bar in enumerate(bars):
        period_index = benchmark_by_period.get(period_key(bar["date"], timeframe))
        buy_condition = False
        rs1 = rs2 = None
        strength_n1 = strength_n2 = combined_strength = None
        if (
            index >= max(p1, p2)
            and period_index is not None
            and period_index >= max(p1, p2)
        ):
            benchmark_close = benchmark_rows[period_index][1]
            bench_n1 = benchmark_close / benchmark_rows[period_index - p1][1]
            bench_n2 = benchmark_close / benchmark_rows[period_index - p2][1]
            if manual_n is not None and period_index == len(benchmark_rows) - 1:
                bench_n1, bench_n2 = manual_n
            rs1 = bar["close"] / closes[index - p1]
            rs2 = bar["close"] / closes[index - p2]
            if bench_n1 > 0:
                strength_n1 = relative_strength_pct(rs1, bench_n1)
            if bench_n2 > 0:
                strength_n2 = relative_strength_pct(rs2, bench_n2)
            if strength_n1 is not None and strength_n2 is not None:
                combined_strength = (strength_n1 + strength_n2) / 2
            previous = bars[index - 1]
            checks = []
            if condition_flags["rs1"]:
                checks.append(rs1 is not None and bench_n1 > 0 and rs1 > bench_n1)
            if condition_flags["rs2"]:
                checks.append(rs2 is not None and bench_n2 > 0 and rs2 > bench_n2)
            if condition_flags["supertrend"]:
                checks.append(
                    trend[index] is not None and bar["close"] > trend[index]
                )
            if condition_flags["ema"]:
                checks.append(
                    ema_fast[index] is not None
                    and ema_slow[index] is not None
                    and ema_fast[index] > ema_slow[index]
                )
            if condition_flags["rsi"]:
                checks.append(
                    rsi_values[index - 2] is not None
                    and rsi_values[index - 1] is not None
                    and rsi_values[index - 2] <= rsi_threshold
                    and rsi_values[index - 1] > rsi_threshold
                )
            if condition_flags["previous_bullish"]:
                checks.append(previous["close"] > previous["open"])
            if condition_flags["current_bullish"]:
                checks.append(bar["close"] > bar["open"])
            if condition_flags["higher_close"]:
                checks.append(bar["close"] > previous["close"])
            buy_condition = all(checks)

        buy_signal = buy_condition and not previous_buy_condition
        previous_buy_condition = buy_condition
        current_trend = trend[index]
        if (
            condition_flags["supertrend"]
            and active
            and current_trend is not None
            and bar["close"] < current_trend
        ):
            active = False
        if buy_signal:
            signal = "ADD" if active else "BUY"
            active = True
        elif include_no_signal:
            signal = "NO SETUP"
        else:
            latest = None
            continue

        previous_close = bars[index - 1]["close"] if index else None
        latest = {
            "Signal": signal,
            "BUY Setup": buy_condition,
            "Entry Price": bar["close"] if buy_signal else None,
            "Last Entry Price": bar["close"] if buy_signal else None,
            "Stop Loss": bar["low"] if buy_signal else None,
            "Supertrend": current_trend,
            "EMA Fast": ema_fast[index],
            "EMA Slow": ema_slow[index],
            "RSI": rsi_values[index],
            "RS N1": rs1,
            "RS N2": rs2,
            "Relative Strength N1 (%)": strength_n1,
            "Relative Strength N2 (%)": strength_n2,
            "Combined RS Strength (%)": combined_strength,
            "Close": bar["close"],
            "% Change": (
                (bar["close"] / previous_close - 1) * 100
                if previous_close
                else None
            ),
            "Last bar": bar["date"].date(),
        }
    if latest is None:
        return None
    return {"Symbol": company[0], "Company": company[1], **latest}


def rank_results(df):
    if df.empty:
        return df
    df["RS Rank"] = df["Combined RS Strength (%)"].rank(
        method="min", ascending=False
    ).astype("Int64")
    signal_order = {
        "BUY": 0,
        "ADD": 1,
        "NO SETUP": 2,
        "INSUFFICIENT HISTORY": 3,
        "DATA ERROR": 4,
    }
    df["_signal_order"] = df["Signal"].map(signal_order)
    return (
        df.sort_values(
            ["_signal_order", "RS Rank", "% Change"],
            ascending=[True, True, False],
            ignore_index=True,
        )
        .drop(columns="_signal_order")
    )


def run_index_comparison(
    index_names,
    benchmark_rows,
    timeframe,
    p1,
    p2,
    include_partial,
    supertrend_period,
    supertrend_multiplier,
    ema_fast_period,
    ema_slow_period,
    rsi_period,
    rsi_threshold,
    manual_n=None,
    buy_conditions=None,
):
    if not index_names:
        raise RuntimeError("Select at least one index to compare.")
    rows = []
    failures = []
    progress = st.progress(0, text="Comparing index signals...")

    def compare_index(index_name):
        settings = INDEX_SETTINGS.get(index_name, SECTOR_INDEX_SETTINGS.get(index_name))
        if settings is None:
            raise ValueError(f"Unknown index: {index_name}")
        symbol = settings["yahoo_symbol"]
        bars, company = yahoo_period_bars(symbol, timeframe)
        bars = confirmed_bars(bars, include_partial, timeframe)
        match = scan_stock(
            bars,
            (index_name, company),
            benchmark_rows,
            timeframe,
            p1,
            p2,
            supertrend_period,
            supertrend_multiplier,
            ema_fast_period,
            ema_slow_period,
            rsi_period,
            rsi_threshold,
            manual_n,
            include_no_signal=True,
            buy_conditions=buy_conditions,
        )
        if match is None:
            return {
                "Symbol": index_name,
                "Company": company,
                "Signal": "INSUFFICIENT HISTORY",
                "BUY Setup": False,
                "Combined RS Strength (%)": None,
                "% Change": None,
                "Close": None,
                "Last bar": None,
                "Error": "Not enough data for the configured periods and indicators.",
            }
        return match

    with ThreadPoolExecutor(max_workers=5) as executor:
        futures = {
            executor.submit(compare_index, index_name): index_name
            for index_name in index_names
        }
        completed = 0
        for future in as_completed(futures):
            index_name = futures[future]
            completed += 1
            try:
                rows.append(future.result())
            except Exception as exc:
                failures.append(f"{index_name}: {exc}")
                rows.append(
                    {
                        "Symbol": index_name,
                        "Company": index_name,
                        "Signal": "DATA ERROR",
                        "BUY Setup": False,
                        "Combined RS Strength (%)": None,
                        "% Change": None,
                        "Close": None,
                        "Last bar": None,
                        "Error": str(exc),
                    }
                )
            progress.progress(
                completed / len(index_names),
                text=f"Comparing indices: {completed}/{len(index_names)}",
            )
    progress.empty()
    result = pd.DataFrame(rows).rename(columns={"Symbol": "Index"})
    result = result.drop(columns=["Company"], errors="ignore")
    result = rank_results(result)
    return result, failures


def run_yahoo_scan(
    symbols,
    benchmark_rows,
    timeframe,
    p1,
    p2,
    include_partial,
    supertrend_period,
    supertrend_multiplier,
    ema_fast_period,
    ema_slow_period,
    rsi_period,
    rsi_threshold,
    manual_n=None,
    buy_conditions=None,
):
    if not symbols:
        raise RuntimeError("The selected index constituent list is empty.")
    matches = []
    failures = []
    progress = st.progress(
        0, text=f"Downloading {timeframe.lower()} stock data from Yahoo Finance..."
    )
    completed = 0

    def check_symbol(symbol):
        bars, company = yahoo_period_bars(f"{symbol}.NS", timeframe)
        bars = confirmed_bars(bars, include_partial, timeframe)
        return scan_stock(
            bars,
            (symbol, company),
            benchmark_rows,
            timeframe,
            p1,
            p2,
            supertrend_period,
            supertrend_multiplier,
            ema_fast_period,
            ema_slow_period,
            rsi_period,
            rsi_threshold,
            manual_n,
            buy_conditions=buy_conditions,
        )

    with ThreadPoolExecutor(max_workers=5) as executor:
        futures = {executor.submit(check_symbol, symbol): symbol for symbol in symbols}
        for future in as_completed(futures):
            symbol = futures[future]
            completed += 1
            try:
                match = future.result()
                if match is not None:
                    matches.append(match)
            except Exception as exc:
                failures.append(f"{symbol}: {exc}")
            progress.progress(
                completed / len(symbols),
                text=(
                    f"Checking Yahoo Finance {timeframe.lower()} data: "
                    f"{completed}/{len(symbols)}"
                ),
            )
    progress.empty()
    if failures and not matches and len(failures) == len(symbols):
        raise RuntimeError(
            "Yahoo Finance could not return usable data for this index's scan. "
            + failures[0]
        )
    columns = [
        "Signal",
        "BUY Setup",
        "Symbol",
        "Company",
        "Entry Price",
        "Last Entry Price",
        "Stop Loss",
        "Supertrend",
        "EMA Fast",
        "EMA Slow",
        "RSI",
        "RS N1",
        "RS N2",
        "Relative Strength N1 (%)",
        "Relative Strength N2 (%)",
        "Combined RS Strength (%)",
        "RS Rank",
        "Close",
        "% Change",
        "Last bar",
    ]
    df = pd.DataFrame(matches, columns=columns)
    df = rank_results(df)
    return df, failures


@st.cache_data(ttl=86400, show_spinner=False)
def symbols_from_constituents_file(filename, base_url):
    url = f"{base_url}{filename}"
    response = requests.get(url, headers=UA, timeout=30)
    response.raise_for_status()
    symbols = pd.read_csv(io.StringIO(response.text))["Symbol"].str.strip()
    return set(symbols[symbols.ne("")].dropna())


@st.cache_data(ttl=86400, show_spinner=False)
def index_symbols(index_name):
    if index_name == ALL_NIFTY_STOCKS:
        filenames = [
            (
                settings["constituents_file"],
                settings.get(
                    "constituents_base_url",
                    "https://www.niftyindices.com/IndexConstituent/",
                ),
            )
            for name, settings in INDEX_SETTINGS.items()
            if name != ALL_NIFTY_STOCKS
        ]
        return set().union(
            *(
                symbols_from_constituents_file(filename, base_url)
                for filename, base_url in filenames
            )
        )
    settings = INDEX_SETTINGS[index_name]
    return symbols_from_constituents_file(
        settings["constituents_file"],
        settings.get(
            "constituents_base_url",
            "https://www.niftyindices.com/IndexConstituent/",
        ),
    )


def calc_n(index_name, timeframe, p1, p2, include_partial):
    rows, data_source = period_closes(index_name, timeframe)
    if not rows:
        raise RuntimeError(
            f"No {timeframe.lower()} history was returned for the benchmark index."
        )
    rows = confirmed_rows(rows, include_partial, timeframe)
    closes = [close for _, close in rows]
    if len(closes) < max(p1, p2) + 1:
        raise RuntimeError(
            f"Not enough {timeframe.lower()} history for the index."
        )
    return (
        rows[-1][0].date(),
        closes[-1],
        closes[-1] / closes[-1 - p1],
        closes[-1] / closes[-1 - p2],
        data_source,
        rows,
    )


def to_excel(df, info):
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name="Signals", index=False)
        pd.DataFrame(list(info.items()), columns=["Item", "Value"]).to_excel(
            writer, sheet_name="Scan info", index=False
        )
    return buffer.getvalue()


st.sidebar.header("Settings")
scan_mode = st.sidebar.selectbox(
    "Scanner mode", ["Stock", "Index", "Sector"], index=0
)
benchmark_index = st.sidebar.selectbox(
    "RS benchmark index", COMPARISON_INDEX_NAMES, index=0
)
comparison_indices = st.sidebar.multiselect(
    "Indices to compare individually",
    COMPARISON_INDEX_NAMES,
    default=list(COMPARISON_INDEX_NAMES),
    help="Each selected index is compared separately against the benchmark above.",
    disabled=scan_mode != "Index",
)
stock_universe = st.sidebar.selectbox(
    "Stock universe",
    [ALL_NIFTY_STOCKS, *COMPARISON_INDEX_NAMES],
    index=0,
    help="All supported Nifty constituents are included by default.",
    disabled=scan_mode != "Stock",
)
sector_indices = st.sidebar.multiselect(
    "Nifty sector indices",
    SECTOR_INDEX_NAMES,
    default=list(SECTOR_INDEX_NAMES),
    disabled=scan_mode != "Sector",
)
timeframe = st.sidebar.selectbox(
    "Timeframe",
    list(TIMEFRAME_SETTINGS),
    index=list(TIMEFRAME_SETTINGS).index("Weekly"),
)
timeframe_settings = TIMEFRAME_SETTINGS[timeframe]
p1 = st.sidebar.number_input(
    f"RS period 1 ({timeframe.lower()} bars)",
    1,
    200,
    timeframe_settings["p1"],
    key=f"rs_period_1_{timeframe}",
)
p2 = st.sidebar.number_input(
    f"RS period 2 ({timeframe.lower()} bars)",
    1,
    300,
    timeframe_settings["p2"],
    key=f"rs_period_2_{timeframe}",
)
supertrend_period = st.sidebar.number_input("Supertrend ATR period", 2, 50, 10)
supertrend_multiplier = st.sidebar.number_input(
    "Supertrend multiplier", 0.5, 10.0, 3.0, 0.1
)
ema_fast_period = st.sidebar.number_input("Fast EMA period", 2, 100, 20)
ema_slow_period = st.sidebar.number_input("Slow EMA period", 3, 200, 50)
rsi_period = st.sidebar.number_input("RSI period", 2, 50, 3)
rsi_threshold = st.sidebar.number_input("RSI cross level", 1.0, 99.0, 80.0, 1.0)
include_partial = st.sidebar.checkbox(
    f"Use the unfinished current {timeframe.lower()} bar",
    False,
    key=f"include_partial_{timeframe}",
)
manual = st.sidebar.checkbox("Type N1 and N2 myself")
n1_manual = st.sidebar.number_input(
    "N1", 0.0, 10.0, 1.0, 0.0001, format="%.4f", disabled=not manual
)
n2_manual = st.sidebar.number_input(
    "N2", 0.0, 10.0, 1.0, 0.0001, format="%.4f", disabled=not manual
)
with st.sidebar.expander("BUY indicator and condition switches"):
    st.caption("Toggle each rule independently. All are enabled by default.")
    buy_conditions = {
        key: st.checkbox(
            label,
            value=BUY_CONDITION_DEFAULTS[key],
            key=f"buy_condition_{key}",
        )
        for key, label in BUY_CONDITION_LABELS.items()
    }
    if not any(buy_conditions.values()):
        st.warning("Enable at least one BUY condition.")
with st.sidebar.expander("Fundamental filters"):
    use_fundamentals = st.checkbox(
        "Enable fundamental analysis (optional)",
        False,
        disabled=scan_mode == "Sector",
    )
    fundamental_period = st.selectbox(
        "Statement period",
        ["Quarterly", "Yearly"],
        disabled=not use_fundamentals,
    )
    fundamental_filters = []
    if use_fundamentals:
        condition_count = st.number_input(
            "Number of conditions", 1, len(FUNDAMENTAL_COLUMNS), 1, 1
        )
        st.caption(
            "All conditions must pass. Quarterly/Yearly applies to statement "
            "metrics; valuation and growth fields use Yahoo's latest values."
        )
        for condition_index in range(int(condition_count)):
            metric = st.selectbox(
                f"Metric {condition_index + 1}",
                FUNDAMENTAL_COLUMNS,
                index=condition_index % len(FUNDAMENTAL_COLUMNS),
                key=f"fundamental_metric_{condition_index}",
            )
            operator, default_threshold = FUNDAMENTAL_DEFAULTS[metric]
            condition_col, value_col = st.columns(2)
            operator = condition_col.selectbox(
                f"Condition {condition_index + 1}",
                [">", "<"],
                index=[">", "<"].index(operator),
                key=f"fundamental_operator_{condition_index}",
            )
            threshold = value_col.number_input(
                f"Value {condition_index + 1}",
                -1_000_000_000.0,
                1_000_000_000_000.0,
                default_threshold,
                1.0,
                format="%.2f",
                key=f"fundamental_threshold_{condition_index}",
            )
            fundamental_filters.append((metric, operator, float(threshold)))
    else:
        fundamental_period = "Quarterly"
        fundamental_filters = []

st.title("📈 Nifty RS Scanner")
st.caption(
    "Scan all supported Nifty stocks, compare Nifty indices, or scan Nifty sector "
    "indices using Yahoo Finance data and the enabled BUY conditions."
)
enabled_buy_conditions = ", ".join(
    label for key, label in BUY_CONDITION_LABELS.items() if buy_conditions[key]
)
with st.expander("Signal rules"):
    st.markdown(
        f"- **BUY:** all enabled conditions pass: {enabled_buy_conditions}.\n"
        "- **ADD:** the BUY setup triggers again while the inferred position is active.\n"
        f"- **Strength:** stock/index relative strength is compared with "
        f"{benchmark_index}; combined strength is the average of both RS-period "
        "outperformance values.\n"
        "- Individual BUY conditions can be switched on or off in Settings.\n"
        "- Only BUY and ADD signals are shown. Entry is the qualifying candle "
        "close and stop loss is that candle's low, matching the Pine script."
    )

if scan_mode == "Index":
    st.subheader("Compare indices against the benchmark")
    st.caption(
        "Choose Nifty 50 or another index as the RS benchmark, then compare the "
        "same BUY setup across all supported indices or a selected subset."
    )

comparison_config = (
    scan_mode,
    benchmark_index,
    tuple(comparison_indices),
    stock_universe,
    tuple(sector_indices),
    timeframe,
    int(p1),
    int(p2),
    include_partial,
    manual,
    float(n1_manual),
    float(n2_manual),
    int(supertrend_period),
    float(supertrend_multiplier),
    int(ema_fast_period),
    int(ema_slow_period),
    int(rsi_period),
    float(rsi_threshold),
    tuple(sorted(buy_conditions.items())),
)

if scan_mode == "Index" and st.button("Compare indices", type="primary"):
    st.session_state.pop("index_comparison", None)
    st.session_state.pop("stock_result", None)
    if ema_fast_period >= ema_slow_period:
        st.error("Fast EMA period must be shorter than slow EMA period.")
    elif not comparison_indices:
        st.error("Select at least one index to compare.")
    elif not any(buy_conditions.values()):
        st.error("Enable at least one BUY condition.")
    else:
        try:
            with st.spinner("Loading Yahoo Finance benchmark history..."):
                calculated = calc_n(
                    benchmark_index, timeframe, int(p1), int(p2), include_partial
                )
            last_day, _, calculated_n1, calculated_n2, data_source, benchmark_rows = (
                calculated
            )
            n1 = float(n1_manual) if manual else calculated_n1
            n2 = float(n2_manual) if manual else calculated_n2
            if manual:
                data_source = f"{data_source} (manual N values)"
            with st.spinner("Checking the BUY setup on each index..."):
                comparison_df, failures = run_index_comparison(
                    comparison_indices,
                    benchmark_rows,
                    timeframe,
                    int(p1),
                    int(p2),
                    include_partial,
                    int(supertrend_period),
                    float(supertrend_multiplier),
                    int(ema_fast_period),
                    int(ema_slow_period),
                    int(rsi_period),
                    float(rsi_threshold),
                    (n1, n2) if manual else None,
                    buy_conditions,
                )
            st.session_state["index_comparison"] = {
                "config": comparison_config,
                "benchmark_index": benchmark_index,
                "benchmark_rows": benchmark_rows,
                "data_source": data_source,
                "last_day": last_day,
                "n1": n1,
                "n2": n2,
                "timeframe": timeframe,
                "p1": int(p1),
                "p2": int(p2),
                "df": comparison_df,
                "failures": failures,
            }
        except Exception as exc:
            st.error(f"Could not compare indices: {exc}")

comparison = (
    st.session_state.get("index_comparison") if scan_mode == "Index" else None
)
if comparison and comparison["config"] != comparison_config:
    st.warning("Settings changed. Compare indices again before scanning stocks.")
elif comparison and scan_mode == "Index":
    col1, col2, col3 = st.columns(3)
    col1.metric("RS benchmark", comparison["benchmark_index"])
    col2.metric(f"N1 ({comparison['p1']} {timeframe.lower()} bars)", f"{comparison['n1']:.4f}")
    col3.metric(f"N2 ({comparison['p2']} {timeframe.lower()} bars)", f"{comparison['n2']:.4f}")
    st.caption(
        f"Last benchmark bar: {comparison['last_day']} · "
        f"Benchmark data: {comparison['data_source']}"
    )
    st.subheader("Index comparison — full BUY setup")
    comparison_df = comparison["df"]
    display_columns = [
        column
        for column in (
            "Index",
            "Signal",
            "BUY Setup",
            "Combined RS Strength (%)",
            "RS Rank",
            "RS N1",
            "RS N2",
            "Close",
            "Last bar",
            "Error",
        )
        if column in comparison_df.columns
    ]
    index_display_df = comparison_df.sort_values(
        "RS Rank", ascending=True, na_position="last"
    )
    for row in index_display_df.to_dict("records"):
        rank = row.get("RS Rank")
        score = row.get("Combined RS Strength (%)")
        rank_label = f"#{int(rank)}" if pd.notna(rank) else "Unranked"
        score_label = f"{float(score):+.2f}%" if pd.notna(score) else "N/A"
        with st.container(border=True):
            st.markdown(f"### {row['Index']} · {rank_label}")
            signal_col, strength_col = st.columns(2)
            signal_col.metric("Current signal", row["Signal"])
            strength_col.metric("Combined RS strength", score_label)
            if bool(row.get("BUY Setup")):
                st.success("Matches the full BUY setup")
            elif pd.notna(row.get("Error")):
                st.error(row["Error"])
            else:
                st.caption("Does not currently match the full BUY setup")
    with st.expander("Detailed index comparison table"):
        st.dataframe(
            index_display_df[display_columns],
            width="stretch",
            hide_index=True,
        )
    if comparison["failures"]:
        st.warning(
            f"Yahoo Finance could not compare {len(comparison['failures'])} index(es). "
            "See the Error column for details."
        )

    matching = comparison_df[comparison_df["BUY Setup"].fillna(False)]
    if not matching.empty:
        selectable = matching.sort_values(
            ["RS Rank", "Combined RS Strength (%)"],
            ascending=[True, False],
        )["Index"].tolist()
        st.success(
            f"{len(selectable)} index(es) match the full BUY setup. "
            "Choose one to scan its constituents."
        )
    else:
        selectable = comparison_df.loc[
            ~comparison_df["Signal"].isin(
                ["DATA ERROR", "INSUFFICIENT HISTORY"]
            )
        ].sort_values(
            ["RS Rank", "Combined RS Strength (%)"],
            ascending=[True, False],
            na_position="last",
        )["Index"].tolist()
        st.info(
            "No index currently matches every BUY rule. You can still select an "
            "index by relative-strength rank and scan its constituents."
        )

    selectable = [ALL_NIFTY_STOCKS, *selectable]
    if selectable:
        st.subheader("Step 2 — scan stocks")
        st.caption(
            "Choose a single index or scan the deduplicated combined universe "
            "across all supported Nifty indices. Only current BUY and ADD signals "
            "are shown."
        )
        selected_index = st.selectbox(
            "Index or universe to scan",
            selectable,
            key="selected_index_to_scan",
        )
        stock_config = (
            comparison_config,
            selected_index,
            fundamental_period,
            tuple(sorted(fundamental_filters)),
        )
        if st.button("Scan selected index or universe", type="primary"):
            st.session_state.pop("stock_result", None)
            try:
                symbols = sorted(index_symbols(selected_index))
                stock_df, stock_failures = run_yahoo_scan(
                    symbols,
                    comparison["benchmark_rows"],
                    timeframe,
                    int(p1),
                    int(p2),
                    include_partial,
                    int(supertrend_period),
                    float(supertrend_multiplier),
                    int(ema_fast_period),
                    int(ema_slow_period),
                    int(rsi_period),
                    float(rsi_threshold),
                    (comparison["n1"], comparison["n2"]) if manual else None,
                    buy_conditions,
                )
                stock_df, fundamental_failures, missing_fundamentals = (
                    apply_fundamental_filters(
                        stock_df, fundamental_filters, fundamental_period
                    )
                )
                st.session_state["stock_result"] = {
                    "config": stock_config,
                    "benchmark_index": comparison["benchmark_index"],
                    "benchmark_label": comparison["benchmark_index"],
                    "data_source": comparison["data_source"],
                    "last_day": comparison["last_day"],
                    "n1": comparison["n1"],
                    "n2": comparison["n2"],
                    "index_label": selected_index,
                    "timeframe": timeframe,
                    "fundamental_period": fundamental_period,
                    "p1": int(p1),
                    "p2": int(p2),
                    "df": stock_df,
                    "error": None,
                    "failures": stock_failures,
                    "fundamental_failures": fundamental_failures,
                    "missing_fundamentals": missing_fundamentals,
                }
            except Exception as exc:
                st.session_state["stock_result"] = {
                    "config": stock_config,
                    "benchmark_index": comparison["benchmark_index"],
                    "benchmark_label": comparison["benchmark_index"],
                    "data_source": comparison["data_source"],
                    "last_day": comparison["last_day"],
                    "n1": comparison["n1"],
                    "n2": comparison["n2"],
                    "index_label": selected_index,
                    "timeframe": timeframe,
                    "fundamental_period": fundamental_period,
                    "p1": int(p1),
                    "p2": int(p2),
                    "df": pd.DataFrame(),
                    "error": str(exc),
                    "failures": [],
                    "fundamental_failures": 0,
                    "missing_fundamentals": 0,
                }

if scan_mode == "Stock":
    st.subheader("Scan Nifty stocks")
    st.caption(
        "The default universe includes all constituents from the supported Nifty "
        "indices. Choose one index to narrow the scan."
    )
    stock_config = (
        comparison_config,
        stock_universe,
        fundamental_period,
        tuple(sorted(fundamental_filters)),
    )
    if st.button("Scan stocks", type="primary"):
        st.session_state.pop("stock_result", None)
        if ema_fast_period >= ema_slow_period:
            st.error("Fast EMA period must be shorter than slow EMA period.")
        elif not any(buy_conditions.values()):
            st.error("Enable at least one BUY condition.")
        else:
            try:
                with st.spinner("Loading Yahoo Finance benchmark history..."):
                    calculated = calc_n(
                        benchmark_index, timeframe, int(p1), int(p2), include_partial
                    )
                last_day, _, calculated_n1, calculated_n2, data_source, benchmark_rows = (
                    calculated
                )
                n1 = float(n1_manual) if manual else calculated_n1
                n2 = float(n2_manual) if manual else calculated_n2
                if manual:
                    data_source = f"{data_source} (manual N values)"
                symbols = sorted(index_symbols(stock_universe))
                stock_df, stock_failures = run_yahoo_scan(
                    symbols,
                    benchmark_rows,
                    timeframe,
                    int(p1),
                    int(p2),
                    include_partial,
                    int(supertrend_period),
                    float(supertrend_multiplier),
                    int(ema_fast_period),
                    int(ema_slow_period),
                    int(rsi_period),
                    float(rsi_threshold),
                    (n1, n2) if manual else None,
                    buy_conditions,
                )
                stock_df, fundamental_failures, missing_fundamentals = (
                    apply_fundamental_filters(
                        stock_df, fundamental_filters, fundamental_period
                    )
                )
                st.session_state["stock_result"] = {
                    "config": stock_config,
                    "benchmark_index": benchmark_index,
                    "benchmark_label": benchmark_index,
                    "data_source": data_source,
                    "last_day": last_day,
                    "n1": n1,
                    "n2": n2,
                    "index_label": stock_universe,
                    "timeframe": timeframe,
                    "fundamental_period": fundamental_period,
                    "p1": int(p1),
                    "p2": int(p2),
                    "df": stock_df,
                    "error": None,
                    "failures": stock_failures,
                    "fundamental_failures": fundamental_failures,
                    "missing_fundamentals": missing_fundamentals,
                }
            except Exception as exc:
                st.error(f"Could not scan stocks: {exc}")

if scan_mode == "Sector":
    st.subheader("Scan Nifty sector indices")
    st.caption("Compare selected sector indices against the chosen RS benchmark.")
    if st.button("Scan sectors", type="primary"):
        if ema_fast_period >= ema_slow_period:
            st.error("Fast EMA period must be shorter than slow EMA period.")
        elif not sector_indices:
            st.error("Select at least one sector index.")
        elif not any(buy_conditions.values()):
            st.error("Enable at least one BUY condition.")
        else:
            try:
                with st.spinner("Loading Yahoo Finance benchmark history..."):
                    calculated = calc_n(
                        benchmark_index, timeframe, int(p1), int(p2), include_partial
                    )
                last_day, _, calculated_n1, calculated_n2, data_source, benchmark_rows = (
                    calculated
                )
                n1 = float(n1_manual) if manual else calculated_n1
                n2 = float(n2_manual) if manual else calculated_n2
                if manual:
                    data_source = f"{data_source} (manual N values)"
                with st.spinner("Checking sector indices..."):
                    sector_df, failures = run_index_comparison(
                        sector_indices,
                        benchmark_rows,
                        timeframe,
                        int(p1),
                        int(p2),
                        include_partial,
                        int(supertrend_period),
                        float(supertrend_multiplier),
                        int(ema_fast_period),
                        int(ema_slow_period),
                        int(rsi_period),
                        float(rsi_threshold),
                        (n1, n2) if manual else None,
                        buy_conditions,
                    )
                st.caption(
                    f"Benchmark: {benchmark_index} · {timeframe} bars · "
                    f"Latest confirmed bar: {last_day} · {data_source}"
                )
                for row in sector_df.to_dict("records"):
                    score = row.get("Combined RS Strength (%)")
                    score_text = f"{float(score):+.2f}%" if pd.notna(score) else "N/A"
                    with st.container(border=True):
                        st.markdown(f"### {row['Index']} · {row['Signal']}")
                        first_col, second_col = st.columns(2)
                        first_col.metric("Combined RS strength", score_text)
                        second_col.metric(
                            "Close",
                            f"{float(row['Close']):.2f}"
                            if pd.notna(row.get("Close"))
                            else "N/A",
                        )
                        if bool(row.get("BUY Setup")):
                            st.success("Matches the full BUY setup")
                        elif row.get("Error"):
                            st.error(row["Error"])
                        else:
                            st.caption("Does not currently match the full BUY setup")
                if failures:
                    st.warning(
                        f"Yahoo Finance could not scan {len(failures)} sector index(es)."
                    )
            except Exception as exc:
                st.error(f"Could not scan sector indices: {exc}")

result = st.session_state.get("stock_result")
if scan_mode == "Index":
    result_config = (
        comparison_config,
        st.session_state.get("selected_index_to_scan"),
        fundamental_period,
        tuple(sorted(fundamental_filters)),
    )
else:
    result_config = (
        comparison_config,
        stock_universe,
        fundamental_period,
        tuple(sorted(fundamental_filters)),
    )
if (
    result
    and result["config"] == result_config
):
    col1, col2, col3 = st.columns(3)
    result_timeframe = result["timeframe"]
    col1.metric(
        f"N1 ({result['p1']} {result_timeframe.lower()} bars)",
        f"{result['n1']:.4f}",
    )
    col2.metric(
        f"N2 ({result['p2']} {result_timeframe.lower()} bars)",
        f"{result['n2']:.4f}",
    )
    col3.metric(f"Last {result_timeframe.lower()} bar", str(result["last_day"]))
    st.caption(
        f"Index / universe: {result['index_label']} · "
        f"RS benchmark: {result['benchmark_label']} · "
        f"N values: {result['data_source']} · Stock prices: Yahoo Finance"
    )

    if result["error"]:
        st.error(result["error"])
    else:
        if result["failures"]:
            st.warning(
                f"Yahoo Finance did not return data for "
                f"{len(result['failures'])} constituent(s); the remaining stocks "
                "were scanned."
            )
        if result.get("fundamental_failures"):
            st.warning(
                f"Yahoo Finance fundamentals were unavailable for "
                f"{result['fundamental_failures']} stock(s); those stocks were "
                "excluded while filters were enabled."
            )
        if result.get("missing_fundamentals"):
            st.warning(
                f"Required fundamentals were missing for "
                f"{result['missing_fundamentals']} stock(s); those stocks were "
                "excluded."
            )
        df = result["df"]
        st.subheader(f"{len(df)} current BUY and ADD signals")
        if df.empty:
            st.info("No current BUY or ADD signals match these settings.")
        else:
            signal_counts = df["Signal"].value_counts()
            summary_left, summary_right = st.columns(2)
            summary_left.metric("BUY", int(signal_counts.get("BUY", 0)))
            summary_right.metric("ADD", int(signal_counts.get("ADD", 0)))

            def format_price(value):
                return f"{float(value):.2f}" if pd.notna(value) else "N/A"

            for row in df.head(25).to_dict("records"):
                score = row.get("Combined RS Strength (%)")
                rank = row.get("RS Rank")
                score_text = f"{float(score):+.2f}%" if pd.notna(score) else "N/A"
                rank_text = f"#{int(rank)}" if pd.notna(rank) else "N/A"
                entry = row.get("Entry Price")
                stop = row.get("Stop Loss")
                close = row.get("Close")

                with st.container(border=True):
                    st.markdown(f"### {row['Symbol']} · {row['Signal']}")
                    st.caption(row["Company"])
                    strength_col, rank_col = st.columns(2)
                    strength_col.metric("Combined RS strength", score_text)
                    rank_col.metric("Strength rank", rank_text)
                    st.caption(
                        f"Entry Price {format_price(entry)} · "
                        f"Stop Loss {format_price(stop)} · Close {format_price(close)}"
                    )
            if len(df) > 25:
                st.info(
                    "Showing the top 25 signals here. Download the full list or "
                    "open the detailed table below."
                )
            with st.expander("Full stock signal table"):
                st.dataframe(df, width="stretch", hide_index=True)
            info = {
                "Run time": f"{datetime.now():%Y-%m-%d %H:%M}",
                "Index / universe": result["index_label"],
                "RS benchmark": result["benchmark_label"],
                "Timeframe": result["timeframe"],
                "Fundamental period": result["fundamental_period"],
                "RS period 1 (bars)": result["p1"],
                "RS period 2 (bars)": result["p2"],
                "Data source": result["data_source"],
                "N1": f"{result['n1']:.4f}",
                "N2": f"{result['n2']:.4f}",
                f"Last {result['timeframe'].lower()} bar": str(result["last_day"]),
                "Setup": f"{result['timeframe']} RS BUY / ADD",
                "Enabled BUY conditions": (
                    ", ".join(
                        label
                        for key, label in BUY_CONDITION_LABELS.items()
                        if buy_conditions[key]
                    )
                ),
                "Supertrend ATR": int(supertrend_period),
                "Supertrend multiplier": float(supertrend_multiplier),
                "Fast EMA period": int(ema_fast_period),
                "Slow EMA period": int(ema_slow_period),
                "RSI period": int(rsi_period),
                "RSI cross level": float(rsi_threshold),
                "Fundamental filters": (
                    ", ".join(
                        f"{column} {operator} {threshold:g}"
                        for column, operator, threshold in fundamental_filters
                    )
                    or "None"
                ),
            }
            st.download_button(
                "⬇ Download Excel",
                to_excel(df, info),
                file_name=f"{result['timeframe']}_RS_signals_{datetime.now():%Y-%m-%d}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                type="primary",
            )
            st.download_button(
                "Download CSV for Google Sheets",
                df.to_csv(index=False).encode("utf-8-sig"),
                file_name=f"{result['timeframe']}_RS_signals_{datetime.now():%Y-%m-%d}.csv",
                mime="text/csv",
            )

st.divider()
st.caption(
    "Yahoo Finance supplies index and stock prices at the selected timeframe. "
    "Constituent lists "
    "come from Nifty Indices. Signals are for screening only, not financial advice."
)
