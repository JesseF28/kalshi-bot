# Kalshi 15 minute Bitcoin replay

## Did 15-minute Bitcoin trends translate into Kalshi profits?

### Takeaway

Moss was profitable in a six-day replay at both sampled entry times, but it traded only 27 of 568 contracts and earned its entire profit on one UTC day. Simple previous-candle momentum and reversal lost money after costs at both entry times. The sample does not establish a repeatable timing advantage. [Replay results](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin 15 minute backtest/kalshi_replay_results.json>)

### Cited Findings

- The fixed sample was November 26 through December 1, 2026 UTC, from November 25 at 6:00 p.m. to December 1 at 6:00 p.m. Central. Kalshi returned 568 unique finalized markets. All had valid bid and ask quotes at both sampled times. Settlement was Yes for 290 and No for 278. The market query omitted the status filter, so the eight missing quarter-hour opens between 08:00 and 09:45 UTC on Thursday, November 26 were missing from the listing rather than filtered for unsettled status. They coincide exactly with the published Thursday closure of 3:00–5:00 a.m. Eastern, or 2:00–4:00 a.m. Central. [Kalshi trading hours](https://help.kalshi.com/en/articles/13823807-what-are-trading-hours) · [Markets API](https://docs.kalshi.com/api-reference/market/get-markets) · [Replay inputs](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin 15 minute backtest/kalshi_replay_inputs.json>)
- The five fixed rules used one contract per non-neutral signal and held until official settlement. The two rules based on the immediately preceding Kraken candle used its open-to-close move, following it for momentum and trading the opposite side for reversal. Moss used its v1.0.28 default weights, entry threshold 0.40, and v1 regime classification. It used only Kraken BTC/USD 15-minute candles that had closed by each market open. Kraken supplied 720 contiguous completed bars plus the uncommitted bar, which was dropped. The earliest evaluated market had 72 prior warmup bars plus its signal bar. A batch calculation was checked against recalculation using three chronological prefixes. [Kraken OHLC documentation](https://docs.kraken.com/api-reference/market-data/get-ohlc-data) · [Moss decision module](https://github.com/JesseF28/kalshi-bot/blob/14818c8fa6908fe4f03ddb4b04972a15b12e5e9b/core/decision.py) · [Replay script](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin 15 minute backtest/kalshi_replay.py>)
- Net results below use the closing best ask proxies at the first and fifth complete minutes of each window. Results are cents per contract after the modeled taker fee. Each strategy was held until settlement, so its win rate is identical across entry lags. [Replay results](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin 15 minute backtest/kalshi_replay_results.json>)

| Rule | Contracts | Won | Win rate | Net at +1 minute | Net at +5 minutes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Always Yes | 568 | 290 | 51.06% | −0.12¢ | −1.26¢ |
| Always No | 568 | 278 | 48.94% | −4.13¢ | −2.44¢ |
| Previous-candle momentum | 568 | 294 | 51.76% | −1.31¢ | −1.95¢ |
| Previous-candle reversal | 568 | 274 | 48.24% | −2.94¢ | −1.74¢ |
| Moss v1.0.28 default | 27 | 14 | 51.85% | +3.23¢ | +6.37¢ |

- Moss emitted 27 signals across three UTC dates, or 4.75% of all 568 observed markets. Its 14 wins and average entry prices of 46.96¢ at +1 and 44.07¢ at +5 yielded net totals of $0.8732 and $1.7201. December 1 UTC contributed $1.1258 and $1.8449 of those totals from 12 simulated contracts. Omitting that day leaves the other 15 trades at −$0.2526 and −$0.1248. Moss's results were negative on its other two active UTC dates, November 27 and 29. [Replay results](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin 15 minute backtest/kalshi_replay_results.json>)
- One additional cent of execution cost per contract reduces Moss to +2.23¢ at +1 and +5.37¢ at +5. Two additional cents reduce it to +1.23¢ and +4.37¢. An improvement of one cent yields +4.23¢ and +7.37¢, and a two-cent improvement yields +5.23¢ and +8.37¢. These values shift estimated net profit by the stated all-in amount and keep the baseline fee unchanged. The positive aggregate remains concentrated on the same UTC date. [Replay results](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin 15 minute backtest/kalshi_replay_results.json>)
- Kraken's same-window candle direction agreed with the official settlement on 534 of 568 windows, or 94.0%. This comparison uses the completed candle for the market being settled solely to describe the basis difference. Every simulated trading signal used candles from before that market opened. [Replay results](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin 15 minute backtest/kalshi_replay_results.json>)

### Inferences

- Momentum won slightly more than half its trades, but +1-minute entries averaged 51.45¢ and average gross profit before fees was only +0.31¢. Directional accuracy and net profitability can diverge because the contract price changes.
- Moss is a candidate for a fresh replay or a paper test at frozen entry rules. Six consecutive days, 27 trades, three trading dates and one profitable date give little basis for choosing an entry minute or a time of day. The two entry lags are paired observations of the same 27 contracts and provide no independent replication.

### Gaps

- The six-day slice supports neither an hour-of-day ranking nor any inference about performance over months. Longer untouched samples with the same rules and the exact live input data history would address this.
- At the start of the sample the live bot could use more historical warmup than the study had available. The study used a contiguous available history and the live-runner default regime classifier. Sensitivity to alternate warmup lengths was outside this check.

## How closely did the replay model contract mechanics and fills?

### Takeaway

The replay used actual contract outcomes and historical quoted prices, including the quoted spread and a taker fee estimate. A closing one-minute quote is an execution proxy, with live fill prices depending on data latency, available size, and order matching.

### Cited Findings

- The replay queried finalized settlements returned by the markets endpoint. For each eligible window, the listed rule compared the simple average of the CF Benchmarks Bitcoin Real-Time Index in the 60 seconds before close with the 60 seconds before open. A tie went to Yes. All observed markets had binary $1 or $0 settlement values. Kraken provided a separate BTC/USD spot signal. [Kalshi crypto rules](https://help.kalshi.com/en/articles/13823838-crypto-markets) · [Kalshi markets API](https://docs.kalshi.com/api-reference/market/get-markets) · [Public replay inputs](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin 15 minute backtest/kalshi_replay_inputs.json>)
- The quote convention was the historical one-minute `yes_ask.close_dollars` to buy Yes, and one dollar minus `yes_bid.close_dollars` to buy No. The quote's `end_period_ts` had to equal the market open plus 60 or 300 seconds exactly. The replay explicitly disabled a synthetic leading candle and required a valid two-sided quote. Kalshi defines the complementary price relationship for the two sides. [Batch candlestick API](https://docs.kalshi.com/api-reference/market/batch-get-market-candlesticks) · [Complementary bids and asks](https://docs.kalshi.com/api-reference/market/get-market-orderbook)
- The public series response on December 2 returned `fee_type=quadratic`, `fee_multiplier=1`. The official fee schedule effective July 7, 2026 describes $0.07 times P times (1−P) for a one-contract taker entry with multiplier 1, with the price plus fee rounded up to a centicent ($0.0001). It lists no settlement charge. When the entry debit was instead conservatively rounded up to a whole cent for sensitivity, Moss yielded +2.89¢ and +6.00¢ per contract at +1 and +5 minutes respectively. [Series metadata](https://external-api.kalshi.com/trade-api/v2/series/KXBTC15M) · [Official fee schedule, pp. 2–3](https://kalshi.com/docs/kalshi-fee-schedule.pdf) · [Replay results](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin 15 minute backtest/kalshi_replay_results.json>)
- The public batch endpoint limits request coverage to 10,000 potential candles and 100 tickers. The script uses consecutive six-hour groups to stay within the documented bound and collects only the two requested bar closes per market. Kalshi partitions older data into a separate archive. The saved inputs let the replay run repeatedly without relying on the Kraken rolling history or the present Kalshi cutoff. [Batch endpoint](https://docs.kalshi.com/api-reference/market/batch-get-market-candlesticks) · [Historical data](https://docs.kalshi.com/getting_started/historical_data) · [Replay script](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin 15 minute backtest/kalshi_replay.py>)

### Inferences

- The spread is implicit in the entry ask. Cash out at settlement depends on the official market determination. There is no modeled second, early-exit order.
- A bot observes the candle close only once the market data is delivered. The quote has no quoted size in the candle and may disappear before an order arrives. One-unit simulation limits assumptions about scale and measures prices available in the historical data, with no observed fills.

### Gaps

- Exact quote-to-fill latency, depth, queue dynamics, possible price improvement, and account-specific rounding need actual feed and execution data. The fee and fill sensitivities model some of that uncertainty.
- Reproduce offline from the workspace using `python -B "research_notes/Bitcoin 15 minute backtest/kalshi_replay.py" --cached`. The cached public input snapshot was captured December 2, 2026 at approximately 17:45 UTC. [Saved inputs](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin 15 minute backtest/kalshi_replay_inputs.json>)
