# Bitcoin perpetual futures basis and Kalshi KXBTC15M

## What does the research say about perpetual futures, spot lead–lag, and funding?

### Takeaway

Binance’s BTC perpetual is a plausible source of price discovery and volatility information. A measured exchange lead can be much shorter than the minimum one-minute latency used here, and the literature offers limited evidence about the remaining time to Kalshi settlement.

### Cited Findings

- Stalder and Cosenza identify Binance spot and perpetual markets as primary contributors to Bitcoin price discovery in a high-frequency, cross-venue sample. The relative contribution varies with transaction costs, volume, and the time of day. [Price discovery study, chapter 2](https://sonar.rero.ch/documents/332575/files/2025ECO005.pdf#page=73)
- Alexander, Heck, and Kaeck find that Binance’s tether-margined perpetual transmitted substantial realized volatility to other instruments in their historical sample. Their dependent variable is volatility, which provides a rationale for testing but leaves the direction of later price moves unanswered. [Applied Mathematical Finance article](https://doi.org/10.1080/1350486x.2022.2125885)
- Zeri’s thesis analysis estimates a roughly 50 ms peak spot response on one March 2026 sample day. Leadership reversed in several earlier zero-fee spot windows. The study uses thirteen nonconsecutive days and acknowledges possible confounding in the fee comparison. [Author’s study summary](https://tommasozeri.github.io/research/btc-perp-spot-price-discovery/index.html)
- Binance builds its premium index from impact bid and ask prices relative to a composite price index. Funding uses a time-weighted premium over a funding interval combined with a clamped interest adjustment. The replay uses both the exchange’s published premium-index close and the observed futures-versus-spot trade-close difference as separate inputs. [Binance funding calculation](https://www.binance.com/en-AE/support/faq/detail/360033525031), [Binance premium kline documentation](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/market-data#premium-index-kline-data)
- Hansen, Kim, and Kimbrough found recurring BTC and ETH volatility and volume patterns, and identify perpetual funding times as a possible explanation. Clock-time effects motivate a time-matched funding event study while leaving directional profitability open. [Journal of Financial Econometrics article](https://doi.org/10.1093/jjfinec/nbac034), [Open study and intrahour analysis](https://arxiv.org/abs/2109.12142)

### Inferences

- Older lead–lag evidence supports measuring whether persistent futures dislocations add information after conditioning on current Kalshi quotes, spot volatility, and strike distance. The raw basis can reflect short-lived price pressure, liquidity, and carrying costs. Kalshi pays a USD spot-index-dependent binary amount, so an observed BTCUSDT spread supplies a signal with uncertain value. [Kalshi KXBTC15M series metadata](https://external-api.kalshi.com/trade-api/v2/series/KXBTC15M), [Binance funding calculation](https://www.binance.com/en-AE/support/faq/detail/360033525031)

### Gaps

- The studies use earlier samples and different clocks, venues, and targets. The extent to which a subsecond exchange lead survives through a Kalshi quote and the settlement average needs direct data at that clock resolution.

## Did completed Binance candles improve the KXBTC15M probability forecast?

### Takeaway

The basis model gave a small improvement at +9 minutes in the Nov 16–Dec 1, 2026 holdout. Its paired interval against Kalshi midpoint crossed zero, and it performed worse than the midpoint at +5 and +12 minutes.

### Cited Findings

- Used 89,280 aligned one-minute futures and premium-index bars spanning Oct 1–Dec 1 UTC. The six ZIPs are Binance Vision USD-M BTCUSDT trade klines and premium-index klines for Oct and Nov monthly, plus the Dec 1 daily files. Every ZIP matched the published SHA-256, and open and close timestamps passed minute-grid validation. The spot side comes from the project’s previously verified Binance archive. [Binance public data](https://github.com/binance/binance-public-data/blob/master/python/README.md#futures-only-data), [Downloaded file manifest](btc_perpetual_manifest.json), [Spot archive manifest](../Kalshi%2015%20minute%20strategy%20search/binance_minute_manifest.json)
- The replay includes 5,600 official market outcomes and 16,746 matched quote decisions. It excluded 54 crossed or one-sided +12-minute quotes, with zero additional exclusions for futures or premium inputs. Training uses Oct 4–Nov 5, validation Nov 6–15, and holdout Nov 16–Dec 1 by contract open in UTC. The holdout was excluded from fitting and entry-setting selection for these models. Earlier project strategies were evaluated on the same dates. [Kalshi candlestick API](https://docs.kalshi.com/api-reference/market/batch-get-market-candlesticks), [Recorded quotes and settlements](../Kalshi%2015%20minute%20strategy%20search/contract_quotes.jsonl), [Replay results](perpetual_basis_results.json)
- For each quote timestamp `d`, the last admissible feature bar opens at `d − 2 minutes` and closes immediately before `d − 1 minute`. The basis uses `10,000 × (log(perpetual close) − log(spot close))`. Its two features are the deviation from its trailing 60-bar median and its three-minute change. The premium comparator uses the same transformations after conversion to basis points. The models standardize and clip added inputs using training-derived medians and interquartile ranges, and fit a separate ridge-logistic model for each lag. [Replay script](replay_perpetual_basis.py), [Decision audit](perpetual_basis_decisions.csv.gz)
- The market midpoint is the average of the recorded Yes bid and ask. The spot-adjusted comparator uses midpoint log odds as an offset with an intercept, volatility-normalized strike information, three-minute spot momentum, and recent realized spot volatility. The perpetual and premium models add their respective inputs to the same controls. All four models score the same rows at each lag. [Earlier spot model](../Kalshi%2015%20minute%20strategy%20search/compare_strategies.py), [Replay script](replay_perpetual_basis.py)

| Quote after open | Training | Validation | Holdout | Midpoint Brier | Spot-adjusted Brier | Basis Brier | Premium Brier |
|---|---:|---:|---:|---:|---:|---:|---:|
| +5 minutes | 3,128 | 952 | 1,520 | 0.199503 | 0.199974 | 0.199993 | 0.199747 |
| +9 minutes | 3,128 | 952 | 1,520 | 0.137299 | 0.137297 | 0.137110 | 0.137327 |
| +12 minutes | 3,103 | 944 | 1,499 | 0.092321 | 0.092615 | 0.092779 | 0.092701 |

- The +9 basis-minus-midpoint Brier difference was −0.000189. The paired 90% bootstrap interval across 16 UTC day blocks was [−0.000644, +0.000261]. The paired basis-minus-spot-adjusted difference was −0.000186 with interval [−0.000341, −0.000030]. At +9 in validation, basis Brier was 0.140932 against 0.140419 for midpoint and 0.140830 for the spot-adjusted model. Holdout +9 basis log loss was 0.424251 against 0.424814 for midpoint and 0.424688 for the matched spot adjustment. [Replay results](perpetual_basis_results.json)
- Adding the basis moved the +9 spot-adjusted probability by a median absolute 0.176 percentage points on the holdout and 0.934 points at the 95th percentile. [Decision audit](perpetual_basis_decisions.csv.gz)

### Inferences

- The small +9 improvement versus the spot-adjusted control is a lead for a later independent test. The mixed result across lags, flat validation, and interval against midpoint provide little evidence that the signal is a robust improvement over Kalshi pricing. The three lags share underlying contracts and the displayed bootstrap intervals are pointwise.

### Gaps

- The matched spot data are Binance BTCUSDT closes. Kalshi labels come from the exchange’s final settlement, which the series metadata bases on one minute of CF Benchmarks’ real-time USD index. An earlier and later sequence of CF Benchmarks observations, plus receipt timestamps from both feeds, would isolate cross-venue price discovery more directly. [Kalshi crypto settlement help](https://help.kalshi.com/en/articles/13823838-crypto-markets), [KXBTC15M series metadata](https://external-api.kalshi.com/trade-api/v2/series/KXBTC15M)

## Was the incremental information large enough to trade after fees and an adverse penny?

### Takeaway

The basis never met the validation entry-count minimum. At the smallest existing edge threshold, its +12-minute diagnostic lost 8.78¢ per contract after fees and a one-cent adverse entry price on the holdout.

### Cited Findings

- Evaluated Yes at the observed ask and No at one minus the observed Yes bid, taking the larger modeled edge at an ask of 10¢–95¢. The paper model pays the reported ask plus the standard quadratic taker fee `0.07 × P × (1 − P)`, then repeats the P&L with purchase price one cent higher and fee recomputed at that price. With a one-contract fill, direct-member balance changes round the fee and price together up to a centicent. The audit also reports whole-cent balance rounding on the stressed purchase price. [Kalshi series fee metadata](https://external-api.kalshi.com/trade-api/v2/series/KXBTC15M), [Kalshi fee schedule](https://kalshi.com/docs/kalshi-fee-schedule.pdf#page=2), [Kalshi fee rounding](https://docs.kalshi.com/getting_started/fee_rounding), [Replay script](replay_perpetual_basis.py)
- Trade selection uses validation only, testing 3¢, 6¢, and 10¢ of expected edge after fees and requiring at least 20 simulated entries over five days. The raw midpoint has zero entries at a positive edge because the quoted ask exceeds or equals the midpoint before fees. For basis, the 3¢ validation counts were 0, 0, and 4 across +5, +9, and +12. All higher thresholds had zero basis entries. Spot-adjusted produced only one validation entry. Both trading models failed qualification. [Replay results](perpetual_basis_results.json)
- The table is the diagnostic replay of the smallest fixed edge threshold across validation and holdout. P&L is per contract after modeled taker fees and one cent of adverse entry. A missing mean denotes zero entries. [Replay results](perpetual_basis_results.json), [Decision audit](perpetual_basis_decisions.csv.gz)

| Model and lag | Validation entries / days | Validation P&L | Holdout entries / days | Holdout wins | Holdout P&L |
|---|---:|---:|---:|---:|---:|
| Basis +5 and +9, each | 0 / 0 | — | 0 / 0 | 0 | — |
| Basis +12 | 4 / 3 | +48.37¢ | 12 / 8 | 5 | −8.78¢ |
| Spot-adjusted +12 | 1 / 1 | −39.65¢ | 1 / 1 | 1 | +37.33¢ |
| Premium +5 | 9 / 5 | −4.98¢ | 23 / 11 | 14 | +7.44¢ |
| Premium +9 | 0 / 0 | — | 0 / 0 | 0 | — |
| Premium +12 | 2 / 2 | −36.59¢ | 7 / 5 | 2 | −23.64¢ |

- Basis +12 lost $1.0537 overall on the holdout. Its day-block 90% interval was [−27.10¢, +16.57¢] per contract, and the mean excluding the best day was −16.09¢. Whole-cent rounding lowered the stressed average to −9.25¢. Premium +5 had a 90% interval of [−7.28¢, +23.84¢], selected No on 22 of 23 holdout entries, and earned $1.4691 on its best day out of $1.7112 overall. Excluding that day reduced the average to +1.21¢. [Replay results](perpetual_basis_results.json)

### Inferences

- The +9 forecast gain produced zero simulated trades at the smallest fee-adjusted hurdle. The positive +5 premium diagnostic was concentrated, followed negative validation, and had weaker holdout Brier than midpoint. The evidence supports leaving both signals out of the paper entry rules.
- Track funding timestamps separately if the question is whether perpetual mechanics create time-of-day changes in conditional volatility. A future study could use Binance’s documented public funding history and compare pre-specified windows around actual funding times with comparable UTC and non-funding windows. Realized funding rates belong on decisions made after their timestamps. [Binance Futures funding history](https://developers.binance.com/en/docs/catalog/core-trading-derivatives-trading-usd-s-m-futures/api/rest-api/market-data#get-funding-rate-history), [Funding periodicity study](https://doi.org/10.1093/jjfinec/nbac034)

### Gaps

- Quote candlesticks provide aggregate minute bid and ask fields. They give no fill confirmation, contemporaneous depth, or venue-to-venue latency. Even the adverse penny is a sensitivity, and actual taker fills would require replaying sequenced book updates or prospective paper observations. [Kalshi candlestick API](https://docs.kalshi.com/api-reference/market/batch-get-market-candlesticks)
- The replay covers one 16-day holdout. A new time interval would provide a cleaner confirmation than reusing the dates shared with previous project research. A stacked pooling of the +5, +9, and +12 diagnostics would reuse the same underlying markets.
- Reproduce offline by running `python -B replay_perpetual_basis.py` from this directory, using the saved [Binance perpetual minute series](btc_perpetual_minutes.csv.gz) and the sibling project replay inputs. Re-fetching inputs with `python -B collect_perpetual_archives.py` requires access to the six public archive URLs. The [decision audit](perpetual_basis_decisions.csv.gz) covers 7,387 unique validation and holdout contract-lag pairs and records the historical quotes, features, forecasts, and fixed-floor simulated outcomes.
