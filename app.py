import io
import json
import urllib.parse
import urllib.request
from datetime import datetime

import pandas as pd
import requests
import streamlit as st
from bs4 import BeautifulSoup

st.set_page_config(page_title="Weekly RS Scanner", page_icon="📈", layout="wide")

DEFAULT_FILTERS = """weekly close / [P1] weeks ago close > [N1]
and weekly close / [P2] weeks ago close > [N2]
and weekly close > weekly supertrend( 10 , 3 )
and weekly ema( weekly close , 20 ) > weekly ema( weekly close , 50 )
and 2 weeks ago weekly rsi( 3 ) <= 80
and 1 week ago weekly rsi( 3 ) > 80
and 1 week ago weekly close > 1 week ago weekly open
and weekly close > weekly open
and weekly close > 1 week ago weekly close"""

UA = {"User-Agent": "Mozilla/5.0"}


@st.cache_data(ttl=3600, show_spinner=False)
def yahoo_weekly_closes(symbol):
    url = (
        "https://query1.finance.yahoo.com/v8/finance/chart/"
        + urllib.parse.quote(symbol)
        + "?range=5y&interval=1wk"
    )
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as response:
        payload = json.load(response)["chart"]
    if payload.get("error") or not payload.get("result"):
        raise RuntimeError(f"Yahoo Finance returned no weekly data for {symbol}.")
    result = payload["result"][0]
    closes = result["indicators"]["quote"][0]["close"]
    return [
        (datetime.fromtimestamp(timestamp), close)
        for timestamp, close in zip(result["timestamp"], closes)
        if close is not None
    ]


@st.cache_data(ttl=3600, show_spinner=False)
def google_weekly_closes(google_symbol):
    url = (
        "https://www.google.com/finance/getprices"
        f"?q={urllib.parse.quote(google_symbol)}"
        "&x=NSE&i=604800&p=5Y&f=d,c"
    )
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as response:
        lines = response.read().decode("utf-8", errors="replace").splitlines()

    base_timestamp = None
    rows = []
    for line in lines:
        if line.startswith("COLUMNS=") or line.startswith("EXCHANGE"):
            continue
        parts = line.split(",")
        if len(parts) < 2:
            continue
        timestamp_text = parts[0].strip()
        try:
            close = float(parts[1])
        except (OverflowError, ValueError):
            continue
        if timestamp_text.startswith("a"):
            base_timestamp = int(timestamp_text[1:])
            timestamp = base_timestamp
        elif base_timestamp is not None and timestamp_text.isdigit():
            timestamp = base_timestamp + int(timestamp_text) * 604800
        else:
            continue
        rows.append((datetime.fromtimestamp(timestamp), close))
    return rows


@st.cache_data(ttl=3600, show_spinner=False)
def weekly_closes(benchmark):
    google_symbol = "NIFTY_50" if benchmark == "NIFTY_50" else "NIFTY_500"
    try:
        rows = google_weekly_closes(google_symbol)
        if len(rows) >= 53:
            return rows, "Google Finance"
    except Exception:
        pass

    yahoo_symbol = "^NSEI" if benchmark == "NIFTY_50" else "^CRSLDX"
    rows = yahoo_weekly_closes(yahoo_symbol)
    return rows, "Yahoo Finance fallback"


@st.cache_data(ttl=86400, show_spinner=False)
def nifty500_symbols():
    url = "https://www.niftyindices.com/IndexConstituent/ind_nifty500list.csv"
    response = requests.get(url, headers=UA, timeout=30)
    response.raise_for_status()
    return set(pd.read_csv(io.StringIO(response.text))["Symbol"].str.strip())


def calc_n(benchmark, p1, p2, include_partial):
    rows, data_source = weekly_closes(benchmark)
    if not rows:
        raise RuntimeError("No weekly history was returned for the benchmark index.")
    today = datetime.now()
    if (
        rows[-1][0].isocalendar()[:2] == today.isocalendar()[:2]
        and today.weekday() < 5
        and not include_partial
    ):
        rows = rows[:-1]
    closes = [close for _, close in rows]
    if len(closes) < max(p1, p2) + 1:
        raise RuntimeError("Not enough weekly history for the index.")
    return (
        rows[-1][0].date(),
        closes[-1],
        closes[-1] / closes[-1 - p1],
        closes[-1] / closes[-1 - p2],
        data_source,
    )


def run_chartink(clause):
    session = requests.Session()
    session.headers.update(UA)
    page = session.get("https://chartink.com/screener/", timeout=30)
    page.raise_for_status()
    token = BeautifulSoup(page.text, "html.parser").select_one(
        "meta[name='csrf-token']"
    )
    if token is None:
        raise RuntimeError("Could not reach Chartink (it may be blocking this server).")
    response = session.post(
        "https://chartink.com/screener/process",
        headers={"x-csrf-token": token["content"]},
        data={"scan_clause": clause},
        timeout=60,
    )
    response.raise_for_status()
    try:
        payload = response.json()
    except ValueError as exc:
        raise RuntimeError("Chartink did not return valid JSON: " + response.text[:300]) from exc
    if "data" not in payload:
        raise RuntimeError("Chartink rejected the scan: " + str(payload)[:300])
    return pd.DataFrame(payload["data"])


