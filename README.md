# Weekly RS Scanner

A Streamlit web app that calculates two relative-strength ratios
from the selected Nifty 50, Next 50, Midcap 100, Smallcap 100, Microcap 250,
Nifty 100, Nifty 200, Nifty 500, or combined All supported Nifty stocks
universe using Yahoo Finance data. The combined universe deduplicates all
supported index constituents and uses Nifty 500 as its RS benchmark. Choose
Daily, Weekly, or Monthly bars and
adjust both RS lookback periods for that timeframe. The app scans the selected
index's constituents directly from Yahoo Finance at the same timeframe; it no
longer depends on Chartink. It reports BUY, ADD, SELL, and inferred HOLD states
with entry and Supertrend stop-loss prices. The sidebar also lets you change
the Supertrend, EMA, and RSI periods/thresholds, and optionally apply market
cap, P/E, ROE, debt/equity, revenue-growth, and earnings-growth filters.
Results include each stock's relative strength over both RS periods, an
equal-weight combined strength score, and a cross-list rank.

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
Download `app-debug.apk` from the completed workflow's artifact and install it
on the Android phone. The APK opens the hosted app; it requires internet access.

This repository is public to support straightforward deployment. Yahoo
Finance supplies index and stock prices at the selected timeframe. Nifty
Indices supplies the constituent lists because Yahoo Finance does not provide an official
constituent-list API. These services may change availability or behavior.
Yahoo's fundamentals endpoint is unofficial and some companies may have
missing values. Signals are technical screening results, not financial advice.
