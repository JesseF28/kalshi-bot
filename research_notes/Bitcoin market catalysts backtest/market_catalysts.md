# Bitcoin market activity and cross-asset signals

## What pre-entry observations predicted 15-minute movement?

### Takeaway

Recent Bitcoin volatility and a large price move on unusual volume were reliable warning signs of a bigger next window. Neither the best training momentum rule nor following Ether produced a repeatable net gain at the tested cost. [Backtest results](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin market catalysts backtest/btc_market_activity_results.json>)

### Cited Findings

- The test used the prior study’s checksum-verified Binance BTCUSDT spot archive, covering April 2021 through October 2026. It evaluated 191,937 of 195,781 BTC windows after removing periods without the full contiguous warm-up. Training was April 2021–December 2023 UTC (92,577 eligible windows), validation was 2024 (35,136), and the holdout was January 2025–October 2026 (64,224). Directional returns are target open to close in basis points. One basis point is 0.01%. [BTC data audit](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin 15 minute backtest/bitcoin_empirical.md>) · [Backtest code](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin market catalysts backtest/btc_market_activity.py>) · [Binance public data specification](https://github.com/binance/binance-public-data)
- Thresholds were fixed at the training 90th percentile for high activity and the 10th for quiet. Pre-entry high activity means the mean of the four completed bars’ absolute open-to-close returns exceeded 40.10 bp. The completed prior bar shock threshold was 45.12 bp absolute. Relative volume used the prior bar’s base-asset volume divided by the median of the 672 bars immediately before it, with a 2.582× threshold. Quiet means the four-bar absolute mean was at most 5.42 bp. The same thresholds apply to all splits, so the holdout event share can differ from 10%. [Backtest code](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin market catalysts backtest/btc_market_activity.py>) · [Thresholds and results](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin market catalysts backtest/btc_market_activity_results.json>)

| Holdout condition known at window open | Windows | Mean absolute next move | Next move ≥50 bp | Matched selected vs control mean absolute move |
| --- | ---: | ---: | ---: | ---: |
| All eligible windows | 64,224 | 15.13 bp | 4.11% | — |
| Active previous hour | 2,728 | 38.04 bp | 24.82% | 38.06 vs 21.22 bp |
| Quiet previous hour | 8,220 | 7.46 bp | 0.43% | 7.54 vs 11.58 bp |
| Large previous bar | 3,390 | 32.99 bp | 19.85% | 33.00 vs 20.00 bp |
| High previous volume | 8,462 | 26.58 bp | 13.60% | 26.17 vs 17.38 bp |
| Large previous bar and high volume | 2,188 | 36.76 bp | 23.63% | 36.79 vs 20.73 bp |

- Matched controls are non-signal windows in the same Central calendar month, weekday and quarter-hour. The table shows the mean across selected windows of their matched-cell control means. Matched sample counts were 2,724 for a high-activity hour and 2,170 for the combined signal. The average absolute move after a high-activity hour was 45.28 bp in training, 40.09 in validation and 38.04 in holdout, against 20.29, 18.70 and 15.13 overall. For combined shocks, the corresponding absolute means were 47.30, 41.26 and 36.76 bp. Matching did not erase the association. [Results](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin market catalysts backtest/btc_market_activity_results.json>)
- Of 12 direction rules defined as following or fading the activity inputs, the training leader was following the previous bar when both its move and volume crossed their thresholds. It earned +2.63 bp in training, +0.46 bp in validation, then −0.25 bp in holdout (44.42% correct direction, approximate week-clustered 95% interval −1.71 to +1.22 bp, net −2.25 bp at 2 bp round trip). Buying regardless of previous-bar sign when both thresholds were crossed averaged +2.47, +1.42 and +1.62 bp gross in chronological splits. The last interval was −0.08 to +3.31 bp, the last up rate was 50.91%, and 2 bp simulated costs reduced the holdout result to −0.38 bp. [Results](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin market catalysts backtest/btc_market_activity_results.json>)
- The independent cross-asset check downloaded 67 checksum-verified Binance ETHUSDT spot archives with 195,781 ETH candles. The previous ETH candle's raw Pearson correlation with next-window BTC return was −0.00145 in holdout. A residualized feature removed 1.119 times the same completed BTC bar return from ETH, with the coefficient fit in training. Following a residual above its training absolute 90th percentile (29.39 bp) averaged +0.58 bp in training, −0.80 in validation and +0.83 in holdout (5,582 windows, 49.61% wins, interval −0.24 to +1.89 bp, net −1.17 bp at 2 bp round trip). This comparison tested prior-window Ether data rather than its simultaneous association with BTC. [ETH manifest](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin market catalysts backtest/eth_archive_manifest.json>) · [ETH download and verification code](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin market catalysts backtest/download_eth_spot.py>) · [Results](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin market catalysts backtest/btc_market_activity_results.json>)

### Inferences

- An activity flag is an estimate of move magnitude. The sample used the same 2025–26 historical holdout as the first report, with new features specified before computing their results. Correlated rules and repeated study of the same period make the new direction comparisons exploratory. [Backtest code](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin market catalysts backtest/btc_market_activity.py>) · [Initial spot study](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin 15 minute backtest/bitcoin_empirical.md>)

### Gaps

- Candle opens abstract from feed delay and execution. The 2 bp cost is an illustrative threshold. I did not benchmark a real spot execution path, test lead/lag inside a bar, or estimate Binance-to-Kraken signal equivalence. [Backtest code](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin market catalysts backtest/btc_market_activity.py>)

## What other reports or cross-market inputs are relevant?

### Takeaway

Equity risk, borrowing conditions and crypto fund demand matter at some horizons. Publication timing and sampling frequency govern what can be tested as a 15-minute signal. [IMF research](https://www.imf.org/-/media/files/publications/wp/2023/english/wpiea2023163-print-pdf.pdf) · [Spot ETP fund-flow study](https://doi.org/10.1016/j.econlet.2025.112304)

### Cited Findings

- Che, Copestake, Furceri and Terracciano find an important common crypto price factor and greater equity–crypto co-movement after 2020. Their monetary tightening model works at daily frequency and includes dollar, Treasury curve, oil, gold and VIX indicators. Benigno and Rosa find weak systematic Bitcoin response to measured macro surprises in a different, 2017–22 intraday analysis. These differences in design and sample support evaluating an observable equity-futures or dollar surprise by regime. [IMF working paper](https://www.imf.org/-/media/files/publications/wp/2023/english/wpiea2023163-print-pdf.pdf) · [New York Fed staff report](https://www.newyorkfed.org/research/staff_reports/sr1052.html)
- Hansen, Kim and Kimbrough document recurring Bitcoin and Ether volume and volatility patterns across Coinbase Pro, Binance and Uniswap V2, including patterns linked by the authors to futures funding times. Binance’s standard USD-M open-interest history endpoint offers 5- and 15-minute readings, with one month of history at that endpoint and no records for some periods without trades. The field timestamp denotes period end. Longer backtests need archives with verified production timestamps or first-party capture. [Periodicity paper](https://arxiv.org/abs/2109.12142) · [Binance derivatives market-data documentation](https://developers.binance.com/docs/derivatives/usds-margined-futures/market-data/rest-api/Open-Interest-Statistics)
- On January 10, 2024, the SEC approved the listing of several spot Bitcoin ETPs. The funds are a plausible market-structure change to test. Oefele’s first-year ETP study found daily Bitcoin price changes were the primary driver of daily net fund flows in that sample. BlackRock’s public IBIT shares-outstanding and basket fields carry as-of dates. A backtest using fund flow as a feature needs first-availability times or a conservative lag, because a date label alone does not establish availability inside that day. [SEC approval](https://www.sec.gov/newsroom/speeches-statements/gensler-statement-spot-bitcoin-011023) · [Oefele study](https://doi.org/10.1016/j.econlet.2025.112304) · [iShares fund data](https://www.ishares.com/us/products/333011/ishares-bitcoin-trust-etf)

### Inferences

- Point-in-time futures basis, funding and changes in open interest could help distinguish strong spot demand from a leveraged unwind. An extreme ETH bar and an extreme BTC bar often contain common information. The tested residual controls for a simple linear common move, and its historic effect remains weak at this horizon. [Market activity results](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin market catalysts backtest/btc_market_activity_results.json>) · [Binance derivative fields](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-futures/api/rest-api/market-data)

### Gaps

- I did not acquire a complete point-in-time panel of equity futures, dollar quotes, funding, open interest, liquidation orders or ETF flow publications. Those inputs are source-backed candidates and contextual drivers, with no incremental returns estimated here. [IMF paper](https://www.imf.org/-/media/files/publications/wp/2023/english/wpiea2023163-print-pdf.pdf) · [ETF study](https://doi.org/10.1016/j.econlet.2025.112304) · [Binance documentation](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-futures/api/rest-api/market-data)

## What can be tested next against Kalshi contracts?

### Takeaway

The strongest candidate to carry forward is a completed-hour volatility flag. Its value can be measured by applying the existing Moss rule with and without the flag on an untouched set of Kalshi contracts. [Market activity results](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin market catalysts backtest/btc_market_activity_results.json>) · [Prior Kalshi replay](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin 15 minute backtest/kalshi_empirical.md>)

### Cited Findings

- A Kalshi 15-minute crypto settlement compares index averages from the minute before opening and the minute before closing. Archived bid and ask candlesticks support a consistent quote proxy. Evaluating a new sizing or selection flag requires contemporaneous quotes, actual settlement, the applicable series fee, and enough observations across dates. [Kalshi crypto rules](https://help.kalshi.com/en/articles/13823838-crypto-markets) · [Kalshi market candlesticks](https://docs.kalshi.com/api-reference/market/get-market-candlesticks) · [Official fee schedule](https://kalshi.com/fee-schedule)

### Inferences

- Keep the threshold and entry delays fixed in an untouched evaluation. Compare net P&L, per-contract average, trade coverage, entry prices and day concentration for Moss with and without activity bands, using the same historical data and settlement outcomes. Treat the active-hour flag as a risk context signal until that conditional comparison shows value after costs. [Prior Kalshi replay methods](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin 15 minute backtest/kalshi_empirical.md>) · [Market activity code](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin market catalysts backtest/btc_market_activity.py>)

### Gaps

- No activity-conditioned Kalshi quote and settlement replay was run here, so this study leaves the net contract effect open. The historical spot and Ether results use Binance’s quote currencies and timestamps. [Market activity code](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin market catalysts backtest/btc_market_activity.py>) · [Kalshi crypto rules](https://help.kalshi.com/en/articles/13823838-crypto-markets)
