# Overnight Bitcoin strategy search

This snapshot records the Droplet status at publication. Open the cloud dashboard for current progress.

**Running** · Dec 03 at 12:47:01 AM Central · 1,382,400 configurations tested

The search uses 5,600 settled Kalshi 15-minute contracts and is scheduled through Dec 03 at 07:00 AM Central.
Signals use completed Bitcoin candles before the entry quote at minute 5, 9, or 12.
Every proposed trade uses the chosen side's historical ask, the official settlement result, and the modeled taker fee.
The quote archive does not contain depth, so these results use one-contract fill proxies.

## Data and test periods

- October 4 to November 5 UTC trains gates and signals. November 6 to 15 selects the finalists. November 16 to December 1 is evaluated once after selection.
- The later period was used in previous project research. A result here needs a fresh-date replay even if it passes the screen.
- Lagged daily context with usable observations: WTI oil, VIX, 2-year yield, Broad dollar. WTI and dollar are delayed eight calendar days, VIX and yields three. Daily levels are historical series, with vintage revisions possible.
- Intraday outside BTC inputs: ETH, PAXG. PAXG is a tokenized-gold proxy.
- 4 timestamped macro releases and 0 timestamped geopolitical events in the contract archive. Event-specific results need enough independent dates.

## Configurations tested

| Family | Tested |
| --- | ---: |
| Quote repricing | 276,480 |
| Volatility transitions | 276,480 |
| Spot and perpetual pressure | 276,480 |
| Cross-asset divergences | 276,480 |
| Macro conditions | 276,480 |

[Binance market data](https://github.com/binance/binance-public-data) · [Kalshi fee schedule](https://kalshi.com/docs/kalshi-fee-schedule.pdf)
