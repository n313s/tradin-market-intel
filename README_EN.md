# Tradin Finance v2.4

An Arabic-first, multi-source quantitative market intelligence dashboard. It aggregates market feeds, computes momentum and volatility features, monitors provider health, and displays validated machine-learning classifications and risk-aware trade-plan candidates.

**Status:** Public experimental software. It is not an automated trading system and no profitability or predictive performance is guaranteed.

## Product identity v2.4

Brand: **Tradin | المالية — Tradin Finance**. Tagline: **Global financial analysis, clearer decisions, measured risk.** This is an analytical dashboard, not an automated trading system or investment advice.

The v2.4 implementation and remaining blockers are documented in [V2_4_IMPLEMENTATION.md](V2_4_IMPLEMENTATION.md) and [DOMAIN_SETUP.md](DOMAIN_SETUP.md).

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

The cloud profile currently uses public Binance Spot market data for BTCUSDT, ETHUSDT, and SOLUSDT only. The live Streamlit URL has recently shown a prolonged startup/loading state and needs its Community Cloud logs reviewed. The custom landing-domain deployment is configured through GitHub Actions, but 7arb.vip still returns ERR_EMPTY_RESPONSE until its DNS is corrected. Community Cloud apps use a streamlit.app subdomain and do not support binding app.7arb.vip directly. It attempts WebSocket and falls back to the public REST endpoint with five-second polling when the WebSocket returns HTTP 451. REST polling is less granular and is not an independent second source. It is not a Tradin broker feed, does not include MT5 account context, and intentionally cannot qualify a trade plan from a single provider group. WAIT is expected.


## Interactive 3D UI and subscription requests

Version 2.4 provides a descriptive Plotly 2D/3D view with camera rotation, reset, and a lightweight 2D mode. Its axes show elapsed time, relative price change, and rolling volatility calculated from observed ticks. It is descriptive visualization, not a predictive model.

The subscription tab supports Supabase email sign-in and annual plans (Starter $9, Pro $99, Elite $999; 365 days each), subject to Supabase setup. Requests remain `PENDING_REVIEW` until an administrator verifies the on-chain transfer. See [SUBSCRIPTION_SETUP.md](SUBSCRIPTION_SETUP.md).

These wallet addresses collect payments for Tradin from customers; they are not payment destinations for third-party market-data vendors. Obtain the required external-display or redistribution rights from the market-data vendor and exchanges before showing raw market data to paying subscribers. Personal-use plans do not automatically grant commercial display rights.

## Local MT5 mode

Use Windows, Python 3.11 x64, and the MT5 Desktop terminal. Install requirements.txt and requirements-mt5.txt, set CLOUD_MODE=0, AUTO_START_ENGINE=0, and ENABLE_MT5=1 in a local-only .env, then run the engine and Streamlit dashboard in separate terminals.

## Safety model

The repository contains no order_send call. BUY/SELL outputs, where available, are read-only candidates requiring manual review. Invalid or stale broker context, failed position/order queries, missing model validation, or insufficient provider diversity fail closed to WAIT. Model probabilities classify price direction at a horizon; they are not trade-win probabilities.

Community Cloud apps sleep after 12 hours without traffic and local SQLite storage is not durable. This is an experimental public dashboard, not a 24/7 trading service.


## Digital-asset support

The dashboard displays four public receiving destinations: Bitcoin Mainnet (BTC / Legacy P2PKH), USDT on Ethereum (ERC-20), USDT on BNB Smart Chain (BEP-20), and USDT on Solana (SPL). These public addresses are intentionally included in source code; no private keys or recovery phrases are stored in this repository.

Each card identifies its receiving network and the relevant token contract or mint reference. On BNB Smart Chain, use the Binance-Peg BSC-USD contract shown in the card. On Solana, use the official USD₮ mint and ensure the destination's USDT associated token account (ATA) exists or can be created by the sending wallet. The Ethereum and BNB destinations intentionally use the same EVM address, but the networks and balances remain separate.

Always verify the network, asset, and token contract before sending; start with a small test transfer. Contributions are voluntary and are not an investment, purchase, or promise of return. Format checks do not prove address ownership, on-chain account existence, or wallet-provider deposit support.

## Copyright and modification rights

Copyright © 2026–2027 Mohamed Mahdi “Al-Souri”. All rights reserved. Public repository visibility does not grant an open-source licence or implied permission to copy, modify, create derivative works, redistribute, resell, or commercially exploit this software. Such use requires prior written permission from the rights holder. When permission is granted, retain the copyright and attribution notices. Third-party components remain subject to their respective licences. See [RIGHTS_AND_LICENSE.md](RIGHTS_AND_LICENSE.md).



## v2.4 data qualification and domain limitations

The cloud config still contains only Binance BTCUSDT, ETHUSDT and SOLUSDT. A Binance REST fallback is not an independent source. The v2.4 trade-plan gate requires quality >=80 and explicit closed-candle, EMA50/200, MACD, breakout, multi-timeframe, news and macro evidence. Those OHLC/news/macro engines are not yet connected, so WAIT is the correct output. Streamlit Community Cloud supports only `*.streamlit.app` app URLs, not `app.7arb.vip`; the root landing page is prepared for GitHub Pages, pending Pages/DNS setup.
