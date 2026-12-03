# Bitcoin around U.S. economic releases

## Which scheduled releases reliably enlarged 15-minute moves?

### Takeaway

CPI produced the largest immediate move. Fed press conferences and payroll reports had the clearest evidence of elevated movement in the second 15-minute window. [Matched event results](./macro_event_results.json)

### Cited Findings

- The test used Binance BTCUSDT spot 15-minute candles from April 2021 through October 2026. The calendar retained 66 CPI releases, 66 payroll reports, 66 PPI releases, and 45 scheduled FOMC statement and press-conference pairs. BLS dates came from the dated releases in each official archive. Their release times were 8:30 a.m. Eastern or 7:30 a.m. Central. Fed statements were at 2 p.m. Eastern or 1 p.m. Central, followed by the press conference at 2:30 p.m. Eastern or 1:30 p.m. Central. The San Francisco Fed workbook independently matched the scheduled statement timestamps and included all corresponding press-conference timestamps. [CPI archive](https://www.bls.gov/bls/news-release/cpi.htm) · [CPI schedule](https://www.bls.gov/schedule/news_release/cpi.htm) · [Employment Situation archive](https://www.bls.gov/bls/news-release/empsit.htm) · [Employment Situation schedule](https://www.bls.gov/schedule/news_release/empsit.htm) · [PPI archive](https://www.bls.gov/bls/news-release/ppi.htm) · [PPI schedule](https://www.bls.gov/schedule/news_release/ppi.htm) · [FOMC calendar](https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm) · [Fed timing documentation](https://www.federalreserve.gov/econres/feds/files/2025048pap.pdf#page=36) · [SF Fed database](https://www.frbsf.org/research-and-insights/data-and-indicators/us-monetary-policy-event-study-database/) · [Release inputs](./macro_event_calendar.csv) · [Bitcoin archive manifest](../Bitcoin%2015%20minute%20backtest/binance_archive_manifest.json)
- Controls used the same weekday and local clock time within four weeks on either side, excluding dates with any indexed release. This yields up to eight control bars per event. Each pair compares the event to its own control mean. Dates use `America/New_York` to handle daylight saving. Returns are open to close in basis points, with 100 bp equal to 1%. The interval is an approximate 95% bootstrap interval for the mean paired difference, resampling event dates within each release class. Control sets can overlap, so read the intervals as descriptive. The holdout uses January 2025 through October 2026 with the release classes and horizons fixed. [Reproducible script](./macro_event_backtest.py) · [Event bars and controls](./macro_event_bars.csv)
- Movement in the first 15-minute window exceeded controls in each major class in both the April 2021–December 2024 and January 2025–October 2026 samples. The effect weakened for CPI and FOMC statements in later data. CPI's first bar had a mean absolute move of 127.96 bp versus 24.72 bp in controls before 2025, compared with 58.85 bp versus 19.99 bp in the holdout. CPI's holdout first bar reached 50 bp on 10 of 21 announcements, versus 10.3% of clock-matched controls on an event-weighted basis. [Results by period](./macro_event_results.json)

| Release | Holdout events | First 15m event vs control | Next 15m event vs control | 95% interval for next-bar paired lift |
|---|---:|---:|---:|---:|
| CPI | 21 | 58.85 vs 19.99 bp, 2.94× | 23.48 vs 16.42 bp, 1.43× | −0.88 to +16.15 bp |
| Payrolls | 21 | 42.08 vs 21.58 bp, 1.95× | 32.08 vs 13.60 bp, 2.36× | +6.28 to +32.39 bp |
| PPI | 21 | 33.88 vs 19.52 bp, 1.74× | 24.78 vs 18.40 bp, 1.35× | −1.47 to +14.32 bp |
| FOMC statement | 15 | 38.64 vs 19.24 bp, 2.01× | 24.70 vs 16.08 bp, 1.54× | −0.90 to +17.56 bp |
| Fed press conference | 15 | 51.56 vs 17.55 bp, 2.94× | 52.50 vs 15.98 bp, 3.29× | +21.39 to +53.09 bp |

[Full table data, including signed returns, volume and first-bar intervals](./macro_event_results.json)

### Inferences

- The payroll and press conference times identify heightened price-movement risk extending into another 15-minute window. In the holdout, the payroll second-bar paired lift was positive in both 2025 and 2026, as was the press-conference second-bar lift. Direction needs a separate test. [Split results](./macro_event_results.json)
- A March 2026 working paper by Kroner, Mohammed and Vega used minute data across Binance, Coinbase and OKX through 2025. Its authors found volatility, volume, and bid–ask spreads rose around CPI, payrolls and FOMC announcements and remained elevated for up to 30 minutes. Higher-yield and risk-off surprises were associated with crypto declines, with stronger effects in later years. A 2023 New York Fed working paper on 2017–2022 found limited systematic sensitivity outside CPI. The studies use different sample periods, news measures and specifications. [2026 conference draft](https://users.nber.org/~confer/conf_papers/2387/f238700/f238700.pdf) · [2023 New York Fed staff report](https://www.newyorkfed.org/research/staff_reports/sr1052.html)

### Gaps

- Dates include the actual archived releases during federal funding lapses. October 2025 CPI went unpublished. The archive sources provide report timestamps and actual values, while this study lacks a historical dataset of contemporaneous consensus forecasts. The study measures spot associations and cannot isolate causality from simultaneous unindexed news or establish that a calendar entry predicts a price direction. [BLS revised dates](https://www.bls.gov/bls/2025-lapse-revised-release-dates.htm) · [CPI archive](https://www.bls.gov/bls/news-release/cpi.htm) · [Inputs](./macro_event_calendar.csv)

## Did the completed release bar predict the next bar?

### Takeaway

A reversal after the initial FOMC statement bar is the strongest directional candidate in this set. The holdout includes just 15 meetings, and the gross confidence interval reaches slightly below zero. [Spot rule results](./macro_event_results.json)

### Cited Findings

- The FOMC rule uses the completed 1:00–1:15 p.m. Central statement candle. At 1:15, it uses the opposite direction for the 1:15–1:30 p.m. Central window ending at the scheduled press conference. The historical simulation uses the next bar's open and close as fill proxies. A 2 bp or 5 bp round-trip deduction is illustrative. Returns on the short side are direction-adjusted spot returns. [Rule implementation](./macro_event_backtest.py) · [Fed timing](https://www.federalreserve.gov/econres/feds/files/2025048pap.pdf#page=36)
- Fade won **12 of 15 holdout meetings**, averaging **+13.60 bp gross**, **+11.60 bp** after 2 bp, or **+8.60 bp** after 5 bp. The approximate 95% interval is **−0.16 to +25.77 bp** gross, and the 99% interval is **−4.71 to +29.47 bp**. Removing its strongest holdout date gives **+10.47 bp gross**. It averaged **+9.13 bp** on 30 earlier meetings with 15 wins. Yearly gross means were +21.28 bp in 2021 after March, +23.06 in 2022, +13.42 in 2023, −18.21 in 2024, +17.40 in 2025 and +9.26 through October 2026. [Rule splits and cost sensitivity](./macro_event_results.json) · [Event-level returns](./macro_event_bars.csv)
- In a smaller exploratory breakdown of the holdout, buying after an initial down statement candle won **7 of 9** at **+7.81 bp gross** and **+5.81 bp after 2 bp**, with a gross interval of **−9.08 to +21.64 bp**. Taking the down direction after an initial up candle won **5 of 6** at **+22.28 bp gross**. Those splits are too small for a direction-specific conclusion. [Direction splits](./macro_event_results.json)
- CPI momentum scored +19.84 bp gross before 2025 and +2.93 bp in the holdout, with a holdout interval of −10.34 to +16.35 bp. Payroll momentum earned +2.14 bp gross in the holdout and about zero after the modeled 2 bp cost. PPI momentum flipped from −4.97 bp earlier to +10.85 bp in the holdout. Press-conference momentum earned +3.74 bp gross in a holdout with a −26.53 to +34.84 bp interval. [Rule results](./macro_event_results.json)

### Inferences

- The FOMC reversal held up better than the training-selected calendar times in the first Bitcoin study. It remains one hypothesis among multiple examined rules, with a losing 2024, uncertain effects, and signed spot returns rather than executable Kalshi returns. [Early clock study](../Bitcoin%2015%20minute%20backtest/bitcoin_empirical.md) · [FOMC fade results](./macro_event_results.json)

### Gaps

- The signal needs the first candle to have actually closed and been received. Open-price execution at that instant is idealized. Neither bid–ask data nor a bar feed’s publish lag is represented in the spot test. The historical Kalshi replay from the prior study did not target these release windows. [Spot implementation](./macro_event_backtest.py) · [Prior Kalshi replay methods](../Bitcoin%2015%20minute%20backtest/kalshi_empirical.md)

## Do rates, the dollar or stocks improve the read, and how does it transfer to Kalshi?

### Takeaway

Traditional markets help interpret the shock at release. Their simple delayed signal rules remained inconclusive for Bitcoin's next tradable quarter-hour. The FOMC statement reversal earned +12.53¢ per Kalshi contract across only seven historical examples. [Cross-market results](./macro_event_results.json) · [Kalshi replay](./fomc_kalshi_results.json)

### Cited Findings

- The SF Fed's USMPD statement readings start 10 minutes before the FOMC statement and end 20 minutes afterward. The test used the S&P 500 futures move, dollar index move, or two-year Treasury yield change and scored BTC at +30–45 minutes after the statement. That window coincides with the beginning of the press conference. Hypotheses were following S&P 500 futures, following the opposite direction of DXY, or following the opposite direction of the two-year yield. [USMPD documentation](https://www.frbsf.org/research-and-insights/data-and-indicators/us-monetary-policy-event-study-database/) · [Methodology](https://www.frbsf.org/wp-content/uploads/wp2025-30.pdf) · [Joined event panel](./fomc_cross_market_bars.csv)
- On 15 holdout meetings, following S&P futures averaged +4.51 bp gross with a −34.66 to +40.49 bp interval after losing −7.81 bp earlier. Opposite-DXY averaged −8.07 bp, and opposite-two-year yield −9.26 bp, in the holdout. The longer-run negative result for the two-year inverse rule does not establish an opposing strategy in the holdout. [Cross-market results](./macro_event_results.json)
- Kalshi compares opening and closing one-minute BRTI averages, while these spot tests use candle opens and closes. A strategy needs the quoted executable Yes or No ask after the signal, official settlements and actual fees. A high reaction magnitude can increase entry prices or spread without raising net contract returns. [Kalshi crypto rules](https://help.kalshi.com/en/articles/13823838-crypto-markets) · [Candlesticks API](https://docs.kalshi.com/api-reference/market/get-market-candlesticks) · [Fee schedule](https://kalshi.com/fee-schedule)
- An exploratory contract replay tested the FOMC statement fade on each of the 15 later meeting dates. The signal used only the completed 1:00–1:15 p.m. Central Binance spot candle. The targeted KXBTC15M contract opened at 1:15 p.m. Central, and the entry quote used the end of its first minute at 1:16. The test used the Yes ask for up, or $1 less the Yes bid for down, and held to official settlement. Seven markets were available from live or archive APIs, covering all seven tested 2026 dates and zero of eight 2025 dates. Availability refers to matched official event and contract lookups on both endpoints. [Kalshi historical data](https://docs.kalshi.com/getting_started/historical_data) · [Historical market API](https://docs.kalshi.com/api-reference/historical/get-historical-markets) · [Historical quotes API](https://docs.kalshi.com/api-reference/historical/get-historical-market-candlesticks) · [Replay code](./fomc_kalshi_replay.py) · [Saved official inputs](./fomc_kalshi_inputs.json)
- The replay won **five of seven**, with a mean simulated ask of **57.29¢** and a gross average of **+14.14¢**. Modeling the quadratic taker fee with multiplier one gave **+12.53¢ net per contract**, or **+$0.8772 total**, with entry debit rounded to $0.0001. Using cent rounding across the sample gave **+12.14¢ net per contract**. Deducting two additional cents per fill reduced the net average to **+10.53¢**. Dropping the strongest winning date reduced the average to **+4.56¢**. These are estimated charges using the published formula, and per-market historical fees were not independently verified. [Replay results](./fomc_kalshi_results.json) · [Kalshi fee schedule](https://kalshi.com/docs/kalshi-fee-schedule.pdf)

### Inferences

- The strongest transferable observation is the scheduling of elevated volatility. The initial Fed move reversal is a more specific hypothesis with encouraging historical spot and contract results. The contract replay used the same dates that helped identify the spot candidate and contains only seven observations. It provides no independent confirmation. [Matched returns](./macro_event_results.json) · [Contract results](./fomc_kalshi_results.json)

### Gaps

- The public Fed workbook is compiled after each meeting. A timed trading test would need contemporaneous underlying futures, dollar and yield quotes with documented publication and execution latency. The simple cross-asset test covers only FOMC events and therefore cannot evaluate all intraday cross-market signals. [USMPD documentation](https://www.frbsf.org/research-and-insights/data-and-indicators/us-monetary-policy-event-study-database/)
- The Kalshi replay uses quote candles and does not establish displayed size, fill, or timing after signal publication. Re-running `python -B -X utf8 fomc_kalshi_replay.py --cached` uses the saved public responses and regenerates the results. [Kalshi order book reference](https://docs.kalshi.com/api-reference/market/get-market-orderbook) · [Replay code](./fomc_kalshi_replay.py) · [Replay inputs](./fomc_kalshi_inputs.json)
- Offline reproduction uses `python -B -X utf8 macro_event_backtest.py` from this directory with pandas, numpy, and openpyxl. The script reads the saved release calendar, SF Fed workbook and original verified spot candles, then regenerates the event-level and aggregate files. Refresh options fetch official inputs. [Code](./macro_event_backtest.py) · [Calendar](./macro_event_calendar.csv) · [SF Fed workbook](./sf_fed_fomc_market_changes.xlsx) · [Spot candles](../Bitcoin%2015%20minute%20backtest/binance_btcusdt_spot_15m.csv.gz)
