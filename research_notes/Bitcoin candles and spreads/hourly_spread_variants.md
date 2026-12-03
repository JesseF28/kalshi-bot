# Bitcoin hourly two-leg spread variants

## Which new hourly spread structures were tested?

### Takeaway

The replay tested three widths for buying an outside move after an active Bitcoin hour and for buying the middle after a quiet hour. The middle can win often while still losing money because the modeled purchase can cost close to its $2 maximum payout. [Replay code](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin candles and spreads/hourly_spread_variants.py>) · [Results](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin candles and spreads/hourly_variants_results.json>)

### Cited Findings

- For each width, both threshold markets had the same hourly `KXBTCD` event and expiration. The opening anchor was the last completed Binance BTCUSDT spot close. The nearest listed strikes had to be at least 25, 50, or 75 basis points away on both sides. Strikes could round outward up to 45, 80, or 105 basis points, respectively. The market had to be open by the signal time and listed by that time when the creation timestamp was available. Pair selection used strike distance alone, before the quotes or outcomes were scored. [Model code](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin candles and spreads/hourly_spread_variants.py>) · [Binance public data format](https://github.com/binance/binance-public-data) · [Kalshi market fields](https://docs.kalshi.com/api-reference/market/get-markets)
- Buying NO at the lower threshold and YES at the upper threshold pays $1 when the settlement ends outside the corridor and $0 in the middle. Buying the complementary sides, YES lower and NO upper, pays $2 in the middle and $1 outside. For the middle, the full entry debit includes both asks and both fees. Its cost net of the $1 settlement floor is the break-even inside probability when expressed in dollars, and its loss outside is that same net debit. [Payoff and fee code](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin candles and spreads/hourly_spread_variants.py>) · [Kalshi crypto settlement](https://help.kalshi.com/en/articles/13823838-crypto-markets)
- An active hour was the established threshold of at least 40.097468 bp mean absolute open-to-close move across four completed 15-minute spot candles. A quiet hour was at most 20 bp by the same measure. The study took all 92 active windows from Aug 1 through Dec 1, 2026 UTC. It took up to three qualifying quiet windows per Central date from Oct 4 onward by a fixed timestamp hash, for 180 sampled out of 1,108 qualifying quiet windows. Nov 1 through Dec 1 UTC was the later block. [Previous annual spread study](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin hourly Kalshi spread/hourly_spread_results.json>) · [Sampling code and results](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin candles and spreads/hourly_spread_variants.py>)
- Entry used both sides of the one-minute quote ending one minute after the hourly signal, without requesting a synthetic quote. A NO ask was the complement of the YES bid. I scored actual, mutually consistent, finalized market outcomes and rounded the fee-inclusive debit upward to a centicent per leg. The stress case moved each ask up by one cent with a cap of $0.9999 and recalculated the fee. [Kalshi quote candles](https://docs.kalshi.com/api-reference/market/batch-get-market-candlesticks) · [Kalshi bid/ask complement](https://docs.kalshi.com/api-reference/market/get-market-orderbook) · [Kalshi fee schedule](https://kalshi.com/docs/kalshi-fee-schedule.pdf) · [Archive cutoff](https://docs.kalshi.com/api-reference/historical/get-historical-cutoff-timestamps)

### Inferences

- A wide middle has a higher hit-rate hurdle when its purchase debit is already close to $2. The full entry debit and the cost after the settlement floor answer different questions about capital and P&L. [Replay results](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin candles and spreads/hourly_variants_results.json>)

### Gaps

- The one-minute quote closes describe each book separately. They do not establish shared millisecond timing, posted size, or whether simultaneous fills were possible. The Binance anchor is a spot input, while contract settlement follows the exchange outcome. [Quote endpoint fields](https://docs.kalshi.com/api-reference/market/batch-get-market-candlesticks) · [Settlement source](https://help.kalshi.com/en/articles/13823838-crypto-markets)

## Did any width or side produce a repeatable net after costs?

### Takeaway

All six candidates lost in the later sample even before the extra price stress. The smallest loss was the quiet ±50 bp middle at −0.41¢ per pair after fees and −2.30¢ with the stress. [Results](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin candles and spreads/hourly_variants_results.json>)

### Cited Findings

All P&L values are modeled cents per one-contract-per-leg pair. The validation sample ends Oct 31 UTC. The later sample spans Nov 1 through Dec 1 UTC. The nominal widths rounded out to the actual nearby listed strikes. [Exact quote and settlement rows](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin candles and spreads/hourly_variants_quotes.jsonl>) · [Summary JSON](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin candles and spreads/hourly_variants_results.json>)

| Strategy | Validation n | Validation net | Validation stressed | Later n | Later hits | Later net | Later stressed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Active tails ±25 bp | 37 | −11.13¢ | −13.18¢ | 54 | 34 | −8.93¢ | −10.97¢ |
| Active tails ±50 bp | 38 | +6.13¢ | +4.06¢ | 54 | 21 | −12.31¢ | −14.38¢ |
| Active tails ±75 bp | 38 | +5.32¢ | +3.22¢ | 54 | 15 | −6.64¢ | −8.74¢ |
| Quiet middle ±25 bp | 84 | −1.41¢ | −3.31¢ | 91 | 56 | −0.79¢ | −2.71¢ |
| Quiet middle ±50 bp | 46 | −3.02¢ | −4.89¢ | 83 | 68 | −0.41¢ | −2.30¢ |
| Quiet middle ±75 bp | 18 | +4.11¢ | +2.24¢ | 54 | 47 | −2.80¢ | −4.68¢ |

- The ±50 bp middle finished inside 68 of 83 times (81.9%) against an 82.34¢ average economic debit. Both legs required an average $1.8234 fee-inclusive modeled debit at entry. Removing the best Central date reduced its stressed result to −3.27¢ per pair. The day-resampled 90% interval on stressed net was about −9.34¢ to +4.38¢. [Results](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin candles and spreads/hourly_variants_results.json>)
- The ±75 bp middle finished inside 47 of 54 times (87.0%) and still averaged −2.80¢ after fees. Entry required $1.8984 on average, equivalent to 89.84¢ after the $1 payout floor. Quiet ±75 bp coverage was 18 of 86 in validation and 54 of 94 later, primarily because one of the pair markets lacked a valid two-sided quote at the required minute. [Results and coverage](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin candles and spreads/hourly_variants_results.json>)
- All 54 later active hours had usable quotes at the three widths. The original ±50 bp candidate went from a 50.0% win rate and 43.87¢ mean cost during validation to a 38.9% win rate and 51.20¢ mean cost in the later block. Its nominal targets rounded to about a 57.55 bp actual mean half-width in the later block. [Results](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin candles and spreads/hourly_variants_results.json>)
- The cached replay reproduced the results file byte for byte. An independent Decimal check recomputed entry debits, realized payouts, and stressed costs for 1,302 scored constructions from 272 unique selected hours. There were no pending network errors after retrying two requests. [Cache](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin candles and spreads/hourly_variants_quotes.jsonl>) · [Reproducible script](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin candles and spreads/hourly_spread_variants.py>)

### Inferences

- Neither buying the tails after a large prior hour nor buying the middle after a quiet one earned enough to qualify. The screen required positive net with price stress on both chronological blocks, at least 20 entries across five days per block, and positive stressed later net after removing the best day. The small baseline loss of the ±50 middle is a price benchmark for a genuinely equivalent cheaper structure. [Recorded pass criteria and results](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin candles and spreads/hourly_spread_variants.py>) · [Observed results](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin candles and spreads/hourly_variants_results.json>)

### Gaps

- The 50 bp tails were a comparison with the earlier year-long study on overlapping dates. Quiet hours were sampled within each day and some widths had fewer valid quotes, which limits direct comparisons of average P&L across widths. These are retrospective fixed rules and do not establish a live observed fill. [Prior year-long replay](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin hourly Kalshi spread/hourly_spread_results.json>) · [New coverage and intervals](<C:/Users/jesse/OneDrive/Documents/kalshi/research_notes/Bitcoin candles and spreads/hourly_variants_results.json>)
