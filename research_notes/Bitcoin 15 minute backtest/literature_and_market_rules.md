# Bitcoin intraday research and Kalshi market rules

## What patterns have replicated?

### Takeaway

Trading activity and volatility vary with the time of day, the day of the week, and the minute within an hour. Published evidence on return direction is sensitive to the venue, period, and exact forecast horizon.

### Cited findings

- Hansen, Kim, and Kimbrough analyzed Bitcoin and Ether on Binance, Coinbase Pro, and Uniswap V2. Their centralized-exchange extended sample covered January 1, 2019 to May 31, 2021. Recurrent patterns included lower weekend activity, especially Saturdays, and peaks in activity around regular clock marks. They separately estimated volatility models on January 2017 through December 2019 and evaluated on January 2020 through July 2021. Their findings concern volatility, liquidity, and volume. [Journal of Financial Econometrics](https://doi.org/10.1093/jjfinec/nbac034) · [Author manuscript and appendix](https://arxiv.org/abs/2109.12142)
- Brauneis, Mestel, and Theissen used hourly data for 1,940 crypto pairs from 38 venues, July 2018 to the beginning of January 2022. Average returns reached a relative peak at 15:00–16:00 UTC across their pooled sample. Activity, volatility, and illiquidity peaked at 16:00–17:00 UTC, with the broad patterns also appearing in three chronological subperiods and on pairs involving BTC. Their main results describe hourly profiles, and their conclusion leaves testing trading-strategy profitability for future work. Higher activity and wider effective trading costs can coincide. [The Crypto World Trades at Tea Time](https://link.springer.com/article/10.1007/s11156-024-01304-1)
- Baur, Cahill, Godfrey, and Liu analyzed over 15 million high-frequency price and volume observations on seven Bitcoin exchanges. They documented sample-specific patterns such as lower weekend volume and higher Monday returns, yet found return patterns did not persist consistently across years. [Finance Research Letters article](https://doi.org/10.1016/j.frl.2019.04.023) · [Author SSRN record](https://ssrn.com/abstract=3088472)
- Schmidt and Kraft used five-minute Bitcoin observations from 2020 to 2026 and reported stronger activity around the 3–4 p.m. New York ETF fixing window after January 2024. The activity response shifted with daylight saving time and replicated on another exchange. The article abstract reports time-of-day predictability for volume and volatility and weak evidence for directional returns. Separately, Schmidt's hourly natural-experiment study reports a volatility peak that moved with U.S. daylight saving time in 2022–2025, a pattern absent in 2016–2018. [Trading to the Fixing](https://www.sciencedirect.com/science/article/pii/S1544612326014601) · [Bitcoin on Wall Street Time](https://www.mdpi.com/1911-8074/19/9/707)
- Shanaev, Vasenin, and Stepanov examined one-minute candles on seven exchanges, using each exchange's earliest available month through December 31, 2021. The mean return in the four **single minutes** labeled :00, :15, :30 and :45 was +0.58 basis points per minute across their sample, with the strongest and most consistent effects in 2021. They evaluated persistence on Bitfinex in January–August 2022. The net-profit simulation used Bitfinex-specific spreads and rolling volume-dependent fees, including a zero-fee tier at $7.5 million of 30-day volume. Under the report's fee-and-spread assumptions some lower-capital simulations lost all initial capital. The finding targets one-minute spot returns at quarter-hour boundaries. [Turn-of-the-Candle Effect in Bitcoin Returns, sections 3–4 and tables 2 and 5](https://researchportal.northumbria.ac.uk/ws/portalfiles/portal/121797908/1_s2.0_S2405844023014433_main.pdf)
- Kim and Hansen's 2026 preprint found concentrated trading around quarter-hour boundaries using six Binance perpetual contracts from January 1, 2021 through October 31, 2024. Their order-flow result concerns information in signed imbalance at the quarter-hour opening and forward returns over four to twelve hours. Treat it as a preprint and preserve the distinction between the timestamp and the sign of orders observed around it. [The Quarter-Hour Effect](https://arxiv.org/abs/2607.09426)
- Shen, Urquhart, and Wang used tick data from five BTC/USD exchanges through December 31, 2020, aggregated to one minute. Their primary predictor spans the prior session close to 30 minutes after the next session's volume-based opening, and their target is the last half-hour of that session. Predictability was stronger for high-volume or high-volatility opening sessions. This is a different horizon from the previous completed 15-minute candle predicting the immediate next 15 minutes. Wen and coauthors found both intraday momentum and reversal on Bitcoin from March 3, 2013 to May 31, 2020, with patterns changing around jumps, Fed announcements, liquidity conditions, and COVID-19. [Bitcoin Intraday Time-Series Momentum, equations 1–3](https://centaur.reading.ac.uk/100181/3/21Sep2021Bitcoin%20Intraday%20Time-Series%20Momentum.R2.pdf) · [Intraday Return Predictability in the Cryptocurrency Markets](https://www.sciencedirect.com/science/article/pii/S1062940822000833)

### Inferences

- A repeatedly busy window can be a reasonable candidate for liquidity or volatility research. Establish an independently repeatable directional signal and its executable cost separately.
- The single-minute turn-of-candle result provides a clear hypothesis for a future minute-level check. Fifteen-minute OHLC averages over the target period and lacks the return path needed to isolate that minute. A Kalshi 15-minute contract captures an index comparison across its window.

### Gaps

- These papers do not establish a universally profitable 15-minute BTC buy time or a transferable Kalshi strategy. The newest ETF fixing paper's findings above come from the publisher abstract, with its full methodology inaccessible in this environment.

## What makes a time-of-day test credible?

### Takeaway

Define the entry clock before scoring, use only information available at entry, and freeze any chosen hour or rule before evaluating later data. Test realistic trading costs on the product actually scored.

### Cited findings

- A 2026 study testing Kraken spot session boundaries and lagged rules illustrates selection risk. The BTC winner selected on 2016–2020 was an 11:00 UTC Momentum/Long rule, which lost 29.1% before costs on 2021–2025 and lagged buy-and-hold. The different 08:00 UTC winner ranked on the full sample is subject to hindsight. The family-level test did not establish a superior model across the 300 combinations. The session horizons were 12 hours and the modeled 0–2 bps neglected several execution costs. [Lagged Momentum and Reversal, section 4 and table 13](https://www.mdpi.com/1911-8074/19/9/692)
- Hansen, Kim, and Kimbrough discuss short-horizon effects from bid–ask bounce, stale prices, rounding, and differing exchange staleness. Shynkevich documents periodic surges that increased trading costs and volatility while finding little adverse price impact in the examined Bitcoin and Ether spot and perpetual activity. [Hansen et al., section 4.4](https://arxiv.org/abs/2109.12142) · [Trading Periodicity and Algorithmic Divide](https://onlinelibrary.wiley.com/doi/10.1002/fut.70089)
- Schmidt's DST design shows that U.S. equity open is 13:30 UTC under daylight saving time and 14:30 UTC under standard time, and the Bitcoin volatility peak shifted accordingly in the later sample. The hourly profiles across regime and weekday/weekend can change. [Bitcoin on Wall Street Time](https://www.mdpi.com/1911-8074/19/9/707)

### Inferences

- Maintain UTC for ordering and sequence integrity. Use `America/Chicago` for Central-time grouping so a clock-based rule tracks CST/CDT. A UTC-based quarter-hour timing hypothesis and a U.S. session hypothesis should be labeled explicitly.
- A 96-slot scan will produce apparent winners by chance. Prefer a small predeclared rule family, select only on training, evaluate on multiple later periods, and account for clustering by date or week. Compare fills with appropriate spread, crossing fee, slippage, and available quantity assumptions.
- Freeze timing for both signal and entry. A prior candle's close can be used for a later entry quote once the completed candle is available. Using a same-bar closing price for a decision at its open introduces look-ahead. Bar returns can illustrate a signal while realized profitability still depends on the execution model.

### Gaps

- The literature is a guide to hypotheses and test design. The actual counts, holdout performance, and cost sensitivity for the user's data belong to the separate historical tests.

## How does Kalshi change the test?

### Takeaway

Kalshi's contract target is the prior-minute average of a multi-exchange Bitcoin index. A directional model must distinguish probability of the contract settling Yes from the price paid for that outcome.

### Cited findings

- Kalshi says a 15-minute market compares an average from the minute before it closes with the average from the minute before it opens. The CRYPTO15M contract terms specify 60-second simple averaging from CF Benchmarks and that the applicable threshold comparison is specified for each market. The live `KXBTC15M-26DEC021230-30` market record inspected by the parent earlier had a Yes condition of closing BRTI average **at least** the opening reference average. Kalshi market responses include `rules_primary` and `result`. [Kalshi Crypto Markets](https://help.kalshi.com/en/articles/13823838-crypto-markets) · [Contract terms](https://kalshi-public-docs.s3.amazonaws.com/contract_terms/CRYPTO15M.pdf) · [Get Market](https://docs.kalshi.com/api-reference/market/get-market)
- CF Benchmarks computes BRTI from BTC/USD order data across eligible constituent exchanges. Kalshi says historical index values routed through its CF Benchmarks API can reflect later revisions and the market terms govern settlement. For realized labels use the official contract result or settlement value. [CF Benchmarks BRTI](https://www.cfbenchmarks.com/data/indices/BRTI) · [Kalshi Crypto Markets](https://help.kalshi.com/en/articles/13823838-crypto-markets)
- Binary outcomes pay $1 if the purchased side wins and $0 if it loses. Kalshi documents that No ask equals $1 minus the highest Yes bid, and Yes ask equals $1 minus the highest No bid. Quote size matters. Field prices are per contract. Fees may vary by series. [Kalshi payouts](https://kalshi.com/prediction-markets) · [Orderbook documentation](https://docs.kalshi.com/api-reference/market/get-market-orderbook) · [Fee schedule](https://kalshi.com/fee-schedule)
- Historical one-minute market candles expose Yes bid and Yes ask OHLC with a candle end timestamp. The endpoints can optionally synthesize a prior point and data can lag. Older markets and candles route to historical endpoints across published cutoffs. Candles supply a quote proxy and omit executable depth and latency. [Market candlesticks](https://docs.kalshi.com/api-reference/market/get-market-candlesticks) · [Historical data](https://docs.kalshi.com/getting_started/historical_data)

### Inferences

- If buying one side for entry ask `a` plus a fee `f` and holding to binary settlement, expected profit is that side's win probability minus `a + f` in dollars. An illustrative $0.55 entry and $0.02 cost require a 57% break-even win probability. Use per-trade costs when asks vary. A BTC move's size does not change the binary payout.
- Keep time of day distinct from the number of minutes elapsed since the window opened. Waiting within the window changes both the information available and the market price. Compare lead times against their own causally available quotes on matching contracts, with entry delays and missing quotes accounted for.
- A single-venue BTC open-to-close sign is a useful signal proxy. It can diverge from official outcomes because the two settlement averaging windows and underlying price source differ.

### Gaps

- Public quote candles cannot establish the fill a hypothetical live order would have received. Full order-book replay or recorded paper fills would be required to quantify latency, queue position, and depth sensitivity.
