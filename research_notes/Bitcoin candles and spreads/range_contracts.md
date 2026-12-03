# Kalshi Bitcoin ranges and matching threshold spreads

## Can one range contract replace two threshold contracts?

### Takeaway

Buying **NO** on a `KXBTC` price range gives the outside-band exposure in one ticket. Buying **YES** gives the inside-band exposure. These tickets settle on the BTC level at expiry. A move through a boundary followed by a return into the band pays the inside ticket. [Kalshi BTC contract terms](https://assets.kalshi.com/contract_terms/BTC.pdf)

### Cited Findings

Kalshi lists `KXBTC` ranges and `KXBTCD` thresholds. Both point to the same rulebook, which defines settlement using the simple average of CF Benchmarks' Bitcoin Real-Time Index over the final 60 seconds. A range includes both stated endpoints. The December 1, 2026 noon ET example had 186 bounded ranges, two unbounded ranges and 188 corresponding above-price thresholds. A separate 5 p.m. ET daily listing uses the same `KXBTC` ticker family and had been open for 25 hours. This replay observes each eligible expiry one hour before close even when the listing has been open longer. [Range series](https://external-api.kalshi.com/trade-api/v2/series/KXBTC) · [Threshold series](https://external-api.kalshi.com/trade-api/v2/series/KXBTCD) · [Hourly event](https://external-api.kalshi.com/trade-api/v2/events/KXBTC-26DEC0112) · [Daily example](https://external-api.kalshi.com/trade-api/v2/markets/KXBTC-26DEC0117-B51625) · [Contract terms](https://assets.kalshi.com/contract_terms/BTC.pdf)

### Inferences

For an inclusive band from L to U and a settlement value on the one-cent grid, the matching above-price strikes are L minus $0.01 and U. Each threshold is a strict greater-than condition. The payoff per one-lot basket follows directly from the contract terms. [Example range](https://external-api.kalshi.com/trade-api/v2/markets/KXBTC-26OCT0321-B84750) · [Lower threshold](https://external-api.kalshi.com/trade-api/v2/markets/KXBTCD-26OCT0321-T84699.99) · [Upper threshold](https://external-api.kalshi.com/trade-api/v2/markets/KXBTCD-26OCT0321-T84799.99)

| Position | Below L | From L through U | Above U |
| --- | ---: | ---: | ---: |
| Range NO | $1 | $0 | $1 |
| Lower threshold NO + upper threshold YES | $1 | $0 | $1 |
| Range YES | $0 | $1 | $0 |
| Lower threshold YES + upper threshold NO | $1 | $2 | $1 |

Subtracting a dollar from both the inside pair's initial debit and final payout expresses the equivalent inside exposure. The additional dollar must still be funded until settlement. For example, in the $84,700–$84,799.99 window ending at 9 p.m. ET on October 3, the direct YES cost 38.64¢ with fees. The pair cost 34.18¢ after accounting for the dollar returned at settlement and required $1.3418 upfront. The official value of $84,776.72 paid $1 on direct YES and $2 on the pair. [Quote and settlement rows](range_parity_rows.jsonl)

### Gaps

All 106 covered expiries had the same recorded value across the three tickets and that value was on the cent grid. The public terms examined specify the average without explicitly saying how the average is rounded. Without a cent-grid settlement, the region strictly between L minus $0.01 and L would break the payout identity. [Contract terms](https://assets.kalshi.com/contract_terms/BTC.pdf) · [Quote and settlement rows](range_parity_rows.jsonl)

## Did the one-ticket volatility or quiet strategy make money?

### Takeaway

The single-ticket active-hour rule paid off on 28 of 35 holdout observations. It cost 92.35¢ on average including fees and lost 12.35¢ per observation before added execution friction. Buying the matched two-ticket spread cost still more. The quiet rule's holdout contained seven observations and none settled inside. [Replay results](range_parity_results.json)

### Cited Findings

The October 4 through December 1, 2026 UTC sample splits on November 16 UTC. At each hour, measure the mean absolute open-to-close change of the prior four completed Binance BTC/USDT quarter-hour candles. The active rule uses the earlier study's 40.10-bp cutoff. The quiet rule uses 5.42 bp and samples the first qualifying hour per UTC day. Select the listed range containing the last completed Binance close, then observe the first minute's Kalshi closing ask with 59 minutes remaining. Each covered direct position has both threshold contracts with the same expiry, common reported BRTI value and complementary outcomes. Quotes and official outcomes covered 106 of 107 eligible hours. One validation quiet hour lacked a unique containing range. Of the 106 covered bins, 105 were $100 wide and one was $250 wide. [Binance public market data](https://github.com/binance/binance-public-data) · [Batch candlestick API](https://docs.kalshi.com/api-reference/market/batch-get-market-candlesticks) · [Replay script](range_parity_replay.py) · [Replay results](range_parity_results.json)

The estimates use the contemporaneous YES ask and infer the NO ask as $1 minus the contemporaneous YES bid. Apply the standard taker formula to each leg at its ask for one contract, rounding the debit upward to a centicent. Add 1¢ of friction per leg separately for the stressed results. P&L is expressed in cents per one-lot position or one-lot basket held to settlement. [Kalshi fee schedule](https://kalshi.com/docs/kalshi-fee-schedule.pdf) · [Replay results](range_parity_results.json)

| Signal and route | Validation n | Validation after fees | Holdout n | Holdout after fees | Holdout with added friction |
| --- | ---: | ---: | ---: | ---: | ---: |
| Active · direct NO | 29 | +6.48¢ | 35 | −12.35¢ | −13.35¢ |
| Active · threshold pair | 29 | +3.13¢ | 35 | −16.11¢ | −18.11¢ |
| Quiet · direct YES | 35 | +0.08¢ | 7 | −22.44¢ | −23.44¢ |
| Quiet · threshold pair | 35 | +0.03¢ | 7 | −22.79¢ | −24.79¢ |

### Inferences

All 29 validation active tickets paid $1. In the holdout, the ticket paid $1 in 80% of cases and needed a 92.35% payout rate to break even at its mean entry cost. The one-ticket route was cheaper after fees in 63 of 64 active comparisons, including 34 of 35 in the holdout. Routing each matched active holdout to the cheaper quoted alternative improved the modeled mean by less than 0.01¢ before additional friction. For quiet hours the inside pair was cheaper before added friction in 20 of 42 comparisons, often by little and with approximately $1 more cash required. [Replay results](range_parity_results.json)

The active direct holdout spanned 14 Central calendar days. Resampling those days gave a 90% after-friction interval of −24.95¢ to −1.76¢ per position. Dropping the largest aggregate P&L day gave −16.60¢. Neither route passed the holdout in either regime. [Replay results](range_parity_results.json)

### Gaps

The research sample spans two months, with seven quiet holdout observations spread over six Central days. It evaluates a single listed bin close to the spot anchor. Wider, symmetric, offset or asymmetric bands require a separate test. The Binance close is a proxy for the anchor. A study of Kalshi's hourly BTC ranges reported a median BRTI-versus-Binance settlement difference of −9.6 bp in its September–November sample. That is economically important for bins only $100 wide. [Zeri hourly range study](https://tommasozeri.github.io/research/wisdom-of-crowds-bitcoin-range/) · [Replay results](range_parity_results.json)

## Were both tails plus the range ever cheap enough to lock a payout?

### Takeaway

The two theoretically fixed-payout baskets had zero positive ask-price observations after fees in 106 complete quote sets, including all 42 holdout sets. [Replay results](range_parity_results.json)

### Cited Findings

The range YES plus the outside threshold pair totals $1 in every cent-grid price outcome. Before fees, two of 106 sets cost under $1. The best modeled all-in debit was $1.0112 for $1 of settlement proceeds. The best holdout debit was $1.0399. The complementary basket of range NO plus the inside threshold pair totals $2. Before fees, ten of 106 sets cost under $2. The best modeled debit was $2.0168 and the best holdout debit was $2.0211. An additional cent on each leg raises these quoted deficits by 3¢. [Quote and settlement rows](range_parity_rows.jsonl) · [Replay results](range_parity_results.json) · [Kalshi fee schedule](https://kalshi.com/docs/kalshi-fee-schedule.pdf)

### Inferences

The fee hurdle explains why adding apparently cheap asks sometimes produced a small pre-fee discrepancy without positive modeled P&L. Zeri's earlier study found reasonably calibrated BTC range probabilities using market midpoints. A midpoint estimates price and the executable side of the order book determines what a buyer must pay. [Zeri hourly range study](https://tommasozeri.github.io/research/wisdom-of-crowds-bitcoin-range/) · [Replay results](range_parity_results.json)

### Gaps

Candle closes align by minute cutoff. They do not establish that all legs were available simultaneously, show available size, or show whether a combination could fill at those prices. Brief discrepancies within a minute are outside the test. A prospective comparison needs synchronized order-book observations, fillable sizes, fees and leg-by-leg fill accounting. The replay placed no orders. [Kalshi candlestick documentation](https://docs.kalshi.com/api-reference/market/batch-get-market-candlesticks)
