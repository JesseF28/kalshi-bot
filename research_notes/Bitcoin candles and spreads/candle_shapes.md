# Bitcoin candlestick rules on Kalshi’s 15-minute contracts

## What did the actual Bitcoin candles trigger?

### Takeaway

The test separated four chart patterns from simple early-window momentum. Each signal used only trades already reflected in closed Binance spot candles, then crossed the quoted Kalshi ask on the side indicated by the pattern. [Rule code](./candle_pattern_replay.py) · [Example charts](./candle_pattern_examples.png)

### Cited Findings

- The replay used 5,600 settled Kalshi BTC Up/Down contracts from October 4 through December 1, 2026 UTC and checksum-verified one-minute Binance BTCUSDT data. There were 16,746 usable contract and entry-time combinations. It rejected 54 crossed or one-sided quotes, all at minute 12. The Binance chart drove the signal and Kalshi’s official result determined the $0 or $1 cash payout. These are different price references. Binance uses BTCUSDT and Kalshi’s rule references CF Benchmarks’ BRTI. [Result coverage](./candle_pattern_results.json) · [Archived input provenance](<../Kalshi 15 minute strategy search/binance_minute_manifest.json>) · [Kalshi settlement rules](https://help.kalshi.com/en/articles/13823838-crypto-markets)
- Entry quotes were sampled at +5, +9 or +12 minutes after open. The latest admissible candle ended a full minute before the entry quote. The script uses completed Binance bar-close times and verifies the gap to the quote. It uses Yes ask for a long signal and $1 minus the Yes bid for a No signal. [Rule code](./candle_pattern_replay.py) · [Binance public data](https://github.com/binance/binance-public-data) · [Kalshi candlestick API](https://docs.kalshi.com/api-reference/market/batch-get-market-candlesticks) · [Kalshi complementary quotes](https://docs.kalshi.com/api-reference/market/get-market-orderbook)
- **Wick rejection** uses the preceding 15-minute candle. Its range must be at least 8 bp, body at most 35% of range, dominant wick at least 55%, and opposite wick at most 25%. It goes up on a dominant lower wick when the last admissible close is above the prior midpoint. The down case mirrors this. [Rule code](./candle_pattern_replay.py)
- **Inside bar breakout** uses two pre-open 15-minute candles. The second must fit inside the first and have at most 75% of its range. The side follows the break when the last admissible close exceeds the inner candle’s high or low. [Rule code](./candle_pattern_replay.py)
- **Failed range sweep** looks for early prices to breach exactly one end of the preceding 15-minute range by at least 2 bp. It fades the break when the last admissible close returns strictly inside. [Rule code](./candle_pattern_replay.py)
- **Minute engulfing** uses the last two admissible in-window one-minute candles. The second body must cover the first, point in the opposite direction and be at least a 2 bp move. The signal follows that second body. The **momentum control** follows the price move from the open whenever it reaches 5 bp in either direction by the last admissible close. [Rule code](./candle_pattern_replay.py)
- The chart shows the first chronological later-sample signal from each of the four patterns. Each example uses the actual Bitcoin candles, archived Kalshi ask, and official result. The examples all happened to lose under that deterministic selection. [Example chart](./candle_pattern_examples.png) · [Chart generation code](./plot_candle_examples.py) · [Per-entry audit](./candle_pattern_holdout_trades.csv)

### Inferences

- Directional candle shape and a correct crossing of a recent chart level are separate from clearing the price paid for the binary bet. The inside-bar holdout win rate of 67.5% still lost money with a mean ask of 68.7¢ before fees. [Frozen results](./candle_pattern_results.json)

### Gaps

- The historical one-minute quote bars support a fill proxy at their close. They do not establish displayed depth at that moment, a live order fill, or that the Binance chart exactly matched the settlement benchmark. [Kalshi candlestick API](https://docs.kalshi.com/api-reference/market/batch-get-market-candlesticks) · [Kalshi settlement rules](https://help.kalshi.com/en/articles/13823838-crypto-markets)

## Which frozen rules survived costs and held-out dates?

### Takeaway

No candle rule qualified for the Paper Book. Failed range sweep was the closest, returning +0.66¢ per contract under one-cent stress on the holdout, then turning negative when one date was removed. Its validation also lost money. [Frozen results](./candle_pattern_results.json)

### Cited Findings

- The first period was October 4 through November 5 UTC. Validation covered November 6 through 15 UTC. The held-out period covered November 16 through December 1 UTC and includes partial Central Time dates, hence up to 17 Central dates. This is the same held-out date range used for unrelated price and Moss models in the prior research. The new candle rules were evaluated with their own validation freeze. It is a fresh rule applied to a reused evaluation period. [Frozen settings and hashes](./candle_pattern_frozen.json) · [Prior research](<../Kalshi 15 minute strategy search/paper_strategy_results.json>)
- Each pattern tested six combinations on validation across 5, 9 and 12 minutes and maximum asks of 60¢ and 80¢, with a 10¢ price floor. The rule with highest total net after stress among variants clearing 20 trades across five dates was frozen within each family. The four candle families and momentum check made 30 variants. The activation check required positive net under stress in validation and holdout, enough trades and dates in both, and positive held-out net after dropping its best Central Time date. The momentum control was diagnostic. [Frozen settings](./candle_pattern_frozen.json) · [Replay code](./candle_pattern_replay.py)
- Fees use the 7% quadratic multiplier-one charge, rounding fee plus trade cost to the next centicent. Stress buys at an ask one cent worse and recalculates the fee. Each trade holds through official settlement. [Kalshi fee schedule](https://kalshi.com/docs/kalshi-fee-schedule.pdf) · [Rule code](./candle_pattern_replay.py)

| Frozen rule | Entry and maximum ask | Validation after 1¢ stress | Holdout trades and wins | Holdout after fees | Holdout after 1¢ stress | Stressed holdout minus its best day |
|---|---|---:|---:|---:|---:|---:|
| Wick rejection | +5m, 60¢ | −5.71¢ | 109, 48 wins | −1.93¢ | −2.93¢ | −5.64¢ |
| Inside bar breakout | +5m, 80¢ | −5.80¢ | 40, 27 wins | −2.62¢ | −3.60¢ | −5.99¢ |
| Failed range sweep | +9m, 60¢ | −1.69¢ | 223, 89 wins | +1.68¢ | +0.66¢ | −1.71¢ |
| Minute engulfing | +5m, 80¢ | +1.48¢ | 185, 96 wins | −1.95¢ | −2.94¢ | −4.28¢ |
| Momentum control | +12m, 60¢ | +13.67¢ | 82, 37 wins | +0.83¢ | −0.18¢ | −4.17¢ |

Per-contract P&L in the table. The failed sweep’s holdout total under stress was +$1.4754 across 223 one-contract entries. Its 95% Central-calendar-day bootstrap interval for stressed mean return spans −5.74¢ to +7.99¢. Removing its top date, November 24, flips the stressed mean to −1.71¢. Engulfing’s apparent validation strength also faded on holdout. [Frozen results](./candle_pattern_results.json) · [Per-entry audit](./candle_pattern_holdout_trades.csv)

### Inferences

- Failed sweep is informative as a chart condition to log before a future test. The results do not establish repeatable net gains for the tested setup. Further tuning its price cap or trigger on these dates would use evaluation data in strategy selection. [Frozen results](./candle_pattern_results.json)
- The simple momentum diagnostic illustrates why after-fee gains alone can be misleading. Its validation win-price combination did not survive a one-cent adverse entry on later dates. [Frozen results](./candle_pattern_results.json)

### Gaps

- The study leaves fresh-date performance and actual execution unverified. A separate quote sample would be needed to test a revised candle rule without reusing these dates. Research used public archived inputs and did not place orders or activate the Paper Book. [Inputs and strategy audit](./candle_pattern_results.json)
