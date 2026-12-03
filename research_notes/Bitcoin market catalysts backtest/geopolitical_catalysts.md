# Geopolitical news and 15-minute Bitcoin moves

## How did Bitcoin move around major geopolitical headlines?

### Takeaway

In ten selected headline cases, the median absolute Bitcoin move was **1.176% in the 15-minute candle containing the news**, versus **0.108%** for the same weekday and Central time in nearby weeks. It stayed elevated at **0.606% in the next full candle**, versus **0.098%** for its controls. [Event results](./geopolitical_event_results.json)

### Cited Findings

- The study used the 15-minute Binance spot BTCUSDT tape from the prior research. The case list was determined from public reporting and event significance before examining candle returns. Seven selected military escalations and three separately identified relief announcements cover February 2022 through April 2026. Each was compared with 16 nearby same-weekday and same-clock candles, eight weeks before and after, using America/Chicago civil time. The scripts avoid reusing the same event within 24 hours as a control. All events had all 16 controls available. Numbers below are open-to-close returns in basis points. The event candle is the quarter-hour containing the landmark. The following candle opens at the next quarter-hour. The timestamps represent a documented public landmark or alert, and knowledge of the event plausibly reached some participants earlier. [Binance public data documentation](https://github.com/binance/binance-public-data) · [Earlier methodology](<../Bitcoin 15 minute backtest/bitcoin_empirical.md>) · [Timestamp definitions](./geopolitical_events.json) · [Replay code](./geopolitical_event_study.py)

| Documented landmark | UTC, date shown in UTC | Event candle | Next full 15 min | Matched median absolute event candle |
| --- | --- | ---: | ---: | ---: |
| Russia announces invasion of Ukraine. [Contemporaneous timeline](https://www.aljazeera.com/news/2022/2/24/timeline-putin-attacks-ukraine-how-it-happened) | 2022-02-24 03:00, approx. | −108 bp | −27 bp | 16 bp |
| First public rocket sirens at start of Oct. 7 attacks. [Inquiry timeline](https://ynet-pic1.yit.co.il/picserver6/wcm_upload_files/2025/03/19/B1kdBS00hJg/The_7_October_Parliamentary_Commission_Report___The_Roberts_Report_.pdf#page=20) | 2023-10-07 03:29 | +7 bp | +2 bp | 6 bp |
| Iranian drone launches toward Israel reported. [Contemporaneous liveblog](https://www.timesofisrael.com/liveblog-april-13-2024/) | 2024-04-13 19:48 | −300 bp | −347 bp | 6 bp |
| IDF confirms Iranian ballistic missile launches. [Contemporaneous liveblog](https://www.timesofisrael.com/liveblog-october-1-2024/) | 2024-10-01 16:34 | −47 bp | +66 bp | 13 bp |
| U.S. announces pause on most reciprocal tariffs. [Trade representative timing](https://www.finance.senate.gov/imo/media/doc/responses_to_questions_for_the_record_to_jamieson_greer2.pdf#page=19) · [Official statement](https://www.govinfo.gov/content/pkg/DCPD-202500452/html/DCPD-202500452.htm) | 2025-04-09 17:18 | +295 bp | +17 bp | 19 bp |
| Israel announces strikes on Iran. [Live report](https://www.timesofisrael.com/liveblog-june-13-2025/) · [Emergency directive](https://www.gov.il/en/pages/update-for-tourists) | 2025-06-13 00:11 | −127 bp | −58 bp | 12 bp |
| U.S. announces strikes on Iranian nuclear sites. [Timestamp and original post](https://docs.house.gov/billsthisweek/20250623/Al%20Green%20Impeachment%206.24.pdf#page=3) | 2025-06-21 23:50 | +91 bp | −14 bp | 3 bp |
| U.S. announces Israel–Iran ceasefire. [Contemporaneous timestamp](https://www.al-monitor.com/originals/2025/06/trump-announces-iran-israel-ceasefire-irgc-targets-qatars-al-udeid) | 2025-06-23 22:02 | +156 bp | +63 bp | 11 bp |
| First public Israeli alert around start of U.S.–Israeli strikes on Iran. [Live reporting](https://transcripts.cnn.com/show/ctmo/date/2026-02-28/segment/01) · [Official strike time](https://www.centcom.mil/OPERATIONS-AND-EXERCISES/EPIC-FURY/) | 2026-02-28 06:15, approx. | −141 bp | −80 bp | 11 bp |
| U.S. announces two-week Iran ceasefire. [Presidential statement](https://www.presidency.ucsb.edu/documents/statement-united-states-military-operations-iran-0) · [Contemporaneous timing](https://www.youtube.com/watch?v=uOl_T-tLMPs) | 2026-04-07 22:32, approx. | +49 bp | +106 bp | 9 bp |

- All ten primary event candles exceeded their matched absolute-move medians, and eight of ten following candles did. Seven escalations had an absolute median of 108 bp (matched 10.8 bp) on the event candle and 58 bp (matched 9.8 bp) in the next candle. Three relief announcements had an absolute median of 156 bp (matched 10.8 bp) on the event candle and 63 bp (matched 10.0 bp) next. The event candle fell in five of seven military cases and rose in all three relief cases. [Event results](./geopolitical_event_results.json)

### Inferences

- Large moves clustered around these selected policy and military news markers. Results vary by headline and the market's state. For example, Bitcoin rose about 0.91% in the event candle when the U.S. announced its June 2025 strikes. Bitcoin had already fallen 2.77% in the hour before the approximately 03:00 UTC Russian invasion anchor, a sign that a single timestamp can miss part of the repricing. [Event results](./geopolitical_event_results.json)

### Gaps

- Cases come from a judgment sample of prominent shocks. Several belong to the same conflict. Controls account for clock patterns and nearby market regimes but cannot establish causation or account for every overlapping release, anticipated escalation, market factor, or contemporaneous disclosure. [Timestamp definitions](./geopolitical_events.json) · [Replay code](./geopolitical_event_study.py)

## Did the move continue after the news was observable?

### Takeaway

Following the direction of the completed event candle worked in **8 of 10** primary examples, with a median direction-signed move of **+42.56 bp** in the next candle. Switching to the alternate landmarks as a group cut this to **6 of 10**. The unusually high volatility survived that change. [Event results](./geopolitical_event_results.json)

### Cited Findings

- The momentum calculation sets direction only after the event candle closes. It uses the next candle’s open-to-close move, with negative directions expressed as short-equivalent signed returns. It averaged +62.03 bp gross and +60.03 bp with a hypothetical 2 bp round-trip cost. The Iran drone report in April 2024 is a large contributor. Omitting it cut the gross mean to +30.42 bp, the low end of the leave-one-event-out mean range. This exercise has ten selected cases and no frozen chronological holdout. [Event results](./geopolitical_event_results.json)
- Alternate anchors changed several individual reactions. The October 2024 story moved from **−47 bp** in the confirmed-launch candle with **+66 bp** in the next to **+12 bp** in a documented earlier warning candle with **−25 bp** in the next. February 2026 moved from **−141 bp** at the initial alert to **+86 bp** at the later U.S. statement. April 2024's initial report and later confirmation both captured unusually large negative moves. When all listed alternate anchors replace primary ones, median absolute event moves are **109 bp** (9.7 bp matched) and median absolute next-window moves **47 bp** (11.4 bp matched). [Timestamp definitions](./geopolitical_events.json) · [Event results](./geopolitical_event_results.json)

### Inferences

- An objectively timestamped headline plus a completed-price-reaction filter is a concrete research candidate. The ten cases are too few and too related to infer the win rate, and the sign is sensitive to which stage of the story was tradable. Entries at exact candle opens are optimistic during fast markets. A credible follow-up would lock a timestamped news-source policy and fixed classification before testing new events, with actual sided quotes, latency, and market costs. [Replay code](./geopolitical_event_study.py) · [Kalshi order book](https://docs.kalshi.com/api-reference/market/get-market-orderbook)

### Gaps

- No 2022–26 archive of 15-minute Kalshi contracts or odds was used for this event sample. Kalshi Bitcoin settles on the CF Benchmarks Bitcoin index’s minute averages at window open and close, and contract profitability depends on the price and fees actually paid. A 0.6% spot move is a magnitude on the underlying tape. No estimate of its per-contract profit is available for these cases. [Kalshi crypto market rules](https://help.kalshi.com/en/articles/13823838-crypto-markets) · [Earlier Kalshi replay](<../Bitcoin 15 minute backtest/kalshi_empirical.md>)

## What does independent published evidence say?

### Takeaway

Primary studies on the Russia–Ukraine invasion support short-run repricing and liquidity effects. Geopolitical news indexes provide broader historical context at daily or monthly frequency. [Kamal and Wahlstrøm](https://doi.org/10.1016/j.frl.2023.104224) · [Caldara and Iacoviello](https://www.matteoiacoviello.com/gpr.htm)

### Cited Findings

- Kamal and Wahlstrøm examined hourly returns and liquidity around a threat and the actual Russian invasion for the top 5 and top 100 cryptocurrencies. They found reduced liquidity following both events and broader effects around the invasion itself. This is evidence that announcement reactions can coexist with adverse execution conditions. [Original study](https://doi.org/10.1016/j.frl.2023.104224)
- Mohamad used minute-by-minute data on currencies, crypto, metals and energy over 24 hours before and 24 hours after the invasion. The paper found Bitcoin and Brent dominated price discovery in its setup, while the documented flight-to-safety result covered the dollar, yen, silver, Brent, WTI and natural gas. The selected episode and the price-discovery measure address different questions from whether buying Bitcoin could systematically profit. [Original study](https://doi.org/10.1016/j.econlet.2022.110558)
- Caldara and Iacoviello build their index from newspaper coverage of adverse geopolitical events and risks. Their published daily data are updated Mondays and their monthly data at the beginning of each month. A future-available daily index value cannot determine what a trader knew at a 15-minute entry decision. [Federal Reserve paper](https://www.federalreserve.gov/econres/ifdp/measuring-geopolitical-risk.htm) · [Index data and publication timing](https://www.matteoiacoviello.com/gpr.htm)

### Inferences

- Shock classifications, anticipation, and spreads help explain why a volatility alert is a more defensible result than a general buy rule. A historical daily geopolitical risk index can frame regimes when aligned to its actual publication schedule. Immediate event entries require a trade-time source and an execution test. [Original study](https://doi.org/10.1016/j.frl.2023.104224) · [Index publication timing](https://www.matteoiacoviello.com/gpr.htm) · [Event results](./geopolitical_event_results.json)

### Gaps

- This case study does not test a comprehensive minute-by-minute news archive, changes in oil or equities, or their incremental contribution to real-time Bitcoin signals. No estimates of a general geopolitical or ceasefire premium are warranted from the ten cases. [Replay code](./geopolitical_event_study.py)
