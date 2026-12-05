# Tradin Market Intel v2.2

An Arabic-first, multi-source quantitative market intelligence dashboard. It aggregates market feeds, computes momentum and volatility features, monitors provider health, and displays validated machine-learning classifications and risk-aware trade-plan candidates.

**Status:** Public experimental software. It is not an automated trading system and no profitability or predictive performance is guaranteed.

## Public Streamlit deployment

Repository: https://github.com/n313s/tradin-market-intel  
Entrypoint: dashboard.py  
Dependencies: requirements.txt

Create an app at https://share.streamlit.io/, select this repository, branch main, and file dashboard.py. Add these app Secrets:

~~~toml
CLOUD_MODE = "1"
AUTO_START_ENGINE = "1"
ENABLE_MT5 = "0"
CONFIG_PATH = "config.cloud.json"
DATABASE_PATH = "./data/market.db"
STALE_AFTER_SECONDS = "12"
SIGNAL_MIN_HISTORY_SECONDS = "60"
~~~

The cloud profile uses public Binance Spot WebSocket data for BTCUSDT, ETHUSDT, and SOLUSDT only. It is not a Tradin broker feed, does not include MT5 account context, and intentionally cannot qualify a trade plan from a single provider group. WAIT is expected.

## Local MT5 mode

Use Windows, Python 3.11 x64, and the MT5 Desktop terminal. Install requirements.txt and requirements-mt5.txt, set CLOUD_MODE=0, AUTO_START_ENGINE=0, and ENABLE_MT5=1 in a local-only .env, then run the engine and Streamlit dashboard in separate terminals.

## Safety model

The repository contains no order_send call. BUY/SELL outputs, where available, are read-only candidates requiring manual review. Invalid or stale broker context, failed position/order queries, missing model validation, or insufficient provider diversity fail closed to WAIT. Model probabilities classify price direction at a horizon; they are not trade-win probabilities.

Community Cloud apps sleep after 12 hours without traffic and local SQLite storage is not durable. This is an experimental public dashboard, not a 24/7 trading service.
