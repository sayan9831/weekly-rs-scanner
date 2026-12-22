# Nifty RS Scanner

A Streamlit web app with Stock, Index, and Sector scanner modes. Stock mode
scans all supported Nifty constituents by default, or a selected index's
constituents. Index mode compares selected Nifty indices against an RS benchmark, then scans
an index's constituents. Sector mode compares Nifty sector indices against the
same benchmark.
Supported stock universes include Nifty 50, Next 50, Midcap 100, Smallcap 100,
Microcap 250, Nifty 100/200/500, and a deduplicated union of all supported
constituents. The combined universe uses Nifty 500 as its RS benchmark.

Choose 15-minute, 30-minute, 60-minute, 240-minute, Daily, Weekly (the default),
or Monthly bars and adjust both RS lookback periods for that timeframe. Yahoo
Finance provides the price data; 240-minute bars are aggregated from hourly
bars. Intraday history is limited by Yahoo Finance's availability. Stock scans
display current BUY and ADD signals using the supplied Pine Script conditions.
Entry is the qualifying candle's close and stop loss is its low. The app does
not depend on Chartink.

Each BUY rule can be switched on or off independently in the sidebar: both RS
periods, Supertrend, EMA, RSI, and each candle condition. All are enabled by
default to preserve the supplied Pine Script setup.

Stock results include relative strength over both RS periods, an equal-weight
combined strength score, and a cross-list rank. The sidebar also lets you
change Supertrend, EMA, and RSI periods/thresholds, and optionally apply
market-cap, P/E, ROE, debt/equity, revenue-growth, and earnings-growth filters.
Fundamental analysis is optional and can be toggled on or off. When enabled,
filters support custom `>` / `<` conditions, including EPS, revenue, net income,
and operating income, with Quarterly or Yearly statement data. Valuation and
growth metrics use Yahoo Finance's latest values.

Results can be downloaded as an Excel workbook or CSV for importing into
Google Sheets.

## Run locally

```bash
python -m pip install -r requirements.txt
streamlit run app.py
```

## Publish on Streamlit Community Cloud

1. Sign in to [Streamlit Community Cloud](https://share.streamlit.io/) with
   GitHub.
2. Select **Create app**, choose this repository, the `main` branch, and
   `app.py` as the app file.
3. Select **Deploy**. Streamlit will provide the public app URL when the
   deployment is ready.

## Build the Android APK

Deploy the Streamlit app first. In GitHub, open **Actions → Build Android
APK → Run workflow**, then enter the deployed `https://*.streamlit.app/` URL.
Download `app-debug.apk` from the completed workflow's artifact, or use the
latest APK under **Releases**, then install it on the Android phone. The APK is
a mobile WebView for the hosted app and requires internet access.

This repository is public to support straightforward deployment. Yahoo
Finance supplies index and stock prices at the selected timeframe. Nifty
Indices supplies the constituent lists because Yahoo Finance does not provide an official
constituent-list API. These services may change availability or behavior.
Yahoo's fundamentals endpoint is unofficial and some companies may have
missing values. Signals are technical screening results, not financial advice.