def to_excel(df, info):
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name="Selected stocks", index=False)
        pd.DataFrame(list(info.items()), columns=["Item", "Value"]).to_excel(
            writer, sheet_name="Scan info", index=False
        )
    return buffer.getvalue()


st.sidebar.header("Settings")
bench_label = st.sidebar.selectbox(
    "Benchmark index", ["Nifty 50", "Nifty 500"]
)
benchmark = "NIFTY_500" if bench_label == "Nifty 500" else "NIFTY_50"
p1 = st.sidebar.number_input("RS period 1 (weeks)", 1, 200, 16)
p2 = st.sidebar.number_input("RS period 2 (weeks)", 1, 300, 52)
only500 = st.sidebar.checkbox("Keep only Nifty 500 stocks", True)
include_partial = st.sidebar.checkbox("Use the unfinished current week", False)
manual = st.sidebar.checkbox("Type N1 and N2 myself")
n1_manual = st.sidebar.number_input(
    "N1", 0.0, 10.0, 1.0, 0.0001, format="%.4f", disabled=not manual
)
n2_manual = st.sidebar.number_input(
    "N2", 0.0, 10.0, 1.0, 0.0001, format="%.4f", disabled=not manual
)

st.title("📈 Weekly RS Scanner")
st.caption(
    "N values use live Nifty 50 or Nifty 500 data, the scan runs on Chartink, "
    "and selected stocks can be downloaded as an Excel file."
)

with st.expander("Scan filters (edit if Chartink rejects a line)"):
    filters = st.text_area(
        "Filters",
        DEFAULT_FILTERS,
        height=230,
        help="[N1], [N2], [P1], [P2] are replaced automatically.",
    )

if st.button("Run scan", type="primary"):
    st.session_state.pop("result", None)
    try:
        if manual:
            n1, n2, last_day, data_source = (
                n1_manual,
                n2_manual,
                "manual",
                "Manual",
            )
        else:
            with st.spinner("Calculating N values..."):
                last_day, _, n1, n2, data_source = calc_n(
                    benchmark, int(p1), int(p2), include_partial
                )
        body = (
            filters.replace("[P1]", str(int(p1)))
            .replace("[P2]", str(int(p2)))
            .replace("[N1]", f"{n1:.4f}")
            .replace("[N2]", f"{n2:.4f}")
        )
        clause = "( {cash} ( " + " ".join(body.split()) + " ) )"
        result = {
            "n1": n1,
            "n2": n2,
            "last_day": last_day,
            "clause": clause,
            "data_source": data_source,
            "df": None,
            "error": None,
        }
        try:
            with st.spinner("Running the scan on Chartink..."):
                df = run_chartink(clause)
            if only500 and not df.empty:
                try:
                    df = df[df["nsecode"].isin(nifty500_symbols())]
                except Exception:
                    st.warning(
                        "Could not load the Nifty 500 list, so all results are shown."
                    )
            result["df"] = df.rename(
                columns={
                    "nsecode": "Symbol",
                    "name": "Company",
                    "per_chg": "% Change",
                    "close": "Close",
                    "volume": "Volume",
                    "bsecode": "BSE Code",
                }
            )
        except Exception as exc:
            result["error"] = str(exc)
        st.session_state["result"] = result
    except Exception as exc:
        st.error(
            f"Could not calculate N values: {exc}  \n"
            "Tick 'Type N1 and N2 myself' in the sidebar."
        )

result = st.session_state.get("result")
if result:
    col1, col2, col3 = st.columns(3)
    col1.metric(f"N1 ({int(p1)} weeks)", f"{result['n1']:.4f}")
    col2.metric(f"N2 ({int(p2)} weeks)", f"{result['n2']:.4f}")
    col3.metric("Last weekly bar", str(result["last_day"]))
    st.caption(
        f"Benchmark: {bench_label} · Live data source: {result['data_source']}"
    )

    with st.expander(
        "Scan used (copy into chartink.com if needed)",
        expanded=result["error"] is not None,
    ):
        st.code(result["clause"], language="text")

    if result["error"]:
        st.error(result["error"])
    elif result["df"] is not None:
        df = result["df"]
        st.subheader(f"{len(df)} stocks selected")
        if df.empty:
            st.info("No stocks match this week.")
        else:
            st.dataframe(df, use_container_width=True, hide_index=True)
            info = {
                "Run time": f"{datetime.now():%Y-%m-%d %H:%M}",
                "Benchmark": bench_label,
                "Data source": result["data_source"],
                "N1": f"{result['n1']:.4f}",
                "N2": f"{result['n2']:.4f}",
                "Last weekly bar": str(result["last_day"]),
                "Scan": result["clause"],
            }
            st.download_button(
                "⬇ Download Excel",
                to_excel(df, info),
                file_name=f"Weekly_buy_scan_{datetime.now():%Y-%m-%d}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                type="primary",
            )

st.divider()
st.caption(
    "Unofficial: uses the same request as the Chartink website and may break "
    "if Chartink changes. For personal use only; not financial advice."
)
