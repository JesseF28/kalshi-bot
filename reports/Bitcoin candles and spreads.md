# Bitcoin setups struggle to clear Kalshi costs

**None of the candlestick or spread rules qualified to start the $10,000 Paper Book.** The closest new 15-minute rule, fading a failed break of the prior candle’s range, averaged **+0.66¢ per contract** on later dates after fees and a one-cent worse fill. It lost in validation and turned negative when its best later day was removed. All six hourly two-leg variants lost on later dates after fees. A single Kalshi range ticket was cheaper than the equivalent two-leg outside position in **63 of 64** active-hour comparisons, but the ticket itself lost **12.35¢** per later entry. The Paper Book is paused. [Candlestick results](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin candles and spreads/candle_pattern_results.json>) · [Hourly spread results](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin candles and spreads/hourly_variants_results.json>) · [Range replay results](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin candles and spreads/range_parity_results.json>)

## A failed breakout was the strongest candle pattern

The replay evaluated **5,600 settled Kalshi 15-minute BTC contracts** from October 4 through December 1, 2026 UTC. The patterns used completed Binance spot candles that ended at least **one full minute** before the Kalshi entry quote. Each family tested entries at +5, +9 and +12 minutes and asks capped at 60¢ or 80¢. The best total after stress among settings with at least 20 trades on five validation dates was frozen before scoring later dates. Validation was November 6–15 UTC. The holdout was November 16–December 1 UTC, the same date range used to evaluate unrelated price and Moss rules in the previous study. Binance drove the signal. Kalshi’s official settlement, based on CF Benchmarks’ Bitcoin index, determined the payout. [Frozen settings](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin candles and spreads/candle_pattern_frozen.json>) · [Prior price and Moss replay](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Kalshi 15 minute strategy search/paper_strategy_results.json>) · [Kalshi settlement rules](https://help.kalshi.com/en/articles/13823838-crypto-markets)

**Wick rejection** looked for a long wick in the previous 15-minute candle and confirmation across its midpoint. **Inside-bar breakout** followed a break of a smaller candle contained inside the one before it. **Failed range sweep** faded a break of exactly one end of the prior 15-minute range after price moved back inside. **Minute engulfing** followed a one-minute body that covered the preceding opposite-direction body. The figure shows the first chronological holdout signal for each pattern. All four examples lost under that selection. The table gives the aggregate results using quoted asks, modeled taker fees and, where shown, an extra cent added to the entry price before recomputing the fee. [Replay code](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin candles and spreads/candle_pattern_replay.py>) · [Individual entries](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin candles and spreads/candle_pattern_holdout_trades.csv>) · [Fee schedule](https://kalshi.com/docs/kalshi-fee-schedule.pdf)

![Four actual Bitcoin candlestick patterns with contract open and Kalshi entry quote marked](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin candles and spreads/candle_pattern_examples.png>)

| Frozen pattern | Entry and ask cap | Validation with 1¢ worse fill | Holdout trades | Holdout after fees | Holdout with 1¢ worse fill |
| --- | --- | ---: | ---: | ---: | ---: |
| Wick rejection | +5 min, 60¢ | −5.71¢ | 109 | −1.93¢ | −2.93¢ |
| Inside-bar breakout | +5 min, 80¢ | −5.80¢ | 40 | −2.62¢ | −3.60¢ |
| Failed range sweep | +9 min, 60¢ | −1.69¢ | 223 | +1.68¢ | +0.66¢ |
| Minute engulfing | +5 min, 80¢ | +1.48¢ | 185 | −1.95¢ | −2.94¢ |
| Early momentum control | +12 min, 60¢ | +13.67¢ | 82 | +0.83¢ | −0.18¢ |

Figures are per contract. The inside-bar rule won **27 of 40** trades, but its **68.7¢ average ask before fees** exceeded its **67.5% win rate**. The failed-sweep rule earned a modeled **$1.4754** in total with the worse fill across 223 one-contract entries. Removing November 24 Central Time brought the average down to **−1.71¢**. Its day-resampled 95% interval ran from **−5.74¢ to +7.99¢**. [Candlestick results and intervals](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin candles and spreads/candle_pattern_results.json>)

## Quiet-hour spreads won often and still lost money

The threshold replay used the last completed Binance close and the four preceding 15-minute candles to set the anchor and measure activity. The active cutoff was **40.10 basis points** of average absolute movement per candle and the quiet cutoff was **20 basis points**. For each nominal half-width, the replay selected the nearest eligible listed strikes outward from the anchor. Both contracts shared one `KXBTCD` expiry, and both quotes came from the one-minute bar ending a minute after the hourly signal. There were **92 active setups** from August 1 through December 1 UTC and **180 sampled quiet setups** from October 4 onward. November 1–December 1 UTC was the later block. Each row is per pair of one contract on each leg. [Hourly spread methods and results](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin candles and spreads/hourly_spread_variants.md>) · [Quote API](https://docs.kalshi.com/api-reference/market/batch-get-market-candlesticks)

| Spread | Validation after fees | Later pairs | Later hits | Later after fees | Later with 1¢ worse fill per leg |
| --- | ---: | ---: | ---: | ---: | ---: |
| Active tails ±25 bp | −11.13¢ | 54 | 34 | −8.93¢ | −10.97¢ |
| Active tails ±50 bp | +6.13¢ | 54 | 21 | −12.31¢ | −14.38¢ |
| Active tails ±75 bp | +5.32¢ | 54 | 15 | −6.64¢ | −8.74¢ |
| Quiet middle ±25 bp | −1.41¢ | 91 | 56 | −0.79¢ | −2.71¢ |
| Quiet middle ±50 bp | −3.02¢ | 83 | 68 | −0.41¢ | −2.30¢ |
| Quiet middle ±75 bp | +4.11¢ | 54 | 47 | −2.80¢ | −4.68¢ |

The outside position buys **NO at the lower threshold and YES at the upper threshold**. It pays $1 outside and $0 inside. The middle position buys **YES at the lower threshold and NO at the upper threshold**. It pays $2 inside and $1 outside. That $1 floor reduces economic exposure, while both asks and fees still have to be funded upfront. The quiet ±50 bp middle cost **$1.8234** on average at entry, leaving an **82.34¢ economic cost** after accounting for the $1 returned at settlement. Its **81.9%** inside rate fell short of that break-even level. The ±75 bp middle hit **87.0%**, but its average economic cost was **89.84¢** on a full **$1.8984** entry debit. Only 18 quiet ±75 bp pairs had usable validation quotes, so its earlier profit came from a particularly small set. [Payout and cost results](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin candles and spreads/hourly_variants_results.json>) · [Kalshi threshold contract terms](https://assets.kalshi.com/contract_terms/BTC.pdf)

## A single range ticket usually lowered the outside cost

For an inclusive `KXBTC` band from lower boundary L to upper boundary U, direct **NO** pays outside and direct **YES** pays inside. The two matching strict above-price `KXBTCD` threshold strikes on a one-cent settlement grid are **L minus one cent** and **U**. Both series use the final 60-second average of CF Benchmarks’ Bitcoin Real-Time Index. All **106 covered expiries** showed the same cent-grid settlement value across their three compared tickets. The published terms examined leave rounding precision unstated, so the exact payoff equivalence depends on that grid. [Kalshi contract terms](https://assets.kalshi.com/contract_terms/BTC.pdf) · [Range and threshold audit](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin candles and spreads/range_contracts.md>)

The replay selected the listed band containing the last completed Binance close and priced it at the first minute’s quote with 59 minutes remaining. **105 of 106** covered bands were $100 wide. The October 4–December 1 sample split on November 16 UTC. Its quiet definition was **5.42 bp** of average movement, with one sampled setup per UTC day, so its inside trade represents a narrower band and quieter regime than the two-leg width tests. The range NO paid on **all 29 earlier active setups** and averaged **+6.48¢** after fees. On the later sample it paid **28 of 35**, requiring **92.35%** wins to break even at the average fee-inclusive entry cost. The direct route was cheaper after fees in **34 of 35** later outside comparisons. [Range and threshold results](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin candles and spreads/range_parity_results.json>)

| Route | Validation entries | Validation after fees | Later entries | Later after fees | Later with 1¢ added cost per leg |
| --- | ---: | ---: | ---: | ---: | ---: |
| Active outside via direct NO | 29 | +6.48¢ | 35 | −12.35¢ | −13.35¢ |
| Active outside via two thresholds | 29 | +3.13¢ | 35 | −16.11¢ | −18.11¢ |
| Quiet inside via direct YES | 35 | +0.08¢ | 7 | −22.44¢ | −23.44¢ |
| Quiet inside via two thresholds | 35 | +0.03¢ | 7 | −22.79¢ | −24.79¢ |

The quiet later group covered seven setups across six Central dates and all seven finished outside. Its average has limited precision. The inside-pair P&L accounts for both upfront cash debits and the $1 settlement floor. [Coverage and cash-debit details](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin candles and spreads/range_parity_results.json>)

## Fees erased every observed fixed-payout discrepancy

On the matched cent grid, **range YES plus the outside pair** pays $1 across all settlement outcomes. **Range NO plus the middle pair** pays $2. At quoted asks, two of 106 baskets appeared to cost below $1 and ten appeared to cost below $2 before fees. After fees, **zero** were below their potential fixed payout. The best modeled debits in the full sample were **$1.0112** and **$2.0168**. The best of the 42 later quote sets cost **$1.0399** and **$2.0211**. [Recorded quote sets and payout calculations](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin candles and spreads/range_parity_results.json>) · [Kalshi fee schedule](https://kalshi.com/docs/kalshi-fee-schedule.pdf)

One-minute candle closes leave simultaneous order-book size and fill timing unobserved. Using the matching direct range ticket reduces the number of fills required and can lower cost for a given payoff. The question for any revised rule is whether the forecast exceeds that lower fee-inclusive price on fresh dates. For the failed sweep, the existing later sample has already been scored. Changing its thresholds or price cap would turn that sample into development data. [Quote endpoint fields](https://docs.kalshi.com/api-reference/market/batch-get-market-candlesticks) · [Frozen candlestick settings](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin candles and spreads/candle_pattern_frozen.json>)

## Reproduce the replays

From the study folder, run `python -B candle_pattern_replay.py evaluate` to score the saved frozen candle settings, then `python -B plot_candle_examples.py` to regenerate the chart. The two spread replays run from saved quotes using `python -B hourly_spread_variants.py --cached` and `python -B range_parity_replay.py --cached`. [Candlestick replay](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin candles and spreads/candle_pattern_replay.py>) · [Chart script](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin candles and spreads/plot_candle_examples.py>) · [Hourly spread replay](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin candles and spreads/hourly_spread_variants.py>) · [Range replay](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin candles and spreads/range_parity_replay.py>)
