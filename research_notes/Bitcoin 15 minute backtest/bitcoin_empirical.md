# Bitcoin 15-minute spot backtest

## Does a clock time produce a repeatable long edge?

### Takeaway

The leading training hour and quarter-hour both returned slightly negative gross results on the untouched spot holdout. The most repeatable time-of-day result was larger price moves around the U.S. stock-market open, with little average directional move.

### Cited Findings

- The primary dataset is 195,781 BTCUSDT spot prices and volume observations in 15-minute Binance candles from 2021-04-01 00:00 UTC through 2026-10-31 23:45 UTC. Sixty-seven official monthly ZIP archives were individually SHA-256 verified. I normalized milliseconds before 2025 and microseconds from 2025, checked OHLC relationships and finite prices, found no duplicate timestamps and 59 expected bars missing in five gaps. The file stops in October because the November monthly archive had yet to be published when checked. [Binance Public Data](https://github.com/binance/binance-public-data) · [Archive manifest](./binance_archive_manifest.json) · [Backtest results](./btc_timing_results.json)
- Training ran April 2021–December 2023 (96,421 bars), validation ran January–December 2024 (35,136 bars), and holdout ran January 2025–October 2026 (64,224 bars, 96 weekly clusters). Windows used UTC dates for splits, with `America/Chicago` daylight-saving conversion for entry time buckets. I selected slots by gross training mean before looking at validation and holdout, computed an approximate 95% interval with week-clustered standard errors, and corrected training p-values across the 24 hourly plus 96 quarter-hour candidates. A 1 bp move denotes 0.01%. [Backtest code](./btc_timing_backtest.py) · [Backtest results](./btc_timing_results.json)

| Long-only rule, Central Time | Training gross | Validation gross | Holdout gross per simulated window | Holdout windows | Holdout up rate |
|---|---:|---:|---:|---:|---:|
| Always long | +0.024 bp | +0.266 bp | −0.002 bp [−0.167, +0.163] | 64,224 | 49.77% |
| Midnight hour, each quarter-hour entry 00:00–00:59 | +0.94 bp | +0.49 bp | −0.29 bp [−1.03, +0.44] | 2,676 | 49.44% |
| 17:00–17:15 | +3.38 bp | +1.62 bp | −0.09 bp [−2.16, +1.98] | 669 | 48.88% |

- Training-adjusted p-values were 1.00 for midnight and 0.51 for 17:00 CT. The candidates’ gross conclusions are essentially unchanged using adjacent close-to-close instead of open-to-close. Midnight’s 2025 and 2026 holdout components were +0.17 and −0.85 bp. The 17:00 slot components were −0.69 and +0.62 bp. Hour-by-hour training ranks correlated −0.35 with holdout ranks and quarter-hour ranks correlated −0.04. [Backtest results](./btc_timing_results.json)
- Average absolute 15-minute move in the holdout was 31.99 bp in weekday windows starting from 08:30 through 09:45 CT (2,868 bars), 15.60 bp during other weekday times (43,044 bars), and 11.38 bp on weekends (18,312 bars). The morning window also led in both earlier splits (30.86 bp vs 21.31 and 16.77 in training, then 36.56 vs 19.80 and 13.32 in validation). Its holdout signed mean was −0.06 bp [−1.60, +1.48], with 2025 and 2026 means of −1.31 and +1.44 bp. These are clock-based groupings that include holidays falling on weekdays. [Backtest results](./btc_timing_results.json)
- Moss's bundled CSV under the name `hyperliquid_BTCUSDC_15m.csv` contains 178,176 later-joined timestamps from April 2021 through April 2026. For all 8,832 aligned bars across April 2021, January 2023, and January 2024, its Open, High, Low, Close, and Volume exactly match official Binance USD-M BTCUSDT futures (each corresponding monthly archive separately SHA-256 verified). July 2025 and April 2026 yielded zero all-field matches. The direct archives for the exact matches are [April 2021](https://data.binance.vision/data/futures/um/monthly/klines/BTCUSDT/15m/BTCUSDT-15m-2021-04.zip), [January 2023](https://data.binance.vision/data/futures/um/monthly/klines/BTCUSDT/15m/BTCUSDT-15m-2023-01.zip), and [January 2024](https://data.binance.vision/data/futures/um/monthly/klines/BTCUSDT/15m/BTCUSDT-15m-2024-01.zip). [Moss bundled file](https://github.com/moss-site/moss-trade-bot-skills/blob/7b276237b17fead150f8dee6931f458336fc7c24/moss-trade-bot-factory-1.0.27/scripts/data_cache/hyperliquid_BTCUSDC_15m.csv) · [Binance futures data schema](https://github.com/binance/binance-public-data#futures)
- As a secondary sensitivity, the spot-selected midnight and 17:00 rules also had negative gross means of −0.36 and −0.81 bp on the Moss-labeled series through April 2026. The paired Binance spot and Moss-labeled 15-minute moves correlate 0.996–0.999 within year, so this check has substantial overlap with the primary underlying signal. [Backtest results](./btc_timing_results.json)

### Inferences

- No frozen clock-time rule gave a repeatable positive return. Choosing a winner from the holdout itself would repeat the original search and require another untouched sample.
- Weekday 08:30–10:00 CT is a reproducible higher-volatility period in these data. Volatility can motivate a monitoring or risk-control filter, while the signed returns provide little basis for buying at the open.
- The exact futures match on checked earlier months demonstrates why the filename alone is insufficient provenance. The newer samples’ venue was not verified, and I did not infer a precise switch date. The backtest conclusions rely on directly verified official Binance spot data.

### Gaps

- Calendar-time results cover a single primary spot venue and quote currency. They are sensitive to regime changes, execution assumptions, and the underlying candle definition. No price depth, actual spot fills, or precise first and last exchange trade order book were captured.
- Time scans pooled weekdays and weekends, except the fixed U.S. morning volatility and fixed weekday trend slices. An exhaustive search across day-of-week, calendar events, or alternate timezones would require a new frozen test.

## Do lagged BTC moves predict the next 15 minutes?

### Takeaway

Following an outsized move during U.S. cash hours was the strongest training scenario and turned negative out of sample. Short-horizon reversal had a modest holdout result of about +0.26 bp before costs, below even the low illustrative fee-and-slippage hurdle.

### Cited Findings

- Rules used the sign of the immediately previous complete 15-minute bar or the previous four complete bars, with a minimum 25 bp previous-bar move for some variants. The complete hour uses the open four bars back and the final pre-entry close. Filtering broke at missing bars. Buy-only variants tested after an up or down bar. Follow and fade variants scored signed price change rather than any assumed short-sale instrument. Fixed U.S. hours were weekdays 08:30–15:00 CT. The position was set before the target bar’s prices, assumed entry at the target bar open and exit at its close. Ten rule variants were evaluated with frozen parameters, the best training variant was mechanically ranked by gross bp, and all holdout values below are per selected window. [Backtest code](./btc_timing_backtest.py) · [Backtest results](./btc_timing_results.json)

| Previous-price rule | Training gross | Validation gross | Holdout gross | Holdout windows | Holdout directional win rate |
|---|---:|---:|---:|---:|---:|
| Follow ≥25 bp last candle, weekday U.S. cash hours | +2.35 bp | +0.60 bp | −0.24 bp [−1.24, +0.76] | 4,029 | 46.93% |
| Long after a down 15-minute bar | −0.05 bp | +0.43 bp | +0.26 bp [+0.03, +0.49] | 32,225 | 51.62% |
| Fade previous 15-minute direction | −0.07 bp | +0.16 bp | +0.26 bp [+0.10, +0.43] | 64,192 | 51.83% |
| Follow previous 15-minute direction | +0.07 bp | −0.16 bp | −0.26 bp [−0.43, −0.10] | 64,192 | 48.13% |
| Fade previous full hour direction | +0.11 bp | +0.10 bp | +0.08 bp [−0.07, +0.23] | 64,215 | 51.78% |

- The two reversal variants showed similar recent magnitudes in 2025 and 2026 (+0.28 and +0.24 bp for symmetric fading, +0.28 and +0.23 bp for long after down). Because they are correlated variants and the training signs were reversed, the individual nominal intervals do not establish that any strategy has a stable, deployable edge. [Backtest results](./btc_timing_results.json)
- The test reports hypothetical 0, 2, 5, 10 and 20 bp round trip. At 2 bp, the holdout mean is −1.74 bp for long after a dip and symmetric fade, and −2.24 bp for training-selected cash-hours momentum. At 5 bp, the same means are −4.74, −4.74 and −5.24 bp. The best absolute gross mean among all ten rules in holdout was +0.261 bp. [Backtest results](./btc_timing_results.json)

### Inferences

- If prioritizing a candidate for independent research, next-bar reversal is a narrower, evidence-based hypothesis to test against actual contract odds. A ~52% underlying direction rate can coexist with negative net profits. Neither a strategy recommendation nor an estimate of Kalshi P&L follows from these spot moves.
- These statistics do not reproduce exact per-window Moss live signals. That requires the same Kraken candle source and limited lookback as the app. The nearby Kalshi replay research is the appropriate source for any contract-level results.

### Gaps

- Same-instant inference at the spot bar open is an optimistic execution assumption. A valid Kalshi replay uses actual quotes at a precommitted delay after entry signal calculation, official settlements, and contract-specific costs. Spot bp scenarios are illustrative and cannot be applied directly to contract-cent returns.
- Report reproducibility uses the normalized, compressed spot history and the original Moss local CSV. The download script verifies the 67 official archive ZIPs. Run `python -B -X utf8 download_btc_spot.py` and then `python -B -X utf8 btc_timing_backtest.py` from this notes directory. [Downloader](./download_btc_spot.py) · [Candle data](./binance_btcusdt_spot_15m.csv.gz) · [Backtest code](./btc_timing_backtest.py)
