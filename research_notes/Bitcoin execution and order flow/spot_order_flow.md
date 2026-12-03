# Binance Spot Trade Imbalance for Kalshi BTC 15-Minute Contracts

## What does signed spot volume measure?

### Takeaway

Binance reports the volume executed by aggressive buyers in each BTCUSDT spot minute. Signed volume measures the difference between aggressive buy and sell volume. Order-book imbalance also incorporates changes from additions and cancellations at the best quotes. [Binance archive schema](https://github.com/binance/binance-public-data/#klines), [Cont, Kukanov and Stoikov](https://arxiv.org/abs/1011.6402)

### Cited Findings

- Binance’s spot archive documents minute-open timestamps in microseconds for these dates, total base-asset volume in column 6 and taker-buy base-asset volume in column 10, counting from one. Daily and monthly ZIPs publish SHA-256 checksums. [Binance public data](https://github.com/binance/binance-public-data/)
- Albers et al. used trade imbalance alongside other book and price signals on liquid Bitcoin venues. Their combined models explained 10%–37% of variation in 500 ms future returns, depending on the venue. They found their relative buy-sell imbalance noisier than the signed dollar-volume measure, and found fees mattered to taker profitability. [Albers et al., published study](https://doi.org/10.1080/1350486X.2022.2080083), [Full author manuscript](https://arxiv.org/abs/2108.09750)
- Silantyev found signed trade-flow imbalance explained contemporaneous BitMEX XBTUSD perpetual price changes better than aggregate book imbalance on that venue. Cont, Kukanov and Stoikov found that their best-quote imbalance explained contemporaneous price changes more reliably than trade-volume measures across 50 NYSE stocks. [Silantyev](https://doi.org/10.1007/s42521-019-00007-w), [Cont, Kukanov and Stoikov](https://arxiv.org/abs/1011.6402)

### Inferences

- The microstructure evidence motivates testing signed spot trades as an additional predictor. The predictive Bitcoin result was at a 500 ms horizon and used several venues and signals. The Kalshi test extends the question to several minutes and a separate settlement index. [Albers et al.](https://arxiv.org/abs/2108.09750), [Kalshi crypto market settlements](https://help.kalshi.com/en/articles/13823838-crypto-markets)

### Gaps

- The Binance minute archives have no event-level depth, order submissions, cancellations or queue position. The replay cannot evaluate the predictive performance of order-book imbalance or the value of time priority. [Binance archive schema](https://github.com/binance/binance-public-data/#klines), [Cont, Kukanov and Stoikov](https://arxiv.org/abs/1011.6402)

## Did signed Binance volume improve the KXBTC15M paper replay?

### Takeaway

At the primary +9-minute decision, signed flow worsened Brier score slightly and the confidence interval included zero. The price-controlled flow model lost 0.73¢ per simulated contract in validation. Its holdout gained 3.59¢ on nine contracts after fees and price stress, and lost 5.56¢ per contract when November 20 was removed. [Replay results](spot_trade_volume_results.json)

### Cited Findings

- The collector downloaded 32 public ZIPs, the October 2026 monthly archive and one daily archive for every UTC date from November 1 through December 1. The ZIP hashes matched the existing project's verified manifest, the 89,280 timestamps covered every UTC minute in the span, and all shared OHLCV fields matched the prior cache. The recovered per-minute taker-buy base volume was finite and bounded by total base volume. [Public archive example](https://data.binance.vision/data/spot/monthly/klines/BTCUSDT/1m/BTCUSDT-1m-2026-10.zip.CHECKSUM), [Pinned manifest](../Kalshi%2015%20minute%20strategy%20search/binance_minute_manifest.json), [Collector](collect_spot_trade_volume.py), [Verified spot data](binance_btcusdt_spot_trade_volume_1m.csv.gz)
- The analysis used 5,600 official KXBTC15M settlements in the existing quote cache. Within each tested lag every model used identical qualifying rows. At +9, the counts were 3,128 for fitting from October 4 to November 5 UTC, 952 for validation from November 6 to 15, and 1,520 across all 16 days of November 16 to December 1. The project has evaluated earlier strategies on the same holdout dates. The +12 diagnostic dropped 54 decisions with invalid two-sided quotes, including 21 in the holdout. [Prior replay metadata](../Kalshi%2015%20minute%20strategy%20search/paper_strategy_results.json), [Saved official quotes and settlements](../Kalshi%2015%20minute%20strategy%20search/contract_quotes.jsonl), [Replay results](spot_trade_volume_results.json), [Kalshi candlestick API](https://docs.kalshi.com/api-reference/market/batch-get-market-candlesticks)
- The two flow inputs were `(2 × taker-buy BTC − total BTC) / total BTC` over the latest three available minutes and the inverse hyperbolic sine of signed BTC volume divided by the prior hour’s typical three-minute volume. At a +9-minute decision, the latest spot bar started at +7 and ended at +8. Ridge logistic models fitted and scaled the inputs on training rows. The nested baselines used the quote midpoint logit, with one pair adding distance to the official strike, recent spot return and 45-minute spot volatility. The primary +9-minute lag, feature windows, 3¢ net forecast edge and 10¢–95¢ allowable asks were fixed before scoring. [Backtest](backtest_spot_trade_volume.py)
- Execution took the YES ask or the NO ask implied by `1 − YES bid`, with a simulated one-contract position held to settlement. The model used the general quadratic taker fee with multiplier 1, rounded price plus fee up to $0.0001, and repriced the entry 1¢ higher for the stress case. A separate sensitivity rounded the stressed all-in entry up to a whole cent with the same entries. Kalshi documents per-order, per-fill rounding with different balance precision for direct and non-direct members. [Kalshi order book API](https://docs.kalshi.com/api-reference/market/get-market-orderbook), [Kalshi fee schedule](https://kalshi.com/docs/kalshi-fee-schedule.pdf), [Kalshi fee rounding](https://docs.kalshi.com/getting_started/fee_rounding), [Backtest](backtest_spot_trade_volume.py)

| +9-minute holdout model | Brier, lower is better | Trades / UTC days | After fees | After fees + 1¢ | Remove best day, stressed |
|---|---:|---:|---:|---:|---:|
| Quote midpoint | 0.137299 | 0 / 0 | — | — | — |
| Calibrated quote | 0.137534 | 0 / 0 | — | — | — |
| Calibrated quote and flow | 0.137694 | 12 / 9 | −5.50¢ | −6.52¢ | −14.10¢ |
| Calibrated quote and spot price | 0.137499 | 0 / 0 | — | — | — |
| Calibrated quote, spot price and flow | 0.137648 | 9 / 6 | +4.61¢ | +3.59¢ | −5.56¢ |

All returns shown are per one-contract entry. The three baselines had zero entries under the 3¢ threshold rule. [Replay results](spot_trade_volume_results.json)

- The paired primary Brier difference was +0.000149 with a 90% UTC-day bootstrap interval of −0.000069 to +0.000363. The positive stressed $0.3231 total came from four wins out of nine with a mean ask of 38.44¢. The best UTC day contributed $0.7679. The per-trade stressed interval was −21.51¢ to +34.19¢, and the whole-cent cost sensitivity averaged +3.11¢. [Replay results](spot_trade_volume_results.json)
- The +5-minute price-controlled flow model made +4.04¢ stressed per entry on 70 validation trades, then fell to −3.83¢ on 99 holdout trades. The price-controlled +12-minute flow model lost 2.06¢ stressed per entry on 55 holdout trades. The +5 calibrated quote plus flow model made 17.46¢ stressed per holdout trade across six entries and lost 3.52¢ across nine validation entries. [Replay results](spot_trade_volume_results.json)
- Independent checks reproduced the flow features for the November 16 00:09 UTC decision directly from the archived input, verified the one-minute gap, checked the fee against decimal arithmetic, and reconciled all splits and excluded quote rows. [Backtest](backtest_spot_trade_volume.py), [Verified spot data](binance_btcusdt_spot_trade_volume_1m.csv.gz), [Replay results](spot_trade_volume_results.json)
- The backtest runs offline as `python -B backtest_spot_trade_volume.py` from this folder using NumPy, pandas, the verified Binance cache and the earlier project's Kalshi quote cache. The collector refreshes the verified spot file from the pinned public archives. [Backtest](backtest_spot_trade_volume.py), [Collector](collect_spot_trade_volume.py)

### Inferences

- The tested signed-volume features are research-only. The slight deterioration in primary probability accuracy, validation loss, sparse holdout fills and reliance on one day for positive holdout P&L give insufficient evidence of a durable edge. The diagnostics also provide no consistent evidence across decision times. [Replay results](spot_trade_volume_results.json)

### Gaps

- The quote inputs are candle-end historical bid and ask values and contain no executable size or individual quote timing. Replay costs model the touch and a 1¢ price move, with no fill confirmation. The flow comes from one BTCUSDT venue and the contract settles on a separate CF Benchmarks underlying. [Kalshi candlestick API](https://docs.kalshi.com/api-reference/market/batch-get-market-candlesticks), [Kalshi crypto market settlements](https://help.kalshi.com/en/articles/13823838-crypto-markets), [Backtest](backtest_spot_trade_volume.py)
- The holdout contains sixteen UTC days and was already used to evaluate other project strategies. Independent evidence requires new calendar dates. The analysis does not address whether other venues or a shorter feed-to-order delay add value. [Replay results](spot_trade_volume_results.json), [Prior replay metadata](../Kalshi%2015%20minute%20strategy%20search/paper_strategy_results.json)
