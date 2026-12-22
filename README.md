# Weekly RS Scanner

A Streamlit web app that calculates two relative-strength ratios from a
benchmark index, runs the configured weekly scan on Chartink, optionally keeps
only Nifty 500 constituents, and lets you download results as an Excel file.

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

This repository is public to support straightforward deployment. The app
queries Yahoo Finance, Nifty Indices, and Chartink at runtime; these services
may change availability or behavior. It is for personal use only and is not
financial advice.
